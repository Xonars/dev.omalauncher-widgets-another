#!/usr/bin/env python3
"""Produce plain OWL from a local template and the pinned Spatial library."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "libraries/owl-spatial/0.5.0"
TOKEN_PATH = ROOT / "docs/design/tokens.json"
TOKEN_MAP = [["spaceXs",["space","xs"]],["spaceSm",["space","sm"]],["spaceMd",["space","md"]],["spaceLg",["space","lg"]],["spaceXl",["space","xl"]],["textBody",["type","body"]],["textTitle",["type","title"]],["touchMin",["geometry","touchMin"]],["markerWidth",["geometry","markerWidth"]],["ruleWidth",["geometry","ruleWidth"]],["breakpointMedium",["breakpoints","medium"]],["breakpointExpanded",["breakpoints","expanded"]]]

def compose(template, components, tokens):
    bindings = []
    for name, (group, key) in TOKEN_MAP:
        value = tokens[group][key]
        if type(value) is not int or value <= 0:
            raise ValueError("Invalid token: " + name)
        bindings.append("  let owlUi" + name[0].upper() + name[1:] + " = " + str(value))
    for marker, content in (("  // @owl-ui:tokens", "\n".join(bindings)),
                            ("  // @owl-ui:components", components.rstrip())):
        if template.splitlines().count(marker) != 1:
            raise ValueError("Expected exactly one standalone marker: " + marker)
        template = template.replace(marker + "\n", content + "\n", 1)
    if "@owl-ui:" in template:
        raise ValueError("Unresolved library marker")
    return template

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "local/owl-ui/gallery/app.owl.in")
    parser.add_argument("--output", type=Path, default=ROOT / "apps/xonars/owl-gallery/app.owl")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = compose(args.source.read_text(encoding="utf-8"), (LIB / "components.owl.inc").read_text(encoding="utf-8"),
                     json.loads(TOKEN_PATH.read_text(encoding="utf-8")))
    if args.check:
        if args.output.read_bytes() != result.encode("utf-8"):
            parser.exit(1, "Generated OWL is stale; run tools/pack-owl-ui.py\n")
        print("OWL UI output is reproducible")
    else:
        args.output.write_bytes(result.encode("utf-8"))

if __name__ == "__main__":
    main()
