"""Compare terrain variants on decision-relevant statistics.

Slope measured at a fixed absolute spacing is misleading when comparing a
384-block world against a 2048-block one: the taller world contains 5.33x more
terrain per sample, so every sample straddles more relief. The fair comparison
samples at equal *relative* resolution (2048-world spacing / 5.333 in the
vanilla world).

Reported per variant:
  max / p50 / p90      surface height
  land%               columns at or above sea level
  steep%              neighbours steeper than 45 degrees
  meanStep64          average |dh| over 64 horizontal blocks -- how much the
                      ground rises as you walk one "small hill" away
"""

from __future__ import annotations

import argparse
import json
import pathlib
import statistics
import subprocess
import sys

PROJECT = pathlib.Path(__file__).resolve().parent.parent
PROBE = PROJECT / "tools/terrain_probe.py"
STRETCH = 2048 / 384


def run(settings: pathlib.Path, min_y: int, height: int, sea: int,
        grid: int, spacing: int, fade_foot: int | None = None) -> dict:
    csv = PROJECT / "build/_shape_probe.csv"
    csv.unlink(missing_ok=True)
    r = subprocess.run(
        [sys.executable, str(PROBE), "--settings", str(settings),
         "--min-y", str(min_y), "--height", str(height),
         "--grid", str(grid), "--spacing", str(spacing),
         "--quiet", "--csv-out", str(csv)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = r.stdout
    out: dict = {}
    for line in text.splitlines():
        s = line.strip()
        for key, label in (("max", "surface max"), ("p50", "surface p50"),
                           ("p90", "surface p90"), ("noterrain", "no terrain")):
            if s.startswith(label):
                out[key] = int(s.split(":")[1])
        if s.startswith("columns steeper"):
            out["steep"] = float(s.split("=")[-1].strip().rstrip("%"))
    if not csv.exists():
        return out

    rows = []
    for line in csv.read_text(encoding="utf-8").splitlines()[1:]:
        if line.strip():
            x, z, h = line.split(",")
            rows.append((int(x), int(z), int(h)))
    out["land%"] = sum(1 for _, _, h in rows if h >= sea) / len(rows) * 100

    # How much of the terrain is jammed into the container's top band. The
    # final_density router fades to zero there, so any column inside it is
    # having its peak flattened. This is the metric that catches "tall but
    # table-topped" terrain that max height alone happily reports as success.
    if fade_foot is not None:
        clipped = sum(1 for _, _, h in rows if h >= fade_foot)
        out["clipped%"] = clipped / len(rows) * 100
        out["head"] = (min_y + height - 1) - max(h for _, _, h in rows)

    # Average height change over one 64-block hop, from the 16-neighbourhood.
    steps = []
    g = grid
    for dz in range(g - 1):
        for dx in range(g - 1):
            a = rows[dz * g + dx][2]
            for b in (rows[dz * g + dx + 1][2], rows[(dz + 1) * g + dx][2]):
                steps.append(abs(b - a) * 64 / spacing)
    out["meanStep64"] = statistics.mean(steps) if steps else 0.0
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=16)
    args = ap.parse_args()

    print(f"fair comparison: equal relative resolution "
          f"(2048-world at N blocks == vanilla at N/{STRETCH:.2f} blocks)")
    print(f"probing {args.grid}x{args.grid}\n")

    print(f"{'variant':22} {'max':>5} {'p50':>5} {'p90':>5} {'land%':>6} "
          f"{'steep%':>7} {'step64':>7} {'head':>5} {'clip%':>6}")

    # Vanilla reference at 48-block spacing (= 256 / 5.333)
    v = run(PROJECT / "build/vanilla384.json", -64, 384, 63,
            args.grid, int(round(256 / STRETCH)), fade_foot=304)
    print(f"{'vanilla 384 @48':22} {v.get('max',0):5} {v.get('p50',0):5} "
          f"{v.get('p90',0):5} {v.get('land%',0):6.1f} {v.get('steep',0):7.1f} "
          f"{v.get('meanStep64',0):7.1f} {v.get('head',0):5} {v.get('clipped%',0):6.1f}")

    # Shipped 640 as it actually performs.
    s = run(PROJECT / "build/verify.json", -128, 640, 84,
            args.grid, int(round(256 / (640 / 384))), fade_foot=508)
    print(f"{'shipped 640 @96':22} {s.get('max',0):5} {s.get('p50',0):5} "
          f"{s.get('p90',0):5} {s.get('land%',0):6.1f} {s.get('steep',0):7.1f} "
          f"{s.get('meanStep64',0):7.1f} {s.get('head',0):5} {s.get('clipped%',0):6.1f}")

    for tag in ("A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L",
                "M", "N", "O"):
        p = PROJECT / f"build/shape/shape_{tag}.json"
        if not p.exists():
            continue
        settings = json.loads(p.read_text(encoding="utf-8"))
        sea = settings["sea_level"]
        # 2048 container: top fade runs 1451..1536, so 1451 is its foot.
        m = run(p, -512, 2048, sea, args.grid, 256, fade_foot=1451)
        print(f"2048 variant {tag:10} {m.get('max',0):5} {m.get('p50',0):5} "
              f"{m.get('p90',0):5} {m.get('land%',0):6.1f} {m.get('steep',0):7.1f} "
              f"{m.get('meanStep64',0):7.1f} {m.get('head',0):5} "
              f"{m.get('clipped%',0):6.1f}   sea={sea}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
