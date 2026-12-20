"""Pick camera anchors for the promo shot list from a heightmap CSV.

The CSV is produced by ``tools/heightmap_probe.py`` and has the columns
``x,z,height,uncarved,river,continent,temperature`` (one row per grid cell).

Every anchor is chosen by a documented rule so the shot list is reproducible;
when a rule cannot be satisfied the fixed fallback anchor is used and the
anchor is marked ``"fallback": true`` in the output.

Usage:
    python tools/promo/pick-sites.py --csv build/promo/heightmap.csv \
        --spacing 128 --origin-x -6144 --origin-z -6144 --out promo/sites.json
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import sys

SEA = 165

# Fixed anchors that are already verified in docs/OPEN-GAPS.md.
FALLBACK = {
    "peak": (-3178, 172, -4458),
    "coast": (-3178, 172, -4458),
    "river": (2936, 166, -484),
    "mouth": (30, 166, 13),
}


def load_rows(path: pathlib.Path) -> dict[tuple[int, int], dict]:
    with path.open(newline="") as handle:
        return {(int(r["x"]), int(r["z"])): r for r in csv.DictReader(handle)}


def height_of(rows: dict, key: tuple[int, int]) -> float | None:
    row = rows.get(key)
    return None if row is None else float(row["height"])


def neighbors(rows: dict, key: tuple[int, int], spacing: int, radius: int):
    x, z = key
    for dz in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if dx == 0 and dz == 0:
                continue
            other = (x + dx * spacing, z + dz * spacing)
            if other in rows:
                yield other


def relief(rows: dict, key: tuple[int, int], spacing: int) -> float:
    floor = height_of(rows, key)
    if floor is None:
        return 0.0
    top = floor
    for other in neighbors(rows, key, spacing, 2):
        value = height_of(rows, other)
        if value is not None:
            floor = min(floor, value)
            top = max(top, value)
    return top - floor


def pick_peak(rows: dict) -> tuple[int, int]:
    return max(rows, key=lambda k: float(rows[k]["height"]))


def pick_crest(rows: dict, spacing: int, peak: tuple[int, int]) -> tuple[int, int]:
    heights = sorted(float(r["height"]) for r in rows.values())
    p99 = heights[int(len(heights) * 0.99)]
    candidates = [
        key
        for key in rows
        if float(rows[key]["height"]) >= p99
        and relief(rows, key, spacing) >= 120.0
        and (key[0] - peak[0]) ** 2 + (key[1] - peak[1]) ** 2 >= (4 * spacing) ** 2
    ]
    if not candidates:
        return peak
    return min(candidates, key=lambda k: (k[0] - peak[0]) ** 2 + (k[1] - peak[1]) ** 2)


def pick_cliff(rows: dict, spacing: int) -> tuple[int, int]:
    land = [k for k in rows if float(rows[k]["height"]) >= SEA]
    pool = land or list(rows)
    return max(pool, key=lambda k: relief(rows, k, spacing))


def pick_coast(rows: dict, spacing: int, anchor: tuple[int, int]) -> tuple[int, int]:
    candidates = []
    for key in rows:
        if float(rows[key]["height"]) < SEA - 2:
            continue
        for other in neighbors(rows, key, spacing, 1):
            value = height_of(rows, other)
            if value is not None and value < SEA - 20:
                candidates.append(key)
                break
    if not candidates:
        return anchor
    return min(candidates, key=lambda k: (k[0] - anchor[0]) ** 2 + (k[1] - anchor[1]) ** 2)


def river_cells(rows: dict) -> list[tuple[int, int]]:
    out = []
    for key, row in rows.items():
        carve = float(row["uncarved"]) - float(row["height"])
        if float(row["river"]) > 0.35 or carve > 12.0:
            out.append(key)
    return out


def pick_river(rows: dict, spacing: int) -> tuple[int, int] | None:
    cells = [
        key for key in river_cells(rows)
        if SEA - 40 <= float(rows[key]["height"]) <= SEA + 40
    ]
    inland = []
    for key in cells:
        if any((height_of(rows, other) or 0.0) < SEA - 20 for other in neighbors(rows, key, spacing, 2)):
            continue
        inland.append(key)
    pool = inland or cells
    if not pool:
        return None
    return max(pool, key=lambda k: float(rows[k]["uncarved"]) - float(rows[k]["height"]))


def pick_mouth(rows: dict, spacing: int) -> tuple[int, int] | None:
    best = None
    best_carve = -1.0
    for key in river_cells(rows):
        carve = float(rows[key]["uncarved"]) - float(rows[key]["height"])
        if abs(float(rows[key]["height"]) - SEA) > 12.0:
            continue
        near_sea = any(
            (height_of(rows, other) or 0.0) < SEA - 10.0
            for other in neighbors(rows, key, spacing, 2)
        )
        if near_sea and carve > best_carve:
            best, best_carve = key, carve
    return best


def pick_lake(rows: dict, spacing: int) -> tuple[int, int] | None:
    best = None
    best_depth = 0.0
    for key in rows:
        value = float(rows[key]["height"])
        if not (SEA + 5 <= value <= SEA + 120):
            continue
        ring = list(neighbors(rows, key, spacing, 1))
        if not ring:
            continue
        ring_heights = [height_of(rows, other) for other in ring]
        ring_heights = [v for v in ring_heights if v is not None]
        if len(ring_heights) < 8:
            continue
        lift = min(ring_heights) - value
        if lift >= 12.0 and lift > best_depth:
            best, best_depth = key, lift
    return best


def pick_shelf(rows: dict, spacing: int) -> tuple[int, int] | None:
    ocean = [k for k in rows if float(rows[k]["height"]) < SEA - 20]
    if not ocean:
        return None
    candidates = [
        k for k in rows if -120.0 <= float(rows[k]["height"]) <= -40.0
    ]
    if not candidates:
        return None
    return min(
        candidates,
        key=lambda k: min((k[0] - o[0]) ** 2 + (k[1] - o[1]) ** 2 for o in ocean),
    )


def pick_trench(rows: dict) -> tuple[int, int]:
    return min(rows, key=lambda k: float(rows[k]["height"]))


def to_site(rows: dict, key: tuple[int, int], spacing: int, role: str) -> dict:
    x, z = key
    value = float(rows[key]["height"])
    return {
        "role": role,
        "x": x + spacing // 2,
        "z": z + spacing // 2,
        "surface": round(value, 1),
        "fallback": key in (FALLBACK.get(role),),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", default="build/promo/heightmap.csv")
    parser.add_argument("--spacing", type=int, default=128)
    parser.add_argument("--origin-x", type=int, default=-6144)
    parser.add_argument("--origin-z", type=int, default=-6144)
    parser.add_argument("--sea", type=int, default=SEA)
    parser.add_argument("--out", default="promo/sites.json")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parents[2]
    rows = load_rows(root / args.csv)
    if not rows:
        print("empty heightmap csv", file=sys.stderr)
        return 1

    peak = pick_peak(rows)
    anchors: dict[str, tuple[int, int] | None] = {
        "peak": peak,
        "crest": pick_crest(rows, args.spacing, peak),
        "cliff": pick_cliff(rows, args.spacing),
        "coast": pick_coast(rows, args.spacing, (FALLBACK["coast"][0], FALLBACK["coast"][2])),
        "river": pick_river(rows, args.spacing),
        "mouth": pick_mouth(rows, args.spacing),
        "lake": pick_lake(rows, args.spacing),
        "shelf": pick_shelf(rows, args.spacing),
        "trench": pick_trench(rows),
    }

    sites = {}
    fallback_flags = {}
    river_key = anchors.get("river")
    mouth_key = anchors.get("mouth")
    if river_key is not None and mouth_key is not None:
        # A carved channel right next to the mouth is the estuary, not a valley.
        if (river_key[0] - mouth_key[0]) ** 2 + (river_key[1] - mouth_key[1]) ** 2 < 384 ** 2:
            river_key = None
    anchors["river"] = river_key
    for role, key in anchors.items():
        if key is None:
            fb = FALLBACK.get(role)
            if fb is None:
                print(f"no site for {role}", file=sys.stderr)
                return 1
            sites[role] = {"role": role, "x": fb[0], "z": fb[2], "surface": None}
            fallback_flags[role] = True
            continue
        cell_spacing = args.spacing // 2
        site = {
            "role": role,
            "x": key[0] + cell_spacing,
            "z": key[1] + cell_spacing,
            "surface": round(float(rows[key]["height"]), 1),
            "grid": [key[0], key[1]],
        }
        sites[role] = site
        fallback_flags[role] = False

    payload = {
        "sea_level": args.sea,
        "spacing": args.spacing,
        "origin": [args.origin_x, args.origin_z],
        "sites": sites,
        "fallback": {role: flag for role, flag in fallback_flags.items() if flag},
    }
    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    for role, site in sites.items():
        print(f"{role:8s} x={site['x']:6d} z={site['z']:6d} surface={site['surface']}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
