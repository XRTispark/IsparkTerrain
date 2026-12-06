"""Fit the terrain's feature *width* to the Wilds Regrown reference profile.

Why this exists
---------------
The shipped preset reaches good heights, but its hills are too narrow: the 1/e
autocorrelation length of the surface along X is ~64 blocks, while the reference
generator (Wilds Regrown, measured with a probe against its own landform noise)
sits at 128-200 blocks. Narrow features are why the terrain reads as "busy" and
not as "big mountains": twice as many ridges are packed into the same distance.

Feature width is set almost entirely by the xz scale of the 3D base noise
(`overworld/base_3d_noise`, an old_blended_noise). The 2D climate noise decides
*where* mountains and basins are, not how wide an individual ridge is.

This script sweeps a divisor on that scale (and optionally the climate noise),
probes each variant over a local patch, and prints the same metric block that the
reference was measured with, so the two can be compared directly.

Usage:
    python tools/fit_wilds.py                 # sweep the default table
    python tools/fit_wilds.py --grid 48 --spacing 8
    python tools/fit_wilds.py --apply W3      # make a variant the shipped data
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import tune_shape  # noqa: E402
from tune_shape import (  # noqa: E402
    CONTAINER_HEIGHT, CONTAINER_MIN_Y, PROJECT, STRETCH,
    build_variant, load_vanilla,
)

# Target band for the reference, in blocks. Derived from the Wilds landform
# probe: most landforms land between 88 and 208, mountains 144-200.
TARGET_LAMBDA = (128, 200)

# Divisors applied to vanilla's scales. base_xz moves the ridge width, climate
# moves the continent/erosion/ridge arrangement. G (the shipped presets) uses
# base_xz = STRETCH*2 and climate = STRETCH, which is the W1 row below.
VARIANTS = [
    ("W1", dict(base_xz=STRETCH * 2.0, base_y=STRETCH * 2.0, climate=STRETCH * 1.0)),
    ("W2", dict(base_xz=STRETCH * 3.0, base_y=STRETCH * 2.0, climate=STRETCH * 1.0)),
    ("W3", dict(base_xz=STRETCH * 4.0, base_y=STRETCH * 2.0, climate=STRETCH * 1.0)),
    ("W4", dict(base_xz=STRETCH * 5.0, base_y=STRETCH * 2.0, climate=STRETCH * 1.0)),
    ("W5", dict(base_xz=STRETCH * 4.0, base_y=STRETCH * 2.0, climate=STRETCH * 2.0)),
    ("W6", dict(base_xz=STRETCH * 5.0, base_y=STRETCH * 2.0, climate=STRETCH * 2.0)),
    ("W7", dict(base_xz=STRETCH * 6.0, base_y=STRETCH * 2.0, climate=STRETCH * 2.0)),
]


def pct(values: list[int], q: float) -> float:
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def lambda_x(grid: dict[tuple[int, int], int], xs: list[int]) -> float | None:
    spacing = xs[1] - xs[0]
    lags: list[float] = []
    for z in sorted({z for _, z in grid}):
        row = [grid[(x, z)] for x in xs]
        mean = sum(row) / len(row)
        var = sum((v - mean) ** 2 for v in row) / len(row)
        if var <= 1e-9:
            continue
        for lag in range(1, len(row) - 2):
            num = sum((row[i] - mean) * (row[i + lag] - mean) for i in range(len(row) - lag))
            if (num / (len(row) - lag)) / var < math.exp(-1):
                lags.append(lag * spacing)
                break
    if not lags:
        return None
    lags.sort()
    return lags[len(lags) // 2]


def measure(csv_path: pathlib.Path, sea: int) -> dict:
    grid: dict[tuple[int, int], int] = {}
    with csv_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            grid[(int(row["x"]), int(row["z"]))] = int(row["surface"])
    xs = sorted({x for x, _ in grid})
    hs = list(grid.values())

    steep = total = 0
    for z in sorted({z for _, z in grid}):
        for i in range(len(xs) - 1):
            total += 1
            if abs(grid[(xs[i + 1], z)] - grid[(xs[i], z)]) > (xs[i + 1] - xs[i]):
                steep += 1

    return dict(
        p50=pct(hs, 0.50), p90=pct(hs, 0.90), p99=pct(hs, 0.99),
        mx=max(hs), mn=min(hs),
        land=sum(1 for h in hs if h >= sea) / len(hs) * 100,
        steep=steep / total * 100 if total else float("nan"),
        lam=lambda_x(grid, xs),
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=48)
    ap.add_argument("--spacing", type=int, default=8)
    ap.add_argument("--origin-x", type=int, default=0)
    ap.add_argument("--origin-z", type=int, default=0)
    ap.add_argument("--only", default=None)
    ap.add_argument("--apply", default=None)
    args = ap.parse_args()

    settings = json.loads(
        (PROJECT / "src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json")
        .read_text(encoding="utf-8-sig"))
    sea = settings["sea_level"]

    vanilla = load_vanilla()
    variants = VARIANTS
    if args.only:
        wanted = {t.strip().upper() for t in args.only.split(",")}
        variants = [v for v in variants if v[0] in wanted]

    out_dir = PROJECT / "build/fit"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"container min_y={CONTAINER_MIN_Y} height={CONTAINER_HEIGHT} sea={sea}")
    print(f"sampling {args.grid}x{args.grid} @ {args.spacing} blocks "
          f"(span {args.grid * args.spacing})")
    print(f"target lambda {TARGET_LAMBDA[0]}..{TARGET_LAMBDA[1]} blocks\n")
    print(f"{'tag':4} {'base_xz':>7} {'climate':>7} {'max':>5} {'p50':>5} "
          f"{'p90':>5} {'p99':>5} {'land%':>6} {'steep%':>6} {'lambda':>6}")

    results = {}
    for tag, cfg in variants:
        path = build_variant(vanilla, tag=tag, **cfg)
        csv_path = out_dir / f"{tag}.csv"
        r = subprocess.run(
            [sys.executable, str(PROJECT / "tools/terrain_probe.py"),
             "--settings", str(path),
             "--min-y", str(CONTAINER_MIN_Y), "--height", str(CONTAINER_HEIGHT),
             "--grid", str(args.grid), "--spacing", str(args.spacing),
             "--origin-x", str(args.origin_x), "--origin-z", str(args.origin_z),
             "--quiet", "--csv-out", str(csv_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if not csv_path.exists():
            print(f"{tag:4} probe failed: {r.stdout[-400:]}")
            continue
        m = measure(csv_path, sea)
        results[tag] = (cfg, m)
        lam = f"{m['lam']:.0f}" if m["lam"] else "n/a"
        print(f"{tag:4} {cfg['base_xz']:7.2f} {cfg['climate']:7.2f} "
              f"{m['mx']:5} {m['p50']:5.0f} {m['p90']:5.0f} {m['p99']:5.0f} "
              f"{m['land']:6.1f} {m['steep']:6.1f} {lam:>6}")

    if args.apply:
        cfg, _ = results[args.apply]
        print(f"\napplying {args.apply}: {cfg}")
        tune_shape._write_shipped(vanilla, cfg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
