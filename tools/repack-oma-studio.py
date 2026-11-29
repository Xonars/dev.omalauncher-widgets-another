#!/usr/bin/env python3
"""Reproducibly compose Studio from pinned local templates and existing verified helpers."""
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT / "local/owl-ui/oma-studio"
APP = ROOT / "apps/xonars/oma-studio/app.owl"

def extract(text, name):
    return text.split('  let '+name+' = """\n',1)[1].split('\n"""',1)[0]+"\n"

def render():
    release = (ROOT/"apps/xonars/oma-release/app.owl").read_text()
    update = (ROOT/"apps/xonars/oma-update/app.owl").read_text()
    inspector = extract(release,"inspector").split('\nif __name__ == "__main__":',1)[0]
    metadata = extract(release,"metadataHelper").split('\ndef main():',1)[0]
    helper = inspector+"\n"+metadata+"\n"+(DIR/"worker.py").read_text().lstrip()
    repo = extract(update,"repoHelper")
    launcher = (DIR/"launch.py").read_text()
    tokens = update[update.index("  let owlUiSpaceXs"):update.index("  meta { owl: 10; version:")].rstrip()
    components = update[update.index("  component OwlRule()"):update.index("  component MaintenanceContent()")].rstrip()
    embeds = "\n".join('  let '+name+' = """\n'+value.rstrip()+'\n"""' for name,value in
                       (("studioHelper",helper),("studioLauncher",launcher),("repoHelper",repo)))
    return (DIR/"app.owl.in").read_text().replace("  // @tokens",tokens).replace("  // @helpers",embeds).replace("  // @components",components)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    data=render()
    if args.check:
        if APP.read_text()!=data:
            p.exit(1,"Stale OMA Studio package\n")
    else:
        APP.write_text(data)

if __name__=="__main__":
    main()
