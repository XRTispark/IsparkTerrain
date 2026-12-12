"""Dump the raw final-density profile of a single column.

Answers "what does the density function actually say at this x,z" so it can be
compared, block for block, against a decoded region column.

Also scans the `depth` noise router (the value biome multi_noise matches
against), which is how the underground biome bands are re-calibrated for a
taller container:

    python tools/density_column.py --settings build/expanded.json --depth-scan
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import _javaenv

# JDK resolution lives in tools/_javaenv.py: ISSPARK_JAVA -> in-repo toolchain ->
# %APPDATA% runtime -> JAVA_HOME -> PATH. It is platform-aware, so these probes
# run unchanged on Windows and on the Linux CI image.
JAVA = _javaenv.java()
JAVAC = _javaenv.javac()

SRC = r"""
import com.mojang.serialization.*;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.world.level.biome.*;
import net.minecraft.world.level.levelgen.*;

public class DensityColumn {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        JsonObject root;
        try (Reader r = Files.newBufferedReader(Paths.get(args[0]), StandardCharsets.UTF_8)) {
            root = JsonParser.parseReader(r).getAsJsonObject();
        }
        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        DynamicOps<JsonElement> ops =
            net.minecraft.resources.RegistryOps.<JsonElement>create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC.parse(ops, root)
            .getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();
        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);

        if (args[1].equals("depth")) {
            depthScan(rs.router().depth(), args[2].split(","),
                      Integer.parseInt(args[3]), Integer.parseInt(args[4]),
                      Integer.parseInt(args[5]), Integer.parseInt(args[6]));
            return;
        }

        if (args[1].equals("biome")) {
            JsonObject dim;
            try (Reader r = Files.newBufferedReader(Paths.get(args[2]), StandardCharsets.UTF_8)) {
                dim = JsonParser.parseReader(r).getAsJsonObject();
            }
            MultiNoiseBiomeSource source = MultiNoiseBiomeSource.CODEC.codec()
                .parse(ops, dim.getAsJsonObject("generator").getAsJsonObject("biome_source"))
                .getOrThrow(m -> new IllegalStateException(String.valueOf(m)));
            biomeScan(source, rs.sampler(), args[3].split(","),
                      Integer.parseInt(args[4]), Integer.parseInt(args[5]),
                      Integer.parseInt(args[6]), Integer.parseInt(args[7]));
            return;
        }

        if (args[1].equals("deepdark")) {
            // args: dimension.json surface.csv out.csv
            JsonObject dim;
            try (Reader r = Files.newBufferedReader(Paths.get(args[2]), StandardCharsets.UTF_8)) {
                dim = JsonParser.parseReader(r).getAsJsonObject();
            }
            MultiNoiseBiomeSource source = MultiNoiseBiomeSource.CODEC.codec()
                .parse(ops, dim.getAsJsonObject("generator").getAsJsonObject("biome_source"))
                .getOrThrow(m -> new IllegalStateException(String.valueOf(m)));
            deepDarkTops(source, rs.sampler(), rs.router().depth(),
                         Paths.get(args[3]), Paths.get(args[4]), minY, height);
            return;
        }

        int x = Integer.parseInt(args[1]);
        int z = Integer.parseInt(args[2]);
        DensityFunction fd = rs.router().finalDensity();
        DensityFunction init = rs.router().initialDensityWithoutJaggedness();

        double[] d = new double[height];
        double[] di = new double[height];
        for (int i = 0; i < height; i++) {
            final int by = minY + i, bx = x, bz = z;
            DensityFunction.FunctionContext ctx = new DensityFunction.FunctionContext() {
                public int blockX() { return bx; }
                public int blockY() { return by; }
                public int blockZ() { return bz; }
            };
            d[i] = fd.compute(ctx);
            di[i] = init.compute(ctx);
        }

        System.out.println("column x=" + x + " z=" + z + " minY=" + minY + " height=" + height);
        System.out.println("topmost final   d>0 : " + topmost(minY, d));
        System.out.println("topmost initial d>0 : " + topmost(minY, di));
        System.out.println("\ny     final      initial");
        int i = height - 1;
        while (i >= 0) {
            int j = i;
            boolean pos = d[i] > 0.0;
            boolean posi = di[i] > 0.0;
            while (j - 1 >= 0 && (d[j - 1] > 0.0) == pos && (di[j - 1] > 0.0) == posi) j--;
            System.out.printf("%6d..%-6d final=%s %+.6f  initial=%s %+.6f%n",
                minY + j, minY + i, pos ? "SOLID" : "fluid", d[i],
                posi ? "SOLID" : "fluid", di[i]);
            i = j - 1;
        }
    }

    static String topmost(int minY, double[] d) {
        for (int i = d.length - 1; i >= 0; i--) if (d[i] > 0.0) return String.valueOf(minY + i);
        return "none";
    }

    /** Sample the depth router over a grid at each requested Y, print percentiles. */
    static void depthScan(DensityFunction depth, String[] ys, int grid, int spacing,
                          int originX, int originZ) {
        System.out.println("depth scan: " + grid + "x" + grid + " columns, spacing " + spacing
            + ", origin " + originX + "," + originZ);
        System.out.println("      y        min         p50         p90         max");
        for (String ysText : ys) {
            final int by = Integer.parseInt(ysText.trim());
            double[] v = new double[grid * grid];
            int k = 0;
            for (int i = 0; i < grid; i++) {
                for (int j = 0; j < grid; j++) {
                    final int bx = originX + i * spacing, bz = originZ + j * spacing;
                    v[k++] = depth.compute(new DensityFunction.FunctionContext() {
                        public int blockX() { return bx; }
                        public int blockY() { return by; }
                        public int blockZ() { return bz; }
                    });
                }
            }
            java.util.Arrays.sort(v);
            System.out.printf("%7d  %+10.4f  %+10.4f  %+10.4f  %+10.4f%n",
                by, v[0], v[v.length / 2], v[(int) (v.length * 0.9)], v[v.length - 1]);
        }
    }

    /** For each (x,z,surface) row, find the depth interval where deep_dark wins.
     *
     * Along a column only `depth` changes (every other climate channel has
     * y_scale 0), and depth is linear in y, so the biome pick is fully described
     * by the depth value. Reporting the deep_dark depth interval lets a band
     * edit be evaluated in Python without re-running the probe.
     */
    static void deepDarkTops(MultiNoiseBiomeSource source, Climate.Sampler sampler,
                             DensityFunction depth, Path surfaceCsv, Path outCsv,
                             int minY, int height) throws Exception {
        double slope = 3.0 / height;              // |d(depth)/dy| of y_clamped_gradient
        java.util.List<String> lines = Files.readAllLines(surfaceCsv, StandardCharsets.UTF_8);
        try (PrintWriter out = new PrintWriter(Files.newBufferedWriter(outCsv, StandardCharsets.UTF_8))) {
            out.println("x,z,surface,depth_surface,dd_lo,dd_hi");
            int n = 0;
            for (String line : lines) {
                if (line.isBlank() || line.startsWith("x,")) continue;
                String[] p = line.split(",");
                int x = Integer.parseInt(p[0].trim());
                int z = Integer.parseInt(p[1].trim());
                int s = Integer.parseInt(p[2].trim());
                final int bx = x, by = s, bz = z;
                double ds = depth.compute(new DensityFunction.FunctionContext() {
                    public int blockX() { return bx; }
                    public int blockY() { return by; }
                    public int blockZ() { return bz; }
                });
                double lo = Double.NaN, hi = Double.NaN;
                for (int k = 0; k <= 90; k++) {
                    double d = k / 100.0;
                    int y = (int) Math.round(s + (ds - d) / slope);
                    if (y < minY || y > minY + height - 1) continue;
                    String name = source.getNoiseBiome(QuartPos.fromBlock(x), QuartPos.fromBlock(y),
                            QuartPos.fromBlock(z), sampler)
                        .unwrapKey().map(kk -> kk.location().toString()).orElse("");
                    if (name.endsWith("deep_dark")) {
                        if (Double.isNaN(lo)) lo = d;
                        hi = d;
                    }
                }
                out.println(x + "," + z + "," + s + "," + ds + ","
                    + (Double.isNaN(lo) ? "" : lo) + "," + (Double.isNaN(hi) ? "" : hi));
                if (++n % 1000 == 0) System.out.println("  " + n + " columns");
            }
            System.out.println("deepdark: wrote " + outCsv + " (" + n + " columns)");
        }
    }

    /** Count which biome multi_noise picks at each Y over a grid. */
    static void biomeScan(MultiNoiseBiomeSource source, Climate.Sampler sampler, String[] ys,
                          int grid, int spacing, int originX, int originZ) {
        System.out.println("biome scan: " + grid + "x" + grid + " columns, spacing " + spacing
            + ", origin " + originX + "," + originZ);
        for (String ysText : ys) {
            final int by = Integer.parseInt(ysText.trim());
            java.util.Map<String, Integer> counts = new java.util.TreeMap<>();
            for (int i = 0; i < grid; i++) {
                for (int j = 0; j < grid; j++) {
                    int bx = originX + i * spacing, bz = originZ + j * spacing;
                    String name = source.getNoiseBiome(QuartPos.fromBlock(bx), QuartPos.fromBlock(by),
                            QuartPos.fromBlock(bz), sampler)
                        .unwrapKey().map(k -> k.location().toString()).orElse("?");
                    counts.merge(name, 1, Integer::sum);
                }
            }
            StringBuilder sb = new StringBuilder();
            counts.entrySet().stream()
                .sorted((a, b) -> Integer.compare(b.getValue(), a.getValue()))
                .limit(6)
                .forEach(e -> sb.append(e.getKey().replace("minecraft:", "")).append('=')
                    .append(e.getValue()).append(' '));
            StringBuilder cave = new StringBuilder();
            counts.forEach((k, v) -> {
                if (k.contains("caves") || k.contains("deep_dark")) {
                    cave.append(k.replace("minecraft:", "")).append('=').append(v).append(' ');
                }
            });
            System.out.printf("%7d  %-70s | %s%n", by, sb.toString().trim(),
                cave.length() == 0 ? "-" : cave.toString().trim());
        }
    }
}
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", required=True)
    ap.add_argument("--x", type=int, help="column mode: block X")
    ap.add_argument("--z", type=int, help="column mode: block Z")
    ap.add_argument("--depth-scan", action="store_true",
                    help="sample the depth router over a grid instead of one column")
    ap.add_argument("--biome-scan", action="store_true",
                    help="count multi_noise biome picks per Y over a grid")
    ap.add_argument("--deep-dark", action="store_true",
                    help="per column: depth at the surface + the deep_dark depth interval "
                         "(G2 tuning without re-running the probe)")
    ap.add_argument("--surfaces", default=None,
                    help="--deep-dark: CSV from terrain_probe --csv-out (x,z,surface,...)")
    ap.add_argument("--out", default="build/deepdark.csv", help="--deep-dark: output CSV")
    ap.add_argument("--dimension", default="src/main/resources/data/minecraft/dimension/overworld.json",
                    help="biome-scan: dimension JSON holding the multi_noise source")
    ap.add_argument("--ys", default="-512,-400,-300,-221,-100,0,165,400,1000",
                    help="depth-scan: comma separated Y values")
    ap.add_argument("--grid", type=int, default=16, help="depth-scan: columns per axis")
    ap.add_argument("--spacing", type=int, default=512, help="depth-scan: spacing in blocks")
    ap.add_argument("--origin-x", type=int, default=-6144, help="depth-scan: world X of first column")
    ap.add_argument("--origin-z", type=int, default=-6144, help="depth-scan: world Z of first column")
    args = ap.parse_args()

    if args.depth_scan:
        java_args = ["depth", args.ys, str(args.grid), str(args.spacing),
                     str(args.origin_x), str(args.origin_z)]
    elif args.biome_scan:
        java_args = ["biome", _javaenv.path(args.dimension), args.ys,
                     str(args.grid), str(args.spacing),
                     str(args.origin_x), str(args.origin_z)]
    elif args.deep_dark:
        if not args.surfaces:
            ap.error("--deep-dark needs --surfaces <terrain_probe csv>")
        java_args = ["deepdark", _javaenv.path(args.dimension),
                     _javaenv.path(args.surfaces), _javaenv.path(args.out)]
    else:
        if args.x is None or args.z is None:
            ap.error("column mode needs --x and --z (or use --depth-scan/--biome-scan)")
        java_args = [str(args.x), str(args.z)]

    cp_file = _javaenv.PROJECT / "build" / "probe-cp.txt"
    if not cp_file.exists():
        print(f"missing {cp_file} -- run: gradlew printProbeClasspath")
        return 2
    classpath = cp_file.read_text().strip()

    work = pathlib.Path(tempfile.mkdtemp(prefix="dcol_", dir=_javaenv.scratch_dir()))
    src = work / "DensityColumn.java"
    src.write_text(SRC)
    r = subprocess.run([JAVAC, "-cp", classpath, "-d", str(work), str(src)],
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        return 3
    r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp", f"{work}{os.pathsep}{classpath}",
                        "DensityColumn", _javaenv.path(args.settings)] + java_args,
                       capture_output=True, text=True, errors="replace")
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr)
    shutil.rmtree(work, ignore_errors=True)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
