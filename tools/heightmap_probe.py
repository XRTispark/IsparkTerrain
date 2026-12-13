"""Offline probe for the custom heightmap generator.

Parses the *real* dimension/generator JSON through Minecraft's codec (so a typo
in a settings field fails here, not at world load), then samples the generator's
column model on a grid. This is much faster than booting a server and is the
main loop for tuning continents/landform/rivers.

Usage:
    python tools/heightmap_probe.py --grid 96 --spacing 128 --seed 12345 \
        --origin -6144 --csv build/heightmap.csv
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

        int grid = Integer.parseInt(args[2]);
        int spacing = Integer.parseInt(args[3]);
        int originX = Integer.parseInt(args[4]);
        int originZ = Integer.parseInt(args[5]);
        System.out.println("x,z,height,uncarved,river,continent,temperature");
        for (int i = 0; i < grid; i++) {
            for (int j = 0; j < grid; j++) {
                int x = originX + i * spacing;
                int z = originZ + j * spacing;
                HeightmapChunkGenerator.ColumnInfo c = heightmap.columnInfo(x, z);
                System.out.printf("%d,%d,%.3f,%.3f,%.5f,%.5f,%.5f%n",
                        x, z, c.height(), c.uncarved(), c.riverMask(),
                        c.continentalness(), c.temperature());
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
         str(origin_x), str(origin_z)],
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

    def pct(p: float) -> float:
        return heights[min(len(heights) - 1, int(len(heights) * p))]

    print(f"columns={len(rows)} land={land:.1%} "
          f"p50={pct(0.50):.1f} p90={pct(0.90):.1f} p99={pct(0.99):.1f} "
          f"min={heights[0]:.1f} max={heights[-1]:.1f}")
    print(f"river cells (mask>0.35)={sum(1 for r in rivers if r > 0.35) / len(rivers):.2%} "
          f"mask>0.5={sum(1 for r in rivers if r > 0.5) / len(rivers):.2%} "
          f"median={statistics.median(rivers):.4f}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
