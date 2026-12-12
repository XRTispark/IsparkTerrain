"""Terrain height probe.

Loads a noise-settings set through Minecraft's own codecs and samples the real
final-density field over a grid of columns, reporting the surface-height
distribution. This is the only trustworthy way to tell whether a terrain edit
actually raised the mountains -- containers can be widened without the terrain
following.

Because the probe runs offline against vanilla's registry, density-function
references such as "minecraft:overworld/depth" resolve to *vanilla* data, not to
this mod's overrides. Always feed it output from tools/expand_density.py, or the
measurements silently describe vanilla.

Classpath: build/probe-cp.txt (written by `gradlew printProbeClasspath`).

Usage:
    python tools/terrain_probe.py --settings build/expanded.json --min-y -128 --height 640
"""

from __future__ import annotations

import argparse
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import _javaenv

# JDK resolution lives in tools/_javaenv.py (ISSPARK_JAVA -> in-repo toolchain ->
# %APPDATA% runtime -> JAVA_HOME -> PATH), so this probe runs unchanged on
# Windows and on the Linux CI image.
JAVA = _javaenv.java()

SRC = r"""
import com.mojang.serialization.*;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.world.level.levelgen.*;

public class TerrainProbe {
    private static double density(DensityFunction fd, int x, int y, int z) {
        return fd.compute(new DensityFunction.FunctionContext() {
            public int blockX() { return x; }
            public int blockY() { return y; }
            public int blockZ() { return z; }
        });
    }

    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        Path settingsPath = Paths.get(args[0]);
        int minY = Integer.parseInt(args[1]);
        int height = Integer.parseInt(args[2]);
        Path out = Paths.get(args[3]);
        int grid = Integer.parseInt(args[4]);
        int spacing = Integer.parseInt(args[5]);
        int originX = args.length > 6 ? Integer.parseInt(args[6]) : 0;
        int originZ = args.length > 7 ? Integer.parseInt(args[7]) : 0;
        // Density threshold for "solid". 0.0 reports the topmost positive cell, which in this
        // world is often a floating crust (54% of columns are multi-layer); 0.02 skips those
        // and lands ~7 blocks below the true ground.
        double threshold = args.length > 8 ? Double.parseDouble(args[8]) : 0.0;
        // Minimum thickness of the run that counts as ground. 0 keeps the legacy
        // "topmost solid cell" reading; 8 skips floating crusts (a carved horizontal
        // band leaves a thin lid over air) and reports the lid separately, so the
        // two numbers in one CSV tell shell depth without a second probe run.
        int minSolid = args.length > 9 ? Integer.parseInt(args[9]) : 0;
        // Gap-aware shell probe (G13/G12 under the redefined metric): record the
        // thickness of the top solid run, the air gap under it, and the top of the
        // next run. A floating shell is a thin top run separated from the main body
        // by a real gap; the legacy --min-solid reading cannot tell the difference
        // between that and a one-block pocket right under the grass.
        boolean floating = args.length > 10 && Integer.parseInt(args[10]) != 0;

        JsonObject root;
        try (Reader r = Files.newBufferedReader(settingsPath, StandardCharsets.UTF_8)) {
            root = JsonParser.parseReader(r).getAsJsonObject();
        }

        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();

        NoiseGeneratorSettings settings;
        try {
            DynamicOps<JsonElement> ops =
                net.minecraft.resources.RegistryOps.<JsonElement>create(JsonOps.INSTANCE, lookup);
            settings = NoiseGeneratorSettings.DIRECT_CODEC.parse(ops, root)
                .getOrThrow(msg -> new IllegalStateException(String.valueOf(msg)));
        } catch (Exception e) {
            String m = String.valueOf(e.getMessage());
            System.out.println("DECODE_ERROR " + (m.length() > 2000 ? m.substring(0, 2000) : m));
            System.exit(2);
            return;
        }

        System.out.println("decoded OK  minY=" + settings.noiseSettings().minY()
            + " height=" + settings.noiseSettings().height()
            + " top=" + (settings.noiseSettings().minY() + settings.noiseSettings().height() - 1)
            + " sea=" + settings.seaLevel());

        RandomState rs = RandomState.create(
            settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        DensityFunction fd = rs.router().finalDensity();

        StringBuilder sb = new StringBuilder("x,z,surface");
        if (minSolid > 0) sb.append(",surface_min_solid");
        if (floating) sb.append(",top_thick,gap,next_top,next_thick");
        sb.append('\n');
        long t0 = System.currentTimeMillis();
        for (int gz = 0; gz < grid; gz++) {
            for (int gx = 0; gx < grid; gx++) {
                int x = originX + gx * spacing, z = originZ + gz * spacing;
                int surface = minY - 1;
                int surfaceMs = minY - 1;
                int run = 0, runTop = -1;
                if (floating) {
                    int y = minY + height - 1;
                    while (y >= minY && density(fd, x, y, z) <= threshold) y--;
                    surface = y;
                    int topThick = 0, gap = 0, nextTop = -1, nextThick = 0;
                    if (y >= minY) {
                        while (y >= minY && topThick < 64) {
                            if (density(fd, x, y, z) <= threshold) break;
                            topThick++;
                            y--;
                        }
                        while (y >= minY && gap < 16) {
                            if (density(fd, x, y, z) > threshold) break;
                            gap++;
                            y--;
                        }
                        if (y >= minY && density(fd, x, y, z) > threshold) {
                            nextTop = y;
                            while (y >= minY && nextThick < 8) {
                                if (density(fd, x, y, z) <= threshold) break;
                                nextThick++;
                                y--;
                            }
                        }
                    }
                    sb.append(x).append(',').append(z).append(',').append(surface)
                      .append(',').append(topThick).append(',').append(gap)
                      .append(',').append(nextTop).append(',').append(nextThick);
                    sb.append('\n');
                    continue;
                }
                for (int y = minY + height - 1; y >= minY; y--) {
                    final int bx = x, by = y, bz = z;
                    double d = fd.compute(new DensityFunction.FunctionContext() {
                        public int blockX() { return bx; }
                        public int blockY() { return by; }
                        public int blockZ() { return bz; }
                    });
                    if (d <= threshold) { run = 0; continue; }
                    if (run == 0) {
                        runTop = y;
                        if (surface == minY - 1) surface = y;
                    }
                    run++;
                    if (minSolid > 0 && run >= minSolid && surfaceMs == minY - 1) {
                        surfaceMs = runTop;
                        break;  // both readings settled; nothing below can change them
                    }
                    if (minSolid == 0) break;
                }
                sb.append(x).append(',').append(z).append(',').append(surface);
                if (minSolid > 0) sb.append(',').append(surfaceMs);
                sb.append('\n');
            }
        }
        Files.writeString(out, sb.toString());
        System.out.println("PROBE_TIME_MS " + (System.currentTimeMillis() - t0)
            + " columns=" + (grid * grid));
    }
}
"""


