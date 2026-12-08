"""Guard the Xonars illustrated launcher icon family, including its local source."""
import json
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
NS = "{http://www.w3.org/2000/svg}"
ICON = re.compile(r'^  icon:\s*"""(<svg[\s\S]*?</svg>)"""', re.M)
REFERENCES = {"ghost-letters", "lofi-radio"}
TEMPLATES = {
    "owl-gallery": "local/owl-ui/gallery/app.owl.in",
    "oma-studio": "local/owl-ui/oma-studio/app.owl.in",
    "oma-update": "local/owl-ui/oma-update/app.owl.in",
}

class IllustratedIconTest(unittest.TestCase):
    def test_static_icons_and_sources(self):
        seen = set()
        rows = json.loads((ROOT / "store-collection.json").read_text())
        rows += json.loads((ROOT / "archive/store-collection.json").read_text())
        for row in rows:
            path = Path(row["path"])
            parts = path.parts[1:] if path.parts[0] == "archive" else path.parts
            if parts[:2] != ("apps", "xonars") or path.parent.name in REFERENCES:
                continue
            slug = path.parent.name
            with self.subTest(app=slug):
                text = (ROOT / path).read_text()
                self.assertEqual(len(re.findall(r'^ +icon:', text, re.M)), 1)
                match = ICON.search(text)
                self.assertIsNotNone(match)
                svg = match.group(1)
                root = ET.fromstring(svg)
                self.assertEqual(root.tag, NS + "svg")
                self.assertEqual(root.attrib["viewBox"], "0 0 64 64")
                self.assertEqual(root[0].attrib, {"width": "64", "height": "64", "rx": "14", "fill": "#241D2B"})
                self.assertNotIn(svg, seen)
                seen.add(svg)
                self.assertNotIn("currentColor", svg)
                self.assertTrue(all(e.tag in {NS + n for n in ("svg", "rect", "circle", "path", "g")} for e in root.iter()))
                self.assertTrue(all(not any(k.endswith("href") for k in e.attrib) for e in root.iter()))
                source = ROOT / TEMPLATES.get(slug, "local/phone-widgets/" + row["source"])
                source_text = source.read_text()
                self.assertEqual(len(re.findall(r'^ +icon:', source_text, re.M)), 1)
                self.assertEqual(ICON.search(source_text).group(1), svg)
        self.assertGreaterEqual(len(seen), 23)

if __name__ == "__main__":
    unittest.main()
