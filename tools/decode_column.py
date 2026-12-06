"""Decode a single column of blocks straight from a region file.

Answers "what block is actually at y=…?" without trusting heightmaps. Useful
for finding out why a column disagrees with the density probe: structures,
aquifers, ice, lava, bedrock depth, etc.

Usage:
    python tools/decode_column.py <chunk_x> <chunk_z> <local_x> <local_z> [--world run/terrain2048]

Prints the column as runs of identical blocks, from the top of the world down,
plus "top solid (excl. water/lava)" and "top non-air".
"""

from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_world import read_region  # noqa: E402

FLUIDS = {"minecraft:water", "minecraft:lava"}
AIRY = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}


def decode_column(nbt: dict, lx: int, lz: int) -> list[tuple[int, int, str]]:
    """Return [(y_low, y_high, block_name), ...] sorted bottom -> top."""
    cells: dict[int, str] = {}
    for section in nbt.get("sections", []):
        raw_y = section.get("Y")
        if raw_y is None:
            continue
        # Section Y is a signed byte: 224 means -32.
        sy = raw_y - 256 if raw_y > 127 else raw_y
        base_y = sy * 16
        states = section.get("block_states")
        if not states:
            continue
        palette = states.get("palette") or []
        if not palette:
            continue
        names = [p.get("Name", "?") for p in palette]
        data = states.get("data")
        if data is None:
            # Single-palette section: 4096 of the same block.
            if len(names) == 1:
                for ly in range(16):
                    cells[base_y + ly] = names[0]
            continue
        bits = max(4, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        mask = (1 << bits) - 1
        for ly in range(16):
            # Column index inside a section is (ly * 16 + lz) * 16 + lx.
            idx = (ly * 16 + lz) * 16 + lx
            li = idx // per_long
            if li >= len(data):
                continue
            pi = (data[li] >> ((idx % per_long) * bits)) & mask
            cells[base_y + ly] = names[pi] if pi < len(names) else "?"

    if not cells:
        return []

    runs: list[tuple[int, int, str]] = []
    for y in sorted(cells):
        name = cells[y]
        if runs and runs[-1][2] == name and runs[-1][1] + 1 == y:
            runs[-1] = (runs[-1][0], y, name)
        else:
            runs.append((y, y, name))
    return runs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("chunk_x", type=int)
    ap.add_argument("chunk_z", type=int)
    ap.add_argument("local_x", type=int)
    ap.add_argument("local_z", type=int)
    ap.add_argument("--world", default="run/terrain2048")
    args = ap.parse_args()

    if not (0 <= args.local_x < 16 and 0 <= args.local_z < 16):
        print("local_x / local_z must be within 0..15", file=sys.stderr)
        return 1

    rx, rz = args.chunk_x >> 5, args.chunk_z >> 5
    path = pathlib.Path(args.world) / "region" / f"r.{rx}.{rz}.mca"
    if not path.exists():
        print(f"no region file: {path}", file=sys.stderr)
        return 1

    target = None
    for cx, cz, nbt in read_region(path):
        if cx == args.chunk_x and cz == args.chunk_z:
            target = nbt
            break
    if target is None:
        print(f"chunk {args.chunk_x},{args.chunk_z} not found in {path.name}", file=sys.stderr)
        return 1

    y_pos = target.get("yPos", "?")
    print(f"chunk {args.chunk_x},{args.chunk_z}  yPos={y_pos}  "
          f"status={target.get('Status', '?')}")

    runs = decode_column(target, args.local_x, args.local_z)
    if not runs:
        print("no block_states in this chunk")
        return 1

    x = args.chunk_x * 16 + args.local_x
    z = args.chunk_z * 16 + args.local_z
    print(f"column x={x} z={z} (world coords)\n")
    for lo, hi, name in reversed(runs):
        span = f"{lo}" if lo == hi else f"{hi}..{lo}"
        print(f"  {span:>12}  {name}")

    top_solid = next((hi for _, hi, n in reversed(runs)
                      if n not in FLUIDS and n not in AIRY), None)
    top_non_air = next((hi for _, hi, n in reversed(runs) if n not in AIRY), None)
    print(f"\ntop solid (excl. water/lava) = {top_solid}")
    print(f"top non-air                  = {top_non_air}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
