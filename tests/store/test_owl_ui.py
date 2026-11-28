import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "tools/pack-owl-ui.py"
spec = importlib.util.spec_from_file_location("owl_ui_pack", PACK)
pack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pack)

class SpatialLibraryTest(unittest.TestCase):
    def test_gallery_reproducible(self):
        subprocess.run([sys.executable, str(PACK), "--check"], check=True)

    def test_missing_and_duplicate_markers(self):
        tokens = json.loads(pack.TOKEN_PATH.read_text())
        marker = "  // @owl-ui:tokens\n"
        for template in ("app {}", marker + marker + "  // @owl-ui:components\n"):
            with self.assertRaises(ValueError):
                pack.compose(template, "", tokens)

    def test_token_validation(self):
        tokens = json.loads(pack.TOKEN_PATH.read_text())
        tokens["space"]["xs"] = "4"
        with self.assertRaises(ValueError):
            pack.compose("  // @owl-ui:tokens\n  // @owl-ui:components\n", "", tokens)
