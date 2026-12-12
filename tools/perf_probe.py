"""Time the offline generation pipeline so "it feels slow" becomes numbers.

Splits the 9216-column probe into its two stages (`expand_density` and the Java
`terrain_probe`) and reports wall time, per-column cost and the JVM's peak RSS.
Repeated runs are reported with a median, because the first run pays for page
cache misses.

Numbers land in a CSV so a before/after change (`size_horizontal`, cave noise,
aquifer settings) can be compared without trusting memory.

Usage:
    python tools/perf_probe.py                       # 9216 columns, 1 run
    python tools/perf_probe.py --repeat 3 --grid 24 --spacing 64
    python tools/perf_probe.py --variant carve --grid 24   # only river+terrain branch
"""

from __future__ import annotations

import argparse
import csv
import json
import pathlib
import resource
import statistics
import subprocess
import sys
import tempfile
import time

import _javaenv

PROJECT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = PROJECT / "tools"
SETTINGS = PROJECT / "src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json"


def peak_child_rss_mb() -> float:
    """Peak RSS of every child so far (KB on Linux, bytes on macOS)."""
    raw = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    if sys.platform == "darwin":
        raw /= 1024 * 1024
    else:
        raw /= 1024
    return raw


def timed(cmd: list[str]) -> tuple[float, subprocess.CompletedProcess]:
    start = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return time.perf_counter() - start, proc


def run_expand(out: pathlib.Path) -> float:
    secs, proc = timed([sys.executable, str(TOOLS / "expand_density.py"),
                        "--settings", str(SETTINGS), "--out", str(out)])
    if proc.returncode != 0:
        print(proc.stdout[-2000:], proc.stderr[-2000:], file=sys.stderr)
        raise SystemExit("expand_density failed")
    return secs


def run_probe(settings: pathlib.Path, args, csv_out: pathlib.Path) -> float:
    secs, proc = timed([sys.executable, str(TOOLS / "terrain_probe.py"),
                        "--settings", str(settings),
                        "--min-y", "-512", "--height", "2048",
                        "--grid", str(args.grid), "--spacing", str(args.spacing),
                        "--origin-x", str(args.origin_x), "--origin-z", str(args.origin_z),
                        "--quiet", "--csv-out", str(csv_out)])
    if proc.returncode != 0:
        print(proc.stdout[-2000:], proc.stderr[-2000:], file=sys.stderr)
        raise SystemExit("terrain_probe failed")
    return secs


def median(values: list[float]) -> float:
    return statistics.median(values) if values else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=96, help="grid x grid columns (default 96)")
    ap.add_argument("--spacing", type=int, default=128)
    ap.add_argument("--origin-x", type=int, default=-6144)
    ap.add_argument("--origin-z", type=int, default=-6144)
    ap.add_argument("--repeat", type=int, default=1, help="probe repetitions; CSV holds every run")
    ap.add_argument("--skip-expand", action="store_true",
                    help="reuse an already expanded settings file instead of re-running")
    ap.add_argument("--settings", default=None, help="expanded settings; implies --skip-expand")
    ap.add_argument("--variant", choices=("full", "carve", "noodle"), default="full",
                    help="probe only one branch of final_density=min(carve, noodle) to split "
                         "the per-column cost (default: full)")
    ap.add_argument("--csv", default="build/perf.csv")
    args = ap.parse_args()

    columns = args.grid * args.grid
    scratch = pathlib.Path(tempfile.mkdtemp(prefix="perf-", dir=_javaenv.scratch_dir()))
    expanded = pathlib.Path(args.settings) if args.settings else scratch / "expanded.json"
    if args.settings:
        args.skip_expand = True

    print(f"columns   : {columns}  (grid {args.grid}x{args.grid}, spacing {args.spacing})")
    print(f"settings  : {expanded if args.skip_expand else SETTINGS}")
    print(f"repeat    : {args.repeat}")
    print()

    rows: list[dict] = []
    expand_secs = 0.0
    if not args.skip_expand:
        expand_secs = run_expand(expanded)
        print(f"expand_density : {expand_secs:7.2f} s")
        rows.append({"run": 0, "stage": "expand", "seconds": round(expand_secs, 3),
                     "columns": 0, "ms_per_column": 0.0,
                     "peak_child_rss_mb": round(peak_child_rss_mb(), 1)})

    probe_times: list[float] = []
    if args.variant != "full":
        data = json.loads(expanded.read_text(encoding="utf-8"))
        final = data["noise_router"]["final_density"]
        if final.get("type") != "minecraft:min":
            raise SystemExit("--variant needs final_density of type minecraft:min")
        key = "argument1" if args.variant == "carve" else "argument2"
        data["noise_router"]["final_density"] = final[key]
        variant_path = scratch / f"variant_{args.variant}.json"
        variant_path.write_text(json.dumps(data), encoding="utf-8")
        expanded = variant_path
        print(f"variant   : {args.variant} (one branch of final_density)")
        print()
    for i in range(1, args.repeat + 1):
        csv_out = scratch / f"cols_{i}.csv"
        secs = run_probe(expanded, args, csv_out)
        probe_times.append(secs)
        peak = peak_child_rss_mb()
        print(f"terrain_probe {i}: {secs:7.2f} s   "
              f"{secs * 1000 / columns:6.1f} ms/column   peak child RSS {peak:.0f} MB")
        rows.append({"run": i, "stage": "probe", "seconds": round(secs, 3),
                     "columns": columns, "ms_per_column": round(secs * 1000 / columns, 2),
                     "peak_child_rss_mb": round(peak, 1)})

    out = PROJECT / args.csv
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print()
    print(f"total pipeline (expand + 1 probe) : {expand_secs + probe_times[0]:7.2f} s")
    print(f"probe median over {len(probe_times)} run(s)      : {median(probe_times):7.2f} s"
          f"  ({median(probe_times) * 1000 / columns:.1f} ms/column)")
    print(f"wrote {out.relative_to(PROJECT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
