"""Stitch every captured clip of one pass into a single full-length film.

    python tools/promo/make_full.py
    python tools/promo/make_full.py --pass 9x16

The clips are all encoded with the same parameters, so the concat demuxer can
stream-copy them without re-encoding.  Output name carries the real duration:
``promo/IsparkTerrain-full-5m48s-1080p60.mp4``.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys


def probe_duration(ffprobe: str, path: pathlib.Path) -> float:
    out = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        check=True, stdout=subprocess.PIPE,
    ).stdout.decode().strip()
    return float(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pass", dest="pass_name", default="16x9")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parents[2]
    promo = root / "promo"
    shots = json.loads((promo / "shots.json").read_text())["shots"]
    clips_dir = promo / "clips" / args.pass_name

    clips = []
    total = 0.0
    for shot in shots:
        path = clips_dir / f"{shot['id']}.mp4"
        if path.exists() and path.stat().st_size > 1000:
            clips.append(path)
            total += probe_duration(args.ffprobe, path)
    if not clips:
        print("no clips found", file=sys.stderr)
        return 1

    suffix = "1080p60" if args.pass_name == "16x9" else "vertical-1080p60"
    minutes = int(total // 60)
    seconds = int(round(total - minutes * 60))
    if seconds == 60:
        minutes += 1
        seconds = 0
    out = root / (args.out or f"promo/IsparkTerrain-full-{minutes}m{seconds:02d}s-{suffix}.mp4")
    out.parent.mkdir(parents=True, exist_ok=True)
    listing = promo / "edit" / f"concat-{args.pass_name}.txt"
    listing.parent.mkdir(parents=True, exist_ok=True)
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in clips))

    cmd = [args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
           "-f", "concat", "-safe", "0", "-i", str(listing),
           "-c", "copy", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)
    real = probe_duration(args.ffprobe, out)
    print(f"wrote {out} clips={len(clips)} duration={real:.1f}s ({int(real // 60)}m{real % 60:.0f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
