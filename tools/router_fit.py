"""Fit surface height against the *resolved* router climate fields.

`density_candidates.py` read density functions straight out of the registry and
got constants for all of them. That is an artifact: vanilla's `RandomState.create`
re-binds those functions through a visitor (cache + real noise instances), so a
raw registry instance is not what generation uses.

Here we take the fields off the already-resolved `NoiseRouter` instead, and also
sample `Climate.Sampler` at (x, 0, z). For each coordinate we report spread and
Pearson r against the measured surface so we can choose the spline coordinate
that actually predicts column height.

Usage:
    python tools/router_fit.py            # report only
    python tools/router_fit.py --csv out.csv
"""

from __future__ import annotations

import argparse
import csv
import os
import pathlib
import statistics
import subprocess
import tempfile

import _javaenv

JAVA = str(_javaenv.java())
PROJECT = pathlib.Path(__file__).resolve().parent.parent
PROBE_CP = PROJECT / "build" / "probe-cp.txt"
COLUMNS = PROJECT / "build" / "probe_map.csv"

SRC = r"""
import com.mojang.serialization.*;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.resources.RegistryOps;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.levelgen.*;

public class RouterFit {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        DynamicOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC
            .parse(ops, readJson(args[0])).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));
        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        NoiseRouter r = rs.router();
        DensityFunction fd = r.finalDensity();
        Climate.Sampler sampler = rs.sampler();

        System.out.println("x,z,surface,temp,veg,cont,ero,depth,ridges,sCont,sEro,sDepth,sWeird");
        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();
        double threshold = args.length > 2 ? Double.parseDouble(args[2]) : 0.0;
        try (BufferedReader br = Files.newBufferedReader(Paths.get(args[1]), StandardCharsets.UTF_8)) {
            String line = br.readLine();
            while ((line = br.readLine()) != null) {
                String[] p = line.split(",");
                // build/probe_map.csv is "x,z" (2 columns); the old `p.length < 3`
                // skipped every row and the tool reported 0 rows.
                if (p.length < 2) continue;
                int x = Integer.parseInt(p[0].trim());
                int z = Integer.parseInt(p[1].trim());
                int surface = minY;
                for (int y = minY + height - 1; y >= minY; y--) {
                    if (fd.compute(ctx(x, y, z)) > threshold) { surface = y; break; }
                }
                DensityFunction.FunctionContext c0 = ctx(x, 0, z);
                Climate.TargetPoint tp = sampler.sample(x >> 2, 0, z >> 2);
                System.out.printf(java.util.Locale.ROOT,
                    "%d,%d,%d,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f,%.6f%n",
                    x, z, surface,
                    r.temperature().compute(c0), r.vegetation().compute(c0),
                    r.continents().compute(c0), r.erosion().compute(c0),
                    r.depth().compute(c0), r.ridges().compute(c0),
                    Climate.unquantizeCoord(tp.continentalness()),
                    Climate.unquantizeCoord(tp.erosion()),
                    Climate.unquantizeCoord(tp.depth()),
                    Climate.unquantizeCoord(tp.weirdness()));
            }
        }
    }

    static DensityFunction.FunctionContext ctx(final int x, final int y, final int z) {
        return new DensityFunction.FunctionContext() {
            public int blockX() { return x; }
            public int blockY() { return y; }
            public int blockZ() { return z; }
        };
    }

    static JsonObject readJson(String path) throws IOException {
        try (Reader r = Files.newBufferedReader(Paths.get(path), StandardCharsets.UTF_8)) {
            return JsonParser.parseReader(r).getAsJsonObject();
        }
    }
}
"""


def strip_log(out: str) -> list[str]:
    rows = []
    for ln in out.splitlines():
        m = "[STDOUT]: "
        if m in ln:
            ln = ln.split(m, 1)[1]
        if ln.startswith("x,z,") or ln[:1] in "-0123456789":
            rows.append(ln)
    return rows


def corr(a: list[float], b: list[float]) -> float:
    n = len(a)
    if n < 3:
        return 0.0
    ax, ay = statistics.fmean(a), statistics.fmean(b)
    sxy = sum((x - ax) * (y - ay) for x, y in zip(a, b))
    sxx = sum((x - ax) ** 2 for x in a)
    syy = sum((y - ay) ** 2 for y in b)
    return sxy / ((sxx * syy) ** 0.5) if sxx > 0 and syy > 0 else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", default="build/expanded.json")
    ap.add_argument("--csv", default="build/router_fit.csv")
    ap.add_argument("--threshold", type=float, default=0.0,
                    help="density above which a cell counts as solid; 0.02 skips floating crusts")
    args = ap.parse_args()

    cp = PROBE_CP.read_text(encoding="utf-8").strip()
    settings = PROJECT / args.settings
    if not settings.exists():
        raise SystemExit(
            f"missing {args.settings}; run: python tools/expand_density.py "
            f"--settings src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json "
            f"--out {args.settings}")
    cols = PROJECT / "build" / "probe_map.csv"
    if not cols.exists():
        raise SystemExit(f"missing {cols.relative_to(PROJECT)}; write \"x,z\" sample points first")
    workdir = pathlib.Path(tempfile.mkdtemp(prefix="routerfit_", dir=_javaenv.scratch_dir()))
    jf = workdir / "RouterFit.java"
    jf.write_text(SRC, encoding="utf-8")
    c = subprocess.run([_javaenv.javac(), "-cp", cp, "-d", str(workdir), str(jf)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if c.returncode != 0:
        print(c.stdout, c.stderr)
        raise SystemExit("javac failed")

    r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp",
                        os.pathsep.join([str(workdir), cp]),
                        "RouterFit", _javaenv.path(args.settings), str(COLUMNS),
                        str(args.threshold)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("probe failed")

    rows = strip_log(r.stdout)
    if len(rows) <= 1:
        raise SystemExit("probe produced no rows (check build/probe_map.csv and the java output)")
    out = PROJECT / args.csv
    out.write_text("".join(x + "\n" for x in rows), encoding="utf-8")
    print(f"wrote {out.relative_to(PROJECT)} ({len(rows) - 1} rows)")

    import shutil
    shutil.rmtree(workdir, ignore_errors=True)

    data = list(csv.DictReader(out.read_text(encoding="utf-8").splitlines()))
    surf = [float(d["surface"]) for d in data]
    names = [k for k in data[0] if k not in ("x", "z", "surface")]
    print()
    print(f"{'field':<10} {'min':>10} {'max':>10} {'std':>9} {'distinct':>9} {'r(surface)':>11}")
    print("-" * 66)
    for n in names:
        vals = [float(d[n]) for d in data]
        sd = statistics.pstdev(vals)
        print(f"{n:<10} {min(vals):>10.4f} {max(vals):>10.4f} {sd:>9.4f} "
              f"{len(set(round(v, 6) for v in vals)):>9} {corr(vals, surf):>11.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
