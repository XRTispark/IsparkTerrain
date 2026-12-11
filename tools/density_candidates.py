"""Probe candidate 2D density functions against real terrain surface height.

`fit_surface.py` assumed `minecraft:overworld_amplified/offset` is the spline that
drives column height. Sampling showed it is constant across the whole map, so
that id is not the one our settings use (our preset is `minecraft:overworld`
with `continents` swapped, not the amplified preset).

This script measures, for the same 1024 columns as `build/probe_map.csv`:
  * the value of every candidate density function at (x, 0, z)
  * the real surface Y from `finalDensity`

and reports mean / stddev / distinct count plus Pearson r against surface, so we
pick a coordinate that genuinely varies and predicts height.

Usage:
    python tools/density_candidates.py
    python tools/density_candidates.py --csv build/density_candidates.csv
"""

from __future__ import annotations

import argparse
import csv
import json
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

CANDS = [
    "minecraft:overworld/offset",
    "minecraft:overworld/factor",
    "minecraft:overworld/depth",
    "minecraft:overworld/jaggedness",
    "minecraft:overworld/continents",
    "minecraft:overworld/erosion",
    "minecraft:overworld/ridges",
    "minecraft:overworld_amplified/offset",
    "minecraft:overworld_amplified/factor",
    "minecraft:overworld_amplified/depth",
    "minecraft:overworld_amplified/continents",
    "minecraft:overworld_amplified/erosion",
    "minecraft:overworld_amplified/ridges",
    "minecraft:issparkterrain/biome_continents",
    "minecraft:amplified/offset",
]

SRC = r"""
import com.mojang.serialization.*;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.resources.*;
import net.minecraft.world.level.levelgen.*;

public class CandidateProbe {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();
        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        DynamicOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC
            .parse(ops, readJson(args[0])).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));
        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        DensityFunction finalDensity = rs.router().finalDensity();
        var dfLookup = lookup.lookupOrThrow(Registries.DENSITY_FUNCTION);

        List<String> ids = new ArrayList<>();
        for (int i = 2; i < args.length; i++) ids.add(args[i]);
        List<DensityFunction> fns = new ArrayList<>();
        StringBuilder head = new StringBuilder("x,z,surface");
        for (String id : ids) {
            try {
                @SuppressWarnings("unchecked")
                Holder<DensityFunction> h = (Holder<DensityFunction>) dfLookup
                    .getOrThrow(ResourceKey.create(Registries.DENSITY_FUNCTION, ResourceLocation.parse(id)));
                fns.add(h.value());
                head.append(",").append(id);
            } catch (Exception e) {
                fns.add(null);
                head.append(",").append(id).append("_MISSING");
            }
        }
        System.out.println(head);

        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();
        try (BufferedReader br = Files.newBufferedReader(Paths.get(args[1]), StandardCharsets.UTF_8)) {
            String line = br.readLine();
            while ((line = br.readLine()) != null) {
                String[] p = line.split(",");
                if (p.length < 3) continue;
                final int x = Integer.parseInt(p[0].trim());
                final int z = Integer.parseInt(p[1].trim());
                int surface = minY;
                for (int y = minY + height - 1; y >= minY; y--) {
                    final int by = y;
                    DensityFunction.FunctionContext c = ctx(x, by, z);
                    if (finalDensity.compute(c) > 0.0) { surface = y; break; }
                }
                StringBuilder row = new StringBuilder();
                row.append(x).append(',').append(z).append(',').append(surface);
                DensityFunction.FunctionContext c0 = ctx(x, 0, z);
                for (DensityFunction f : fns) {
                    row.append(',').append(f == null ? "NaN" : String.format("%.6f", f.compute(c0)));
                }
                System.out.println(row);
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
        marker = "[STDOUT]: "
        if marker in ln:
            ln = ln.split(marker, 1)[1]
        if ln.startswith("x,z,") or ln[:1] in "-0123456789":
            rows.append(ln)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", default="build/expanded.json")
    ap.add_argument("--csv", default="build/density_candidates.csv")
    args = ap.parse_args()

    if not PROBE_CP.exists():
        raise SystemExit(f"missing {PROBE_CP}")
    cp = PROBE_CP.read_text(encoding="utf-8").strip()

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="cand_", dir=_javaenv.scratch_dir()))
    jf = workdir / "CandidateProbe.java"
    jf.write_text(SRC, encoding="utf-8")
    c = subprocess.run([_javaenv.javac(), "-cp", cp, "-d", str(workdir), str(jf)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if c.returncode != 0:
        print(c.stdout, c.stderr)
        raise SystemExit("javac failed")

    r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp",
                        os.pathsep.join([str(workdir), cp]),
                        "CandidateProbe", _javaenv.path(args.settings), str(COLUMNS)] + CANDS,
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("probe failed")

    rows = strip_log(r.stdout)
    out = PROJECT / args.csv
    out.write_text("".join(x + "\n" for x in rows), encoding="utf-8")
    print(f"wrote {out.relative_to(PROJECT)} ({len(rows) - 1} rows)")

    import shutil
    shutil.rmtree(workdir, ignore_errors=True)

    data = list(csv.DictReader(out.read_text(encoding="utf-8").splitlines()))
    surf = [float(d["surface"]) for d in data]
    names = [k for k in data[0] if k not in ("x", "z", "surface")]

    print()
    print(f"{'candidate':<44} {'min':>10} {'max':>10} {'std':>9} {'nval':>5} {'r':>8}")
    print("-" * 92)
    for n in names:
        vals = []
        for d in data:
            v = d[n]
            vals.append(float("nan") if v in ("NaN", "") else float(v))
        good = [v for v in vals if v == v]
        if not good:
            print(f"{n:<44} {'-':>10} {'-':>10} {'-':>9} {0:>5} {'-':>8}")
            continue
        mx = statistics.fmean(good)
        sd = statistics.pstdev(good) if len(good) > 1 else 0.0
        pairs = [(v, s) for v, s in zip(vals, surf) if v == v]
        if len(pairs) > 2 and sd > 0 and statistics.pstdev([s for _, s in pairs]) > 0:
            vx = [a for a, _ in pairs]
            vy = [b for _, b in pairs]
            ax, ay = statistics.fmean(vx), statistics.fmean(vy)
            sxy = sum((a - ax) * (b - ay) for a, b in pairs)
            sxx = sum((a - ax) ** 2 for a in vx)
            syy = sum((b - ay) ** 2 for b in vy)
            rr = sxy / ((sxx * syy) ** 0.5) if sxx > 0 and syy > 0 else 0.0
        else:
            rr = 0.0
        print(f"{n:<44} {min(good):>10.4f} {max(good):>10.4f} {sd:>9.4f} {len(good):>5} {rr:>8.4f}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
