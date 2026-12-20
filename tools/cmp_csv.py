"""Join two `x,z,surface` CSVs on (x, z) and report how well they agree.

Used to reconcile the offline density probe against the terrain the game
actually generated: the probe writes one CSV, tools/column_surface.py writes
the other, then this compares them column by column.

Usage:
    python tools/cmp_csv.py build/probe.csv build/rock.csv probe rock
    python tools/cmp_csv.py a.csv b.csv --drop 100     # ignore |diff| > 100
"""

from __future__ import annotations

import argparse
import csv
import pathlib


def read_csv(path: pathlib.Path, value: str = "surface") -> dict[tuple[int, int], float]:
    out: dict[tuple[int, int], float] = {}
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            try:
                out[(int(row["x"]), int(row["z"]))] = float(row[value])
            except (KeyError, TypeError, ValueError):
                continue
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("label_a", nargs="?", default="a")
    ap.add_argument("label_b", nargs="?", default="b")
    ap.add_argument("--value", default="surface",
                    help="column to compare (surface, height, ...)")
    ap.add_argument("--drop", type=int, default=None,
                    help="ignore columns whose |diff| exceeds this (structures)")
    ap.add_argument("--worst", type=int, default=5)
    args = ap.parse_args()

    a = read_csv(pathlib.Path(args.a), args.value)
    b = read_csv(pathlib.Path(args.b), args.value)
    keys = sorted(set(a) & set(b))
    if not keys:
        print("no overlapping (x, z) columns")
        return 1

    diffs = [(a[k] - b[k], k) for k in keys]
    if args.drop is not None:
        kept = [d for d in diffs if abs(d[0]) <= args.drop]
        dropped = len(diffs) - len(kept)
    else:
        kept, dropped = diffs, 0

    vals = sorted(d for d, _ in kept)

    def pct(p: float) -> int:
        return vals[min(len(vals) - 1, int(len(vals) * p))]

    exact = sum(1 for d in vals if d == 0)
    w2 = sum(1 for d in vals if abs(d) <= 2)
    w8 = sum(1 for d in vals if abs(d) <= 8)

    print(f"{args.label_a} vs {args.label_b}: compared {len(keys)} overlapping columns")
    if dropped:
        print(f"  dropped {dropped} column(s) with |diff| > {args.drop}")
    n = len(vals)
    print(f"  clean {n}: exact {exact} ({exact / n:.1%})  "
          f"within2 {w2} ({w2 / n:.1%})  within8 {w8} ({w8 / n:.1%})")
    print(f"  diff min {vals[0]} p50 {pct(0.5)} p99 {pct(0.99)} max {vals[-1]}")

    if args.worst:
        print(f"  worst {args.worst}:")
        for d, (x, z) in sorted(kept, key=lambda t: -abs(t[0]))[: args.worst]:
            print(f"    x={x} z={z} {args.label_a}={a[(x, z)]} "
                  f"{args.label_b}={b[(x, z)]} diff={d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
