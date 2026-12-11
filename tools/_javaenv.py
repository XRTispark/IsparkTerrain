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
"""

from __future__ import annotations

import os
import pathlib
import shutil
import sys
import tempfile

PROJECT = pathlib.Path(__file__).resolve().parent.parent
TOOLCHAIN = PROJECT / "toolchain" / "java-runtime-delta"
SCRATCH = PROJECT / ".tmp"

_APPDATA_JAVA = pathlib.Path(
    os.path.expandvars(r"%APPDATA%\.minecraft\runtime\java-runtime-delta\bin\java.exe")
)


def _candidates() -> list[pathlib.Path]:
    out: list[pathlib.Path] = []
    env = os.environ.get("ISSPARK_JAVA")
    if env:
        out.append(pathlib.Path(os.path.expandvars(env)))
    out.append(TOOLCHAIN / "bin" / "java.exe")
    out.append(_APPDATA_JAVA)
    home = os.environ.get("JAVA_HOME")
    if home:
        out.append(pathlib.Path(home) / "bin" / "java.exe")
    return out


def java() -> str:
    """Absolute path to a usable java.exe; exits with a hint when none exists."""
    for cand in _candidates():
        if cand.is_file():
            return str(cand)
    sys.exit(
        "no JDK found; expected one of:\n  "
        + "\n  ".join(str(c) for c in _candidates())
        + "\nrun gradlew.bat once to populate toolchain/, or set ISSPARK_JAVA"
    )


def javac() -> str:
    """javac.exe next to :func:`java`, or the one in JAVA_HOME."""
    j = pathlib.Path(java())
    exe = j.with_name("javac.exe")
    if exe.is_file():
        return str(exe)
    home = os.environ.get("JAVA_HOME")
    if home and (pathlib.Path(home) / "bin" / "javac.exe").is_file():
        return str(pathlib.Path(home) / "bin" / "javac.exe")
    found = shutil.which("javac")
    if found:
        return found
    sys.exit(f"javac not found next to {j}")


def scratch_dir() -> pathlib.Path:
    """Project-local scratch directory (created on demand)."""
    SCRATCH.mkdir(parents=True, exist_ok=True)
    return SCRATCH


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
