"""Re-anchor vanilla structure placement for the 2048-block container.

Why this exists
---------------
Vanilla vertical anchors are hardcoded for a min_y=-64 world where sea level is
y=63. This mod uses min_y=-512 with sea level y=165 and a median surface of
y=0 after the G1 lift (it was -228 before that), so every absolute Y means
something completely different.

The decisive mechanism (verified from JigsawPlacement bytecode):

    if (projectStartToHeightmap.isEmpty())
        y = startHeight.sample();                       // absolute
    else
        y = startHeight.sample() + getFirstFreeHeight(); // *offset* from surface

So `project_start_to_heightmap` is an ADDITION, not a replacement. That splits
vanilla structures into two groups:

  * has heightmap projection  -> start_height is a relative offset, already
    correct in any container. Villages (absolute 0) sit exactly on the ground;
    pillager outposts likewise; trail ruins are 15 below the surface.
    **These must NOT be touched.**

  * no heightmap projection    -> start_height is a true absolute Y and drifts
    in a taller container. These are the ones to fix, and the fix is to add the
    projection plus convert to a negative offset from the local surface.

Placement must be surface-relative rather than sea-level-relative because this
mod's median surface (0) is far below its sea level (165), so a
sea-level-relative anchor would float underground structures in open water.

Usage:
    python tools/fit_structures.py            # write overrides
    python tools/fit_structures.py --dry-run  # report only
"""

from __future__ import annotations

import argparse
import json
import pathlib
import zipfile

import _javaenv

PROJECT = pathlib.Path(__file__).resolve().parent.parent
MC_JAR = _javaenv.PROJECT / ".gradle-home/caches/fabric-loom/1.21.4/minecraft-common.jar"
VANILLA = PROJECT / "build" / "vanilla" / "data" / "minecraft" / "worldgen" / "structure"
OUT_DIR = PROJECT / "src" / "main" / "resources" / "data" / "minecraft" / "worldgen" / "structure"

SEA_LEVEL_OLD = 63

# Depth below the *local surface*, measured from the vanilla anchor + sea level.
# Only structures WITHOUT a heightmap projection appear here.
#
# (name, (offset_min, offset_max), heightmap)
UNDERGROUND = [
    # vanilla absolute -27 -> 90 below sea level
    ("ancient_city", (-90, -90), "OCEAN_FLOOR_WG"),
    # vanilla uniform -40..-20 -> 83..103 below sea level
    ("trial_chambers", (-103, -83), "OCEAN_FLOOR_WG"),
]


def load(name: str) -> dict:
    path = VANILLA / f"{name}.json"
    if not path.exists():
        raise SystemExit(f"missing vanilla structure: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def reanchor(doc: dict, lo: int, hi: int, heightmap: str) -> dict:
    """Replace the absolute anchor with a surface-relative one."""
    if lo == hi:
        anchor: dict = {"absolute": lo}
    else:
        anchor = {
            "type": "minecraft:uniform",
            "min_inclusive": {"absolute": lo},
            "max_inclusive": {"absolute": hi},
        }
    doc["start_height"] = anchor
    doc["project_start_to_heightmap"] = heightmap
    return doc


def ensure_vanilla() -> None:
    """Copy the vanilla structure JSONs out of the Loom jar when missing."""
    if VANILLA.is_dir():
        return
    if not MC_JAR.exists():
        raise SystemExit(
            f"vanilla data not extracted and jar missing:\n  {VANILLA}\n  {MC_JAR}\n"
            "run a build first (gradlew build), then re-run this script"
        )
    prefix = "data/minecraft/worldgen/structure/"
    VANILLA.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(MC_JAR) as z:
        for name in z.namelist():
            if name.startswith(prefix) and name.endswith(".json") and "/" not in name[len(prefix):]:
                (VANILLA / name.rsplit("/", 1)[-1]).write_bytes(z.read(name))
    print(f"extracted vanilla structures -> {VANILLA.relative_to(PROJECT)}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    ensure_vanilla()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    written = 0
    for name, (lo, hi), heightmap in UNDERGROUND:
        vanilla = load(name)
        before = json.dumps(vanilla.get("start_height"), sort_keys=True)
        after = reanchor(json.loads(json.dumps(vanilla)), lo, hi, heightmap)
        span = f"{lo}" if lo == hi else f"{lo}..{hi}"

        target = OUT_DIR / f"{name}.json"
        print(f"{name:<16} start_height {before}")
        print(f"{'':<16}   -> {json.dumps(after['start_height'], sort_keys=True)}"
              f"  (+ {heightmap}, {span} blocks below surface)")
        if not args.dry_run:
            target.write_text(
                json.dumps(after, indent=2, sort_keys=True) + "\n", encoding="utf-8"
            )
            written += 1

    if args.dry_run:
        print(f"\ndry run: {len(UNDERGROUND)} structures would be written")
    else:
        print(f"\nwrote {written} overrides to {OUT_DIR}")

    print("\nuntouched (already surface-relative via project_start_to_heightmap):")
    print("  village_* (absolute 0), pillager_outpost (absolute 0),"
          " trail_ruins (absolute -15)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
