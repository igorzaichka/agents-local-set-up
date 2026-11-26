"""Build the portable profile from its readable sources; never edit live VS Code."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "Claude-Factory.code-profile"


def render():
    settings = json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))
    keybindings = json.loads((ROOT / "keybindings.json").read_text(encoding="utf-8"))
    ids = json.loads((ROOT / "extensions.json").read_text(encoding="utf-8"))["recommendations"]
    profile = {
        "name": "Claude Factory",
        "settings": json.dumps({"settings": json.dumps(settings, indent=2)}),
        "keybindings": json.dumps({"platform": 3, "keybindings": json.dumps(keybindings, indent=2)}),
        "extensions": json.dumps([{"identifier": {"id": extension}} for extension in ids]),
    }
    return json.dumps(profile, indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check without writing")
    args = parser.parse_args()
    content = render()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != content:
            parser.exit(1, "Profile is stale; run python vscode/export_profile.py\n")
        print("Profile matches settings, keybindings, and extensions")
    else:
        OUTPUT.write_text(content, encoding="utf-8", newline="\n")
        print(f"Wrote {OUTPUT.name}")


if __name__ == "__main__":
    main()
