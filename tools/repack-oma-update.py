#!/usr/bin/env python3
"""Reproducibly build just OMA Update from its Spatial template and local helpers."""
import argparse
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import re
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "local/phone-widgets/76-oma-update-app.owl"
TEMPLATE = ROOT / "local/owl-ui/oma-update/app.owl.in"
APP = ROOT / "archive/apps/xonars/oma-update/app.owl"
MANIFEST = ROOT / "archive/store-collection.json"
FILES = ["support/oma-updater/README.md","support/oma-updater/apk_verify.py","support/oma-updater/build-main.sh","support/oma-updater/install.py","support/oma-updater/test_updater.py","support/oma-updater/updater.py","widgets/apk-share/README.md","widgets/apk-share/backend.py","widgets/apk-share/test_backend.py","widgets/oma-update/README.md","widgets/oma-update/continue_build.py","widgets/oma-update/repository.py","widgets/oma-update/test_continue_build.py","widgets/oma-update/test_repository.py"]
REPLACEMENTS = [["~/.config/omalauncher/widgets","~/.local/share/omalauncher-store/xonars-oma-update/widgets"],["/root/.config/omalauncher/widgets","/root/.local/share/omalauncher-store/xonars-oma-update/widgets"],["$HOME/.config/omalauncher/widgets","$HOME/.local/share/omalauncher-store/xonars-oma-update/widgets"],["'.config/omalauncher/widgets'","'.local/share/omalauncher-store/xonars-oma-update/widgets'"],["/root/.local/share/oma-updater","/root/.local/share/omalauncher-store/xonars-oma-update/support/oma-updater"],["'.local/share/oma-updater'","'.local/share/omalauncher-store/xonars-oma-update/support/oma-updater'"]]

def transform(text):
    for old, new in REPLACEMENTS:
        text = text.replace(old, new)
    return text

def package():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as archive:
        for name in FILES:
            path = ROOT / "local" / ("phone-widgets/" + name[8:] if name.startswith("widgets/") else name)
            info = zipfile.ZipInfo(name, (2026, 11, 6, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o600 << 16
            archive.writestr(info, transform(path.read_text(encoding="utf-8")).encode("utf-8"))
    return out.getvalue()

def compose():
    spec = importlib.util.spec_from_file_location("pack_owl_ui", ROOT / "tools/pack-owl-ui.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.compose(TEMPLATE.read_text(encoding="utf-8"),
                          (ROOT / "libraries/owl-spatial/0.6.0/components.owl.inc").read_text(encoding="utf-8"),
                          json.loads(module.TOKEN_PATH.read_text(encoding="utf-8")))

def render(source, digest):
    bootstrap = (ROOT / "tools/store-bootstrap.py").read_text(encoding="utf-8")
    bootstrap += f"\ninstall('https://xonars.github.io/dev.omalauncher-widgets-another/resources/{digest}.zip', '{digest}', 'xonars-oma-update')\n"
    prefix = 'python -c ${sh(storeBootstrap)} && '
    text = re.sub(r"""(\b(?:cmd|run|terminal)\(\s*["'])(?=(?:python3? |cat |exec bash |flock -w 15 )?(?:~|/root)/\.local/share/omalauncher-store/)""",
                  lambda m: m[1] + prefix, transform(source))
    insertion = '\n  // Fixed SHA-256 resource package; installed only inside this entry\'s private directory.\n  let storeBootstrap = """\n' + bootstrap + '"""\n  let storeInstall = "python -c ${sh(storeBootstrap)}"\n'
    text = text.replace('app "OMA · обновление" {', 'app "OMA · обновление" {' + insertion, 1)
    text, count = re.subn(r'meta \{ owl: 10; version: "([^"]+)" \}', r'meta { owl: 10; version: "\1"; description: "OMA Spatial Maintenance Center"; license: "MIT"; category: "system" }', text, count=1)
    if count != 1:
        raise ValueError("Unexpected OMA Update metadata")
    return text

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    source = compose()
    payload = package()
    digest = hashlib.sha256(payload).hexdigest()
    rel = f"resources/{digest}.zip"
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    rows = [row for row in manifest if row["path"] == str(APP.relative_to(ROOT))]
    if len(rows) != 1:
        raise ValueError("Expected exactly one OMA Update manifest row")
    rows[0]["resources"] = rel
    expected = {SOURCE: source.encode("utf-8"), APP: render(source, digest).encode("utf-8"),
                ROOT / rel: payload}
    if args.check:
        expected[MANIFEST] = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        for path, data in expected.items():
            if not path.is_file() or path.read_bytes() != data:
                parser.exit(1, f"Stale OMA Update output: {path.relative_to(ROOT)}\n")
    else:
        for path, data in expected.items():
            path.write_bytes(data)
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("OMA Update package:", digest)

if __name__ == "__main__":
    main()
