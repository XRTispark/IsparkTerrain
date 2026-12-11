"""Scan a window for structure blocks and report the Y range they occupy.

Used to verify that re-anchored structures land at the intended depth. Reads
block_states directly (no heightmaps), same decoder rules as decode_column.py.

Usage:
    python tools/scan_structure.py --chunk-x 19 --chunk-z -62 --size 5
    python tools/scan_structure.py --chunk-x 19 --chunk-z -62 --size 5 --blocks tuff_bricks

Prints, per structure block type, how many columns contain it and the min/max Y.
"""

from __future__ import annotations

import argparse
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_world import read_region  # noqa: E402

AIRY = {"minecraft:air", "minecraft:cave_air", "minecraft:void_air"}
FLUIDS = {"minecraft:water", "minecraft:lava"}

# Blocks that only appear because a structure placed them.
DEFAULT_MARKERS = (
    "tuff_bricks", "polished_tuff", "chiseled_tuff", "tuff_brick_stairs",
    "tuff_brick_slab", "copper_bulb", "copper_grate", "copper_door",
    "waxed_copper", "waxed_oxidized", "waxed_exposed", "waxed_weathered",
    "deepslate_bricks", "deepslate_tiles", "cobbled_deepslate",
    "oak_planks", "spruce_planks", "cobblestone", "stone_bricks",
    "sculk", "sculk_catalyst", "sculk_shrieker", "reinforced_deepslate",
)


def section_blocks(nbt: dict):
    """Yield (y, block_name) for every block in a chunk."""
    for section in nbt.get("sections", []):
        raw_y = section.get("Y")
        if raw_y is None:
            continue
        sy = raw_y - 256 if raw_y > 127 else raw_y
        base = sy * 16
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
                if names[0] not in AIRY:
                    for i in range(4096):
                        yield base + i // 256, names[0]
            continue
        bits = max(4, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        mask = (1 << bits) - 1
        for idx in range(4096):
            li = idx // per_long
            if li >= len(data):
                continue
            pi = (data[li] >> ((idx % per_long) * bits)) & mask
            if pi >= len(names):
                continue
            name = names[pi]
            if name in AIRY:
                continue
            yield base + idx // 256, name


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--chunk-x", type=int, required=True)
    ap.add_argument("--chunk-z", type=int, required=True)
    ap.add_argument("--size", type=int, default=5, help="chunks per side, centred on chunk-x/z")
    ap.add_argument("--blocks", nargs="*", default=None, help="substrings to look for")
    ap.add_argument("--world", default="run/terrain2048")
    args = ap.parse_args()

    raw_markers = tuple(args.blocks) if args.blocks else DEFAULT_MARKERS
    # markers are matched against the short name ("chiseled_tuff_bricks"),
    # so a namespaced argument would never hit; strip any namespace first.
    markers = tuple(m.split(":")[-1] for m in raw_markers if m.split(":")[-1])
    half = args.size // 2
    xs = range(args.chunk_x - half, args.chunk_x - half + args.size)
    zs = range(args.chunk_z - half, args.chunk_z - half + args.size)

    by_region: dict[tuple[int, int], list] = collections.defaultdict(list)
    for cx in xs:
        for cz in zs:
            by_region[(cx >> 5, cz >> 5)].append((cx, cz))

    found: dict[str, list[tuple[int, int, int]]] = collections.defaultdict(list)
    columns_with: dict[str, set] = collections.defaultdict(set)

    for (rx, rz), chunks in by_region.items():
        path = pathlib.Path(args.world) / "region" / f"r.{rx}.{rz}.mca"
        if not path.exists():
            continue
        wanted = set(chunks)
        for cx, cz, nbt in read_region(path):
            if (cx, cz) not in wanted:
                continue
            for y, name in section_blocks(nbt):
                short = name.split(":")[-1]
                if any(m in short for m in markers):
                    found[short].append((cx, cz, y))
                    columns_with[short].add((cx, cz))

    if not found:
        print(f"no structure blocks in chunks {xs.start}..{xs.stop-1} / {zs.start}..{zs.stop-1}")
        print(f"markers searched: {', '.join(markers[:8])}...")
        return 0

    print(f"chunks {xs.start}..{xs.stop-1} / {zs.start}..{zs.stop-1}\n")
    print(f"{'block':<34} {'columns':>8} {'blocks':>8} {'y range':>16}")
    for name, hits in sorted(found.items(), key=lambda kv: -len(kv[1])):
        ys = [h[2] for h in hits]
        print(f"{name:<34} {len(columns_with[name]):>8} {len(hits):>8} "
              f"{min(ys):>7}..{max(ys):<8}")

    all_y = [h[2] for hits in found.values() for h in hits]
    print(f"\noverall structure y range: {min(all_y)}..{max(all_y)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
