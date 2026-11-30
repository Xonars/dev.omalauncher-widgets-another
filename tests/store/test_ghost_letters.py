import importlib.util
import json
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "local/phone-widgets/ghost-letters"
spec = importlib.util.spec_from_file_location("ghost_letters_game", SOURCE / "game.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
Game = mod.Game

class GhostLettersRules(unittest.TestCase):
    def test_roles_and_rounds(self):
        for total in range(4, 13):
            g = Game.new("classic", total, 1, False, seed=total)
            self.assertFalse(g.marked)
            self.assertEqual(len(g.role_ids("accomplice")), 2 if total >= 10 else int(total >= 7))
            self.assertEqual(len(g.role_ids("witness")), int(total >= 7))
            self.assertEqual(len(g.role_ids("expert")), int(total >= 10))
            self.assertEqual(g.d["rounds"], 5 if total == 4 else 4 if total <= 7 else 3 if total <= 10 else 2)

    def test_optional_marks(self):
        for marked in (False, True):
            g = Game.new("classic", 4, 1, True, marked=marked, seed=1)
            g.d["truth"] = [r[0] for r in g.d["board"]]
            for pid in range(4):
                g.refill(pid)
            for pid in range(1, 4):
                g.post(pid, g.d["players"][pid]["hand"][0], None)
            mail = g.d["mail"][:]
            hand = g.d["players"][0]["hand"][:]
            g.publish(mail[:2] if not marked else mail[0], mail[1] if marked else None, hand[0])
            self.assertEqual(len(g.d["archive"][0]), 1)
            self.assertEqual(len(g.d["letters"][0]["echo"]), 1 if marked else 2)
            self.assertEqual(any(c.get("mark") for c in g.letter_cards(g.d["letters"][0])), marked)
            self.assertEqual(len(g.d["players"][0]["hand"]), 5)

    def test_coop_duel(self):
        g = Game.new("coop", 2, 2, True, seed=1)
        self.assertEqual(g.role_ids("killer"), [])
        while g.phase == "role":
            g.submit({})
        g.advance()
        self.assertEqual(g.actor, 0)
        g.submit({str(i): row[0] for i,row in enumerate(g.d["board"])})
        g.submit({})
        g.advance()
        hand = g.d["players"][g.actor]["hand"][:]
        g.submit({"send":hand[0], "send2":hand[1]})
        self.assertEqual(g.phase, "sort")
        self.assertEqual(len(g.d["mail"]), 2)
        ghost = g.d["players"][0]["hand"][:]
        g.submit({"echo":g.d["mail"][:], "seal":ghost[0], "seal2":ghost[1]})
        self.assertEqual(len(g.view_letter_cards()), 4)
        self.assertEqual(len(g.d["players"][0]["hand"]), 5)

    def test_individual_winners(self):
        g = Game.new("classic", 10, 1, False, seed=3)
        a,b = g.role_ids("accomplice")
        g.d["excluded"] = [a]
        g.d["solved"] = False
        g.end()
        self.assertNotIn(a, g.d["winners"])
        self.assertIn(b, g.d["winners"])

    def test_knowledge_isolated(self):
        g = Game.new("classic", 10, 1, False, seed=12)
        pid = g.role_id("detective")
        g.d["truth"] = [row[0] for row in g.d["board"]]
        first = g.player_knowledge(pid)
        score = g.theories(pid, 0, "vote")
        g.d["truth"] = [row[1] for row in g.d["board"]]
        g.d["archive"] = [[1, 2, 3]]
        self.assertEqual(first, g.player_knowledge(pid))
        self.assertEqual(score, g.theories(pid, 0, "vote"))
        self.assertFalse(first["truth"])
        self.assertIsNone(first["killer"])
        self.assertEqual(first["allies"], [])

    def test_card_associations_and_stable_ids(self):
        names = {c["name"]: c["id"] for c in mod.CARDS}
        for line, card in zip((SOURCE / "deck.txt").read_text().splitlines(), mod.CARDS):
            self.assertEqual(line.split("|")[0], card["name"])
        for a,b in (("Зонт", "Гроза"), ("Крыша", "Стена"), ("Фартук", "Зонт"), ("Батарея", "Гроза")):
            self.assertGreater(mod.affinity(names[a], names[b]), 0)
            self.assertEqual(mod.affinity(names[a], names[b]), mod.affinity(names[b], names[a]))

    def test_full_games(self):
        import random
        for total in range(2, 13):
            for marked in (False, True):
                for seed in range(4):
                    rng = random.Random(seed)
                    mode = "coop" if total < 4 else "classic"
                    ghost = seed % 2 == 0
                    g = Game.new(mode, total, 1, ghost, marked=marked,
                                 difficulty=("easy", "normal", "hard")[seed % 3], seed=seed)
                    for step in range(500):
                        g.view()
                        if g.phase == "result":
                            break
                        if g.actor is None:
                            g.advance()
                            continue
                        picks = {}
                        for group in g.groups():
                            if group["required"]:
                                options = [o["value"] for o in group["options"]]
                                if group["key"] == "send2":
                                    options.remove(picks["send"])
                                picks[group["key"]] = rng.choice(options)
                            elif group["key"] == "echo":
                                picks["echo"] = [o["value"] for o in group["options"]] if group["multiple"] else group["options"][0]["value"]
                        g.submit(picks)
                    else:
                        self.fail(f"Stuck game: {total}, {marked}, {seed}, {g.phase}")
                    self.assertTrue(g.d["winner"])
                    self.assertEqual(g.d["round"], g.d["rounds"])
                    for note in g.d["history"]:
                        if not g.d["players"][note["pid"]]["local"] and note.get("claim") is not None:
                            self.assertTrue(note.get("speech"))

    def test_private_notebooks(self):
        g = Game.new("classic", 5, 2, False, seed=8)
        a,b = g.d["local"]
        self.assertIsNone(g.notebook_view())
        g.d["round"] = 1
        g.set_phase("mail", [a])
        key = str(g.d["board"][0][0])
        before = (g.phase, g.actor, g.d["rev"])
        g.save_notebook({"marks": {key:"likely"}, "suspects": {str(b):"likely"}, "text":"private A"})
        self.assertEqual(g.notebook_view()["text"], "private A")
        self.assertEqual(before, (g.phase, g.actor, g.d["rev"]))
        g.set_phase("mail", [b])
        self.assertEqual(g.notebook_view()["text"], "")
        g.save_notebook({"marks": {key:"unlikely"}, "text":"private B"})
        g.set_phase("mail", [a])
        self.assertEqual(g.notebook_view()["marks"][key], "likely")
        with self.assertRaises(ValueError):
            g.save_notebook({"marks": {"9999":"likely"}})
        g.set_phase("discussion")
        self.assertIsNone(g.notebook_view())
        self.assertIsNone(g.view()["notebook"])

    def test_solo_notebook_during_public_discussion(self):
        g = Game.new("classic", 4, 1, False, seed=3)
        g.d["round"] = 1
        g.set_phase("discussion")
        g.save_notebook({"text":"case notes"})
        self.assertEqual(g.view()["notebook"]["text"], "case notes")
        g.d["round"] = 2
        self.assertEqual(Game(json.loads(json.dumps(g.d))).notebook_view()["text"], "case notes")

    def test_history_uses_corresponding_round(self):
        g = Game.new("classic", 4, 1, False, marked=True, seed=3)
        card = g.d["board"][0][0]
        g.d["round"] = 2
        g.d["letters"] = [dict(round=1, echo=[card], silence=[], seal=None, missing=0),
                          dict(round=2, echo=[], silence=[], seal=None, missing=0)]
        n = dict(pid=1, leads={}, suspect=None, round=1, claim=card, tests=[], check=None, speech="old")
        g.d["history"] = [n]
        g.d["notes"] = [dict(n, round=2)]
        history = g.history_view()
        self.assertFalse(history[0]["entries"][0]["claim"]["opened"])
        self.assertTrue(history[1]["entries"][0]["claim"]["opened"])
        self.assertEqual(history[1]["entries"][0]["claim"]["mark"], "Эхо")

    def test_final_round_dialogue(self):
        g = Game.new("classic", 5, 1, False, seed=4)
        g.d["round"] = g.d["rounds"]
        pid = g.role_id("detective")
        k = g.player_knowledge(pid)
        k["profile"] = "strategist"
        cid = g.d["board"][0][0]
        g.d["letters"] = []
        speech = g.bot_speech(k, cid, [cid], {"0":cid})
        self.assertNotIn("в следующем раунде", speech)
        self.assertIn("голосовани", speech)

    def test_ghost_hints_and_shared_signal(self):
        g = Game.new("classic", 5, 1, False, seed=9)
        g.d["truth"] = [row[0] for row in g.d["board"]]
        for pid in range(5):
            g.refill(pid)
        sent = [g.d["players"][pid]["hand"][0] for pid in range(1,5)]
        hand = g.d["players"][0]["hand"]
        for marked in (False,True):
            g.d["marked"] = marked
            echo, silence, own, discard = g.choose_ghost_letters(sent, hand)
            self.assertTrue(set(echo) <= set(sent))
            self.assertTrue(set(own) <= set(hand))
            self.assertLessEqual(len(own),1)
            self.assertNotIn(discard,own)
            self.assertNotIn(silence,echo)
            if marked:
                self.assertLessEqual(len(echo),1)
            else:
                self.assertIsNone(silence)

    def test_ghost_listens_to_public_versions(self):
        for difficulty in ("normal", "hard"):
            g = Game.new("classic", 6, 1, False, difficulty=difficulty, seed=9)
            g.d["truth"] = [row[0] for row in g.d["board"]]
            g.d["round"] = 2
            before = g.ghost_priorities(g.ghost_context())
            wrong = g.d["board"][2][1]
            for pid in range(1, 6):
                g.d["history"].append(dict(pid=pid, round=1, leads={"0": g.d["truth"][0],
                    "1": g.d["truth"][1], "2": wrong}, suspect=None, claim=None, tests=[]))
            context = g.ghost_context()
            weights = g.ghost_priorities(context)
            self.assertGreater(weights[2], before[2])
            self.assertGreater(weights[2], weights[0])
            self.assertEqual(context["public"][2][wrong], 1.0)
            # The ghost only uses the public record, not private hands or unpublished plans.
            for pid in range(1, 6):
                g.d["players"][pid]["hand"] = [pid]
            self.assertEqual(context, g.ghost_context())

    def test_ghost_projection_and_easy_policy(self):
        for difficulty in ("easy", "normal", "hard"):
            g = Game.new("classic", 6, 1, False, difficulty=difficulty, seed=157814185689306)
            g.d["truth"] = [row[0] for row in g.d["board"]]
            for pid in range(6):
                g.refill(pid)
            hand = g.d["players"][0]["hand"][:]
            context = g.ghost_context()
            cid = hand[0]
            before = [dict(row) for row in context["scores"]]
            g.ghost_apply_hint(context, cid)
            for i, row in enumerate(g.d["board"]):
                for c in row:
                    self.assertAlmostEqual(context["scores"][i][c],
                        before[i][c] + mod.hint_signal(g.d["board"], c, i, cid))
            g.enable_analytics()
            g.choose_ghost_letters([], hand)
            event = g.d["analytics"]["events"][-1]
            self.assertEqual(event["kind"], "bot_ghost")
            self.assertEqual("priorities" in event["decisions"][0], difficulty != "easy")

    def test_suspicion_is_explainable(self):
        g = Game.new("classic", 6, 1, False, seed=17)
        pid = g.role_id("detective")
        target = next(i for i in range(1, 6) if i != pid)
        factors = g.suspicion_factors(pid, target)
        self.assertAlmostEqual(sum(factors.values()), g.suspicion(pid, target))
        self.assertIn("evidence_conflict", factors)
        self.assertIn("claim_conflict", factors)

    def test_social_deduction_uses_time_and_persistence(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        pid = g.role_id("detective")
        target, other = [i for i in range(1, 6) if i != pid][:2]
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 3
        def statement(who, number, card):
            return dict(pid=who, round=number, leads={"0": card},
                        suspect=None, claim=None, tests=[])
        g.d["history"] = [statement(target, n, wrong) for n in (1, 2, 3)]
        g.d["history"] += [statement(other, 1, wrong), statement(other, 2, right),
                           statement(other, 3, right)]
        # In round one nothing distinguished either card; later evidence is strong.
        def score(knowledge, cid, category):
            return float(knowledge["round"] >= 2 and cid == right)
        with patch.object(mod, "evidence_score", side_effect=score):
            persistent = g.suspicion_factors(pid, target)
            revised = g.suspicion_factors(pid, other)
        self.assertEqual(persistent["persistence"], 0)
        self.assertEqual(persistent["evidence_conflict"], revised["evidence_conflict"])
        self.assertEqual(revised["evidence_conflict"], 0)
        self.assertLess(revised["revision"], 0)
        self.assertAlmostEqual(sum(v for k,v in persistent.items() if k != "noise"), 0)
        self.assertAlmostEqual(sum(v for k,v in revised.items() if k != "noise"), 0)
        self.assertLessEqual(persistent["noise"], 0.95 * 0.22)

    def test_social_deduction_does_not_read_private_roles_or_mail(self):
        g = Game.new("classic", 6, 1, False, difficulty="hard", seed=42)
        pid = g.role_id("detective")
        target = next(i for i in range(1, 6) if i != pid)
        before = g.suspicion_factors(pid, target)
        g.d["players"][target]["role"] = "killer"
        g.d["players"][target]["hand"] = [0, 1, 2]
        g.d["truth"] = [row[1] for row in g.d["board"]]
        self.assertEqual(before, g.suspicion_factors(pid, target))

    def test_public_evidence_snapshot_excludes_future_and_private_mail(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        pid = g.role_id("detective")
        knowledge = g.player_knowledge(pid)
        knowledge["letters"] = [dict(round=n, hints=[(0, 1)]) for n in (0, 1, 2)]
        knowledge["own_mail"] = [dict(round=1, missing=[1])]
        snapshot = mod.public_evidence_at(knowledge, 1)
        self.assertEqual([letter["round"] for letter in snapshot["letters"]], [0, 1])
        self.assertEqual(snapshot["own_mail"], [])
        self.assertEqual(snapshot["round"], 1)
        self.assertEqual(len(knowledge["letters"]), 3)

    def test_knowledge_deduplicates_completed_discussion(self):
        g = Game.new("classic", 5, 1, False, seed=2)
        pid = g.role_id("detective")
        n = dict(pid=pid, leads={"0":g.d["board"][0][0]}, suspect=None,
                 round=1, claim=None, tests=[])
        g.d["history"] = [n]
        g.d["notes"] = [n.copy()]
        self.assertEqual(len(g.player_knowledge(pid)["notes"]),1)

    def test_card_gestures_have_one_owner(self):
        # Structural regression: the card renderer must not intercept gestures.
        # Actual Android dispatch still needs an on-device test.
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            face = source.split("  component PlayingCard(", 1)[1].split("  component CategoryLabel(", 1)[0]
            self.assertNotIn("onTap:", face)
            self.assertNotIn("onLongPress:", face)
            for action, preview in (
                ("let current = get(choices, handAction, null)", "previewCard = option"),
                ("if canExplain { ghostNotes = remove(ghostNotes, section.key) }", "previewCard = option"),
                ("notebookMarks = set(notebookMarks, k,", "previewCard = clue"),
            ):
                before = source.split(action, 1)[0].rsplit("onTap:", 1)[0]
                self.assertIn(preview, before.split("onLongPress:", 1)[-1])

    def test_atmospheric_assets_are_public_and_complete(self):
        keys = {"ghost", "detective", "killer", "accomplice", "witness", "expert", "back", "table"}
        public = mod.public_view(None)["atmosphere"]
        self.assertEqual(set(public), keys)
        g = Game.new("classic", 5, 1, False, seed=2)
        self.assertEqual(mod.public_view(g)["atmosphere"], public)
        for key, path in public.items():
            self.assertEqual(Path(path), SOURCE / "assets/atmosphere" / (key + ".webp"))

    def test_analytics_does_not_change_seeded_games(self):
        import random
        for mode,total,ghost in (("classic",5,False),("classic",10,False),("coop",2,True),("coop",4,False)):
            for seed in (1,7):
                first=Game.new(mode,total,1,ghost,seed=seed)
                second=Game(json.loads(json.dumps(first.d)))
                second.enable_analytics()
                rng=random.Random(seed)
                for step in range(500):
                    self.assertEqual(first.d,{k:v for k,v in second.d.items() if k!="analytics"})
                    self.assertNotIn("analytics",mod.public_view(second))
                    if first.phase=="result":
                        break
                    if first.actor is None:
                        first.advance()
                        second.advance()
                        continue
                    picks={}
                    for group in first.groups():
                        if group["required"]:
                            options=[o["value"] for o in group["options"]]
                            if group["key"]=="send2":
                                options.remove(picks["send"])
                            picks[group["key"]]=rng.choice(options)
                    if first.phase=="mail":
                        picks["intent"]=first.d["board"][0][0]
                    first.submit(picks.copy())
                    second.submit(picks.copy())
                else:
                    self.fail("Game did not finish")
                events=second.d["analytics"]["events"]
                self.assertEqual([e["seq"] for e in events],list(range(1,len(events)+1)))
                self.assertTrue(any(e["kind"]=="vote_result" for e in events))
                for event in events:
                    knowledge=event.get("knowledge",{})
                    if knowledge.get("role")=="detective":
                        self.assertFalse(knowledge["truth"])
                        self.assertIsNone(knowledge["killer"])

    def test_completed_archive_and_export_privacy(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            g=Game.new("classic",5,1,False,seed=4)
            g.enable_analytics()
            mod.archive_game(g,root/"games")
            self.assertEqual(mod.archived_games(root/"games"),[])
            g.d["truth"]=[row[0] for row in g.d["board"]]
            g.d["decided"]={str(i):cid for i,cid in enumerate(g.d["truth"])}
            g.d["successes"]=3
            g.d["solved"]=True
            g.d["notebooks"]={"1":{"text":"PRIVATE-NOTE"}}
            g.d["letters"]=[dict(round=0,echo=[g.d["board"][1][1]],silence=[],seal=None,missing=0,comments={"echo":"PRIVATE-COMMENT"})]
            g.end()
            mod.archive_game(g,root/"games")
            mod.archive_game(g,root/"games")
            records=mod.archived_games(root/"games")
            self.assertEqual(len(records),1)
            self.assertNotIn("notebooks",records[0])
            self.assertEqual(mod.statistics(records)["correct"],3)
            self.assertEqual(mod.filter_records(records,{"players":12}),[])
            path=mod.export_analysis(records,root/"export")
            with zipfile.ZipFile(path) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(json.loads(z.read("manifest.json"))["games"],1)
                payload=z.read("games/"+g.d["id"]+".json")
                self.assertNotIn(b"PRIVATE-NOTE",payload)
                self.assertNotIn(b"PRIVATE-COMMENT",payload)
                self.assertEqual(json.loads(payload)["capture"]["schema"],1)
                events=[json.loads(line) for line in z.read("events/"+g.d["id"]+".jsonl").splitlines()]
                self.assertTrue(any(e["kind"]=="result" for e in events))

    def test_dynamic_flow_stops_at_public_reveal_or_local_input(self):
        for ghost in (False,True):
            g=Game.new("classic",5,1,ghost,seed=3)
            g.d["truth"]=[row[0] for row in g.d["board"]]
            for pid in range(5):
                g.refill(pid)
            g.start_round()
            mod.advance_automatically(g)
            self.assertIn(g.phase,("mail","sort","reveal"))
            self.assertNotEqual(g.phase,"intro")
            if g.phase in ("mail","sort"):
                self.assertIsNotNone(g.actor)
        g=Game.new("classic",5,2,False,seed=3)
        g.set_phase("intro")
        mod.advance_automatically(g)
        self.assertEqual(g.phase,"intro")

    def test_simulation_is_deterministic(self):
        for difficulty in ("easy", "normal", "hard"):
            a = mod.simulate_game(42, difficulty)
            b = mod.simulate_game(42, difficulty)
            self.assertEqual(a.d["decided"], b.d["decided"])
            self.assertEqual(a.d["winner"], b.d["winner"])
            self.assertEqual(a.d["local"], [])
            self.assertEqual(a.d["round"], a.d["rounds"])

    def test_verified_claim_conflict_uses_only_own_receipt(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        pid = g.role_id("detective")
        target, observer = [i for i in range(1, 6) if i != pid][:2]
        g.d["round"] = 1
        g.d["history"] = [dict(pid=target, round=1, leads={}, suspect=None,
                                 claim=12, tests=[])]
        g.d["mail_log"] = {"1": {str(pid): {"sent": 12, "sent_cards": [12]}}}
        self.assertGreater(g.suspicion_factors(pid, target)["verified_conflict"], 0)
        self.assertEqual(g.suspicion_factors(observer, target)["verified_conflict"], 0)

    def test_single_test_is_not_an_endorsed_lead(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        pid = g.d["local"][0]
        g.d["round"] = 1
        g.d["speakers"] = [pid]
        g.set_phase("note", [pid])
        card = g.d["board"][0][0]
        g.submit({"lead": [card]})
        note = g.d["history"][0]
        self.assertEqual(note["tests"], [card])
        self.assertEqual(note["leads"], {})

    def test_human_public_lead_is_separate_from_test(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        pid = g.d["local"][0]
        # This fixture represents a human investigator, not a saboteur.
        if g.d["players"][pid]["role"] == "killer":
            detective = g.role_id("detective")
            g.d["players"][pid]["role"], g.d["players"][detective]["role"] = "detective", "killer"
        g.d["round"] = 1
        g.d["speakers"] = [pid]
        g.set_phase("note", [pid])
        wrong, tested = g.d["board"][0][:2]
        self.assertIn("0", [group["key"] for group in g.groups()])
        g.submit({"lead": [tested], "0": wrong})
        note = g.d["history"][0]
        self.assertEqual(note["tests"], [tested])
        self.assertEqual(note["leads"], {"0": wrong})
        self.assertEqual(g.ghost_context()["human"][0][0]["card"], wrong)
        self.assertEqual(g.ghost_context()["human"][0][0]["confidence"], 1.0)

    def test_final_confirmation_is_clear_and_once_per_category(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        g.d["truth"] = [row[0] for row in g.d["board"]]
        g.d["round"] = g.d["rounds"]
        context = g.ghost_context()
        cid = g.d["players"][0]["hand"][0] if g.d["players"][0]["hand"] else 0
        g.ghost_margins = lambda card: [0.65, 0.0, -0.1]
        self.assertEqual([i for i, _ in g.ghost_confirmation(cid, context)], [0])
        g.ghost_apply_hint(context, cid)
        self.assertEqual(context["confirmed"], [0])
        self.assertEqual(g.ghost_confirmation(cid, context), [])
        context["confirmed"] = []
        g.ghost_margins = lambda card: [0.65, 0.0, -0.5]
        self.assertEqual(g.ghost_confirmation(cid, context), [])
        g.ghost_margins = lambda card: [0.65, 0.0, 0.0]
        context["remaining"] = 2
        self.assertEqual(g.ghost_confirmation(cid, context), [])

    def test_sabotage_focus_reacts_to_public_endorsements(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        g.d["truth"] = [row[0] for row in g.d["board"]]
        pid = g.role_id("killer")
        g.d["letters"] = []
        g.d["history"] = []
        g.d["notes"] = []
        self.assertEqual(mod.sabotage_focus(g.player_knowledge(pid)), 0)
        for who in range(1, 6):
            if who != pid:
                g.d["history"].append(dict(pid=who, round=1, leads={"2":g.d["board"][2][1]},
                                           suspect=None, claim=None, tests=[]))
        self.assertEqual(mod.sabotage_focus(g.player_knowledge(pid)), 2)

    def test_arrest_ballot_excludes_self(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        pid = g.d["local"][0]
        g.start_vote(["suspect"])
        options = g.ballot_groups()[0]["options"]
        self.assertNotIn(pid, [o["value"] for o in options])

    def test_kremlin_seed_initial_deal_recovers_missing_clue(self):
        seed = 141717134229087
        for difficulty in ("normal", "hard", "easy"):
            g = Game.new("classic", 6, 1, False, difficulty=difficulty, seed=seed)
            self.assertEqual(g.d["board"], [[51, 6, 65, 94], [32, 105, 49, 117], [20, 125, 57, 106]])
            g.d["truth"] = [94, 117, 20]
            before = g.d["deck"][:]
            self.assertTrue(all(g.ghost_margins(c)[2] <= 0 for c in before[-5:]))
            g.enable_analytics()
            g.prepare_ghost_deal()
            self.assertCountEqual(before, g.d["deck"])
            if difficulty == "easy":
                self.assertEqual(before, g.d["deck"])
                continue
            self.assertLessEqual(len(set(g.d["deck"][-5:]) - set(before[-5:])), 2)
            self.assertTrue(any(g.ghost_margins(c)[2] >= 0.32 and
                                min(g.ghost_margins(c)) >= -0.28 for c in g.d["deck"][-5:]))
            self.assertTrue(any(g.ghost_margins(c)[1] >= 0.32 for c in g.d["deck"][-5:]))
            event = g.d["analytics"]["events"][-1]
            self.assertEqual(event["kind"], "ghost_deal")
            self.assertGreater(event["coverage_after"][2], event["coverage_before"][2])
            # No hidden deck search after the initial deal.
            g.refill(0)
            deck = g.d["deck"][:]
            g.prepare_ghost_deal()
            self.assertEqual(deck, g.d["deck"])
        human = Game.new("classic", 6, 1, True, seed=seed)
        human.d["truth"] = [row[0] for row in human.d["board"]]
        before = human.d["deck"][:]
        human.prepare_ghost_deal()
        self.assertEqual(before, human.d["deck"])

    def test_silence_can_eliminate_one_of_tied_alternatives(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, seed=42)
        g.d["truth"] = [row[0] for row in g.d["board"]]
        rival = g.d["board"][2][1]
        context = g.ghost_context()
        hint = g.d["deck"][-1]
        def signal(board, cid, category, card):
            return 2.0 if category == 2 and cid == rival else 0.0
        with patch.object(mod, "hint_signal", side_effect=signal):
            g.d["marked"] = False
            self.assertEqual(g.adaptive_ghost_gain(hint, context, negative=True), 0)
            g.d["marked"] = True
            self.assertGreater(g.adaptive_ghost_gain(hint, context, negative=True), 0.22)

    def test_unbacked_churn_is_weak_and_not_a_single_revision(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        pid = g.role_id("detective")
        target = next(i for i in range(1, 6) if i != pid)
        g.d["round"] = 3
        for n, cid in enumerate(g.d["board"][2][:3], 1):
            g.d["history"].append(dict(pid=target, round=n, leads={"2": cid},
                                       suspect=None, claim=None, tests=[]))
            factor = g.suspicion_factors(pid, target)["unbacked_churn"]
            self.assertEqual(factor, 0.0)

    def test_investigation_is_public_and_tracks_withdrawal(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        g.d["round"] = 2
        owner = g.d["local"][0]
        source, other = [i for i in range(1, 6) if i != owner][:2]
        def note(pid, number, suspect):
            return dict(pid=pid, round=number, leads={}, suspect=suspect, claim=None,
                        tests=[], check=None, speech="", reason="Публичное основание")
        g.d["history"] = [note(source, 1, owner), note(source, 2, None), note(other, 2, owner)]
        g.d["notes"] = [g.d["history"][-1].copy()]
        g.set_phase("discussion")
        g.save_notebook({"text":"private text", "suspects":{str(source):"likely"}})
        data = g.investigation_view()
        self.assertEqual(data["me"]["count"], 1)
        self.assertEqual(data["me"]["incoming"][0]["pid"], other)
        outgoing = next(p for p in data["people"] if p["pid"] == other)
        self.assertEqual(outgoing["outgoing_pid"], owner)
        self.assertEqual(outgoing["outgoing_reason"], "Публичное основание")
        self.assertEqual(g.public_suspicions()[owner], 1)
        row = next(p for p in data["people"] if p["pid"] == source)
        self.assertEqual(row["rounds"][0]["suspect"], g.name(owner))
        self.assertTrue(row["rounds"][1]["spoken"])
        self.assertIsNone(row["rounds"][1]["suspect"])
        self.assertIsNone(row["outgoing_pid"])
        self.assertEqual(row["outgoing_reason"], "")
        self.assertNotIn("private text", json.dumps(data))
        self.assertNotIn("truth", data)
        self.assertNotIn("role", row)
        self.assertNotIn("hand", row)
        self.assertTrue(data["can_respond"])
        g.defend({"choice":0})
        self.assertFalse(g.investigation_view()["can_respond"])
        self.assertEqual(g.investigation_view()["response"], mod.DEFENSES[0])
        with self.assertRaises(ValueError):
            g.defend({"choice":1})
        self.assertEqual(Game(json.loads(json.dumps(g.d))).investigation_view()["response"], mod.DEFENSES[0])

    def test_tentative_hypothesis_is_not_sustained_sabotage(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        observer = g.role_id("detective")
        target = next(i for i in range(1, 6) if i != observer)
        correct, wrong = g.d["board"][0][:2]
        g.d["round"] = 3
        def note(n, card, stance):
            return dict(pid=target, round=n, leads={"0":card}, suspect=None, claim=None,
                        tests=[card], stance=stance)
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == correct)):
            g.d["history"] = [note(n, wrong, 0) for n in (1,2,3)]
            tentative = g.suspicion_factors(observer, target)
            g.d["history"] = [note(n, wrong, 2) for n in (1,2,3)]
            persistent = g.suspicion_factors(observer, target)
            g.d["history"][-1] = note(3, correct, 2)
            revised = g.suspicion_factors(observer, target)
        self.assertEqual(tentative["persistence"], 0)
        self.assertGreater(persistent["persistence"], 0)
        self.assertEqual(tentative["evidence_conflict"], persistent["evidence_conflict"])
        self.assertLess(revised["constructive_revision"], 0)
        self.assertLess(sum(revised.values()), sum(persistent.values()))

    def test_ghost_test_does_not_erase_prior_public_version(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        owner = g.d["local"][0]
        # This fixture represents a human investigator, not a saboteur.
        if g.d["players"][owner]["role"] == "killer":
            detective = g.role_id("detective")
            g.d["players"][owner]["role"], g.d["players"][detective]["role"] = "detective", "killer"
        wrong, tested = g.d["board"][0][:2]
        g.d["round"] = 3
        g.d["history"] = [
            dict(pid=owner, round=1, leads={"0": wrong}, suspect=None, claim=None, tests=[]),
            dict(pid=owner, round=2, leads={}, suspect=None, claim=None, tests=[tested])]
        self.assertEqual(g.ghost_context()["human"][0][0]["card"], wrong)

    def test_public_self_contradiction_and_dossier(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        a, b = 1, 2
        good, bad = g.d["board"][0][:2]
        g.d["round"] = 2
        g.d["history"] = [
            dict(pid=b, round=1, leads={"0": bad}, suspect=None, claim=None, tests=[]),
            dict(pid=a, round=2, leads={"0": bad}, suspect=b, claim=None, tests=[],
                 reason=f'Версия «{mod.CARDS[bad]["name"]}» расходилась с письмами.')]
        g.set_phase("discussion")
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == good)):
            knowledge = g.player_knowledge(0)
            self.assertEqual(len(g.public_contradictions(knowledge, a)), 1)
            dossier = next(p for p in g.investigation_view()["people"] if p["pid"] == a)
            self.assertEqual(len(dossier["arguments_against"]), 1)
            g.d["truth"] = [row[-1] for row in g.d["board"]]
            self.assertEqual(dossier, next(p for p in g.investigation_view()["people"] if p["pid"] == a))

    def test_investigation_ui_available_in_both_owl_entries(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            for text in ("component Investigation(data)", "Матрица публичных подозрений",
                         'key: "people"', 'notebookTab', 'defend ${sh(token)}'):
                self.assertIn(text, source)

    def test_mobile_board_has_round_letters_panel(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            self.assertIn("component LettersPanel(letters)", source)
            self.assertIn("Первая зацепка", source)
            self.assertIn("LettersPanel { letters: sheet.letters }", source)
            self.assertIn("columns: compactBoard ? (livingMobile ? 4 : (showDesk || layoutWidth < 320 ? 2 : 4)) : 2", source)

    def test_detective_hand_respects_local_turn_privacy(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        pid = g.d["local"][0]
        g.d["round"] = 1
        g.refill(pid)
        g.set_phase("discussion")
        self.assertEqual([c["value"] for c in g.detective_hand_view()], g.d["players"][pid]["hand"])
        g.set_phase("role", [pid])
        self.assertEqual(g.detective_hand_view(), [])
        multi = Game.new("classic", 6, 2, False, seed=42)
        multi.d["round"] = 1
        a, b = multi.d["local"]
        multi.refill(a)
        multi.refill(b)
        multi.set_phase("discussion")
        self.assertEqual(multi.detective_hand_view(), [])
        multi.set_phase("mail", [a])
        self.assertEqual([c["value"] for c in multi.detective_hand_view()], multi.d["players"][a]["hand"])
        multi.set_phase("mail", [b])
        self.assertEqual([c["value"] for c in multi.detective_hand_view()], multi.d["players"][b]["hand"])

    def test_unified_table_components(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            self.assertIn("component DetectiveHand(hand, editable = false)", source)
            self.assertIn("choices = remove(choices, slot.key)", source)
            self.assertIn('notebookTab == "people" && game.investigation != null', source)
            self.assertNotIn('key: "", label: "Стол"', source)
            self.assertNotIn('key: "letters", label: "Письма"', source)
            self.assertIn('component NotebookJournal(rounds, letters)', source)
            self.assertIn('notebookTab == "history"', source)
            self.assertIn('key: "history", label: "Журнал"', source)
            self.assertIn('text: "Блокнот";', source)

    def test_notebook_autosave_and_contextual_turn_actions(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            self.assertIn("on notebookRequest {", source)
            self.assertIn("on notebookReceipt {", source)
            self.assertIn("notebookPersisted = notebookPending", source)
            self.assertNotIn("Сохранить и закрыть", source)
            self.assertIn("component ReplyEditor(groups)", source)
            self.assertIn('detectiveHandOpen = phase == "mail"', source)
            self.assertIn("TurnAction {}", source)
            self.assertIn('if livingMobile { PhasePanel {} }', source)

    def test_mobile_polish_layout_guards(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            letters = source.split("  component LettersPanel(", 1)[1].split("  component LivingBoard(", 1)[0]
            self.assertIn("fill: width; height: livingMobile ? (featured ? 26 : 23) : 32", letters)
            self.assertNotIn('text: "Все"', letters)
            self.assertIn('fontWeight: 700; weight: 1; maxLines: 1', letters)
            self.assertIn('Table { rows: rows; editable: true }', source)
            self.assertIn('component ReplyModes(groups)', source)
            self.assertIn('Table { rows: sheet.board; interactive: true }', source)
            self.assertIn('selectingTest && testAllowed', source)
            self.assertIn('selectingCategory', source)
            self.assertIn('state dynamicFlow = false', source)
            self.assertIn('let autoStep = solo &&', source)
            self.assertIn('if detectiveHandOpen {', source)
            self.assertIn('component TablePlayers(players)', source)
            self.assertIn('component LiveStatement(player, opinion, progress)', source)
            self.assertIn('lettersPanelOpen ? letters : [first(letters)]', source)
            self.assertIn('if spotlight || get(fullSpeech, player, false)', source)
            self.assertNotIn('onTap: intentOpen = !intentOpen', source)
            self.assertNotIn('height: mini ? 20 : 29', source)

    def test_testimony_never_endorses_a_candidate_or_creates_suspicion(self):
        from unittest.mock import patch
        for difficulty in ("easy", "normal", "hard"):
            g = Game.new("classic", 6, 1, False, difficulty=difficulty, seed=42)
            owner = g.d["local"][0]
            observer = next(i for i in range(1, 6) if i != owner)
            g.d["round"] = 1
            g.d["speakers"] = [owner]
            g.set_phase("note", [owner])
            wrong, right = g.d["board"][0][:2]
            g.submit({"test": [wrong]})
            note = g.d["history"][0]
            self.assertEqual(note["leads"], {})
            self.assertEqual(note["tests"], [wrong])
            self.assertEqual(note["stance"], 0)
            self.assertEqual(mod.public_opinions(g.player_knowledge(observer), 0), {})
            context = g.ghost_context()
            self.assertEqual(sum(context["public"][0].values()), 0)
            self.assertEqual(context["human"][0], [])
            self.assertEqual(context["tested"][0], 1)
            with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == right)):
                factors = g.suspicion_factors(observer, owner)
                self.assertEqual(factors["evidence_conflict"], 0)
                self.assertTrue(g.public_reason(observer, owner).startswith("Предварительное подозрение"))

    def test_unopened_mail_is_not_negative_evidence(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        pid = g.d["local"][0]
        k = g.player_knowledge(pid)
        c = k["board"][0][0]
        baseline = mod.evidence_score(k, c, 0)
        k["own_mail"] = [dict(round=1, missing=[7, 99])]
        self.assertEqual(mod.evidence_score(k, c, 0), baseline)

    def test_one_wrong_theory_is_not_a_public_accusation(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        owner = g.d["local"][0]
        observer = next(i for i in range(1, 6) if i != owner)
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 2
        g.d["history"] = [dict(pid=owner, round=1, leads={"0":wrong},
                              suspect=None, claim=None, tests=[], stance=2)]
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == right)):
            self.assertEqual(g.suspicion_factors(observer, owner)["evidence_conflict"], 0)
            self.assertTrue(g.public_reason(observer, owner).startswith("Предварительное подозрение"))
            g.d["history"].append(dict(g.d["history"][0], round=2))
            self.assertEqual(g.suspicion_factors(observer, owner)["persistence"], 0)
            self.assertTrue(g.public_reason(observer, owner).startswith("Предварительное подозрение"))
            g.d["round"] = 3
            g.d["history"].append(dict(g.d["history"][0], round=3))
            self.assertGreater(g.suspicion_factors(observer, owner)["persistence"], 0)
            self.assertIn("не доказательство вины", g.public_reason(observer, owner))

    def test_direct_functional_associations(self):
        self.assertEqual(mod.affinity(7, 1), 4.0)
        self.assertEqual(mod.affinity(99, 110), 4.0)
        self.assertEqual(mod.affinity(1, 7), mod.affinity(7, 1))

    def test_testimony_is_first_reply_mode(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            self.assertIn('state replyMode = "letter"', source)
            self.assertIn('key: "letter", label: "Показание"', source)
            self.assertIn("Версию преступления не заявляю.", source)

    def test_engine4_association_precision(self):
        names = {c["name"]: c["id"] for c in mod.CARDS}
        a = lambda x, y: mod.affinity(names[x], names[y])
        self.assertGreater(a("Экран", "Картина"), a("Стул", "Картина"))
        self.assertGreater(a("Стул", "Подушка"), a("Стул", "Картина"))
        self.assertEqual(a("Ключ", "Замок"), 4.0)
        self.assertEqual(a("Проволока", "Катушка"), 4.0)
        self.assertLess(mod.association_weight("дом", 3), mod.association_weight("изображение", 3))
        self.assertEqual(a("Экран", "Картина"), a("Картина", "Экран"))

    def test_engine4_evidence_does_not_expire(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        k = g.player_knowledge(1)
        k["letters"] = [dict(round=0, hints=[(7, 1)])]
        c = k["board"][0][0]
        self.assertEqual(mod.evidence_score(dict(k, round=1), c, 0),
                         mod.evidence_score(dict(k, round=4), c, 0))

    def test_engine4_mitigation_cannot_buy_innocence(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        observer = g.role_id("detective")
        target = next(i for i in range(1, 6) if i != observer)
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 3
        g.d["history"] = [dict(pid=target, round=1, leads={"0":wrong}, suspect=None, claim=None, tests=[]),
                          dict(pid=target, round=2, leads={"0":right}, suspect=None, claim=None, tests=[]),
                          dict(pid=target, round=3, leads={"0":right}, suspect=None, claim=None, tests=[])]
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(k["round"] > 1 and c == right)):
            factors = g.suspicion_factors(observer, target)
        self.assertLess(factors["constructive_revision"], 0)
        self.assertAlmostEqual(sum(factors[k] for k in ("revision", "constructive_revision",
            "supported_leads", "response", "mitigation_cap")), 0)
        self.assertEqual(factors["social"], 0)

    def test_engine4_tentative_lead_is_not_public_endorsement(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        observer, target = 1, 2
        c = g.d["board"][0][0]
        g.d["history"] = [dict(pid=target, round=1, leads={"0":c}, suspect=None, claim=None, tests=[], stance=0)]
        self.assertEqual(mod.public_opinions(g.player_knowledge(observer), 0), {})
        self.assertEqual(sum(g.ghost_context()["public"][0].values()), 0)

    def test_engine4_coverage_uses_combined_rivals(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        g.d["truth"] = [r[0] for r in g.d["board"]]
        a, b, c, d = g.d["board"][0]
        first = {a:2, b:3, c:0, d:0}
        second = {a:2, b:0, c:3, d:0}
        combined = {k:first[k]+second[k] for k in first}
        self.assertEqual(mod.row_gap(first,a), -1)
        self.assertEqual(mod.row_gap(second,a), -1)
        self.assertEqual(mod.row_gap(combined,a), 1)
        self.assertGreater(mod.log_odds(combined,a), mod.log_odds(first,a))

    def test_engine4_public_claim_dispute_is_symmetric_and_not_proof(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        c = g.d["deck"][-1]
        g.d["history"] = [dict(pid=p, round=1, leads={}, suspect=None, claim=c, tests=[]) for p in (1, 2)]
        k = g.player_knowledge(3)
        self.assertEqual(len(g.public_claim_disputes(k, 1)), 1)
        self.assertEqual(len(g.public_claim_disputes(k, 2)), 1)
        self.assertEqual(g.suspicion_factors(3, 1)["verified_conflict"], 0)
        self.assertEqual(g.suspicion_factors(3, 2)["verified_conflict"], 0)

    def test_engine4_public_pressure_requires_repeat_and_adoption(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, seed=42)
        good, wrong = g.d["board"][0][:2]
        g.d["round"] = 3
        def n(pid, number, cid, stance=2):
            return dict(pid=pid, round=number, leads={"0":cid}, suspect=None, claim=None, tests=[], stance=stance)
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == good)):
            g.d["history"] = [n(1,1,wrong), n(2,1,good), n(1,2,wrong), n(2,3,wrong)]
            self.assertEqual(len(g.public_pressure_events(g.player_knowledge(3), 1)), 1)
            g.d["history"][-1]["stance"] = 0
            self.assertEqual(g.public_pressure_events(g.player_knowledge(3), 1), [])
            g.d["history"][-1]["stance"] = 2
            g.d["history"][0]["stance"] = 0
            self.assertEqual(g.public_pressure_events(g.player_knowledge(3), 1), [])

    def test_v5_last_two_cases_honest_versions_are_neutral(self):
        # Public human statements and letters from the classic and witness cases.
        for mode, total, board, letters, notes in (
            ("classic", 6, [[23,96,103,101],[83,29,44,51],[116,38,58,130]],
             [(0,[84],None),(1,[82],88),(2,[10],None),(3,[73],None),(4,[],None)],
             [(1,{"1":83},64,[58],2),(2,{"1":83,"2":116},70,[23],1),
              (3,{"0":101,"1":83,"2":116},114,[130],2),(4,{"0":101,"1":83,"2":116},97,[96],2)]),
            ("witness", 7, [[61,15,88,0],[54,108,64,124],[115,71,122,28]],
             [(0,[32],None),(1,[31],87),(2,[],None),(3,[83],None),(4,[],74)],
             [(1,{"0":15,"2":28},82,[0],1),(2,{"0":15,"2":28},41,[54],1),
              (3,{},121,[122],0),(4,{},35,[124],0)])):
            g = Game.new(mode, total, 1, False, difficulty="normal", seed=42)
            target = g.d["local"][0]
            observer = next(p for p in range(1,total) if p != target and g.d["players"][p]["role"] == "detective")
            g.d["board"], g.d["round"] = board, 4
            g.d["letters"] = [dict(round=n,echo=e,seal=s,silence=[],extra=[]) for n,e,s in letters]
            g.d["history"] = [dict(pid=target,round=n,leads=l,claim=c,tests=t,stance=st,suspect=None)
                              for n,l,c,t,st in notes]
            factors = g.suspicion_factors(observer,target)
            for key in ("persistence","evidence_conflict","unsupported_shift","unbacked_churn","impossible_claim"):
                self.assertEqual(factors[key],0,(mode,key))
            self.assertTrue(g.public_reason(observer,target).startswith("Предварительное подозрение"))

    def test_v5_impossible_public_mail_and_valid_echo(self):
        g = Game.new("classic",6,1,False,seed=42)
        observer = g.role_id("detective")
        target = next(p for p in range(1,6) if p != observer)
        g.d["round"] = 2
        c = g.d["deck"][-1]
        g.d["history"] = [dict(pid=target,round=1,leads={},claim=c,tests=[],suspect=None)]
        g.d["letters"] = [dict(round=1,echo=[c],seal=None,silence=[],extra=[])]
        self.assertEqual(g.suspicion_factors(observer,target)["impossible_claim"],0)
        g.d["letters"][0]["round"] = 2
        self.assertGreater(g.suspicion_factors(observer,target)["impossible_claim"],1)
        g.d["letters"][0].update(round=1,echo=[],seal=c)
        self.assertGreater(g.suspicion_factors(observer,target)["impossible_claim"],1)

    def test_v5_semantic_priority(self):
        names = {c["name"]:c["id"] for c in mod.CARDS}
        a = lambda x,y:mod.affinity(names[x],names[y])
        self.assertGreater(a("Шарф","Лёд"),a("Ракета","Лёд"))
        self.assertGreater(a("Доска","Парта"),a("Доска","Катушка"))
        self.assertGreater(a("Поезд","Ракета"),a("Компас","Ракета"))

    def test_v51_ghost_ignores_hostile_endorsement_not_private_hands(self):
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        owner = g.d["local"][0]
        killer = g.role_id("killer")
        if killer != owner:
            g.d["players"][killer]["role"], g.d["players"][owner]["role"] = "detective", "killer"
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 2
        detective = g.role_id("detective")
        g.d["history"] = [
            dict(pid=detective, round=1, leads={"0":right}, suspect=None, claim=None, tests=[], stance=1),
            dict(pid=owner, round=1, leads={"0":wrong}, suspect=None, claim=None, tests=[], stance=2)]
        context = g.ghost_context()
        self.assertEqual(context["public"][0][right], 1.0)
        self.assertEqual(context["public"][0][wrong], 0.0)
        self.assertEqual(context["human"][0], [])
        g.d["players"][owner]["hand"] = [0, 1, 2]
        self.assertEqual(context, g.ghost_context())

    def test_v51_arrest_does_not_override_rank_with_second_noise(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        owner = g.d["local"][0]
        observer = next(p for p in range(1,6) if p != owner and g.d["players"][p]["role"] == "detective")
        preferred = next(p for p in range(1,6) if p != observer)
        g.d["vote_keys"] = ["suspect"]
        g.d["ballots"] = {str(owner): {"suspect": next(p for p in range(1,6) if p != owner)}}
        with patch.object(g, "suspicion", side_effect=lambda p,t: 0.02 if t == preferred else 0.01), \
                patch.object(g, "noise", side_effect=lambda purpose,*parts: float(purpose == "uncertain arrest" and parts[1] != preferred)):
            g.finish_vote()
        self.assertEqual(g.d["ballots"][str(observer)]["suspect"], preferred)

    def test_v52_discussion_follows_fixed_seats_and_never_skips(self):
        for difficulty in ("easy", "normal", "hard"):
            g = Game.new("classic", 7, 1, False, difficulty=difficulty, seed=42)
            g.d["truth"] = [row[0] for row in g.d["board"]]
            g.d["local"] = []
            for p in g.d["players"]:
                p["local"] = None
            for number in (1, 2):
                g.d["round"] = number
                g.d["notes"] = []
                g.set_phase("reveal")
                g.advance()
                order = g.d["turn_order"]
                for position, pid in enumerate(order, 1):
                    self.assertEqual(g.phase, "statement")
                    self.assertEqual(g.d["speaker"], pid)
                    self.assertEqual(g.flow_view()["current_speaker"], pid)
                    self.assertEqual(g.flow_view()["discussion_order"], order)
                    self.assertEqual(g.flow_view()["spoken"], position)
                    self.assertEqual(g.flow_view()["spoken_ids"], order[:position])
                    self.assertEqual(g.flow_view()["next_speaker"], order[position] if position < len(order) else None)
                    accused = g.d["notes"][-1]["suspect"]
                    if number == 1 and accused is not None:
                        self.assertIn(accused, order[:position-1])
                    g.advance()
                self.assertEqual(g.phase, "discussion")
                self.assertEqual(g.flow_view()["spoken"], 6)
                self.assertIsNone(g.flow_view()["next_speaker"])

    def test_v6_order_is_seeded_and_persistent(self):
        orders = set()
        for seed in range(20):
            g = Game.new("classic", 6, 1, False, seed=seed)
            order = g.d["turn_order"][:]
            orders.add(tuple(order))
            self.assertEqual(sorted(order), list(range(1,6)))
            self.assertEqual([p["value"] for p in g.view()["roster"]], [0] + order)
            self.assertEqual(Game(json.loads(json.dumps(g.d))).d["turn_order"], order)
            for _ in range(2):
                g.start_round()
                self.assertEqual(g.d["writers"], order)
        self.assertGreater(len(orders), 1)

    def test_v6_public_followup_is_weak_and_requires_repeated_endorsement(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, seed=42)
        observer = g.role_id("detective")
        target = next(p for p in g.d["turn_order"] if p != observer)
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 2
        g.d["exchanges"] = {"1": [dict(source=observer, target=target, key="0", rival=wrong,
                                      alternative=right, gap=0.8, supported=False)]}
        note = dict(pid=target, round=2, leads={"0": wrong}, suspect=None, claim=None, tests=[], stance=1)
        g.d["notes"] = [note]
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == right)):
            self.assertGreater(g.suspicion_factors(observer, target)["challenge_followup"], 0)
            note["stance"] = 0
            self.assertEqual(g.suspicion_factors(observer, target)["challenge_followup"], 0)
            note["stance"] = 1
            note["leads"] = {"0": right}
            self.assertEqual(g.suspicion_factors(observer, target)["challenge_followup"], 0)

    def test_v6_mail_uses_same_order_before_and_after_human(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        owner = g.d["local"][0]
        order = [p for p in g.d["turn_order"] if p != owner]
        order.insert(2, owner)
        g.d["turn_order"] = order
        g.d["truth"] = [r[0] for r in g.d["board"]]
        for p in range(6):
            g.refill(p)
        g.enable_analytics()
        g.start_round()
        g.advance()
        self.assertEqual(g.actor, owner)
        self.assertEqual([e["pid"] for e in g.d["analytics"]["events"] if e["kind"] == "mail"], order[:2])
        g.submit({"send": g.d["players"][owner]["hand"][0]})
        self.assertEqual([e["pid"] for e in g.d["analytics"]["events"] if e["kind"] == "mail"], order)
        self.assertEqual(g.phase, "reveal")

    def test_v6_followup_can_question_last_speaker(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, seed=42)
        source = next(p for p in g.d["turn_order"] if p not in g.d["local"])
        target = next(p for p in g.d["turn_order"] if p != source)
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 1
        g.d["notes"] = [dict(pid=p, round=1, leads={"0": c}, suspect=None, claim=None, tests=[], stance=1)
                        for p,c in [(source,right),(target,wrong)]]
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == right)):
            g.round_exchanges()
        self.assertTrue(any(e["target"] == target for e in g.d["exchanges"]["1"]))

    def test_v6_retry_only_tied_candidates(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        g.d["leaders"] = {"suspect": [2, 4]}
        g.d["pass_no"] = 1
        self.assertEqual(g.candidates("suspect"), [2, 4])

    def test_v6_reveal_heading_above_table(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl", ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            start = source.index('SceneTitle { heading: "Ход Призрака"')
            self.assertLess(start, source.index('Table { rows: sheet.board; interactive: true }', start))
            self.assertIn('phase != "statement" && phase != "reveal"', source)

    def test_v52_unsaid_and_empty_statements_are_not_accusation_targets(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        owner = g.d["local"][0]
        first, waiting = [p for p in range(1,6) if p != owner][:2]
        g.d["round"] = 1
        g.d["speakers"] = [owner, waiting]
        g.set_phase("note", [owner])
        self.assertEqual(g.discussion_targets(owner), [])
        self.assertFalse(any(s["key"] == "person" for s in g.groups()))
        with self.assertRaises(ValueError):
            g.submit({"person": waiting})
        note = dict(pid=first, round=1, leads={}, suspect=None, claim=None, tests=[], stance=0)
        g.d["notes"] = [note]
        self.assertEqual(g.discussion_targets(owner), [])
        note["tests"] = [g.d["board"][0][0]]
        self.assertEqual(g.discussion_targets(owner), [first])
        self.assertEqual([o["value"] for s in g.groups() if s["key"] == "person" for o in s["options"]], [first])
        g.d["history"] = [note]
        g.d["notes"] = []
        g.d["round"] = 2
        self.assertEqual(g.discussion_targets(owner), [first])

    def test_v52_dynamic_mode_preserves_public_statement(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        g.set_phase("statement")
        before = g.d.copy()
        mod.advance_automatically(g)
        self.assertEqual(g.d, before)
        mod.advance_automatically(g, include_intro=False)
        self.assertEqual(g.d, before)

    def test_v52_arrest_uses_only_top_roster_and_withdrawn_suspicions(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        owner = g.d["local"][0]
        source, target = [p for p in range(1,6) if p != owner][:2]
        g.d["round"] = 2
        g.d["history"] = [
            dict(pid=source, round=1, leads={}, suspect=target, claim=None, tests=[]),
            dict(pid=source, round=2, leads={}, suspect=None, claim=None, tests=[])]
        g.start_vote(["suspect"])
        options = g.ballot_groups()[0]["options"]
        self.assertNotIn(owner, [o["value"] for o in options])
        self.assertNotIn(0, [o["value"] for o in options])
        self.assertEqual(next(o for o in options if o["value"] == target)["supporters"], [])
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            self.assertIn('choices = set(choices, "suspect", player.value)', source)
            self.assertIn('activeBallot.options ?? []).any(o => o.value == player.value)', source)
            self.assertIn('ballot ? [] :', source)
            self.assertNotIn('Собрать остальные версии', source)
            self.assertNotIn('advance_fast ${sh(token)}', source)

    def test_mail_screen_guides_selection_and_preserves_board_space(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            for marker in ('"Твоя рука"', '"Сброс"', '"Выбери письмо"',
                           '"Отправить"', 'intentCard != null',
                           '"Твой ход"', "compactLiveCard",
                           'choices = remove(choices, slotKey)',
                           'Управление картами'):
                self.assertIn(marker, source)
            for obsolete in ("Что хочешь проверить? · необязательно",
                             "Письмо готово к отправке", "Сброс · необяз.",
                             "Вернуть ×", "Нажми или сдвинь вверх",
                             "Не заявляет подозрение", "Сопоставь письмо с уликами",
                             "ТВОЙ ХОД · ПИСЬМО"):
                self.assertNotIn(obsolete, source)
            self.assertIn('if !livingMobile && phase != "mail" {', source)
            self.assertIn('choices = set(choices, handAction, option.value)', source)
            self.assertIn('if phase == "mail" && len(game.detective_hand ?? []) > 0', source)

    def test_start_screen_uses_shared_top_roster_and_intro(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            heading = 'SceneTitle { heading: game.title; description: game.brief }'
            self.assertEqual(source.count(heading), 1)
            self.assertLess(source.index(heading), source.index('Table { rows: game.board; interactive:'))
            self.assertLess(source.index(heading), source.index('TablePlayers { players: game.roster }'))
            self.assertIn('game.round > 0 || phase == "board" || phase == "truth" || phase == "opening"', source)
            self.assertEqual(source.count('TablePlayers { players: game.roster }'), 1)
            self.assertEqual(source.count('Roster { players: sheet.roster }'), 1)
            self.assertIn('if sheet.phase == "result" {\n                  Roster', source)
            self.assertIn('if sheet.phase != "board" { LettersPanel { letters: sheet.letters } }', source)
            self.assertIn('else if phase != "board" && phase != "mail" && phase != "note" && phase != "statement"', source)
            self.assertIn('else if game.round > 0 && person != null', source)

    def test_living_table_shared_hand_and_transient_feedback(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            hand = source.split("  component DetectiveHand(", 1)[1].split("  component ChatComposer(", 1)[0]
            self.assertIn("DetectiveHand { hand: hand.options; editable: true }", source)
            self.assertIn("DetectiveHand { hand: game.detective_hand; editable: true }", source)
            self.assertIn("if editable && livingMobile { TurnAction {} }", hand)
            self.assertIn("let handReady = queued != token && !covered", hand)
            self.assertIn("choices = remove(choices, slotKey)", hand)
            self.assertIn("handPulseCard = option.value; handPulse = 0.24", hand)
            self.assertIn("if queued == token && phase == \"mail\" && solo { mailPulse = 0.7;", source)
            self.assertIn("fps: handPulse > 0 || mailPulse > 0 || revealPulse > 0 ? 30 : 1", source)

    def test_living_discussion_and_full_width_vote_review(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            review = source.split("if ballotConfirm && !missing {", 1)[1].split("BallotTabs {", 1)[0]
            self.assertIn('Text { fill: width; text: "Проверь свой голос"', review)
            self.assertIn("for section in ballotSections", review)
            self.assertNotIn("weight:", review)
            self.assertIn('onTap: ballotConfirm = false', review)
            self.assertIn("game.flow.spoken_ids", source)
            self.assertIn("game.flow.next_speaker", source)
            self.assertIn("investigationPerson = person.outgoing_pid", source)
            self.assertIn("selected.outgoing_reason", source)
            self.assertIn("previewCard = opinion.claim", source)

    def test_investigation_stage_focus_and_public_card_references(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            letters = source.split("component LettersPanel(letters)", 1)[1].split("component LivingBoard", 1)[0]
            self.assertIn("let featured = livingMobile && letterStage", letters)
            self.assertIn("hero ? min(102, max(54, layoutHeight * 0.13)) : 34", letters)
            self.assertIn("previewCard = clue", letters)
            speech = source.split("component LiveStatement(", 1)[1].split("component BallotTabs", 1)[0]
            self.assertIn("opinion.claim", speech)
            self.assertIn("opinion.tests", speech)
            self.assertIn("opinion.clues", speech)
            self.assertIn('kind: "Проверка"', speech)
            self.assertIn("previewCard = item.card", speech)
            self.assertIn("if expanded { Opinion", speech)
            self.assertIn("|| ballot) && get(choices, category.key, null)", source)
            self.assertNotIn("game.actor", speech)

    def test_living_canvas_has_safe_native_action_targets(self):
        for path in (ROOT / "local/phone-widgets/ghost-letters.owl",
                     ROOT / "apps/xonars/ghost-letters/app.owl"):
            source = path.read_text()
            surface = source.split("component CardSurface(", 1)[1].split("component DetectiveHand(", 1)[0]
            self.assertIn("Canvas {", surface)
            self.assertNotIn("onTap:", surface)
            self.assertIn("state canvasMode = true persist", source)
            self.assertIn("state gameSound = false persist", source)
            self.assertIn("dragLift < -32 && !assigned", source)
            self.assertIn("dragCard = null; dragLift = 0", source)
            self.assertIn('canvasMode && solo && phase == "discussion"', source)
            self.assertIn('height: livingMobile ? 65 : 80', source)
            self.assertIn("p.outgoing_pid != null", source)

    def test_store_version_matches_engine_and_local_owl(self):
        import re
        local = (SOURCE.parent / "ghost-letters.owl").read_text()
        store = (ROOT / "apps/xonars/ghost-letters/app.owl").read_text()
        for text in (local, store):
            self.assertEqual(re.search(r'\bmeta\s*\{[^}]*\bversion:\s*"([^"]+)"', text)[1],
                             mod.GAME_VERSION)
            self.assertIn('text: "' + mod.GAME_VERSION + ' · ', text)
        import runpy
        sync = runpy.run_path(str(ROOT / "tools/repack-ghost-letters.py"))["sync_version"]
        old = store.replace(mod.GAME_VERSION, "0.0.1")
        self.assertEqual(sync(old, local, (SOURCE / "game.py").read_text()), store)
        with self.assertRaises(ValueError):
            sync(store, local, 'GAME_VERSION = "0.0.1"')

    def test_package_matches_source(self):
        row = next(x for x in json.loads((ROOT / "store-collection.json").read_text()) if x["source"] == "ghost-letters.owl")
        with zipfile.ZipFile(ROOT / row["resources"]) as z:
            for name in ("game.py", "deck.txt", "deck.json"):
                self.assertEqual(z.read("widgets/ghost-letters/" + name), (SOURCE / name).read_bytes())
            assets = [f"assets/cards/{i:03d}.webp" for i in range(131)]
            self.assertEqual(len(list((SOURCE / "assets/cards").glob("*.webp"))), 131)
            assets += [f"assets/atmosphere/{key}.webp" for key in ("ghost", "detective", "killer", "accomplice", "witness", "expert", "back", "table")]
            for name in assets + ["assets/manifest.json", "assets/atmosphere/manifest.json"]:
                data = (SOURCE / name).read_bytes()
                self.assertEqual(z.read("widgets/ghost-letters/" + name), data)
                if name.endswith(".webp"):
                    self.assertEqual(data[:4], b"RIFF")
                    self.assertEqual(data[8:12], b"WEBP")
            for cid in range(131):
                self.assertEqual(Path(mod.card_view(cid)["artwork"]), SOURCE / assets[cid])
            g = Game.new("classic", 5, 1, False, seed=2)
            self.assertTrue(all("artwork" not in p for p in g.people([1,2,3,4])))


    def test_v61_semantic_culture_and_navigation(self):
        names = {c["name"]: c["id"] for c in mod.CARDS}
        a = lambda x, y: mod.affinity(names[x], names[y])
        self.assertGreater(a("Матрёшка", "Краска"), a("Матрёшка", "Занавес"))
        self.assertGreater(a("Матрёшка", "Кремль"), a("Матрёшка", "Стул"))
        self.assertGreater(a("Компас", "Самолёт"), a("Компас", "Тарелка"))
        self.assertEqual(len(names), 131)

    def test_v61_questions_not_repeated_without_new_evidence(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, seed=42)
        source = next(p for p in g.d["turn_order"] if p not in g.d["local"])
        target = next(p for p in g.d["turn_order"] if p != source)
        right, wrong = g.d["board"][0][:2]
        g.d["round"] = 1
        g.d["letters"] = []
        g.d["notes"] = [dict(pid=p, round=1, leads={"0": c}, suspect=None, claim=None, tests=[], stance=1)
                        for p,c in [(source,right),(target,wrong)]]
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == right)):
            g.round_exchanges()
            self.assertEqual(len(g.d["exchanges"]["1"]), 1)
            g.d["history"] = list(g.d["notes"])
            g.d["round"] = 2
            g.d["notes"] = [dict(n, round=2) for n in g.d["notes"]]
            g.round_exchanges()
            self.assertEqual(g.d["exchanges"]["2"], [])

    def test_v61_last_speaker_public_claim_review(self):
        g = Game.new("classic", 6, 1, False, seed=42)
        target = g.d["turn_order"][-1]
        source = next(p for p in g.d["turn_order"] if p != target and p not in g.d["local"])
        c = g.d["deck"][-1]
        g.d["round"] = 2
        n = dict(pid=target, round=1, leads={}, claim=c, tests=[], stance=0, suspect=None)
        g.d["history"] = [n]
        g.d["notes"] = [dict(n, pid=source, round=2, claim=None), dict(n, round=2)]
        g.round_exchanges()
        reviews = [e for e in g.d["exchanges"]["2"] if e.get("kind") == "claim"]
        self.assertEqual(len(reviews), 1)
        self.assertEqual(reviews[0]["target"], target)
        self.assertGreater(g.suspicion_factors(source, target)["impossible_claim"], 1)
        self.assertEqual(g.suspicion_factors(source, target)["challenge_followup"], 0)

    def test_v61_switch_requires_repetition_and_prior_public_question(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, seed=42)
        observer = g.role_id("detective")
        target = next(p for p in g.d["turn_order"] if p != observer)
        right, a, b, c = g.d["board"][0]
        g.d["round"] = 3
        g.d["notes"] = [dict(pid=target, round=n, leads={"0": card}, claim=None, tests=[], stance=1, suspect=None)
                        for n,card in enumerate((a,b,c), 1)]
        with patch.object(mod, "evidence_score", side_effect=lambda k,c,i: float(c == right)):
            self.assertEqual(g.public_switch_events(g.player_knowledge(observer), target), [])
            g.d["exchanges"] = {"1": [dict(source=observer, target=target, key="0", rival=a,
                                           alternative=right, gap=0.8, supported=False)]}
            self.assertGreater(g.suspicion_factors(observer, target)["unexplained_switch"], 0)
            g.d["notes"][-1]["stance"] = 0
            self.assertEqual(g.suspicion_factors(observer, target)["unexplained_switch"], 0)


    def test_v61_ghost_stall_uses_only_legal_discard_and_analytics(self):
        from unittest.mock import patch
        g = Game.new("classic", 6, 1, False, difficulty="normal", seed=42)
        g.d["truth"] = [row[0] for row in g.d["board"]]
        g.d["round"] = 1
        g.refill(0)
        hand, deck = g.d["players"][0]["hand"][:], g.d["deck"][:]
        g.enable_analytics()
        with patch.object(g, "ghost_margins", return_value=[0.0, 0.0, 0.0]), \
             patch.object(g, "adaptive_ghost_gain", return_value=-1.0), \
             patch.object(mod, "hint_signal", return_value=0.0):
            echo, silence, own, discard = g.choose_ghost_letters([], hand)
        self.assertEqual((echo, silence, own), ([], None, []))
        self.assertIn(discard, hand)
        self.assertEqual(deck, g.d["deck"])
        self.assertEqual(hand, g.d["players"][0]["hand"])
        event = next(e for e in g.d["analytics"]["events"] if e["kind"] == "ghost_stall")
        self.assertEqual(event["discard"], discard)
        self.assertEqual(event["reason"], "no_safe_discriminating_hint")




class LivingTableUiTests(unittest.TestCase):
  def test_persistent_board_and_action_dock(self):
    for path in (ROOT / "local/phone-widgets/ghost-letters.owl", ROOT / "apps/xonars/ghost-letters/app.owl"):
        source = path.read_text()
        board = source.split("component LivingBoard(rows, letters)", 1)[1].split("component TurnAction", 1)[0]
        self.assertLess(board.index("LettersPanel { letters: letters }"), board.index("Table { rows: rows; interactive: true }"))
        hand = source.split("component DetectiveHand(hand, editable = false)", 1)[1].split("component ChatComposer", 1)[0]
        # Keep one compact row on mobile, with adaptive columns on wide displays.
        self.assertIn("columns: showDesk ? min(handColumns, max(1, len(hand))) : min(5, max(1, len(hand)))", hand)
        self.assertNotIn("layoutHeight >= 740", hand)
        self.assertIn("let cardH = showDesk ? 126 : (tightTable ? 76 : 90)", hand)
        self.assertIn("height: cardH + 8", hand)
        # Mobile owns the dock; wide layouts use the existing outer TurnAction.
        self.assertIn("if editable && livingMobile { TurnAction {} }", hand)
        self.assertIn("else { TurnAction {} }", source)
        panel = source.split("component PhasePanel()", 1)[1].split("component TablePlayers", 1)[0]
        for marker in ("DetectiveHand {", "ReplyEditor {", "LiveStatement {", "BallotTabs {", "ChatComposer {}", "TurnAction {}", "scroll: true"):
            self.assertIn(marker, panel)
        self.assertIn('if livingMobile { PhasePanel {} }', source)
        self.assertNotIn("ТВОЙ ХОД · Отправка письма", source)
        self.assertIn("choices = remove(choices, slotKey)", hand)

  def test_living_table_ui_contract(self):
    for path in (ROOT / "local/phone-widgets/ghost-letters.owl", ROOT / "apps/xonars/ghost-letters/app.owl"):
        source = path.read_text()
        for marker in ('sheet.chat.messages.filter(m => m.round == sheet.round)',
                       'game.chat.messages ?? []).filter(m => m.round == active)',
                       'if chatPending { chatText = ""; chatPicking = false }',
                       'choices = choices.person == player.value ? remove(choices, "person")',
                       'chatText + (chatText == "" ? "" : " ") + clue.label',
                       'state investigationDetails = false'):
            assert marker in source, (path, marker)

if __name__ == "__main__":
    unittest.main()
