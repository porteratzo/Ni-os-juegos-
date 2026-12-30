#!/usr/bin/env python3
"""Check and import a party pack of extra art (costumes, picture frames, backgrounds) into the game.

    python scripts/import_art.py party-pack.zip            # or the folder
    python scripts/import_art.py party-pack.zip --check    # only say what is wrong
    python scripts/import_art.py party-pack.zip --skip-bad # import the good items, leave out the rest
    python scripts/import_art.py --remove                  # delete everything imported before

If anything is wrong nothing is imported. Afterwards reload the TV page. Layout and sizes: docs/ART_PACK.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from kidsar.art_pack import KINDS, PackError, import_pack, remove_pack  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pack", nargs="?", type=Path, help="the pack: a folder or a .zip")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--skip-bad", action="store_true")
    ap.add_argument("--remove", action="store_true")
    a = ap.parse_args()
    if a.remove:
        print(f"Removed {remove_pack()} imported items. Reload the TV page.")
        return 0
    if a.pack is None or not a.pack.exists():
        ap.error("give the pack folder or .zip" if a.pack is None else f"{a.pack} does not exist")
    try:
        r = import_pack(a.pack, skip_bad=a.skip_bad, check_only=a.check)
    except PackError as e:
        print(f"This pack cannot be imported: {e}")
        return 1
    for w in r.warnings:
        print(f"note: {w}")
    for item, problems in r.errors.items():
        print(f"PROBLEM in {item}:")
        for p in problems:
            print(f"  - {p}")
    done = ", ".join(f"{len(r.installed[k])} {k}" for k in KINDS if r.installed[k])
    if done:
        print(f"Imported {done}. Reload the TV page.")
    elif a.check and not r.errors:
        print("The pack is fine. Run again without --check to import it.")
    elif r.errors:
        print("Nothing was imported." + ("" if a.skip_bad or a.check else " Fix the problems, or use --skip-bad."))
    return 1 if r.errors else 0


if __name__ == "__main__":
    sys.exit(main())
