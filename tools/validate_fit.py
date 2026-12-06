"""Validate a fitted profile: real feature width and cross-window generalization.

Two checks a single fit cannot make for itself:

1. lambda at fine spacing. The self-correlation metric can never report a value
   below the sampling pitch, so a fit measured at 32-block spacing prints
   "lambda 32" whether the ridges are 32 or 300 blocks wide. Re-measuring at
   8-block spacing is the only way to learn the true width.

2. a different window. Quantile knots are calibrated on one region; if the fit
   only holds there it is overfitted to that window's quirk rather than to the
   terrain. Sampling a second, unrelated region is the test.

Usage:
    python tools/validate_fit.py build/quantile/q_G1_p1.json
    python tools/validate_fit.py build/quantile/q_G1_p1.json --grid 128 --spacing 16
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from profile_wilds import REF, lambda_x, measure  # noqa: E402
from tune_shape import CONTAINER_HEIGHT, CONTAINER_MIN_Y, PROJECT  # noqa: E402

# Windows that are known to differ: the calibration region, a far highland, and
# a far lowland. A fit that survives all three is a property of the generator.
WINDOWS = [
    ("calibration", -1024, -1024),
    ("far-north", 3072, -3072),
    ("far-south", -3072, 4096),
]


def probe(settings: pathlib.Path, csv_path: pathlib.Path, grid: int, spacing: int,
          ox: int, oz: int, timeout: int) -> bool:
    if csv_path.exists():
        csv_path.unlink()
    try:
        subprocess.run(
            [sys.executable, str(PROJECT / "tools/terrain_probe.py"),
             "--settings", str(settings),
             "--min-y", str(CONTAINER_MIN_Y), "--height", str(CONTAINER_HEIGHT),
             "--grid", str(grid), "--spacing", str(spacing),
             "--origin-x", str(ox), "--origin-z", str(oz),
             "--quiet", "--csv-out", str(csv_path)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"    probe timed out after {timeout}s")
        return False
    return csv_path.exists()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("settings")
    ap.add_argument("--grid", type=int, default=96)
    ap.add_argument("--spacing", type=int, default=16)
    ap.add_argument("--timeout", type=int, default=900)
    args = ap.parse_args()

    settings = PROJECT / args.settings
    if not settings.exists():
        print(f"missing {settings}")
        return 1

    sea = json.loads(
        (PROJECT / "src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json")
        .read_text(encoding="utf-8-sig"))["sea_level"]
    out = PROJECT / "build/validate"
    out.mkdir(parents=True, exist_ok=True)

    print(f"settings {args.settings}")
    print(f"sample {args.grid}x{args.grid} @ {args.spacing} "
          f"(span {args.grid*args.spacing}), sea {sea}")
    print("reference (Wilds, % of container): "
          f"p50 {REF['p50']*100:.1f}  p90 {REF['p90']*100:.1f}  "
          f"p99 {REF['p99']*100:.1f}  max {REF['mx']*100:.1f}  "
          f"land {REF['land']*100:.1f}  lambda 88-208\n")
    print(f"{'window':12} {'origin':>14} | {'max':>5} {'p99':>5} {'p90':>5} {'p50':>5} | "
          f"{'%p50':>5} {'%p90':>5} {'%p99':>5} {'%max':>5} | {'land%':>6} {'steep%':>6} "
          f"{'lam':>5} {'head':>5}")

    fr = lambda v: (v - CONTAINER_MIN_Y) / CONTAINER_HEIGHT * 100
    lam_vals = []
    for name, ox, oz in WINDOWS:
        csv_path = out / f"{name}_{args.grid}_{args.spacing}.csv"
        if not probe(settings, csv_path, args.grid, args.spacing, ox, oz, args.timeout):
            print(f"{name:12} {f'({ox},{oz})':>14} | probe failed")
            continue
        m = measure(csv_path, sea)
        if m["lam"]:
            lam_vals.append(m["lam"])
        print(f"{name:12} {f'({ox},{oz})':>14} | {m['mx']:5} {m['p99']:5.0f} "
              f"{m['p90']:5.0f} {m['p50']:5.0f} | {fr(m['p50']):5.1f} {fr(m['p90']):5.1f} "
              f"{fr(m['p99']):5.1f} {fr(m['mx']):5.1f} | {m['land']:6.1f} {m['steep']:6.1f} "
              f"{(m['lam'] if m['lam'] else 0):5.0f} "
              f"{CONTAINER_MIN_Y + CONTAINER_HEIGHT - 1 - m['mx']:5}")

    if lam_vals:
        lo, hi = min(lam_vals), max(lam_vals)
        ok = "in range" if (lo >= 88 and hi <= 208) else "OUTSIDE 88-208"
        print(f"\nlambda across windows: {lo:.0f}..{hi:.0f} blocks -> {ok}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
