"""Check that every rough-cut cut lands on a detected beat.

    python tools/promo/check_edl.py promo/edit/edl.json promo/music/beats.json
"""

from __future__ import annotations

import json
import pathlib
import sys


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    root = pathlib.Path(__file__).resolve().parents[2]
    edl = json.loads((root / sys.argv[1]).read_text())
    beats = json.loads((root / sys.argv[2]).read_text())
    beat_times = [b for b in beats["beats"] if b >= edl["audio_start"]]

    cut_times = []
    time = edl["cards"]["title"]
    for segment in edl["segments"]:
        cut_times.append(time)
        time += segment["duration"]

    worst = 0.0
    for cut in cut_times:
        audio_time = edl["audio_start"] + cut
        nearest = min(beat_times, key=lambda b: abs(b - audio_time)) if beat_times else audio_time
        delta = abs(nearest - audio_time)
        worst = max(worst, delta)
        marker = "ok" if delta <= 0.04 else "MISS"
        print(f"cut {cut:7.2f}s -> beat {nearest:7.2f}s delta {delta * 1000:6.1f} ms {marker}")

    print(f"worst offset {worst * 1000:.1f} ms")
    return 0 if worst <= 0.04 else 1


if __name__ == "__main__":
    raise SystemExit(main())
