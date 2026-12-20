"""Offline probe for the custom heightmap generator.

Parses the *real* dimension/generator JSON through Minecraft's codec (so a typo
in a settings field fails here, not at world load), then samples the generator's
column model on a grid. This is much faster than booting a server and is the
main loop for tuning continents/landform/rivers.

Usage:
    python tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
        --origin -6144 --csv build/heightmap.csv
    python tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
        --slope --csv build/heightmap-slope.csv
"""

from __future__ import annotations

import argparse
import csv
import pathlib
import statistics
import subprocess
import sys
import tempfile

import _javaenv

JAVA = _javaenv.java()
ROOT = pathlib.Path(__file__).resolve().parent.parent

SRC = r"""
import com.google.gson.*;
import com.mojang.serialization.*;
import java.nio.file.*;
import com.isspark.terrain.worldgen.heightmap.*;

public class HeightmapProbe {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        JsonObject dimension = JsonParser.parseString(Files.readString(Paths.get(args[0])))
                .getAsJsonObject();
        JsonObject settingsJson = dimension.getAsJsonObject("generator").getAsJsonObject("settings");
        HeightmapSettings settings = HeightmapSettings.CODEC
                .parse(JsonOps.INSTANCE, settingsJson).getOrThrow();
        HeightmapChunkGenerator heightmap = new HeightmapChunkGenerator(settings, null);

        java.lang.reflect.Field seedField = HeightmapChunkGenerator.class.getDeclaredField("worldSeed");
        seedField.setAccessible(true);
        seedField.setLong(heightmap, Long.parseLong(args[1]));
        java.lang.reflect.Method snowMethod = HeightmapChunkGenerator.class
                .getDeclaredMethod("snowThickness", HeightmapSettings.Surface.class, int.class);
        snowMethod.setAccessible(true);

        int grid = Integer.parseInt(args[2]);
        int spacing = Integer.parseInt(args[3]);
        int originX = Integer.parseInt(args[4]);
        int originZ = Integer.parseInt(args[5]);
        boolean withSlope = args.length > 6 && "1".equals(args[6]);
        System.out.println("x,z,height,uncarved,river,continent,temperature,"
                + "land,mountain,mountain_mask,shelf,slope,raw_continent,snow_thickness");
        for (int i = 0; i < grid; i++) {
            for (int j = 0; j < grid; j++) {
                int x = originX + i * spacing;
                int z = originZ + j * spacing;
                HeightmapChunkGenerator.ColumnInfo c = heightmap.columnInfo(x, z);
                double slope = 0.0;
                if (withSlope) {
                    double h = c.height();
                    slope = Math.max(Math.abs(heightmap.columnInfo(x + 4, z).height() - h),
                            Math.abs(heightmap.columnInfo(x, z + 4).height() - h)) / 4.0;
                }
                int snow = (int) snowMethod.invoke(null, settings.surface(),
                        (int) Math.floor(c.height()));
                System.out.printf("%d,%d,%.3f,%.3f,%.5f,%.5f,%.5f,%.5f,%.3f,%.5f,%.5f,%.3f,%.5f,%d%n",
                        x, z, c.height(), c.uncarved(), c.riverMask(),
                        c.continentalness(), c.temperature(),
                        c.land(), c.mountain(), c.mountainMask(), c.shelf(), slope,
                        c.rawContinent(), snow);
            }
        }
    }
}
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dimension", default="src/main/resources/data/minecraft/dimension/overworld.json")
    parser.add_argument("--seed", type=int, default=12345)
    parser.add_argument("--grid", type=int, default=96)
    parser.add_argument("--spacing", type=int, default=128)
    parser.add_argument("--origin", type=int, default=-6144)
    parser.add_argument("--origin-x", type=int)
    parser.add_argument("--origin-z", type=int)
    parser.add_argument("--csv", default="build/heightmap.csv")
    parser.add_argument("--slope", action="store_true",
                        help="also sample a 4-block local slope and report slope/mask statistics")
    args = parser.parse_args()

    cp_file = ROOT / "build" / "probe-cp.txt"
    if not cp_file.exists():
        print("missing build/probe-cp.txt; run: sh gradlew printProbeClasspath", file=sys.stderr)
        return 2
    cp = cp_file.read_text(encoding="utf-8").strip()
    if not cp:
        print("empty build/probe-cp.txt", file=sys.stderr)
        return 2

    work = pathlib.Path(tempfile.mkdtemp(prefix="hm-probe-", dir=_javaenv.scratch_dir()))
    java_file = work / "HeightmapProbe.java"
    java_file.write_text(SRC, encoding="utf-8")
    origin_x = args.origin if args.origin_x is None else args.origin_x
    origin_z = args.origin if args.origin_z is None else args.origin_z

    proc = subprocess.run(
        [JAVA, "-cp", cp, str(java_file),
         str(ROOT / args.dimension), str(args.seed), str(args.grid), str(args.spacing),
         str(origin_x), str(origin_z), "1" if args.slope else "0"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout[-4000:], file=sys.stderr)
        print(proc.stderr[-4000:], file=sys.stderr)
        return proc.returncode

    lines = proc.stdout.splitlines()
    header_index = None
    for i, line in enumerate(lines):
        marker = line.find("x,z,height,uncarved,river,continent,temperature")
        if marker >= 0:
            lines[i] = line[marker:]
            header_index = i
            break
    if header_index is None:
        print(proc.stdout[-4000:], file=sys.stderr)
        print("probe produced no header", file=sys.stderr)
        return 1
    rows = list(csv.DictReader(lines[header_index:]))
    if not rows:
        print(proc.stdout[-4000:], file=sys.stderr)
        print("probe produced no rows", file=sys.stderr)
        return 1
    out = ROOT / args.csv
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    heights = sorted(float(row["height"]) for row in rows)
    rivers = [float(row["river"]) for row in rows]
    land = sum(1 for h in heights if h >= 165) / len(heights)

    def pct(p: float, values: list[float] | None = None) -> float:
        values = heights if values is None else values
        return values[min(len(values) - 1, int(len(values) * p))]

    print(f"columns={len(rows)} land={land:.1%} "
          f"p50={pct(0.50):.1f} p90={pct(0.90):.1f} p99={pct(0.99):.1f} "
          f"min={heights[0]:.1f} max={heights[-1]:.1f}")
    print(f"river cells (mask>0.35)={sum(1 for r in rivers if r > 0.35) / len(rivers):.2%} "
          f"mask>0.5={sum(1 for r in rivers if r > 0.5) / len(rivers):.2%} "
          f"median={statistics.median(rivers):.4f}")

    if "mountain_mask" in rows[0]:
        land_vals = [float(r["land"]) for r in rows]
        masks = [float(r["mountain_mask"]) for r in rows]
        shelves = [float(r["shelf"]) for r in rows]
        sea = 165
        coast_mountain = sum(
            1 for r in rows
            if float(r["uncarved"]) < sea + 60 and float(r["mountain_mask"]) > 0.05)
        min_cont = [float(r["raw_continent"]) for r in rows if float(r["mountain_mask"]) > 0.05]
        print(f"masks: land>0.5={sum(1 for v in land_vals if v > 0.5) / len(land_vals):.1%} "
              f"mountain>0.1={sum(1 for v in masks if v > 0.1) / len(masks):.1%} "
              f"shelf>0.5={sum(1 for v in shelves if v > 0.5) / len(shelves):.1%}")
        print(f"coast: mountain_mask>0.05 below sea+60={coast_mountain / len(rows):.2%} "
              f"min_continent={min(min_cont) if min_cont else float('nan'):.3f}")

    if "slope" in rows[0]:
        slopes = sorted(float(r["slope"]) for r in rows)
        steep = sum(1 for s in slopes if s > 2.0) / len(slopes)
        print(f"slope: p50={pct(0.50, slopes):.2f} p90={pct(0.90, slopes):.2f} "
              f"p99={pct(0.99, slopes):.2f} steep(>2)={steep:.1%}")

    if "snow_thickness" in rows[0]:
        snows = [int(r["snow_thickness"]) for r in rows]
        high_snow = [s for r in rows for s in [int(r["snow_thickness"])]
                     if float(r["height"]) > 620]
        print(f"snow: thickness>1={sum(1 for s in snows if s > 1) / len(snows):.2%} "
              f"max={max(snows)} high_columns_max={max(high_snow) if high_snow else 0}")

    if "river" in rows[0]:
        high_river = [r for r in rows
                      if float(r["uncarved"]) > 620 and float(r["river"]) > 0.35]
        print(f"river: mask>0.35 above y620={len(high_river) / len(rows):.2%}")

    if "height" in rows[0]:
        # Local maxima on the sample grid (meaningful for dense grids, spacing <= 32).
        step = args.spacing
        hmap = {(int(r["x"]), int(r["z"])): float(r["height"]) for r in rows}
        peaks = 0
        for (x, z), h in hmap.items():
            if h < 500:
                continue
            neighbors = [hmap.get((x + dx * step, z + dz * step)) for dx, dz in
                         ((1, 0), (-1, 0), (0, 1), (0, -1))]
            if all(n is not None and h > n for n in neighbors):
                peaks += 1
        print(f"peaks: local maxima>500={peaks}")

    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
