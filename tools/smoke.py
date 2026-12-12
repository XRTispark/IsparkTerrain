"""Fast sanity checks for the dataship + toolchain; safe to run in CI.

The 9216-column probe takes ~11 minutes, so nothing here samples terrain. It
only catches the failures that have actually happened in this repository:

    * a tool no longer compiles (`py_compile`)
    * a JSON file with a BOM, a trailing comma, or wrong encoding
    * a structure JSON that kept vanilla's small-Y `start_height` after the
      container moved to min_y=-512 (the "abandoned mineshaft in the sky" bug)
    * a placed_feature override that no longer matches `adapt_features.py`
    * `build/probe-cp.txt` pointing at jars that no longer exist (the probe then
      dies with `Codec not found`)
    * `expand_density.py` failing to resolve a density-function reference

Usage:
    python tools/smoke.py
    python tools/smoke.py --skip-expand     # no probe classpath needed
"""

from __future__ import annotations

import argparse
import json
import pathlib
import py_compile
import subprocess
import sys
import tempfile

import _javaenv

PROJECT = pathlib.Path(__file__).resolve().parent.parent
TOOLS = PROJECT / "tools"
RESOURCES = PROJECT / "src" / "main" / "resources"
PROBE_CP = PROJECT / "build" / "probe-cp.txt"
SETTINGS = RESOURCES / "data/minecraft/worldgen/noise_settings/overworld.json"

BOM = b"\xef\xbb\xbf"


class Report:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.notes: list[str] = []

    def ok(self, name: str, detail: str = "") -> None:
        print(f"  ok    {name}" + (f"  ({detail})" if detail else ""))

    def fail(self, name: str, detail: str) -> None:
        print(f"  FAIL  {name}  {detail}")
        self.failures.append(f"{name}: {detail}")

    def skip(self, name: str, detail: str) -> None:
        print(f"  skip  {name}  ({detail})")
        self.notes.append(f"{name}: {detail}")


def check_py_compile(rep: Report) -> None:
    print("py_compile")
    bad = 0
    files = sorted(TOOLS.glob("*.py"))
    for f in files:
        try:
            py_compile.compile(str(f), doraise=True, cfile=str(f.with_suffix(".pyc.tmp")))
        except py_compile.PyCompileError as exc:
            bad += 1
            rep.fail(f.name, str(exc).splitlines()[-1])
        finally:
            f.with_suffix(".pyc.tmp").unlink(missing_ok=True)
    if not bad:
        rep.ok("tools/*.py", f"{len(files)} files")


def check_json(rep: Report) -> None:
    print("json")
    bad = 0
    files = sorted(RESOURCES.rglob("*.json"))
    for f in files:
        rel = f.relative_to(RESOURCES)
        raw = f.read_bytes()
        if raw.startswith(BOM):
            bad += 1
            rep.fail(rel.as_posix(), "starts with a UTF-8 BOM")
            continue
        try:
            json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            bad += 1
            rep.fail(rel.as_posix(), str(exc))
    if not bad:
        rep.ok("src/main/resources/**/*.json", f"{len(files)} files")


def check_structures(rep: Report) -> None:
    """No structure may keep a vanilla absolute start_height in the old band.

    Vanilla anchors `ancient_city`/`mineshaft`/`stronghold` at Y -27 or -40..-20.
    This pack moved the container to min_y=-512, so those anchors would bury the
    structures relative to the new surface; every override has to use
    `above_bottom` (or a Y that was re-derived for the taller container).
    """
    print("structures")
    files = sorted((RESOURCES / "data/minecraft/worldgen/structure").glob("*.json"))
    if not files:
        rep.skip("structure/*.json", "none")
        return
    legacy = range(-40, -19)
    bad = 0
    for f in files:
        data = json.loads(f.read_text(encoding="utf-8"))
        sh = data.get("start_height")
        if isinstance(sh, dict) and "absolute" in sh:
            y = sh["absolute"]
            if isinstance(y, int) and y in legacy:
                bad += 1
                rep.fail(f.name, f"start_height.absolute={y} still in vanilla band {-40}..{-20}")
    if not bad:
        rep.ok("structure/*.json", f"{len(files)} files, no legacy absolute Y")


