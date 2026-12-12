"""Reshape the vertical terrain profile to the Wilds Regrown reference by
quantile mapping.

Why this exists
---------------
Sweeps of the linear transform `depth = gradient + bias + k*offset` (see
profile_wilds.py, the P/Q/R/S series) all failed for the same reason: bias only
slides the whole surface and k only scales its spread, so the *shape* of the
height distribution never changes. Measured gaps to the reference on the
delivered preset:

    reference (Wilds)   p50 14.0%  p90 31.5%  p99 59.5%  max 77.4%
    delivered (G)       p50 45.8%  p90 73.5%  p99 97.3%  max 99.7%

i.e. the delivered world is a plateau with nearly every column near the ceiling,
while the reference keeps >90% of the world below sea level and lets only a thin
tail of rare peaks climb.

A monotone map fixes that in one step. Surface height is almost exactly linear in
the offset field:

    y = min_y + (1.5 + offset) * height / 3

so feeding `offset` through a spline whose knots walk the baseline quantiles onto
the reference quantiles reproduces the reference distribution by construction.
Quantiles are preserved by a monotone map, so no sweeping is needed: the knot
values *are* the answer.

Usage:
    python tools/fit_quantile.py                       # report only (reference target)
    python tools/fit_quantile.py --gain 1.0 --gain 1.25
    python tools/fit_quantile.py --target g1 --apply G1
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from profile_wilds import REF, measure  # noqa: E402
from tune_shape import (  # noqa: E402
    CONTAINER_HEIGHT, CONTAINER_MIN_Y, PROJECT, load_vanilla,
)

DEPTH = "overworld_amplified/depth"
OFFSET = "minecraft:overworld_amplified/offset"

# Target profile: (population quantile, height as a fraction of the container).
# Anchored on the measured reference (p50 .140, p90 .315, p99 .595, max .774)
# and filled in on the low side so the bulk of the world sits below sea level.
#
# `g1` is a deliberate departure from the reference (decision 2026-12-12):
# raising the median to ~28% (y=+61, near sea level 165) puts the bulk of the
# surface into the 0..300 band so rivers/coasts/waterfalls are not confined to
# the 0.7% of columns the reference profile leaves near sea level. The tall
# tail stays: p99 still reaches 62% and summits keep the same headroom.
PROFILES = {
    "wilds": [
        (0.000, 0.000),
        (0.020, 0.005),
        (0.100, 0.035),
        (0.250, 0.070),
        (0.500, 0.140),
        (0.750, 0.220),
        (0.900, 0.315),
        (0.990, 0.595),
        (0.995, 0.690),
        (1.000, 0.774),
    ],
    "g1": [
        (0.000, 0.000),
        (0.020, 0.010),
        (0.100, 0.055),
        (0.250, 0.145),
        (0.500, 0.280),
        (0.750, 0.380),
        (0.900, 0.470),
        (0.990, 0.620),
        (0.995, 0.690),
        (1.000, 0.770),
    ],
}
TARGET = PROFILES["wilds"]

# Keep the tallest knot this far below the top of the container so peaks are
# never truncated by the final_density fade.
TOP_MARGIN = 64


def read_csv(path: pathlib.Path) -> list[int]:
    with path.open(encoding="utf-8", newline="") as fh:
        return sorted(int(r["surface"]) for r in csv.DictReader(fh))


def quantile(sorted_vals: list[int], q: float) -> float:
    pos = (len(sorted_vals) - 1) * q
    lo, hi = int(pos), min(int(pos) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def height_to_offset(y: float) -> float:
    """Invert y = min_y + (1.5 + offset) * height / 3."""
    return 3.0 * (y - CONTAINER_MIN_Y) / CONTAINER_HEIGHT - 1.5


def build_spline(knots: list[tuple[float, float]], cap_y: float | None = None) -> dict:
    """Turn (offset_location, offset_value) knot pairs into a minecraft:spline.

    Minecraft extrapolates a spline past its last knot using the last segment's
    slope, which lets a thin tail of columns run far above the modelled maximum
    (measured max 97.4% of the container against a 77.4% target). Height is
    linear in offset, so a clamp on the spline's output bounds height exactly.
    """
    pts = [dict(location=loc, derivative=0.0, value=val) for loc, val in knots]
    for i in range(1, len(pts) - 1):
        dl = pts[i + 1]["location"] - pts[i - 1]["location"]
        dv = pts[i + 1]["value"] - pts[i - 1]["value"]
        pts[i]["derivative"] = dv / dl if dl else 0.0
    spline = {"type": "minecraft:spline",
              "spline": {"coordinate": OFFSET, "points": pts}}
    if cap_y is None:
        return spline
    return {"type": "minecraft:clamp", "input": spline,
            "min": height_to_offset(CONTAINER_MIN_Y),
            "max": height_to_offset(cap_y)}


def initial_knots(baseline: list[int], gain: float,
                  target: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Map baseline height quantiles onto the target quantiles.

    Height is linear in the offset field (y = min_y + (1.5 + offset)*H/3), so
    converting both sides to offset space gives the knot pairs directly.
    """
    top = CONTAINER_MIN_Y + CONTAINER_HEIGHT - 1 - TOP_MARGIN
    knots: list[tuple[float, float]] = []
    for q, frac in target:
        loc = height_to_offset(quantile(baseline, q))
        target_y = min(CONTAINER_MIN_Y + gain * frac * CONTAINER_HEIGHT, top)
        val = height_to_offset(target_y)
        if knots and abs(loc - knots[-1][0]) < 1e-6:
            knots[-1] = (knots[-1][0], val)
            continue
        knots.append((loc, val))
    return knots


