"""Tally biomes actually present in saved region files.

Reads the `biomes` palette from each section, so it reports what the generator
really produced rather than what a `locate biome` search hopes to find.

Usage:
    python tools/scan_biomes.py --world run/terrain2048 --chunk-x 21 --chunk-z -60 --size 9
    python tools/scan_biomes.py --world run/terrain2048 --all

Prints biome -> (column count, y range). Useful for checking whether cave and
deep biomes still generate after the noise router was reshaped.
"""

from __future__ import annotations

import argparse
import collections
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_world import read_region  # noqa: E402


def section_biomes(nbt: dict):
    """Yield (y, biome_name) for every 4x4x4 biome cell in a chunk."""
    for section in nbt.get("sections", []):
        raw_y = section.get("Y")
        if raw_y is None:
            continue
        sy = raw_y - 256 if raw_y > 127 else raw_y
        base = sy * 16
        bio = section.get("biomes")
        if not bio:
            continue
        palette = bio.get("palette") or []
        if not palette:
            continue
        names = [p.split(":")[-1] if isinstance(p, str) else str(p) for p in palette]
        data = bio.get("data")
        if data is None:
            if len(names) == 1:
                for i in range(64):
                    yield base + (i // 16) * 4, names[0]
            continue
        bits = max(1, (len(palette) - 1).bit_length())
        per_long = 64 // bits
        mask = (1 << bits) - 1
        for idx in range(64):
            li = idx // per_long
            if li >= len(data):
                continue
            pi = (data[li] >> ((idx % per_long) * bits)) & mask
            if pi < len(names):
                yield base + (idx // 16) * 4, names[pi]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", default="run/terrain2048")
    ap.add_argument("--chunk-x", type=int)
    ap.add_argument("--chunk-z", type=int)
    ap.add_argument("--size", type=int, default=9)
    ap.add_argument("--all", action="store_true", help="scan every region file")
    args = ap.parse_args()

    region_dir = pathlib.Path(args.world) / "region"
    if not region_dir.exists():
        raise SystemExit(f"no region dir: {region_dir}")

    paths: list[pathlib.Path] = []
    if args.all:
        paths = sorted(region_dir.glob("r.*.mca"))
    else:
        if args.chunk_x is None or args.chunk_z is None:
            raise SystemExit("need --chunk-x/--chunk-z, or --all")
        half = args.size // 2
        wanted_regions = set()
        for cx in range(args.chunk_x - half, args.chunk_x - half + args.size):
            for cz in range(args.chunk_z - half, args.chunk_z - half + args.size):
                wanted_regions.add((cx >> 5, cz >> 5))
        for rx, rz in sorted(wanted_regions):
            p = region_dir / f"r.{rx}.{rz}.mca"
            if p.exists():
                paths.append(p)

    counts: collections.Counter = collections.Counter()
    y_ranges: dict[str, list[int]] = collections.defaultdict(list)
    chunks = 0

    for path in paths:
        region = path.stem.replace("r.", "").split(".")
        rx, rz = int(region[0]), int(region[1])
        for cx, cz, nbt in read_region(path):
            if not args.all:
                half = args.size // 2
                if not (args.chunk_x - half <= cx < args.chunk_x - half + args.size):
                    continue
                if not (args.chunk_z - half <= cz < args.chunk_z - half + args.size):
                    continue
            chunks += 1
            for y, name in section_biomes(nbt):
                counts[name] += 1
                y_ranges[name].append(y)

    if not counts:
        print("no biomes found (are chunks fully generated?)")
        return 0

    print(f"{chunks} chunks scanned from {len(paths)} region file(s)\n")
    print(f"{'biome':<28} {'cells':>8} {'y range':>18}")
    for name, n in counts.most_common():
        ys = y_ranges[name]
        print(f"{name:<28} {n:>8} {min(ys):>8}..{max(ys):<9}")

    print(f"\ndistinct biomes: {len(counts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
