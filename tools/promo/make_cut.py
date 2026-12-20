"""Build the 45-60 s rough cut from the captured clips.

Hard cuts on the detected beat grid (minimal style), two restrained text cards,
BGM from the local Youth FLAC. Writes both the mp4 and promo/edit/edl.json.

    python tools/promo/make_cut.py --beats promo/music/beats.json \
        --audio "C:\\Users\\34784\\Downloads\\YOUTH - Troye Sivan.flac"

If a clip is missing the script drops it from the edit instead of failing, so a
half-finished shoot can still produce a preview.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys

# Order matters: it is the narrative of the cut.
CLIPS = [
    "01-hero-sunrise",
    "05-ridge-traverse",
    "06-cliff-profile",
    "09-waterfall",
    "12-lake-basin",
    "13-plateau-steps",
    "16-sunset-ridge",
    "17-night-stars",
]

FONT = r"C:\Windows\Fonts\msyh.ttc"


def probe_duration(ffprobe: str, path: pathlib.Path) -> float:
    cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration",
           "-of", "default=nw=1:nk=1", str(path)]
    out = subprocess.run(cmd, check=True, stdout=subprocess.PIPE).stdout.decode().strip()
    return float(out)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--clips-dir", default="promo/clips/16x9")
    parser.add_argument("--beats", default="promo/music/beats.json")
    parser.add_argument("--audio", default=r"C:\Users\34784\Downloads\YOUTH - Troye Sivan.flac")
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--out", default="promo/IsparkTerrain-rough-cut-1080p60.mp4")
    parser.add_argument("--edl", default="promo/edit/edl.json")
    parser.add_argument("--target-seconds", type=float, default=50.0)
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parents[2]
    clips_dir = root / args.clips_dir
    beats = json.loads((root / args.beats).read_text())
    interval = float(beats["beat_interval"])
    start = float(beats["suggested_start"])
    beats_list = [b for b in beats["beats"] if b >= start]

    available = []
    for clip_id in CLIPS:
        path = clips_dir / f"{clip_id}.mp4"
        if path.exists():
            available.append((clip_id, path, probe_duration(args.ffprobe, path)))
    if not available:
        print("no clips found", file=sys.stderr)
        return 1

    per_clip = args.target_seconds / len(available)
    beats_per_clip = max(1, round(per_clip / interval))
    segment = beats_per_clip * interval

    segments = []
    timeline = 0.0
    for index, (clip_id, path, duration) in enumerate(available):
        length = min(segment, duration - 0.2)
        source_in = max(0.0, duration / 2.0 - length / 2.0)
        segments.append({
            "id": clip_id,
            "path": str(path),
            "in": round(source_in, 3),
            "out": round(source_in + length, 3),
            "duration": round(length, 3),
            "timeline_start": round(timeline, 3),
            "beat": index * beats_per_clip,
        })
        timeline += length

    title = 2.5
    end_card = 2.5
    total = title + timeline + end_card
    audio_start = start

    filters = []
    inputs = []
    inputs += ["-f", "lavfi", "-t", f"{title}", "-i", "color=c=black:s=1920x1080:r=60"]
    font = FONT if pathlib.Path(FONT).exists() else ""
    if font:
        filters.append(
            f"[0:v]drawtext=fontfile='{font.replace(':', '\\:')}':text='IsparkTerrain':"
            "fontcolor=0xEEE9DB:fontsize=96:x=(w-text_w)/2:y=(h-text_h)/2,"
            "fade=t=in:st=0:d=0.6,fade=t=out:st=%0.2f:d=0.6,setsar=1[v0]"
            % (title - 0.6)
        )
    else:
        filters.append(f"[0:v]setsar=1[v0]")

    for index, segment in enumerate(segments):
        inputs += ["-ss", f"{segment['in']}", "-t", f"{segment['duration']}", "-i", segment["path"]]
        filters.append(f"[{index + 1}:v]fps=60,scale=1920:1080,setsar=1[v{index + 1}]")

    card_index = len(segments) + 1
    inputs += ["-f", "lavfi", "-t", f"{end_card}", "-i", "color=c=black:s=1920x1080:r=60"]
    if font:
        filters.append(
            f"[{card_index}:v]drawtext=fontfile='{font.replace(':', '\\:')}':"
            "text='Y=1536  ·  2048 blocks':fontcolor=0xEEE9DB:fontsize=64:"
            "x=(w-text_w)/2:y=(h-text_h)/2,fade=t=in:st=0:d=0.5,setsar=1[v{0}]".format(card_index)
        )
    else:
        filters.append(f"[{card_index}:v]setsar=1[v{card_index}]")

    concat_inputs = "".join(f"[v{i}]" for i in range(card_index + 1))
    filters.append(f"{concat_inputs}concat=n={card_index + 1}:v=1:a=0[outv]")

    inputs += ["-ss", f"{audio_start}", "-t", f"{total}", "-i", str(pathlib.Path(args.audio))]
    filters.append(
        f"[{card_index + 1}:a]loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[aout]"
    )

    out = root / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [args.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs,
           "-filter_complex", ";".join(filters),
           "-map", "[outv]", "-map", "[aout]",
           "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out)]
    print("running ffmpeg...")
    subprocess.run(cmd, check=True)

    edl = {
        "audio": args.audio,
        "audio_start": round(audio_start, 3),
        "bpm": beats["bpm"],
        "beat_interval": interval,
        "total": round(total, 3),
        "segments": segments,
        "cards": {"title": title, "end": end_card},
        "font": font or None,
    }
    edl_path = root / args.edl
    edl_path.parent.mkdir(parents=True, exist_ok=True)
    edl_path.write_text(json.dumps(edl, indent=2) + "\n")
    print(f"wrote {out} ({total:.1f}s)")
    print(f"wrote {edl_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