def correct_knots(knots: list[tuple[float, float]], baseline: list[int],
                  measured: list[int], gain: float,
                  target: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """One linear correction pass in offset space.

    The measured run tells us what height each knot quantile actually produced.
    Height is linear in offset with slope H/3, so shifting each value by the
    residual (target minus measured, in offset units) lands exactly on target.
    """
    top = CONTAINER_MIN_Y + CONTAINER_HEIGHT - 1 - TOP_MARGIN
    out: list[tuple[float, float]] = []
    for (loc, val), (q, frac) in zip(knots, target):
        got = height_to_offset(quantile(measured, q))
        target_y = min(CONTAINER_MIN_Y + gain * frac * CONTAINER_HEIGHT, top)
        want = height_to_offset(target_y)
        out.append((loc, val + (want - got)))
    # Enforce monotonicity so the spline stays invertible.
    for i in range(1, len(out)):
        if out[i][1] <= out[i - 1][1]:
            out[i] = (out[i][0], out[i - 1][1] + 1e-4)
    return out


def build(vanilla: dict[str, dict], spline: dict, tag: str) -> pathlib.Path:
    proj = (PROJECT / "src/main/resources/data/minecraft/worldgen/"
            "noise_settings/overworld.json")
    settings = json.loads(proj.read_text(encoding="utf-8-sig"))

    depth = {
        "type": "minecraft:add",
        "argument1": {"type": "minecraft:y_clamped_gradient",
                      "from_value": 1.5, "from_y": CONTAINER_MIN_Y,
                      "to_value": -1.5, "to_y": CONTAINER_MIN_Y + CONTAINER_HEIGHT},
        "argument2": spline,
    }

    def resolve(ref: str, stack: tuple[str, ...] = ()):
        rel = ref.split(":", 1)[1] if ":" in ref else ref
        if rel in stack:
            raise RuntimeError(f"cycle: {' -> '.join(stack + (rel,))}")
        if rel == DEPTH:
            return inline(depth, stack + (rel,))
        p = (PROJECT / "src/main/resources/data/minecraft/worldgen/density_function"
             / f"{rel}.json")
        if p.exists():
            return inline(json.loads(p.read_text(encoding="utf-8-sig")), stack + (rel,))
        if rel in vanilla:
            return inline(vanilla[rel], stack + (rel,))
        raise KeyError(f"unresolved density function: {ref}")

    def inline(node, stack: tuple[str, ...] = ()):
        if isinstance(node, str):
            if ":" in node and "/" in node:
                return resolve(node, stack)
            return node
        if isinstance(node, dict):
            return {k: inline(v, stack) for k, v in node.items()}
        if isinstance(node, list):
            return [inline(v, stack) for v in node]
        return node

    settings["noise_router"] = inline(settings["noise_router"])
    out = PROJECT / "build/quantile"
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"q_{tag}.json"
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return path


def write_shipped(spline: dict) -> None:
    p = (PROJECT / "src/main/resources/data/minecraft/worldgen/density_function"
         / f"{DEPTH}.json")
    doc = {
        "type": "minecraft:add",
        "argument1": {"type": "minecraft:y_clamped_gradient",
                      "from_value": 1.5, "from_y": CONTAINER_MIN_Y,
                      "to_value": -1.5, "to_y": CONTAINER_MIN_Y + CONTAINER_HEIGHT},
        "argument2": spline,
    }
    p.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"  wrote density_function/{DEPTH}.json")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--baseline", default=None,
                    help="CSV of the current shipped terrain; omitted = probe the "
                         "shipped data in the same window automatically")
    ap.add_argument("--grid", type=int, default=64)
    ap.add_argument("--spacing", type=int, default=32)
    ap.add_argument("--origin-x", type=int, default=-1024)
    ap.add_argument("--origin-z", type=int, default=-1024)
    ap.add_argument("--gain", type=float, action="append", default=None,
                    help="vertical gain on the target fractions (repeatable)")
    ap.add_argument("--target", choices=sorted(PROFILES), default="wilds",
                    help="target profile: 'wilds' = the reference, 'g1' = raised median")
    ap.add_argument("--passes", type=int, default=2,
                    help="calibration passes (1 is enough if the baseline window matches)")
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--apply", default=None)
    args = ap.parse_args()

    settings = json.loads((PROJECT / "src/main/resources/data/minecraft/worldgen/"
                           "noise_settings/overworld.json").read_text(encoding="utf-8-sig"))
    sea = settings["sea_level"]
    vanilla = load_vanilla()
    target = PROFILES[args.target]
    gains = args.gain or [1.0]
    out_dir = PROJECT / "build/quantile"
    out_dir.mkdir(parents=True, exist_ok=True)

    def probe(settings_path: pathlib.Path, csv_path: pathlib.Path) -> bool:
        if csv_path.exists():
            csv_path.unlink()
        try:
            subprocess.run(
                [sys.executable, str(PROJECT / "tools/terrain_probe.py"),
                 "--settings", str(settings_path),
                 "--min-y", str(CONTAINER_MIN_Y), "--height", str(CONTAINER_HEIGHT),
                 "--grid", str(args.grid), "--spacing", str(args.spacing),
                 "--origin-x", str(args.origin_x), "--origin-z", str(args.origin_z),
                 "--quiet", "--csv-out", str(csv_path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=args.timeout)
        except subprocess.TimeoutExpired:
            print(f"  probe timed out after {args.timeout}s")
            return False
        return csv_path.exists()

    # The baseline must come from the SAME window that will be measured, or the
    # quantiles describe a different population and the fit lands offset.
    if args.baseline:
        baseline = read_csv(PROJECT / args.baseline)
        print(f"baseline {args.baseline}: {len(baseline)} columns")
    else:
        print("probing shipped terrain for the baseline ...")
        if not probe(PROJECT / "build/shipped2048.json", out_dir / "baseline.csv"):
            print("baseline probe failed")
            return 1
        baseline = read_csv(out_dir / "baseline.csv")
        print(f"baseline (shipped, same window): {len(baseline)} columns")

    print(f"  min {baseline[0]} p50 {quantile(baseline,.5):.0f} "
          f"p90 {quantile(baseline,.9):.0f} p99 {quantile(baseline,.99):.0f} "
          f"max {baseline[-1]}")
    print(f"container {CONTAINER_MIN_Y}..{CONTAINER_MIN_Y+CONTAINER_HEIGHT-1} sea={sea}")
    print("reference (Wilds, % of container): "
          f"p50 {REF['p50']*100:.1f}  p90 {REF['p90']*100:.1f}  "
          f"p99 {REF['p99']*100:.1f}  max {REF['mx']*100:.1f}  land {REF['land']*100:.1f}\n")
    print(f"{'tag':6} {'gain':>5} | {'max':>5} {'p99':>5} {'p90':>5} {'p50':>5} | "
          f"{'%p50':>5} {'%p90':>5} {'%p99':>5} {'%max':>5} | {'land%':>6} {'steep%':>6} {'lam':>4}")

    splines: dict[str, dict] = {}
    for gain in gains:
        tag = f"G{gain:g}".replace(".", "")
        knots = initial_knots(baseline, gain, target)
        csv_path = out_dir / f"{tag}.csv"
        best = None
        top = CONTAINER_MIN_Y + CONTAINER_HEIGHT - 1 - TOP_MARGIN
        cap_y = min(CONTAINER_MIN_Y + gain * target[-1][1] * CONTAINER_HEIGHT, top)
        for step in range(args.passes):
            spline = build_spline(knots, cap_y=cap_y)
            path = build(vanilla, spline, f"{tag}_p{step}")
            if not probe(path, csv_path):
                print(f"{tag:6} probe failed on pass {step}")
                best = None
                break
            measured = read_csv(csv_path)
            m = measure(csv_path, sea)
            best = (spline, m)
            if step + 1 < args.passes:
                knots = correct_knots(knots, baseline, measured, gain, target)
        if best is None:
            continue
        spline, m = best
        splines[tag] = spline
        fr = lambda v: (v - CONTAINER_MIN_Y) / CONTAINER_HEIGHT * 100
        lam = f"{m['lam']:.0f}" if m["lam"] else "n/a"
        print(f"{tag:6} {gain:5.2f} | {m['mx']:5} {m['p99']:5.0f} {m['p90']:5.0f} "
              f"{m['p50']:5.0f} | {fr(m['p50']):5.1f} {fr(m['p90']):5.1f} "
              f"{fr(m['p99']):5.1f} {fr(m['mx']):5.1f} | {m['land']:6.1f} "
              f"{m['steep']:6.1f} {lam:>4}")

    if args.apply:
        print(f"\napplying {args.apply}")
        write_shipped(splines[args.apply])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