def check_features(rep: Report) -> None:
    """The 35 placed_feature overrides must match a fresh anchoring pass.

    `adapt_features.py` used to default to the pre-G1 surface median, so an
    accidental `--apply` would silently re-anchor every ore band 228 blocks
    too low. The check re-derives them in memory and diffs against the disk.
    """
    print("placed_feature anchoring")
    if _javaenv.minecraft_jar(required=False) is None:
        rep.skip("adapt_features.py --check", "no minecraft-common.jar yet; run the build first")
        return
    proc = subprocess.run(
        [sys.executable, str(TOOLS / "adapt_features.py"), "--check"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    tail = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    if proc.returncode != 0:
        detail = tail[-1] if tail else proc.stderr.strip().splitlines()[-1]
        rep.fail("adapt_features.py --check", detail[:200])
        return
    summary = next((line for line in reversed(tail) if line.startswith("check:")), "check: PASSED")
    rep.ok("adapt_features.py --check", summary.removeprefix("check: ").strip())


def check_probe_cp(rep: Report) -> bool:
    print("probe classpath")
    if not PROBE_CP.exists():
        rep.skip("build/probe-cp.txt", "missing; run ./gradlew printProbeClasspath")
        return False
    entries = [e for e in PROBE_CP.read_text(encoding="utf-8").strip().split(":") if e]
    missing = [e for e in entries if not pathlib.Path(e).exists()]
    if missing:
        rep.fail("build/probe-cp.txt",
                 f"{len(missing)}/{len(entries)} paths gone; run ./gradlew printProbeClasspath")
        for m in missing[:3]:
            print(f"          {m}")
        return False
    rep.ok("build/probe-cp.txt", f"{len(entries)} jars exist")
    return True


def check_expand(rep: Report, have_cp: bool) -> None:
    print("density expansion")
    if not have_cp:
        rep.skip("expand_density.py", "no probe classpath")
        return
    with tempfile.TemporaryDirectory(dir=_javaenv.scratch_dir()) as tmp:
        out = pathlib.Path(tmp) / "expanded.json"
        proc = subprocess.run(
            [sys.executable, str(TOOLS / "expand_density.py"),
             "--settings", str(SETTINGS), "--out", str(out)],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            rep.fail("expand_density.py", proc.stderr.strip().splitlines()[-1][:160])
            return
        if "all density-function references resolved" not in proc.stdout:
            rep.fail("expand_density.py", proc.stdout.strip().splitlines()[-1][:160])
            return
        try:
            data = json.loads(out.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            rep.fail("expand_density.py", f"output is not JSON: {exc}")
            return
        router = data.get("noise_router", {})
        leftovers = [k for k, v in router.items() if isinstance(v, str)]
        if leftovers:
            rep.fail("expand_density.py", f"unexpanded router keys: {', '.join(leftovers)}")
            return
        for key in ("final_density", "initial_density_without_jaggedness", "depth"):
            if key not in router:
                rep.fail("expand_density.py", f"noise_router.{key} missing")
                return
        rep.ok("expand_density.py", f"noise_router.{len(router)} keys inlined")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-expand", action="store_true",
                    help="do not run expand_density.py (no classpath required)")
    args = ap.parse_args()

    rep = Report()
    check_py_compile(rep)
    check_json(rep)
    check_structures(rep)
    check_features(rep)
    have_cp = check_probe_cp(rep)
    if not args.skip_expand:
        check_expand(rep, have_cp)

    print()
    if rep.failures:
        print(f"smoke: FAILED ({len(rep.failures)} problem(s))")
        for f in rep.failures:
            print(f"  - {f}")
        return 1
    if rep.notes:
        print(f"smoke: PASSED with {len(rep.notes)} skipped check(s)")
        for n in rep.notes:
            print(f"  - {n}")
    else:
        print("smoke: PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
