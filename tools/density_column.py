"""Dump the raw final-density profile of a single column.

Answers "what does the density function actually say at this x,z" so it can be
compared, block for block, against a decoded region column.
"""
from __future__ import annotations

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile


def _find_jdk_tool(name: str) -> str:
    """Resolve a JDK tool from JAVA_HOME first, then PATH."""
    exe = name + (".exe" if os.name == "nt" else "")
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidate = pathlib.Path(java_home) / "bin" / exe
        if candidate.is_file():
            return str(candidate)
    found = shutil.which(name)
    if found:
        return found
    raise SystemExit(
        f"cannot find {name}; install JDK 21+ and set JAVA_HOME "
        "(e.g. export JAVA_HOME=/path/to/jdk-21)"
    )


JAVA = _find_jdk_tool("java")
JAVAC = _find_jdk_tool("javac")

SRC = r"""
import com.mojang.serialization.*;
import com.google.gson.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import net.minecraft.core.*;
import net.minecraft.core.registries.*;
import net.minecraft.world.level.levelgen.*;

public class DensityColumn {
    public static void main(String[] args) throws Exception {
        net.minecraft.SharedConstants.tryDetectVersion();
        net.minecraft.server.Bootstrap.bootStrap();

        JsonObject root;
        try (Reader r = Files.newBufferedReader(Paths.get(args[0]), StandardCharsets.UTF_8)) {
            root = JsonParser.parseReader(r).getAsJsonObject();
        }
        int x = Integer.parseInt(args[1]);
        int z = Integer.parseInt(args[2]);

        HolderLookup.Provider lookup = net.minecraft.data.registries.VanillaRegistries.createLookup();
        DynamicOps<JsonElement> ops =
            net.minecraft.resources.RegistryOps.<JsonElement>create(JsonOps.INSTANCE, lookup);
        NoiseGeneratorSettings settings = NoiseGeneratorSettings.DIRECT_CODEC.parse(ops, root)
            .getOrThrow(m -> new IllegalStateException(String.valueOf(m)));

        int minY = settings.noiseSettings().minY();
        int height = settings.noiseSettings().height();
        RandomState rs = RandomState.create(settings, lookup.lookupOrThrow(Registries.NOISE), 12345L);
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
}
"""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", required=True)
    ap.add_argument("--x", type=int, required=True)
    ap.add_argument("--z", type=int, required=True)
    args = ap.parse_args()

    cp_file = pathlib.Path("build/probe-cp.txt")
    if not cp_file.exists():
        print("missing build/probe-cp.txt -- run: ./gradlew printProbeClasspath "
              "(Windows: gradlew.bat printProbeClasspath)")
        return 2
    classpath = cp_file.read_text().strip()

    work = pathlib.Path(tempfile.mkdtemp(prefix="dcol_"))
    src = work / "DensityColumn.java"
    src.write_text(SRC)
    javac = JAVAC
    r = subprocess.run([javac, "-cp", classpath, "-d", str(work), str(src)],
                       capture_output=True, text=True, errors="replace")
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        return 3
    r = subprocess.run([JAVA, "-Djava.awt.headless=true", "-cp", f"{work}{os.pathsep}{classpath}",
                        "DensityColumn", args.settings, str(args.x), str(args.z)],
                       capture_output=True, text=True, errors="replace")
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr)
    return r.returncode


if __name__ == "__main__":
    sys.exit(main())
