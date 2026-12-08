#!/usr/bin/env python3
from pathlib import Path
import argparse
ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/"local/owl-ui/oma-key"
TARGETS=[ROOT/"archive/apps/xonars/oma-key/app.owl",ROOT/"local/phone-widgets/oma-key.owl"]
def render():
    return (DIR/"app.owl.in").read_text().replace("  // @tokens",(DIR/"tokens.owl.inc").read_text().rstrip()).replace("  // @components",(DIR/"components.owl.inc").read_text().rstrip()).replace("  // @helper",'  let keyHelper = """\n'+(DIR/"backend.py").read_text().rstrip()+'\n"""')
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    args=p.parse_args()
    for path in TARGETS:
        if args.check:
            assert path.read_text()==render(),path
        else:
            path.write_text(render())