def percentile(sorted_vals, q):
    if not sorted_vals:
        return float("nan")
    k = (len(sorted_vals) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(sorted_vals) - 1)
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", required=True, help="noise settings json (expanded)")
    ap.add_argument("--min-y", type=int, default=-128)
    ap.add_argument("--height", type=int, default=640)
    ap.add_argument("--grid", type=int, default=24, help="grid is grid x grid columns")
    ap.add_argument("--spacing", type=int, default=64, help="blocks between columns")
    ap.add_argument("--quiet", action="store_true", help="summary only")
    ap.add_argument("--csv-out", default=None,
                    help="also copy the sampled surface grid here (x,z,height)")
    ap.add_argument("--origin-x", type=int, default=0,
                    help="world X of the first sampled column (default 0)")
    ap.add_argument("--origin-z", type=int, default=0,
                    help="world Z of the first sampled column (default 0)")
    ap.add_argument("--threshold", type=float, default=0.0,
                    help="density above which a cell counts as solid (0 = topmost positive cell, "
                         "0.02 skips floating crusts)")
    ap.add_argument("--min-solid", type=int, default=0,
                    help="thickness a solid run must reach to count as ground; 0 = legacy "
                         "topmost-solid reading, 8 skips floating crusts and adds a "
                         "surface_min_solid column (shell depth, G12/G13)")
    ap.add_argument("--floating", action="store_true",
                    help="record top-run thickness / air gap / next run, so a real "
                         "floating shell (gap >= 8) can be told apart from a 1-block "
                         "pocket right under the grass; prints gap-aware G13/G12")
    args = ap.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    cp_file = root / "build" / "probe-cp.txt"
    if not cp_file.exists():
        print(f"missing {cp_file}; run: ./gradlew printProbeClasspath", file=sys.stderr)
        return 2
    cp = cp_file.read_text(encoding="utf-8").strip()

    work = pathlib.Path(tempfile.mkdtemp(prefix="probe-", dir=_javaenv.scratch_dir()))
    java_file = work / "TerrainProbe.java"
    java_file.write_text(SRC, encoding="utf-8")
    out_csv = work / "surface.csv"

    cmd = [
        JAVA, "-cp", cp, str(java_file),
        str(pathlib.Path(args.settings).resolve()),
        str(args.min_y), str(args.height), str(out_csv),
        str(args.grid), str(args.spacing),
        str(args.origin_x), str(args.origin_z), str(args.threshold), str(args.min_solid),
        "1" if args.floating else "0",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    print(proc.stdout.encode("utf-8", "replace").decode("utf-8", "replace").strip())
    if proc.stderr.strip():
        print("STDERR:", proc.stderr[:3000].encode("ascii", "replace").decode("ascii"))
    if proc.returncode != 0 or not out_csv.exists():
        return proc.returncode or 1

    if args.csv_out:
        dest = pathlib.Path(args.csv_out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(out_csv, dest)

    rows = []
    shells: list[int] = []          # surface - surface_min_solid, per column
    float_rows: list[tuple[int, int, int, int, int, int]] = []  # x,z,surface,thick,gap,next_thick
    for line in out_csv.read_text(encoding="utf-8").splitlines()[1:]:
        if not line.strip():
            continue
        parts = line.split(",")
        x, z, s = parts[:3]
        rows.append((int(x), int(z), int(s)))
        if args.floating:
            tt, g, nt, nth = (int(v) for v in parts[-4:])
            float_rows.append((int(x), int(z), int(s), tt, g, nth))
        if args.min_solid > 0:
            top = int(s)
            ground = int(parts[3])
            if ground > args.min_y - 1 and top > ground:
                shells.append(top - ground)

    surfaces = sorted(r[2] for r in rows)
    # Everything below works from `rows`; the scratch compile dir can go.
    shutil.rmtree(work, ignore_errors=True)
    lo, hi = args.min_y, args.min_y + args.height - 1
    real = [s for s in surfaces if s > lo]  # drop "no terrain" columns

    print()
    print(f"columns sampled : {len(surfaces)}  (grid {args.grid}x{args.grid}, spacing {args.spacing})")
    print(f"container       : {lo} .. {hi}")
    print(f"no terrain      : {len(surfaces) - len(real)}")
    if real:
        print(f"surface min     : {min(real)}")
        print(f"surface p50     : {percentile(real, 0.50):.0f}")
        print(f"surface p90     : {percentile(real, 0.90):.0f}")
        print(f"surface p99     : {percentile(real, 0.99):.0f}")
        print(f"surface max     : {max(real)}")
        span = hi - lo
        print(f"ceiling used    : {(max(real) - lo) / span * 100:.1f}% of container height")

        if args.min_solid > 0:
            print(f"floating lid    : {len(shells)} columns ({len(shells)/max(1,len(real))*100:.2f}%) "
                  f"with surface {args.min_solid}+ blocks above the top thick run")
            if shells:
                shells.sort()
                print(f"  lid thickness : p50 {percentile(shells, 0.50):.0f}  "
                      f"p90 {percentile(shells, 0.90):.0f}  max {max(shells)}")

        if args.floating:
            sea = json.loads(pathlib.Path(args.settings).read_text(encoding="utf-8")) \
                .get("sea_level", 63)
            # The clean pass only touches shells whose whole run sits above water.
            above = [r for r in float_rows if r[2] > args.min_y - 1 and r[2] - r[3] + 1 > sea]

            def rate(pred, pool):
                c = sum(1 for r in pool if pred(r))
                return c, c / max(1, len(pool)) * 100

            is_g13 = lambda r: r[3] < 64 and r[4] >= 8 and r[5] > 0
            is_g13_thin8 = lambda r: r[3] < 8 and r[4] >= 8 and r[5] > 0
            is_g12 = lambda r: r[3] < 8 and r[3] + r[4] >= 8 and r[5] > 0
            print()
            print(f"gap-aware shells (sea level {sea}; 'above' = whole top run above water, "
                  f"{len(above)} columns):")
            for name, pred in (("G13 top<64 gap>=8   ", is_g13),
                               ("G13 top<8  gap>=8   ", is_g13_thin8),
                               ("G12 depth-to-next>=8", is_g12)):
                ca, pa = rate(pred, above)
                call, pall = rate(pred, float_rows)
                print(f"  {name}: above {ca:5}/{len(above)} = {pa:5.2f}%   "
                      f"all {call:5}/{len(float_rows)} = {pall:5.2f}%")

        # Headroom / plateau check. The final_density router fades its output to
        # zero near the ceiling, so any peak that gets too close is chopped by
        # that fade and turns into a flat table top instead of a ridge. A healthy
        # mountain preset keeps its summits well under the fade's foot and only a
        # handful of columns in the top few dozen blocks.
        top_gap = hi - max(real)
        near_top = sum(1 for s in real if s >= hi - 32)
        print(f"headroom        : {top_gap} blocks below container top")
        print(f"columns in top 32 blocks: {near_top} ({near_top/len(real)*100:.2f}%)")

        # Slope: how steep the terrain actually is, in blocks of rise per block
        # of run. This is the number that separates plausible mountains from a
        # vertically-stretched wall, which the height maximum alone cannot show.
        import math
        slopes = []
        for dz in range(args.grid):
            for dx in range(args.grid - 1):
                a = rows[dz * args.grid + dx][2]
                b = rows[dz * args.grid + dx + 1][2]
                slopes.append(abs(b - a) / args.spacing)
            if dz < args.grid - 1:
                for dx in range(args.grid):
                    a = rows[dz * args.grid + dx][2]
                    b = rows[(dz + 1) * args.grid + dx][2]
                    slopes.append(abs(b - a) / args.spacing)
        slopes.sort()
        print()
        print("slope (rise/run, sampled at %d-block spacing):" % args.spacing)
        print(f"  p50  {percentile(slopes, 0.50):.3f}   p90  {percentile(slopes, 0.90):.3f}"
              f"   p99  {percentile(slopes, 0.99):.3f}   max {max(slopes):.3f}")
        steep = sum(1 for s in slopes if s > 1.0)
        print(f"  columns steeper than 45 deg: {steep}/{len(slopes)} = {steep/len(slopes)*100:.1f}%")

        print()
        bands = 10
        counts = [0] * bands
        for s in real:
            idx = min(bands - 1, int((s - lo) / span * bands))
            counts[idx] += 1
        print("vertical distribution (10 bands, low -> high):")
        for i, c in enumerate(counts):
            a = lo + span * i / bands
            b = lo + span * (i + 1) / bands
            bar = "#" * int(round(c / max(counts) * 40)) if max(counts) else ""
            print(f"  {a:6.0f}..{b:6.0f} {c:5d} {bar}")

    if not args.quiet:
        print()
        print("sample rows:")
        for r in rows[:12]:
            print(f"  x={r[0]:6d} z={r[1]:6d} surface={r[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
