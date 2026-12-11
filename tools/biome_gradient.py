"""Re-anchor the biome parameter table to this world's real coastline.

The problem
-----------
The multi_noise biome table is vanilla's. It decides ocean vs land purely from
`continentalness`:

    deep_ocean   continentalness  -1.05 .. -0.46
    ocean        continentalness  -0.46 .. -0.19
    land/coast   continentalness  -0.16 ..  0.40   (and up)

Vanilla assumes terrain crosses sea level at continentalness ~ -0.19. In this
world the container was stretched to 2048 and the depth spline was then re-fit
to Wilds statistics, so the crossing moved far up the scale. Measured on 9216
columns (seed 12345):

    cont bin          median surface    land%
    -0.544 .. -0.468       -443          0.0%
    -0.237 .. -0.160       -414          0.0%
     0.071 ..  0.148       -231          8.2%
     0.379 ..  0.455        -55          8.8%
     0.686 ..  0.763         -1         30.6%
     0.840 ..  0.917        158         47.4%

The median surface only crosses sea level (165) at continentalness ~ +0.866.
Total land is 7.6% of columns, and those columns sit at the top of the
continentalness distribution. But vanilla's table calls continentalness
-0.16..0.40 *land*, so a 495-block-deep trench at cont -0.047 gets a
cherry_grove, and open water is labelled ocean only incidentally.

Naive affine is wrong here
--------------------------
An affine map cannot fix this. Over the measured range, land occupies only the
top ~8% of continentalness; forcing a single straight line through both the
coastline and the land edge inverts the mapping and yields a negative slope
(high continentalness -> ocean).

The fix: quantile re-anchor
---------------------------
Map the *measured quantile position* of continentalness onto vanilla's band
scale, piecewise-linearly through three anchors:

    measured min   -> -1.05   (start of vanilla deep_ocean)
    measured q     -> -0.19   (vanilla ocean/land coastline), q = 1 - land%
    measured max   -> +1.00   (top of vanilla's land band)

This places the coastline exactly at the quantile where the median surface
crosses sea level and stretches the remaining (rare) land across vanilla's
whole land band, so all the existing land biomes still get coverage. The table
stays mutually exclusive and exhaustive because the map is strictly monotone.

Usage:
    python tools/biome_gradient.py --measure
    python tools/biome_gradient.py --apply --dry-run
    python tools/biome_gradient.py --apply
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import pathlib
import shutil
import statistics
import subprocess
import tempfile

import _javaenv

JAVA = str(_javaenv.java())
PROJECT = pathlib.Path(__file__).resolve().parent.parent
PROBE_CP = PROJECT / "build" / "probe-cp.txt"
SETTINGS = PROJECT / "build" / "shipped_climate.json"
DIMENSION = PROJECT / "src" / "main" / "resources" / "data" / "minecraft" / "dimension" / "overworld.json"
SURFACES = PROJECT / "build" / "verify_wilds.csv"
MEASURED = PROJECT / "build" / "biome_gradient.csv"

SEA_LEVEL = 165
VANILLA_DEEP_OCEAN = -1.05
VANILLA_COAST = -0.19
VANILLA_LAND_TOP = 1.00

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
import net.minecraft.world.level.biome.*;
import net.minecraft.world.level.levelgen.*;

public class BiomeGradient {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        JsonObject settingsRoot = readJson(args[0]);
        DynamicOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC
            .parse(ops, settingsRoot).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        Climate.Sampler sampler = rs.sampler();

        System.out.println("x,z,continentalness,erosion,weirdness,temperature,humidity,surface");
        try (BufferedReader br = Files.newBufferedReader(Paths.get(args[1]), StandardCharsets.UTF_8)) {
            String line = br.readLine();   // header
            while ((line = br.readLine()) != null) {
                String[] p = line.split(",");
                if (p.length < 3) continue;
                int x = Integer.parseInt(p[0].trim());
                int z = Integer.parseInt(p[1].trim());
                int surface = Integer.parseInt(p[2].trim());
                Climate.TargetPoint tp = sampler.sample(x >> 2, surface >> 2, z >> 2);
                System.out.printf("%d,%d,%.6f,%.6f,%.6f,%.6f,%.6f,%d%n",
                    x, z,
                    Climate.unquantizeCoord(tp.continentalness()),
                    Climate.unquantizeCoord(tp.erosion()),
                    Climate.unquantizeCoord(tp.weirdness()),
                    Climate.unquantizeCoord(tp.temperature()),
                    Climate.unquantizeCoord(tp.humidity()),
                    surface);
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


def measure() -> int:
    if not PROBE_CP.exists():
        raise SystemExit(f"missing {PROBE_CP}; run: gradlew printProbeClasspath")
    if not SURFACES.exists():
        raise SystemExit(f"missing {SURFACES}; run terrain_probe.py --csv-out first")
    cp = PROBE_CP.read_text(encoding="utf-8").strip()

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="biomegrad_", dir=_javaenv.scratch_dir()))
    jf = workdir / "BiomeGradient.java"
    jf.write_text(SRC, encoding="utf-8")

    c = subprocess.run([_javaenv.javac(), "-cp", cp, "-d", str(workdir), str(jf)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if c.returncode != 0:
        print(c.stdout, c.stderr)
        raise SystemExit("javac failed")

    r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp", f"{workdir}{os.pathsep}{cp}",
                        "BiomeGradient", str(SETTINGS), str(SURFACES)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        raise SystemExit("probe failed")

    MEASURED.write_text(r.stdout, encoding="utf-8")
    rows = list(csv.DictReader(r.stdout.splitlines()))
    print(f"wrote {MEASURED.relative_to(PROJECT)}: {len(rows)} rows")

    shutil.rmtree(workdir, ignore_errors=True)
    return 0


def load_pairs() -> list[tuple[float, int]]:
    rows = list(csv.DictReader(MEASURED.read_text(encoding="utf-8").splitlines()))
    if not rows:
        raise SystemExit("no measured rows")
    return [(float(r["continentalness"]), int(r["surface"])) for r in rows]


def build_anchors(pairs) -> tuple[list[tuple[float, float]], dict]:
    """Return (measured_cont, vanilla_value) anchors, ascending in both."""
    conts = sorted(c for c, _ in pairs)
    n = len(conts)
    land = sum(1 for _, s in pairs if s >= SEA_LEVEL) / n
    q_land = 1.0 - land
    q_idx = max(0, min(n - 1, int(round(q_land * (n - 1)))))
    c_lo, c_mid, c_hi = conts[0], conts[q_idx], conts[-1]
    if not (c_lo < c_mid < c_hi):
        raise SystemExit(f"degenerate anchors: {c_lo:.3f} {c_mid:.3f} {c_hi:.3f}")

    anchors = [(c_lo, VANILLA_DEEP_OCEAN), (c_mid, VANILLA_COAST), (c_hi, VANILLA_LAND_TOP)]
    stats = dict(n=n, land=land, q_land=q_land, c_lo=c_lo, c_mid=c_mid, c_hi=c_hi)
    return anchors, stats


def make_inverse(anchors):
    """Map vanilla band value -> measured continentalness (piecewise linear, extrapolating)."""
    pts = sorted(((v, c) for c, v in anchors))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]

    def inv(v: float) -> float:
        if v <= xs[0]:
            slope = (ys[1] - ys[0]) / (xs[1] - xs[0])
            return ys[0] + (v - xs[0]) * slope
        if v >= xs[-1]:
            slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
            return ys[-1] + (v - xs[-1]) * slope
        for i in range(len(xs) - 1):
            if xs[i] <= v <= xs[i + 1]:
                t = (v - xs[i]) / (xs[i + 1] - xs[i])
                return ys[i] + t * (ys[i + 1] - ys[i])
        raise AssertionError(v)

    return inv


def remap_value(v, inv):
    if isinstance(v, list):
        vals = [inv(float(x)) for x in v]
        lo, hi = min(vals), max(vals)
        return [round(lo, 6), round(hi, 6)]
    if isinstance(v, (int, float)):
        return round(inv(float(v)), 6)
    return v


def apply(anchors, dry: bool) -> int:
    inv = make_inverse(anchors)

    raw = DIMENSION.read_text(encoding="utf-8-sig")
    doc = json.loads(raw)
    entries = doc["generator"]["biome_source"]["biomes"]

    touched = 0
    for e in entries:
        pm = e["parameters"]
        if "continentalness" in pm:
            pm["continentalness"] = remap_value(pm["continentalness"], inv)
            touched += 1

    print(f"entries: {len(entries)}, continentalness remapped: {touched}")
    print("anchors (vanilla value -> measured continentalness):")
    for v in sorted(x[1] for x in anchors):
        print(f"  {v:+.2f} -> {inv(v):+.4f}")
    print("checked vanilla edges:")
    for v in (-1.05, -0.46, -0.19, -0.15, 0.40, 1.00):
        print(f"  {v:+.2f} -> {inv(v):+.4f}")

    if dry:
        print("\ndry run: nothing written")
        return 0

    DIMENSION.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8-sig")
    print(f"\nwrote {DIMENSION.relative_to(PROJECT)} ({DIMENSION.stat().st_size} B)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.measure:
        return measure()

    if not MEASURED.exists():
        raise SystemExit(f"missing {MEASURED}; run with --measure first")

    pairs = load_pairs()
    anchors, st = build_anchors(pairs)

    print(f"rows                {st['n']}")
    print(f"land fraction       {st['land']:.3f}")
    print(f"coast quantile      {st['q_land']:.3f}")
    print(f"measured cont       {st['c_lo']:+.4f} .. {st['c_hi']:+.4f}")
    print(f"coast at cont       {st['c_mid']:+.4f}")
    print()

    if args.apply:
        return apply(anchors, args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
