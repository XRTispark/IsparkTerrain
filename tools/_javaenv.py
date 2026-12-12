"""Shared path resolution for the offline probe tools.

Every probe compiles a throwaway Java class against the Minecraft classpath and
runs it. Both the JDK and the scratch directory used to live outside the
project (``%APPDATA%\\.minecraft\\runtime`` and the system temp dir); they now
resolve inside the repository so a build never writes to the user profile.

Resolution order for the JDK:
    1. ``ISSPARK_JAVA`` environment variable
    2. ``<project>/toolchain/java-runtime-delta``   (copied in-repo JDK 21)
    3. ``%APPDATA%\\.minecraft\\runtime\\java-runtime-delta``
    4. ``JAVA_HOME``
    5. ``java`` on ``PATH``
"""

from __future__ import annotations

import os
import pathlib
import shutil
import sys

PROJECT = pathlib.Path(__file__).resolve().parent.parent
TOOLCHAIN = PROJECT / "toolchain" / "java-runtime-delta"
SCRATCH = PROJECT / ".tmp"

# launchers are ".exe" on Windows and bare names elsewhere
EXE = ".exe" if os.name == "nt" else ""

_APPDATA_JAVA = pathlib.Path(
    os.path.expandvars(r"%APPDATA%\.minecraft\runtime\java-runtime-delta\bin\java.exe")
)


def _candidates() -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    env = os.environ.get("ISSPARK_JAVA")
    if env:
        out.append(pathlib.Path(os.path.expandvars(env)))
    out.append(TOOLCHAIN / "bin" / f"java{EXE}")
    out.append(_APPDATA_JAVA)
    home = os.environ.get("JAVA_HOME")
    if home:
        out.append(pathlib.Path(home) / "bin" / f"java{EXE}")
    found = shutil.which(f"java{EXE}")
    if found:
        out.append(pathlib.Path(found))
    return out


def java() -> str:
    """Absolute path to a usable java launcher; exits with a hint when none exists."""
    for cand in _candidates():
        if cand.is_file():
            return str(cand)
    sys.exit(
        "no JDK found; expected one of:\n  "
        + "\n  ".join(str(c) for c in _candidates())
        + "\nrun gradlew once to populate toolchain/, or set ISSPARK_JAVA"
    )


def javac() -> str:
    """javac next to :func:`java`, else the one in JAVA_HOME or on PATH."""
    j = pathlib.Path(java())
    exe = j.with_name(f"javac{EXE}")
    if exe.is_file():
        return str(exe)
    home = os.environ.get("JAVA_HOME")
    if home and (pathlib.Path(home) / "bin" / f"javac{EXE}").is_file():
        return str(pathlib.Path(home) / "bin" / f"javac{EXE}")
    found = shutil.which(f"javac{EXE}")
    if found:
        return found
    sys.exit(f"javac not found next to {j}")


def scratch_dir() -> pathlib.Path:
    """Project-local scratch directory (created on demand)."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    return SCRATCH


def minecraft_jar(required: bool = True) -> pathlib.Path | None:
    """Locate the merged vanilla jar that holds worldgen JSON.

    Resolution order: ``ISSPARK_MC_JAR`` -> the in-repo Gradle home ->
    ``~/.gradle`` (the default on Linux/CI) -> any Loom cache copy. The vanilla
    JSON lives only in the jar, so every tool that rewrites worldgen data needs
    this one path.
    """
    env = os.environ.get("ISSPARK_MC_JAR")
    cands = [pathlib.Path(os.path.expandvars(env))] if env else []
    cands.append(PROJECT / ".gradle-home/caches/fabric-loom/1.21.4/minecraft-common.jar")
    cands.append(pathlib.Path.home() / ".gradle/caches/fabric-loom/1.21.4/minecraft-common.jar")
    cands.extend(sorted((PROJECT / ".gradle/loom-cache/minecraftMaven").glob(
        "net/minecraft/minecraft-common-*/*/minecraft-common-*.jar")))
    for cand in cands:
        if cand.is_file():
            return cand
    if not required:
        return None
    sys.exit(
        "no minecraft-common.jar found; expected one of:\n  "
        + "\n  ".join(str(c) for c in cands)
        + "\nrun gradlew once, or set ISSPARK_MC_JAR"
    )


def temp_dir() -> pathlib.Path:
    """Scratch dir suitable for ``tempfile.TemporaryDirectory(dir=...)``."""
    return scratch_dir()


def tempfile_kwargs() -> dict:
    """Keyword args that pin ``tempfile`` inside the project."""
    return {"dir": str(scratch_dir())}


def path(value) -> str:
    """Resolve a CLI path argument against the project root.

    The probe tools hand paths to a Java subprocess whose working directory is
    not the project root, so a relative argument like
    ``src/main/resources/.../overworld.json`` has to be made absolute before it
    is passed on. Absolute inputs are returned unchanged.
    """
    p = pathlib.Path(value)
    if not p.is_absolute():
        p = PROJECT / p
    return str(p)


JAVA = java()
