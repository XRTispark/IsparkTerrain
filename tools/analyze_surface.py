"""Surface-grid statistics: percentiles, land share, slope, and feature wavelength.

Reads a CSV produced by `terrain_probe.py --csv-out` (columns x,z,surface) and
reports the metrics we compare against a reference generator:

  p50/p90/p99/max   vertical distribution of solid ground
  land%             columns at or above sea level
  steep%            adjacent columns rising more than one block per block
  lambda            mean autocorrelation length along X (lag where r < 1/e)

lambda is the useful one: it says how wide a single hill/mountain is, which is
independent of how tall the terrain is.
"""
from __future__ import annotations

import argparse
import csv
import math
import pathlib


def load(path: pathlib.Path) -> dict[tuple[int, int], int]:
    out: dict[tuple[int, int], int] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            out[(int(row["x"]), int(row["z"]))] = int(row["surface"])
    return out


def pct(values: list[int], q: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(s[lo])
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def lambda_x(grid: dict[tuple[int, int], int], xs: list[int], zs: list[int],
             detrend: int = 0) -> float | None:
    """Median 1/e autocorrelation length along X, in blocks.

    `detrend` subtracts a centred moving average of that many blocks before
    measuring. Without it the metric is dominated by continent-scale height
    differences (ocean next to a mountain range reads as one enormous feature),
    and on bimodal terrain the answer swings by a factor of ten depending on
    where the window happens to fall. Detrending isolates the width of an
    individual ridge, which is what "how wide are the hills" actually means.
    """
    spacing = xs[1] - xs[0] if len(xs) > 1 else 1
    half = detrend // 2 // spacing if detrend else 0
    lags: list[float] = []
    for z in zs:
        row = [grid[(x, z)] for x in xs]
        if half:
            n = len(row)
            pref = [0]
            for v in row:
                pref.append(pref[-1] + v)
            det = []
            for i in range(n):
                a, b = max(0, i - half), min(n, i + half + 1)
                det.append(row[i] - (pref[b] - pref[a]) / (b - a))
            row = det
        mean = sum(row) / len(row)
        var = sum((v - mean) ** 2 for v in row) / len(row)
        if var <= 1e-9:
            continue
        found = None
        for lag in range(1, len(row) - 2):
            num = sum((row[i] - mean) * (row[i + lag] - mean) for i in range(len(row) - lag))
            r = (num / (len(row) - lag)) / var
            if r < math.exp(-1):
                found = lag * spacing
                break
        if found:
            lags.append(found)
    if not lags:
        return None
    lags.sort()
    return lags[len(lags) // 2]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--sea", type=int, default=165)
    ap.add_argument("--detrend", type=int, default=0,
                    help="subtract a moving average of this many blocks before "
                         "measuring lambda (0 = raw)")
    args = ap.parse_args()

    grid = load(pathlib.Path(args.csv))
    xs = sorted({x for x, _ in grid})
    zs = sorted({z for _, z in grid})
    heights = list(grid.values())
    print(f"grid {len(xs)}x{len(zs)}  columns {len(heights)}")

    land = sum(1 for h in heights if h >= args.sea)
    steep = total = 0
    for z in zs:
        for i in range(len(xs) - 1):
            a = grid[(xs[i], z)]
            b = grid[(xs[i + 1], z)]
            total += 1
            if abs(b - a) > (xs[i + 1] - xs[i]):
                steep += 1
    lam = lambda_x(grid, xs, zs, args.detrend)

    print(f"p50 {pct(heights, 0.5):.0f}  p90 {pct(heights, 0.9):.0f}  "
          f"p99 {pct(heights, 0.99):.0f}  max {max(heights)}  min {min(heights)}")
    print(f"land% {land / len(heights) * 100:.1f}  steep% {steep / total * 100:.1f}  "
          f"lambda {f'{lam:.0f} blocks' if lam else 'n/a'}")


if __name__ == "__main__":
    main()
