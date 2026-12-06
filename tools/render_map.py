"""Render an `x,z,surface` CSV (from tools/terrain_probe.py --csv-out) to PNG.

Needs Pillow, which the plain system Python does not have. On this machine use
the bundled runtime instead:

    C:\\Users\\34784\\.dsh\\dsh-runtimes\\dsh-primary-runtime\\dependencies\\python\\python.exe ^
        tools\\render_map.py build\\verify.csv build\\map.png

Usage:
    python tools/render_map.py <in.csv> <out.png> [sea] [min_y] [top_y]
"""

from __future__ import annotations

import csv
import pathlib
import sys

try:
    from PIL import Image
except ImportError:  # pragma: no cover - guidance for the usual misstep
    raise SystemExit(
        "Pillow is not available in this interpreter.\n"
        "Use the bundled runtime:\n"
        r"  C:\Users\34784\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
        " tools\render_map.py <in.csv> <out.png>"
    )

SEA_DEFAULT = 165
MIN_Y_DEFAULT = -512
TOP_Y_DEFAULT = 1535


def colour(height: int, sea: int, lo: int, hi: int) -> tuple[int, int, int]:
    if height < sea:
        d = (height - lo) / max(1, sea - lo)
        d = max(0.0, min(1.0, d))
        return int(10 + 30 * d), int(30 + 90 * d), int(90 + 110 * d)

    land = (height - sea) / max(1, hi - sea)
    land = max(0.0, min(1.0, land))
    if land < 0.12:
        return 60, 120, 60
    if land < 0.25:
        return 110, 130, 70
    if land < 0.40:
        return 150, 130, 90
    if land < 0.55:
        return 128, 116, 100
    v = int(160 + 95 * min(1.0, (land - 0.55) / 0.45))
    return v, v, v


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    src = pathlib.Path(sys.argv[1])
    dst = pathlib.Path(sys.argv[2])
    sea = int(sys.argv[3]) if len(sys.argv) > 3 else SEA_DEFAULT
    lo = int(sys.argv[4]) if len(sys.argv) > 4 else MIN_Y_DEFAULT
    hi = int(sys.argv[5]) if len(sys.argv) > 5 else TOP_Y_DEFAULT

    pts: dict[tuple[int, int], int] = {}
    with src.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            pts[(int(row["x"]), int(row["z"]))] = int(row["surface"])

    xs = sorted({x for x, _ in pts})
    zs = sorted({z for _, z in pts})
    xi = {v: i for i, v in enumerate(xs)}
    zi = {v: i for i, v in enumerate(zs)}
    print(f"grid {len(xs)} x {len(zs)} = {len(pts)} columns, "
          f"x {xs[0]}..{xs[-1]}, z {zs[0]}..{zs[-1]}")

    scale = max(1, 900 // max(len(xs), len(zs)))
    img = Image.new("RGB", (len(xs) * scale, len(zs) * scale))
    px = img.load()
    for (x, z), h in pts.items():
        rgb = colour(h, sea, lo, hi)
        i, j = xi[x], zi[z]
        for dy in range(scale):
            for dx in range(scale):
                px[i * scale + dx, j * scale + dy] = rgb
    img.save(dst)
    print(f"saved {dst} {img.size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
