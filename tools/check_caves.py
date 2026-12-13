"""Regression check for the heightmap generator's underground.

Counts, over every fully generated chunk:
  * air and water below ``--max-y`` under land columns (surface > ``--min-surface``);
  * cave-biome cells (lush/dripstone);
  * non-bedrock blocks in the bottom bedrock layers.

The 0.5.0 bug flooded every cave below sea level. This script is the gate for
0.5.1: highland caves must be mostly air, not water.

Usage:
    python tools/check_caves.py --world run/world-hm
"""

from __future__ import annotations

import argparse
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_world import read_region, surface_heights  # noqa: E402
from scan_biomes import section_biomes  # noqa: E402

CAVE_BIOMES = {"lush_caves", "dripstone_caves"}


def block_cells(nbt: dict):
    """Yield (y, x, z, name) for every block in a chunk."""
    for section in nbt.get("sections", []):
        raw_y = section.get("Y")
        if raw_y is None:
            continue
        sy = raw_y - 256 if raw_y > 127 else raw_y
        states = section.get("block_states")
        if not states:
            continue
        palette = states.get("palette") or []
        if not palette:
            continue
        names = [p.get("Name", "?") for p in palette]
        data = states.get("data")
        if data is None:
            if len(names) == 1:
                for i in range(4096):
                    yield sy * 16 + (i >> 8), i & 15, (i >> 4) & 15, names[0]
            continue
        # Block states are packed with at least 4 bits per entry.
        bits = max(4, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        mask = (1 << bits) - 1
        for i in range(4096):
            li = i // per_long
            if li >= len(data):
                continue
            pi = (data[li] >> ((i % per_long) * bits)) & mask
            if pi < len(names):
                yield sy * 16 + (i >> 8), i & 15, (i >> 4) & 15, names[pi]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", default="run/world-hm")
    ap.add_argument("--min-surface", type=int, default=200)
    ap.add_argument("--max-y", type=int, default=150)
    args = ap.parse_args()

    region_dir = pathlib.Path(args.world) / "region"
    if not region_dir.exists():
        raise SystemExit(f"no region dir: {region_dir}")

    air = water = 0
    bedrock_bad = 0
    biomes: collections.Counter = collections.Counter()
    chunks = 0

    for path in sorted(region_dir.glob("r.*.mca")):
        for cx, cz, nbt in read_region(path):
            if nbt.get("Status") != "minecraft:full":
                continue
            chunks += 1
            heights = surface_heights(nbt, 2048)
            if len(heights) != 256:
                continue
            min_y = int(nbt.get("yPos", -32)) * 16
            for y, x, z, name in block_cells(nbt):
                if y < min_y + 4 and name != "minecraft:bedrock":
                    bedrock_bad += 1
                if y >= args.max_y:
                    continue
                if heights[z * 16 + x] <= args.min_surface:
                    continue
                if name == "minecraft:air":
                    air += 1
                elif name == "minecraft:water":
                    water += 1
            for _, name in section_biomes(nbt):
                if name in CAVE_BIOMES:
                    biomes[name] += 1

    total = air + water
    water_ratio = water / total if total else 1.0
    print(f"full chunks: {chunks}")
    print(f"highland air  (< y={args.max_y}): {air}")
    print(f"highland water(< y={args.max_y}): {water}  ({water_ratio:.3%})")
    print(f"bottom-layer non-bedrock: {bedrock_bad}")
    print(f"cave biome cells: {dict(biomes)}")

    ok = total > 0 and water_ratio < 0.01 and bedrock_bad == 0
    print("check_caves:", "PASSED" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
