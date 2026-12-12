"""Probe biome climate parameters and the biome they resolve to.

Answers "why is this deep trench showing a land biome" by printing, per sample
point, the six climate parameters the multi_noise selector actually sees, plus
the biome it picks and the terrain surface height for context.

Usage:
    python tools/climate_probe.py --settings src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json \
        --dimension src/main/resources/data/minecraft/dimension/overworld.json \
        --points "344,-952" "3056,-2992" "0,0"
"""

from __future__ import annotations

import argparse
import os
import pathlib
import subprocess
import tempfile

import _javaenv

JAVA = str(_javaenv.java())
PROBE_CP = pathlib.Path(__file__).resolve().parent.parent / "build" / "probe-cp.txt"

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

public class ClimateProbe {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        JsonObject settingsRoot = readJson(args[0]);
        JsonObject dimRoot = readJson(args[1]);

        DynamicOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC
            .parse(ops, settingsRoot).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        // Parse the biome source straight out of the dimension JSON's generator node.
        JsonObject biomeSourceJson = dimRoot.getAsJsonObject("generator").getAsJsonObject("biome_source");
        BiomeSource biomeSource = MultiNoiseBiomeSource.CODEC.codec()
            .parse(ops, biomeSourceJson).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        Climate.Sampler sampler = rs.sampler();
        DensityFunction fd = rs.router().finalDensity();
        DensityFunction ridges = rs.router().ridges();
        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();

        System.out.printf("%-18s %-9s %-9s %-9s %-9s %-9s %-9s %-22s%n",
            "x,z", "cont", "ero", "depth", "weird", "temp", "ridges", "biome (surface)");
        for (int i = 2; i < args.length; i++) {
            String[] parts = args[i].split(",");
            int x = Integer.parseInt(parts[0].trim());
            int z = Integer.parseInt(parts[1].trim());

            // surface height: scan down for first positive density
            int surface = minY;
            for (int y = minY + height - 1; y >= minY; y--) {
                final int by = y;
                DensityFunction.FunctionContext ctx = new DensityFunction.FunctionContext() {
                    public int blockX() { return x; }
                    public int blockY() { return by; }
                    public int blockZ() { return z; }
                };
                if (fd.compute(ctx) > 0.0) { surface = y; break; }
            }

            Climate.TargetPoint tp = sampler.sample(x >> 2, surface >> 2, z >> 2);
            Holder<Biome> biome = biomeSource.getNoiseBiome(x >> 2, surface >> 2, z >> 2, sampler);
            String name = biome.unwrapKey().map(k -> k.location().getPath()).orElse("?");
            final int surfaceY = surface;
            double ridge = ridges.compute(new DensityFunction.FunctionContext() {
                public int blockX() { return x; }
                public int blockY() { return surfaceY; }
                public int blockZ() { return z; }
            });

            System.out.printf("%-18s %-9.3f %-9.3f %-9.3f %-9.3f %-9.3f %-9.3f %-22s  (surface %d)%n",
                x + "," + z,
                Climate.unquantizeCoord(tp.continentalness()),
                Climate.unquantizeCoord(tp.erosion()),
                Climate.unquantizeCoord(tp.depth()),
                Climate.unquantizeCoord(tp.weirdness()),
                Climate.unquantizeCoord(tp.temperature()),
                ridge,
                name, surface);
        }
    }

    static JsonObject readJson(String path) throws IOException {
        try (Reader r = Files.newBufferedReader(Paths.get(path), StandardCharsets.UTF_8)) {
            return JsonParser.parseReader(r).getAsJsonObject();
        }
    }
}
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", required=True)
    ap.add_argument("--dimension", required=True)
    ap.add_argument("--points", nargs="+", required=True, help='x,z pairs, e.g. "344,-952"')
    ap.add_argument("--keep", action="store_true", help="keep the temp dir for debugging")
    args = ap.parse_args()

    if not PROBE_CP.exists():
        raise SystemExit(
            f"missing {PROBE_CP}\nrun: gradlew printProbeClasspath"
        )
    cp = PROBE_CP.read_text(encoding="utf-8").strip()

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="climate_", dir=_javaenv.scratch_dir()))
    java_file = workdir / "ClimateProbe.java"
    java_file.write_text(SRC, encoding="utf-8")

    compiled = subprocess.run(
        [_javaenv.javac(), "-cp", cp, "-d", str(workdir), str(java_file)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if compiled.returncode != 0:
        print(compiled.stdout)
        print(compiled.stderr)
        raise SystemExit("javac failed")

    run = subprocess.run(
        [JAVA, "-Djava.awt.headless=true", "-cp", f"{workdir}{os.pathsep}{cp}",
         "ClimateProbe", _javaenv.path(args.settings), _javaenv.path(args.dimension),
         *args.points],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if run.returncode != 0:
        print(run.stdout)
        print(run.stderr)
        raise SystemExit("probe failed")
    print(run.stdout.strip())

    if not args.keep:
        import shutil
        shutil.rmtree(workdir, ignore_errors=True)
    else:
        print(f"\nkept: {workdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
