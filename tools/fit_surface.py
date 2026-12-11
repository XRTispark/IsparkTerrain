"""Fit surface(continents) so the climate `depth` parameter can be surface-relative.

The problem
-----------
`noise_router.depth` is what the multi_noise biome selector sees, and vanilla
builds it from absolute Y:

    depth = 1.5 - (y - min_y) * 3 / height

which is only meaningful because vanilla terrain hugs y = 64..150. Our container
is 2048 tall and the surface swings from -456 to +606, so a fixed affine on
absolute Y puts `depth` in the `deep_dark` band at the surface of every column
below y=256 -- that is, almost the whole world. The measured result was
`lush_caves` covering 1.19M biome cells including open ocean.

Why the biome `continents` parameter works
-----------------------------------------
`minecraft:issparkterrain/biome_continents` (the value the biome selector sees
as `continents`) is a plain 3-point spline over `overworld_amplified/offset`,
and the terrain offset itself is what lifts or drops a column. Measured over
1024 columns, `r(surface, continents) = 0.9713`, the strongest predictor in the
whole noise router (ridges 0.72, depth 0.96, erosion 0.51). Fitting it gives a
heightmap we can evaluate inside the density-function graph, which makes
`depth` relative to the local surface -- the semantics the vanilla biome table
expects.

Do NOT take `overworld_amplified/offset` straight from the density-function
registry: an unbound registry instance evaluates as the constant -0.6038
(noises are not instantiated yet). Only `rs.router()` after
`RandomState.create` gives live values.

Output
------
  `issparkterrain/surface_pred.json`  spline: continents -> surface Y
  `issparkterrain/climate_depth.json` depth = 0.45 + (surface - y) / 128,
                                      clamped to [-1.5, 2.0]

Usage:
    python tools/fit_surface.py --sample           # probe offset+surface
    python tools/fit_surface.py --build --dry-run  # report the fit
    python tools/fit_surface.py --build            # write both JSON files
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
SAMPLED = PROJECT / "build" / "surface_fit.csv"

DATA = PROJECT / "src" / "main" / "resources" / "data" / "minecraft"
SPLINE_OUT = DATA / "worldgen" / "density_function" / "issparkterrain" / "surface_pred.json"
DEPTH_OUT = DATA / "worldgen" / "density_function" / "issparkterrain" / "climate_depth.json"

COORD_ID = "minecraft:issparkterrain/biome_continents"
SPLINE_ID = "minecraft:issparkterrain/surface_pred"

MIN_Y = -512
TOP_Y = 1536
VANILLA_SLOPE = 1.0 / 128.0          # 1/128 per block, vanilla's depth gradient
SURFACE_DEPTH = 0.45                 # depth value sitting exactly on the surface
CLAMP_MIN = -1.5
CLAMP_MAX = 2.0

SRC = r"""
import com.mojang.serialization.*;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.resources.*;
import net.minecraft.world.level.levelgen.*;

public class SurfaceFit {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        JsonObject settingsRoot = readJson(args[0]);
        DynamicOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC
            .parse(ops, settingsRoot).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        DensityFunction finalDensity = rs.router().finalDensity();
        DensityFunction cont = rs.router().continents();
        DensityFunction ero = rs.router().erosion();

        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();

