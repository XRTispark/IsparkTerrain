"""Sample the biome chosen at every altitude of a column.

Answers "which biome actually occupies y = 900 on a mountain" without loading a
world. The multi_noise selector has no altitude parameter of its own: it sees
continentalness / erosion / depth / weirdness / temperature / humidity only.
In a 2048-block container those inputs stop correlating with height the way
vanilla assumes, so the only honest check is to sample the selector at the
real Y values and look at what comes back.

For each (x, z) the tool first finds the surface with the real final-density
field, then walks from min_y to the top in `--step` blocks and reports the
climate parameters the selector sees plus the biome it resolves to. The
`rel` column (y - surface) is the number that matters: it says how many blocks
below the local surface a biome starts.

Usage:
    python tools/depth_probe.py --settings build/expanded.json \
        --dimension src/main/resources/data/minecraft/dimension/overworld.json \
        --points "0,0" "1200,-800" --step 32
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

public class DepthProbe {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        JsonObject settingsRoot = readJson(args[0]);
        JsonObject dimRoot = readJson(args[1]);
        int step = Integer.parseInt(args[2]);

        DynamicOps<JsonElement> ops = RegistryOps.create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC
            .parse(ops, settingsRoot).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        JsonObject biomeSourceJson = dimRoot.getAsJsonObject("generator").getAsJsonObject("biome_source");
        BiomeSource biomeSource = MultiNoiseBiomeSource.CODEC.codec()
            .parse(ops, biomeSourceJson).getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
        Climate.Sampler sampler = rs.sampler();
        DensityFunction fd = rs.router().finalDensity();
        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();

        System.out.println("x,z,y,rel,cont,ero,depth,weird,temp,hum,biome");
        for (int i = 3; i < args.length; i++) {
            String[] parts = args[i].split(",");
            final int x = Integer.parseInt(parts[0].trim());
            final int z = Integer.parseInt(parts[1].trim());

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

            for (int y = minY; y < minY + height; y += step) {
                Climate.TargetPoint tp = sampler.sample(x >> 2, y >> 2, z >> 2);
                Holder<Biome> biome = biomeSource.getNoiseBiome(x >> 2, y >> 2, z >> 2, sampler);
                String name = biome.unwrapKey().map(k -> k.location().getPath()).orElse("?");
                System.out.printf("%d,%d,%d,%d,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%s%n",
                    x, z, y, y - surface,
                    Climate.unquantizeCoord(tp.continentalness()),
                    Climate.unquantizeCoord(tp.erosion()),
                    Climate.unquantizeCoord(tp.depth()),
                    Climate.unquantizeCoord(tp.weirdness()),
                    Climate.unquantizeCoord(tp.temperature()),
                    Climate.unquantizeCoord(tp.humidity()),
                    name);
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", required=True)
    ap.add_argument("--dimension", required=True)
    ap.add_argument("--points", nargs="+", required=True, help='x,z pairs, e.g. "0,0"')
    ap.add_argument("--step", type=int, default=32)
    ap.add_argument("--csv-out", help="write the CSV here instead of stdout")
    args = ap.parse_args()

    if not PROBE_CP.exists():
        raise SystemExit(f"missing {PROBE_CP}\nrun: gradlew printProbeClasspath")
    cp = PROBE_CP.read_text(encoding="utf-8").strip()

    workdir = pathlib.Path(tempfile.mkdtemp(prefix="depth_", dir=_javaenv.scratch_dir()))
    jf = workdir / "DepthProbe.java"
    jf.write_text(SRC, encoding="utf-8")

    compiled = subprocess.run(
        [_javaenv.javac(), "-cp", cp, "-d", str(workdir), str(jf)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if compiled.returncode != 0:
        print(compiled.stdout)
        print(compiled.stderr)
        raise SystemExit("javac failed")

    run = subprocess.run(
        [JAVA, "-Djava.awt.headless=true", "-cp", f"{workdir}{os.pathsep}{cp}",
         "DepthProbe", _javaenv.path(args.settings), _javaenv.path(args.dimension),
         str(args.step), *args.points],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if run.returncode != 0:
        print(run.stdout)
        print(run.stderr)
        raise SystemExit("probe failed")

    # Minecraft's log4j appends "[hh:mm:ss] [main/INFO]: [STDOUT]: " to every
    # line, so keep only the rows that still parse as our CSV.
    rows = []
    for ln in run.stdout.splitlines():
        marker = "[STDOUT]: "
        if marker in ln:
            ln = ln.split(marker, 1)[1]
        if ln[:1] in "-0123456789" or ln.startswith("x,z,"):
            rows.append(ln)
    csv_text = "".join(r + "\n" for r in rows)

    if args.csv_out:
        out = pathlib.Path(args.csv_out)
        out.write_text(csv_text, encoding="utf-8")
        print(f"wrote {out} ({len(rows) - 1} data rows)")
    else:
        print(csv_text.strip())

    import shutil
    shutil.rmtree(workdir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
