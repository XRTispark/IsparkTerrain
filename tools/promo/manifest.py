"""Collect every captured asset into promo/manifest.json and assert its spec.

    python tools/promo/manifest.py
"""

from __future__ import annotations

import json
import pathlib
import subprocess
import sys

EXPECTED = {
    "16x9": (1920, 1080, 60),
    "9x16": (1080, 1920, 60),
    "still16x9": (3840, 2160, None),
    "still9x16": (2160, 3840, None),
}


def ffprobe(ffprobe_bin: str, path: pathlib.Path) -> dict:
    cmd = [ffprobe_bin, "-v", "error", "-select_streams", "v:0",
           "-show_entries", "stream=width,height,r_frame_rate",
           "-show_entries", "format=duration,size", "-of", "json", str(path)]
    return json.loads(subprocess.run(cmd, check=True, stdout=subprocess.PIPE).stdout)


def main() -> int:
    root = pathlib.Path(__file__).resolve().parents[2]
    ffprobe_bin = sys.argv[1] if len(sys.argv) > 1 else "ffprobe"
    promo = root / "promo"
    entries = []
    problems = []

    for path in sorted((promo / "clips").rglob("*.mp4")):
        payload = ffprobe(ffprobe_bin, path)
        stream = payload["streams"][0]
        num, den = stream["r_frame_rate"].split("/")
        fps = round(float(num) / float(den), 2)
        entry = {
            "kind": "clip",
            "pass": path.parent.name,
            "id": path.stem,
            "file": str(path.relative_to(root)),
            "width": stream["width"],
            "height": stream["height"],
            "fps": fps,
            "duration": round(float(payload["format"]["duration"]), 2),
            "bytes": int(payload["format"]["size"]),
        }
        entries.append(entry)
        spec = EXPECTED.get(entry["pass"])
        if spec:
            width, height, rate = spec
            if (entry["width"], entry["height"]) != (width, height):
                problems.append(f"{entry['file']}: {entry['width']}x{entry['height']} != {width}x{height}")
            if rate and abs(entry["fps"] - rate) > 0.5:
                problems.append(f"{entry['file']}: {entry['fps']} fps != {rate}")

    from PIL import Image

    for path in sorted((promo / "stills").rglob("*.png")):
        with Image.open(path) as image:
            width, height = image.size
        entry = {
            "kind": "still",
            "pass": path.parent.name,
            "id": path.stem,
            "file": str(path.relative_to(root)),
            "width": width,
            "height": height,
            "bytes": path.stat().st_size,
        }
        entries.append(entry)
        spec = EXPECTED.get(entry["pass"])
        if spec and (width, height) != (spec[0], spec[1]):
            problems.append(f"{entry['file']}: {width}x{height} != {spec[0]}x{spec[1]}")

    cut = promo / "IsparkTerrain-rough-cut-1080p60.mp4"
    if cut.exists():
        payload = ffprobe(ffprobe_bin, cut)
        entries.append({
            "kind": "rough-cut",
            "id": "rough-cut",
            "file": str(cut.relative_to(root)),
            "width": payload["streams"][0]["width"],
            "height": payload["streams"][0]["height"],
            "duration": round(float(payload["format"]["duration"]), 2),
            "bytes": int(payload["format"]["size"]),
        })

    for full in sorted(promo.glob("IsparkTerrain-full-*.mp4")):
        payload = ffprobe(ffprobe_bin, full)
        entries.append({
            "kind": "full-cut",
            "id": full.stem,
            "file": str(full.relative_to(root)),
            "width": payload["streams"][0]["width"],
            "height": payload["streams"][0]["height"],
            "duration": round(float(payload["format"]["duration"]), 2),
            "bytes": int(payload["format"]["size"]),
        })

    manifest = {"root": str(promo.relative_to(root)), "assets": entries, "problems": problems}
    (promo / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"assets={len(entries)} problems={len(problems)}")
    for problem in problems:
        print("  ! " + problem)
    print(f"wrote {promo / 'manifest.json'}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
