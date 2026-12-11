"""Make the biome table's ocean/land split follow the signal that drives height.

Why the vanilla split is wrong here
-----------------------------------
Vanilla decides ocean vs land from the climate channel `continentalness`:

    deep_ocean   continentalness  -1.05 .. -0.46
    ocean        continentalness  -0.46 .. -0.19
    land/coast   continentalness  -0.16 ..  0.40

In vanilla that works because terrain height is monotone in the same field and
crosses sea level near -0.19. In this world it does not hold. Height comes from
`overworld_amplified/offset` (vanilla's 3-layer continents->erosion->ridges
spline), and `overworld/continents` had to be scaled 5.333x wider to suit a
2048-tall container, so locally continentalness is nearly constant while height
keeps varying with erosion and ridges. Measured on 9216 columns (seed 12345):

    cont bin          median surface    land%
    -0.544 .. -0.468       -443          0.0%
    -0.237 .. -0.160       -414          0.0%
     0.071 ..  0.148       -231          8.2%
     0.379 ..  0.455        -55          8.8%
     0.686 ..  0.763         -1         30.6%
     0.840 ..  0.917        158         47.4%

Best achievable threshold gives only 68% balanced accuracy, so no band edit can
fix it: a 495-block-deep trench at continentalness -0.047 is labelled
cherry_grove because continentalness simply does not know where the ground is.

What this tool does
-------------------
`noise_router.continents` is read only by the climate sampler
(`NoiseChunk.cachedClimateSampler`); terrain never touches it, because
final_density and initial_density_without_jaggedness reference
`overworld_amplified/*` by resource id. Verified: re-pointing `depth` earlier
left the terrain byte-identical. So this channel can be re-driven without moving
a single block.

Steps:
  1. --point-raw    aim router.continents straight at `overworld_amplified/offset`
  2. re-expand settings, then `python tools/biome_gradient.py --measure`
  3. --build        derive a 3-anchor spline offset -> vanilla band value
  4. --point-final  aim router.continents at that spline, then re-expand

Height becomes strictly monotone in the biome table's continentalness, so the
ocean/land split lands exactly on the coastline instead of being probabilistic.

Usage:
    python tools/fit_biome.py --point-raw
    python tools/fit_biome.py --build --dry-run
    python tools/fit_biome.py --build
    python tools/fit_biome.py --point-final
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib

PROJECT = pathlib.Path(__file__).resolve().parent.parent
DATA = PROJECT / "src" / "main" / "resources" / "data" / "minecraft"
SETTINGS = DATA / "worldgen" / "noise_settings" / "overworld.json"
SPLINE_OUT = DATA / "worldgen" / "density_function" / "issparkterrain" / "biome_continents.json"
MEASURED = PROJECT / "build" / "biome_gradient.csv"

OFFSET_ID = "minecraft:overworld_amplified/offset"
SPLINE_ID = "minecraft:issparkterrain/biome_continents"

SEA_LEVEL = 165
VANILLA_DEEP_OCEAN = -1.05
VANILLA_COAST = -0.175
VANILLA_LAND_TOP = 1.00


def write_router(target: str, dry: bool) -> int:
    doc = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    router = doc["noise_router"]
    old = router["continents"]
    router["continents"] = target
    print(f"router.continents: {old} -> {target}")
    print("terrain unaffected: final_density resolves overworld_amplified/* by id, not via this field")
    if dry:
        print("dry run: nothing written")
        return 0
    SETTINGS.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {SETTINGS.relative_to(PROJECT)} ({SETTINGS.stat().st_size} B)")
    return 0


def build_spline(dry: bool) -> int:
    rows = list(csv.DictReader(MEASURED.read_text(encoding="utf-8").splitlines()))
    if not rows:
        raise SystemExit("no measured rows")
    pairs = sorted((float(r["continentalness"]), int(r["surface"])) for r in rows)

    lo, hi = pairs[0][0], pairs[-1][0]

    # find offset where median surface crosses sea level
    bins = 120
    width = (hi - lo) / bins
    med = []
    for i in range(bins):
        a = lo + i * width
        vals = [s for c, s in pairs if a <= c < a + width]
        if vals:
            vals.sort()
            med.append(((a + a + width) / 2.0, vals[len(vals) // 2]))

    cross = None
    for (c0, s0), (c1, s1) in zip(med, med[1:]):
        if (s0 - SEA_LEVEL) * (s1 - SEA_LEVEL) <= 0 and s0 != s1:
            cross = c0 + (SEA_LEVEL - s0) / (s1 - s0) * (c1 - c0)
            break
    if cross is None:
        raise SystemExit(f"median surface never crosses {SEA_LEVEL}; "
                         f"{med[0][1] if med else '?'}..{med[-1][1] if med else '?'}")

    land = sum(1 for _, s in pairs if s >= SEA_LEVEL) / len(pairs)

    anchors = [(lo, VANILLA_DEEP_OCEAN), (cross, VANILLA_COAST), (hi, VANILLA_LAND_TOP)]
    anchors.sort()

    # spline: coordinate = offset, nodes at the anchors, linear between
    points = []
    for i, (c, v) in enumerate(anchors):
        if i == 0:
            der = (anchors[1][1] - anchors[0][1]) / (anchors[1][0] - anchors[0][0])
        elif i == len(anchors) - 1:
            der = (anchors[-1][1] - anchors[-2][1]) / (anchors[-1][0] - anchors[-2][0])
        else:
            der = 0.0
        points.append({"derivative": round(der, 6), "location": round(c, 6), "value": round(v, 6)})

    doc = {
        "type": "minecraft:spline",
        "spline": {
            "coordinate": OFFSET_ID,
            "points": points,
        },
    }

    print(f"rows                {len(pairs)}")
    print(f"offset range        {lo:+.4f} .. {hi:+.4f}")
    print(f"offset at sea level {cross:+.4f}")
    print(f"land fraction       {land:.3f}")
    print()
    print("spline nodes (offset -> vanilla continentalness):")
    for p in points:
        print(f"  {p['location']:+.4f} -> {p['value']:+.3f}")
    print()
    print("sanity: vanilla band edges land at these offsets")
    for v in (-1.05, -0.46, -0.19, -0.16, 0.40, 1.00):
        loc = _inverse(anchors, v)
        print(f"  {v:+.2f} -> {loc:+.4f}")

    if dry:
        print("\ndry run: nothing written")
        return 0

    SPLINE_OUT.parent.mkdir(parents=True, exist_ok=True)
    SPLINE_OUT.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nwrote {SPLINE_OUT.relative_to(PROJECT)} ({SPLINE_OUT.stat().st_size} B)")
    return 0


def _inverse(anchors, v: float) -> float:
    """vanilla band value -> offset"""
    pts = sorted((val, c) for c, val in anchors)
    for (v0, c0), (v1, c1) in zip(pts, pts[1:]):
        if v0 <= v <= v1:
            t = (v - v0) / (v1 - v0)
            return c0 + t * (c1 - c0)
    if v < pts[0][0]:
        v0, c0 = pts[0]
        v1, c1 = pts[1]
        return c0 + (v - v0) * (c1 - c0) / (v1 - v0)
    v0, c0 = pts[-1]
    v1, c1 = pts[-2]
    return c0 + (v - v0) * (c1 - c0) / (v1 - v0)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--point-raw", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--point-final", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.point_raw:
        return write_router(OFFSET_ID, args.dry_run)
    if args.build:
        return build_spline(args.dry_run)
    if args.point_final:
        return write_router(SPLINE_ID, args.dry_run)

    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
