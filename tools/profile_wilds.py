"""Fit the vertical profile of the terrain to the Wilds Regrown reference.

Why this exists
---------------
Wilds Regrown (clean-room reference, no code reused) puts nearly all of its
ground close to sea level and lets only rare peaks climb. Measured over its own
landform pipeline (staged build, 512-block world, 262144 columns, 768-tall
container, sea 256):

    p50  107  (14.0% of container height above its floor)
    p90  242  (31.5%)
    p99  456  (59.5%)
    max  594  (77.4%)
    land above sea: 7.9%

The shipped 2048 preset instead looks like this (128x128 grid, whole world):

    p50  425  (45.8%)   <- far too high on average
    p90  993  (73.5%)
    p99 1480  (97.3%)   <- summits pressed against the top fade
    max 1528  (99.7%)
    land: 74.5%

So the terrain is not "too small"; it is a plateau. Two things control that:

  bias   a constant added to the depth field; shifts the whole surface down
  k      a multiplier on the offset spline; widens the spread between lowlands
         and peaks

Surface height follows `y = min_y + (1.5 + bias + k*offset) * height / 3.0`
because the depth field is a straight 1.5 -> -1.5 gradient across the container.

This script sweeps (bias, k) and the base noise width together, reports heights
both absolutely and as a fraction of the container so they can be compared with
the reference numbers above, and can write the chosen variant as shipped data.

Usage:
    python tools/profile_wilds.py
    python tools/profile_wilds.py --grid 32 --spacing 64 --origin-x -1024 --origin-z -1024
    python tools/profile_wilds.py --apply P6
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
from tune_shape import (  # noqa: E402
    BASE_3D, CLIMATE, CLIMATE_SHIFTS, CONTAINER_HEIGHT, CONTAINER_MIN_Y,
    PROJECT, STRETCH, load_vanilla, scale_xz, scale_y,
)

# Reference profile as a fraction of container height, measured on Wilds.
REF = dict(p50=0.140, p90=0.315, p99=0.595, mx=0.774, land=0.079)

DEPTH = "overworld_amplified/depth"

# Each variant widens the base noise by base_xz (divisor on vanilla xz_scale)
# and reprofiles the depth field with bias/k.
#
# Solved from the shipped variant (measured o50=+0.627, o99=-0.93, o_max=-1.077
# where 1 unit of offset = 1/3 of the container) against the reference profile:
# to place p50 at 14% and p99 at 59.5% of the container we need k ~ 0.88 and
# bias ~ +0.53. A positive bias lowers the whole surface; k < 1 compresses the
# sea-floor-to-summit spread, which is what a 2048-tall container needs.
VARIANTS = []
for _tag, _bz, _cl, _bias, _k in [
    # S series: hold the profile fixed and sweep the CLIMATE divisor only.
    # base_xz was the wrong knob -- the surface height comes from the
    # continents/erosion/ridges spline, not from the 3D base noise.
    ("S1", 2.0, 1.0, -0.40, 1.10),   # climate as today (= STRETCH)
    ("S2", 2.0, 2.0, -0.40, 1.10),
    ("S3", 2.0, 3.0, -0.40, 1.10),
    ("S4", 2.0, 4.0, -0.40, 1.10),
    ("S5", 2.0, 6.0, -0.40, 1.10),
]:
    VARIANTS.append((_tag, dict(base_xz=STRETCH * _bz, base_y=STRETCH * 2.0,
                                climate=STRETCH * _cl, bias=_bias, k=_k)))


def build(vanilla: dict[str, dict], *, base_xz=1.0, base_y=1.0, climate=1.0,
          bias=0.0, k=1.0, tag: str) -> pathlib.Path:
    """Write one expanded, fully-inlined noise setting and return its path."""
    proj_settings = json.loads(
        (PROJECT / "src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json")
        .read_text(encoding="utf-8-sig"))

    overrides: dict[str, dict] = {}
    if base_xz != 1.0 or base_y != 1.0:
        d = scale_xz(vanilla[BASE_3D], base_xz) if base_xz != 1.0 else dict(vanilla[BASE_3D])
        if base_y != 1.0:
            d = scale_y(d, base_y)
        overrides[BASE_3D] = d
    if climate != 1.0:
        for path in CLIMATE + CLIMATE_SHIFTS:
            overrides[path] = scale_xz(vanilla[path], climate)

    offset = "minecraft:overworld_amplified/offset"
    shaped = {"type": "minecraft:mul", "argument1": k, "argument2": offset}
    if bias:
        shaped = {"type": "minecraft:add", "argument1": bias, "argument2": shaped}
    overrides[DEPTH] = {
        "type": "minecraft:add",
        "argument1": {"type": "minecraft:y_clamped_gradient",
                      "from_value": 1.5, "from_y": CONTAINER_MIN_Y,
                      "to_value": -1.5, "to_y": CONTAINER_MIN_Y + CONTAINER_HEIGHT},
        "argument2": shaped,
    }

    def resolve(ref: str, stack: tuple[str, ...] = ()):
        rel = ref.split(":", 1)[1] if ":" in ref else ref
        if rel in stack:
            raise RuntimeError(f"cycle: {' -> '.join(stack + (rel,))}")
        if rel in overrides:
            return inline(overrides[rel], stack + (rel,))
        proj = (PROJECT / "src/main/resources/data/minecraft/worldgen/density_function"
                / f"{rel}.json")
        if proj.exists():
            return inline(json.loads(proj.read_text(encoding="utf-8-sig")), stack + (rel,))
        if rel in vanilla:
            return inline(vanilla[rel], stack + (rel,))
        raise KeyError(f"unresolved density function: {ref}")

    def inline(node, stack: tuple[str, ...] = ()):
        if isinstance(node, str):
            if ":" in node and "/" in node:
                return resolve(node, stack)
            return node
        if isinstance(node, dict):
            return {k2: inline(v, stack) for k2, v in node.items()}
        if isinstance(node, list):
            return [inline(v, stack) for v in node]
        return node

    settings = dict(proj_settings)
    settings["noise_router"] = inline(proj_settings["noise_router"])

    out = PROJECT / "build/profile"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"p_{tag}.json"
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return path


def pct(values: list[int], q: float) -> float:
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def lambda_x(grid: dict[tuple[int, int], int], xs: list[int],
             detrend: int = 256) -> float | None:
    """Median 1/e autocorrelation length along X, in blocks.

    Detrended by default: on bimodal terrain the raw metric is dominated by the
    continent-scale height step (ocean beside a range reads as one huge feature)
    and the value swings by 10x with the sampling window. Removing a moving
    average isolates the width of a single ridge.
    """
    spacing = xs[1] - xs[0]
    half = detrend // 2 // spacing if detrend else 0
    lags: list[float] = []
    for z in sorted({z for _, z in grid}):
        row = [grid[(x, z)] for x in xs]
        if half:
            n = len(row)
            pref = [0]
            for v in row:
                pref.append(pref[-1] + v)
            row = [row[i] - (pref[min(n, i + half + 1)] - pref[max(0, i - half)])
                   / (min(n, i + half + 1) - max(0, i - half)) for i in range(n)]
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
    return dict(p50=pct(hs, .5), p90=pct(hs, .9), p99=pct(hs, .99),
                mx=max(hs), mn=min(hs),
                land=sum(1 for h in hs if h >= sea) / len(hs) * 100,
                steep=steep / total * 100 if total else float("nan"),
                lam=lambda_x(grid, xs))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=32)
    ap.add_argument("--spacing", type=int, default=64)
    ap.add_argument("--origin-x", type=int, default=-1024)
    ap.add_argument("--origin-z", type=int, default=-1024)
    ap.add_argument("--only", default=None)
    ap.add_argument("--timeout", type=int, default=900,
                    help="per-variant probe timeout in seconds")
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

    out_dir = PROJECT / "build/profile"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"container {CONTAINER_MIN_Y}..{CONTAINER_MIN_Y + CONTAINER_HEIGHT - 1} sea={sea}")
    print(f"sample {args.grid}x{args.grid} @ {args.spacing} from "
          f"({args.origin_x},{args.origin_z}) span {args.grid * args.spacing}")
    print("reference (Wilds, as % of container): "
          f"p50 {REF['p50']*100:.1f}  p90 {REF['p90']*100:.1f}  "
          f"p99 {REF['p99']*100:.1f}  max {REF['mx']*100:.1f}  land {REF['land']*100:.1f}\n")
    print(f"{'tag':4} {'xz':>5} {'bias':>6} {'k':>5} | {'max':>5} {'p99':>5} {'p90':>5} "
          f"{'p50':>5} | {'%p50':>5} {'%p99':>5} {'%max':>5} | {'land%':>6} {'steep%':>6} {'lam':>4}")

    results = {}
    for tag, cfg in variants:
        path = build(vanilla, tag=tag, **cfg)
        csv_path = out_dir / f"{tag}.csv"
        if csv_path.exists():
            csv_path.unlink()
        try:
            subprocess.run(
                [sys.executable, str(PROJECT / "tools/terrain_probe.py"),
                 "--settings", str(path),
                 "--min-y", str(CONTAINER_MIN_Y), "--height", str(CONTAINER_HEIGHT),
                 "--grid", str(args.grid), "--spacing", str(args.spacing),
                 "--origin-x", str(args.origin_x), "--origin-z", str(args.origin_z),
                 "--quiet", "--csv-out", str(csv_path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=args.timeout)
        except subprocess.TimeoutExpired:
            print(f"{tag:4} probe timed out after {args.timeout}s")
            continue
        if not csv_path.exists():
            print(f"{tag:4} probe failed: {r.stdout[-300:]}")
            continue
        m = measure(csv_path, sea)
        results[tag] = (cfg, m)
        fr = lambda v: (v - CONTAINER_MIN_Y) / CONTAINER_HEIGHT * 100
        lam = f"{m['lam']:.0f}" if m["lam"] else "n/a"
        print(f"{tag:4} {cfg['base_xz']/STRETCH:5.1f} {cfg['bias']:6.2f} {cfg['k']:5.2f} | "
              f"{m['mx']:5} {m['p99']:5.0f} {m['p90']:5.0f} {m['p50']:5.0f} | "
              f"{fr(m['p50']):5.1f} {fr(m['p99']):5.1f} {fr(m['mx']):5.1f} | "
              f"{m['land']:6.1f} {m['steep']:6.1f} {lam:>4}")

    if args.apply:
        cfg, _ = results[args.apply]
        print(f"\napplying {args.apply}: {cfg}")
        write_shipped(vanilla, cfg)
    return 0


def write_shipped(vanilla: dict[str, dict], cfg: dict) -> None:
    """Persist the chosen variant as project data (real references, not inlined)."""
    df_root = PROJECT / "src/main/resources/data/minecraft/worldgen/density_function"

    def write(rel: str, doc) -> None:
        p = df_root / f"{rel}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  wrote density_function/{rel}.json")

    if cfg["base_xz"] != 1.0 or cfg["base_y"] != 1.0:
        d = scale_xz(vanilla[BASE_3D], cfg["base_xz"]) if cfg["base_xz"] != 1.0 else dict(vanilla[BASE_3D])
        if cfg["base_y"] != 1.0:
            d = scale_y(d, cfg["base_y"])
        write(BASE_3D, d)
    if cfg["climate"] != 1.0:
        for rel in CLIMATE + CLIMATE_SHIFTS:
            write(rel, scale_xz(vanilla[rel], cfg["climate"]))
    write(DEPTH, {
        "type": "minecraft:add",
        "argument1": {"type": "minecraft:y_clamped_gradient",
                      "from_value": 1.5, "from_y": CONTAINER_MIN_Y,
                      "to_value": -1.5, "to_y": CONTAINER_MIN_Y + CONTAINER_HEIGHT},
        "argument2": ({"type": "minecraft:add", "argument1": cfg["bias"],
                       "argument2": {"type": "minecraft:mul", "argument1": cfg["k"],
                                     "argument2": "minecraft:overworld_amplified/offset"}}
                      if cfg["bias"] else
                      {"type": "minecraft:mul", "argument1": cfg["k"],
                       "argument2": "minecraft:overworld_amplified/offset"}),
    })


if __name__ == "__main__":
    raise SystemExit(main())
