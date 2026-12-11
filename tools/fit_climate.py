"""Restore vanilla's vertical biome banding after the container was stretched.

The problem
-----------
`noise_router.depth` does double duty:

  1. it is the terrain's own depth field (also referenced by
     `overworld_amplified/depth`, which `sloped_cheese` and
     `initial_density_without_jaggedness` consume), and
  2. it is the `depth` climate parameter the multi_noise biome selector reads.

My quantile spline fitters reshaped that same function so the surface lands at
depth 0 everywhere. That part is right and mirrors vanilla. What broke is the
*rate*: vanilla changes depth by 3/384 = 0.0078 per block, so its cave bands sit
13-128 blocks below the surface:

    lush/dripstone caves  depth 0.1..1.2  ->    13..128 blocks down
    deep_dark             depth 1..2      ->   128..256 blocks down

Stretching the container to 2048 blocks left the gradient at 3/2048 = 0.0015
per block, i.e. 5.33x too slow. Cave biomes therefore needed 68-683 blocks of
depth and `deep_dark` was unreachable inside a min_y=-512 world at all - which
is exactly why `locate structure minecraft:ancient_city` returned nothing after
530 seconds, and why an 81-chunk scan found four surface biomes and zero cave
biomes.

The fix
-------
Give the climate sampler its own function: the same zero-crossing (so surface
biomes still sit on the surface) but with vanilla's per-block rate restored by
multiplying by height/384, then clamped to vanilla's depth range so the far
underground saturates instead of diverging.

Terrain is untouched: `final_density` and `initial_density_without_jaggedness`
reference `overworld_amplified/depth` by resource id, not through the router
field, so re-pointing `noise_router.depth` cannot move a single block.

Usage:
    python tools/fit_climate.py --dry-run
    python tools/fit_climate.py
    python tools/fit_climate.py --scale 5.3333 --min -1.5 --max 2.0
"""

from __future__ import annotations

import argparse
import json
import pathlib

PROJECT = pathlib.Path(__file__).resolve().parent.parent
DATA = PROJECT / "src" / "main" / "resources" / "data" / "minecraft"
SETTINGS = DATA / "worldgen" / "noise_settings" / "overworld.json"
OUT = DATA / "worldgen" / "density_function" / "issparkterrain" / "climate_depth.json"

ROUTER_FIELD = "depth"
CLIMATE_ID = "issparkterrain/climate_depth"

CONTAINER_HEIGHT = 2048
VANILLA_HEIGHT = 384


def build(scale: float, lo: float, hi: float) -> dict:
    """clamp(scale * overworld_amplified/depth, lo, hi)."""
    return {
        "type": "minecraft:clamp",
        "min": lo,
        "max": hi,
        "input": {
            "type": "minecraft:mul",
            "argument1": scale,
            "argument2": "minecraft:overworld_amplified/depth",
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", type=float, default=CONTAINER_HEIGHT / VANILLA_HEIGHT,
                    help="gradient multiplier (default restores vanilla's blocks-per-unit)")
    ap.add_argument("--min", type=float, default=-1.5)
    ap.add_argument("--max", type=float, default=2.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    router = settings["noise_router"]
    before = router[ROUTER_FIELD]

    doc = build(args.scale, args.min, args.max)
    router[ROUTER_FIELD] = f"minecraft:{CLIMATE_ID}"

    rate_old = 3.0 / VANILLA_HEIGHT
    rate_new = 3.0 / CONTAINER_HEIGHT * args.scale
    print(f"scale            {args.scale:.4f}  (container {CONTAINER_HEIGHT} / vanilla {VANILLA_HEIGHT})")
    print(f"depth rate       {rate_old * 1000:.3f} per 1000 blocks (vanilla)")
    print(f"                 {rate_new * 1000:.3f} per 1000 blocks (after fix)")
    print(f"router.{ROUTER_FIELD:<10} {before!r} -> {router[ROUTER_FIELD]!r}")
    print(f"cave bands       lush/dripstone depth 0.1..1.2 -> "
          f"{int(0.1 / rate_new)}..{int(1.2 / rate_new)} blocks below surface")
    print(f"                 deep_dark        depth 1..2   -> "
          f"{int(1.0 / rate_new)}..{int(2.0 / rate_new)} blocks below surface")

    if args.dry_run:
        print("\ndry run: nothing written")
        return 0

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    SETTINGS.write_text(json.dumps(settings, indent=2, sort_keys=True), encoding="utf-8")

    print(f"\nwrote {OUT.relative_to(PROJECT)} ({OUT.stat().st_size} B)")
    print(f"patched {SETTINGS.relative_to(PROJECT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