        System.out.println("x,z,cont,ero,surface");
        try (BufferedReader br = Files.newBufferedReader(Paths.get(args[1]), StandardCharsets.UTF_8)) {
            String line = br.readLine();
            while ((line = br.readLine()) != null) {
                String[] p = line.split(",");
                if (p.length < 3) continue;
                final int x = Integer.parseInt(p[0].trim());
                final int z = Integer.parseInt(p[1].trim());
                final int by0 = 0;

                int surface = minY;
                for (int y = minY + height - 1; y >= minY; y--) {
                    final int by = y;
                    DensityFunction.FunctionContext ctx = new DensityFunction.FunctionContext() {
                        public int blockX() { return x; }
                        public int blockY() { return by; }
                        public int blockZ() { return z; }
                    };
                    if (finalDensity.compute(ctx) > 0.0) { surface = y; break; }
                }

                DensityFunction.FunctionContext ctx = new DensityFunction.FunctionContext() {
                    public int blockX() { return x; }
                    public int blockY() { return by0; }
                    public int blockZ() { return z; }
                };
                System.out.printf("%d,%d,%.6f,%.6f,%d%n", x, z, cont.compute(ctx), ero.compute(ctx), surface);
            }
        }
    }

    static JsonObject readJson(String path) throws IOException {
        try (Reader r = Files.newBufferedReader(Paths.get(path), StandardCharsets.UTF_8)) {
            return JsonParser.parseReader(r).getAsJsonObject();
        }
    }
}
"""


def _strip_log(out: str) -> list[str]:
    rows = []
    for ln in out.splitlines():
        marker = "[STDOUT]: "
        if marker in ln:
            ln = ln.split(marker, 1)[1]
        if ln[:1] in "-0123456789" or ln.startswith("x,z,"):
            rows.append(ln)
    return rows


def sample(settings: str, columns: pathlib.Path = COLUMNS) -> int:
    if not PROBE_CP.exists():
        raise SystemExit(f"missing {PROBE_CP}; run: gradlew printProbeClasspath")
    if not columns.exists():
        raise SystemExit(f"missing {columns}; run terrain_probe.py --csv-out first")
    cp = PROBE_CP.read_text(encoding="utf-8").strip()

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="surffit_", dir=_javaenv.scratch_dir()))
    jf = workdir / "SurfaceFit.java"
    jf.write_text(SRC, encoding="utf-8")

    c = subprocess.run([_javaenv.javac(), "-cp", cp, "-d", str(workdir), str(jf)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if c.returncode != 0:
        print(c.stdout, c.stderr)
        raise SystemExit("javac failed")

    r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp", f"{workdir}{os.pathsep}{cp}",
                        "SurfaceFit", _javaenv.path(settings), str(columns)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("probe failed")

    rows = _strip_log(r.stdout)
    SAMPLED.write_text("".join(x + "\n" for x in rows), encoding="utf-8")
    print(f"wrote {SAMPLED.relative_to(PROJECT)} ({len(rows) - 1} rows)")

    import shutil
    shutil.rmtree(workdir, ignore_errors=True)
    return 0


def fit(nodes: int) -> tuple[list[dict], dict]:
    rows = list(csv.DictReader(SAMPLED.read_text(encoding="utf-8").splitlines()))
    if not rows:
        raise SystemExit("no sampled rows")

    pairs = sorted((float(r["cont"]), int(r["surface"])) for r in rows)
    lo, hi = pairs[0][0], pairs[-1][0]
    width = (hi - lo) / nodes

    pts: list[tuple[float, float]] = []
    for i in range(nodes):
        a = lo + i * width
        b = a + width
        vals = [s for o, s in pairs if (a <= o < b) or (i == nodes - 1 and o == hi)]
        if not vals:
            continue
        pts.append(((a + b) / 2.0, float(statistics.median(vals))))

    # surface must not decrease with offset; enforce isotonic (cummax) so the
    # spline stays monotone and the biome map keeps its ordering.
    for i in range(1, len(pts)):
        x, v = pts[i]
        if v < pts[i - 1][1]:
            pts[i] = (x, pts[i - 1][1])

    out = []
    for i, (x, v) in enumerate(pts):
        if i == 0:
            der = (pts[1][1] - pts[0][1]) / (pts[1][0] - pts[0][0])
        elif i == len(pts) - 1:
            der = (pts[-1][1] - pts[-2][1]) / (pts[-1][0] - pts[-2][0])
        else:
            der = (pts[i + 1][1] - pts[i - 1][1]) / (pts[i + 1][0] - pts[i - 1][0])
        out.append({"location": round(x, 6), "value": round(v, 3), "derivative": round(der, 6)})

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    my = statistics.fmean(ys)
    ss_tot = sum((v - my) ** 2 for v in ys) or 1.0
    # linear fit for residual reporting
    mx = statistics.fmean(xs)
    sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    sxx = sum((a - mx) ** 2 for a in xs) or 1.0
    slope = sxy / sxx
    icept = my - slope * mx
    resid = [b - (slope * a + icept) for a, b in zip(xs, ys)]
    ss_res = sum(r * r for r in resid)
    stats = dict(nodes=len(out), rows=len(rows), lo=lo, hi=hi,
                 r2=1 - ss_res / ss_tot, slope=slope,
                 y_lo=min(ys), y_hi=max(ys))
    return out, stats


def build(nodes: int, dry: bool) -> int:
    points, st = fit(nodes)

    print(f"rows                {st['rows']}")
    print(f"continents range    {st['lo']:+.4f} .. {st['hi']:+.4f}")
    print(f"surface range       {st['y_lo']:+.0f} .. {st['y_hi']:+.0f}")
    print(f"linear R^2          {st['r2']:.4f}   slope {st['slope']:.1f} blocks per unit offset")
    print(f"spline nodes        {st['nodes']}")
    print()
    for p in points:
        print(f"  continents {p['location']:+.4f} -> surface {p['value']:+.0f}")

    spline_doc = {
        "type": "minecraft:spline",
        "spline": {"coordinate": COORD_ID, "points": points},
    }
    depth_doc = {
        "type": "minecraft:clamp",
        "min": CLAMP_MIN,
        "max": CLAMP_MAX,
        "input": {
            "type": "minecraft:add",
            "argument1": SURFACE_DEPTH,
            "argument2": {
                "type": "minecraft:mul",
                "argument1": VANILLA_SLOPE,
                "argument2": {
                    "type": "minecraft:add",
                    "argument1": SPLINE_ID,
                    "argument2": {
                        "type": "minecraft:mul",
                        "argument1": -1.0,
                        "argument2": {
                            "type": "minecraft:y_clamped_gradient",
                            "from_y": MIN_Y, "from_value": MIN_Y,
                            "to_y": TOP_Y, "to_value": TOP_Y,
                        },
                    },
                },
            },
        },
    }

    print()
    print(f"depth = {SURFACE_DEPTH} + (surface_pred - y) * {VANILLA_SLOPE:.10f}")
    print(f"      clamped to [{CLAMP_MIN}, {CLAMP_MAX}]")
    print("  -> depth 0 at  " + f"surface + {SURFACE_DEPTH / VANILLA_SLOPE:.0f} blocks above")
    print("  -> deep_dark [1,2] starts " + f"{(1 - SURFACE_DEPTH) / VANILLA_SLOPE:.0f} blocks below surface")

    if dry:
        print("\ndry run: nothing written")
        return 0

    SPLINE_OUT.parent.mkdir(parents=True, exist_ok=True)
    SPLINE_OUT.write_text(json.dumps(spline_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    DEPTH_OUT.write_text(json.dumps(depth_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"\nwrote {SPLINE_OUT.relative_to(PROJECT)} ({SPLINE_OUT.stat().st_size} B)")
    print(f"wrote {DEPTH_OUT.relative_to(PROJECT)} ({DEPTH_OUT.stat().st_size} B)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", action="store_true")
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--settings", default="build/expanded.json")
    ap.add_argument("--columns", default=str(COLUMNS),
                    help="column list CSV (x,z) to sample; default build/probe_map.csv")
    ap.add_argument("--nodes", type=int, default=10)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.sample:
        return sample(args.settings, pathlib.Path(args.columns))
    if args.build:
        return build(args.nodes, args.dry_run)
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
