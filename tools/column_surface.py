"""Extract the terrain surface per column directly from chunk block_states.

Why not use the stored heightmaps (tools/read_world.py)?
  * OCEAN_FLOOR treats ice/snow as solid, so in frozen biomes it reports the ice
    sheet (~sea level) instead of the sea floor -- hundreds of blocks off.
  * Structures (trial chambers, villages) raise the heightmap where they exist.
  * The offline density probe asks "where does final_density turn positive",
    i.e. the topmost solid rock. Decoding block_states gives exactly that.

This walks each section's palette + packed data and returns the highest y whose
block is not in SKIP (air / fluid / ice / snow), which matches the probe's
semantics closely enough to compare column by column.

Usage:
    python tools/column_surface.py --world run/terrain2048 --grid 32 --spacing 16 \
        --origin-x 3056 --origin-z -3088 --csv build/rock.csv
"""

from __future__ import annotations

import argparse
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_world import read_region  # noqa: E402  (reuse the region/NBT reader)

SKIP = {
    "minecraft:air", "minecraft:cave_air", "minecraft:void_air",
    "minecraft:water", "minecraft:lava",
    "minecraft:ice", "minecraft:packed_ice", "minecraft:blue_ice",
    "minecraft:snow_block", "minecraft:snow", "minecraft:powder_snow",
    # foliage is not terrain either
    "minecraft:short_grass", "minecraft:tall_grass", "minecraft:fern",
    "minecraft:large_fern", "minecraft:dead_bush", "minecraft:seagrass",
    "minecraft:tall_seagrass", "minecraft:kelp", "minecraft:kelp_plant",
    "minecraft:vine", "minecraft:mangrove_roots", "minecraft:hanging_roots",
    "minecraft:bamboo", "minecraft:cactus", "minecraft:sugar_cane",
    "minecraft:cocoa", "minecraft:lily_pad", "minecraft:glow_lichen",
}

# Tree parts carry their wood/leaf name per species ("jungle_leaves",
# "spruce_log", "crimson_stem"...). Reading a canopy as rock was the main
# outlier in the 9.9.2 in-game reconciliation (jungle_leaves at y=218), so match
# by suffix instead of listing every species.
VEGETATION_SUFFIX = (
    "_leaves", "_log", "_wood", "_stem", "_hyphae", "_wart_block",
)


def is_terrain_block(name: str | None) -> bool:
    if name is None or name in SKIP:
        return False
    return not name.endswith(VEGETATION_SUFFIX)


def _unpack(indices: list[int], bits: int, count: int) -> list[int]:
    """Split a packed-long array into `count` values of `bits` bits each."""
    per_long = 64 // bits
    mask = (1 << bits) - 1
    out: list[int] = []
    for i in range(count):
        li = i // per_long
        if li >= len(indices):
            break
        out.append((indices[li] >> ((i % per_long) * bits)) & mask)
    return out


def column_top(nbt: dict, lx: int, lz: int) -> int | None:
    """Highest non-SKIP block y at local column (lx, lz) of this chunk."""
    best: int | None = None
    for section in nbt.get("sections", []):
        raw_y = section.get("Y")
        if raw_y is None:
            continue
        # Section Y is a signed byte in NBT: 224 really means -32.
        sy = raw_y - 256 if raw_y > 127 else raw_y
        base_y = sy * 16
        states = section.get("block_states")
        if not states:
            continue
        palette = states.get("palette") or []
        if not palette:
            continue
        names = [p.get("Name") for p in palette]
        if len(palette) == 1:
            # Single-palette section: every cell is this block.
            if not is_terrain_block(names[0]):
                continue
            best = base_y + 15
            continue
        data = states.get("data")
        if not data:
            continue
        bits = max(4, (len(palette) - 1).bit_length())
        cells = _unpack(data, bits, 4096)
        # Column index inside the section is (ly * 16 + lz) * 16 + lx.
        for ly in range(15, -1, -1):
            idx = (ly * 16 + lz) * 16 + lx
            if idx >= len(cells):
                continue
            name = names[cells[idx]] if cells[idx] < len(names) else None
            if is_terrain_block(name):
                y = base_y + ly
                if best is None or y > best:
                    best = y
                break
    return best


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", required=True)
    ap.add_argument("--grid", type=int, default=32, help="grid x grid columns")
    ap.add_argument("--spacing", type=int, default=16)
    ap.add_argument("--origin-x", type=int, default=0)
    ap.add_argument("--origin-z", type=int, default=0)
    ap.add_argument("--csv", default=None, help="write x,z,surface")
    args = ap.parse_args()

    world = pathlib.Path(args.world)
    region_dir = world / "region"
    if not region_dir.is_dir():
        print(f"no region dir at {region_dir}", file=sys.stderr)
        return 1

    # read_region returns absolute chunk coords; keep them absolute. Indexing by
    # (cx & 31, cz & 31) made negative regions overwrite each other, so half of
    # the world decoded as "missing".
    chunks: dict[tuple[int, int], dict] = {}
    for path in sorted(region_dir.glob("r.*.*.mca")):
        for cx, cz, nbt in read_region(path):
            chunks[(cx, cz)] = nbt

    rows: list[tuple[int, int, int]] = []
    missing = 0
    for gx in range(args.grid):
        for gz in range(args.grid):
            x = args.origin_x + gx * args.spacing
            z = args.origin_z + gz * args.spacing
            cx, cz = x >> 4, z >> 4
            nbt = chunks.get((cx, cz))
            if nbt is None:
                missing += 1
                continue
            # Guard against a stale/renamed chunk that carries different coords.
            if int(nbt.get("xPos", cx)) != cx or int(nbt.get("zPos", cz)) != cz:
                missing += 1
                continue
            top = column_top(nbt, x & 15, z & 15)
            if top is not None:
                rows.append((x, z, top))

    if not rows:
        print("no columns decoded", file=sys.stderr)
        return 1

    heights = sorted(r[2] for r in rows)

    def pct(p: float) -> int:
        return heights[min(len(heights) - 1, int(len(heights) * p))]

    expected = args.grid * args.grid
    print(f"columns {len(rows)} / {expected}"
          + (f"  (missing {missing} chunks not on disk)" if missing else "  (all present)"))
    print(f"surface min {heights[0]} p50 {pct(0.5)} p90 {pct(0.9)} "
          f"p99 {pct(0.99)} max {heights[-1]}")

    if args.csv:
        out = pathlib.Path(args.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") as fh:
            fh.write("x,z,surface\n")
            for x, z, y in rows:
                fh.write(f"{x},{z},{y}\n")
        print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
