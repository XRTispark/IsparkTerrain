"""Expand worldgen density-function references into a fully inlined tree.

Minecraft's own codecs resolve `minecraft:overworld/depth` style strings through
a registry. When probing offline that registry is built from vanilla built-in
data, so a mod's data/ overrides are invisible and every measurement silently
reflects vanilla.

This expands those references from an overlay (project overrides first, vanilla
second) so the resulting JSON is self-contained. The probe then measures exactly
what the mod ships.

Usage:
    python tools/expand_density.py --settings <noise_settings.json> --out <expanded.json>
"""

from __future__ import annotations

import argparse
import json
import pathlib
import zipfile

import _javaenv

def _mc_jar() -> pathlib.Path:
    """Old loom layout first, then whatever `printProbeClasspath` actually emitted.

    Loom has moved this jar between `<gradle-home>/caches/fabric-loom/...` and the
    project-local `.gradle/loom-cache/...` across versions/environments; when the
    first path is stale the expansion used to fail with a bare FileNotFoundError.
    """
    old = _javaenv.PROJECT / ".gradle-home/caches/fabric-loom/1.21.4/minecraft-common.jar"
    if old.exists():
        return old
    cp = _javaenv.PROJECT / "build" / "probe-cp.txt"
    if cp.exists():
        for entry in cp.read_text(encoding="utf-8").strip().split(":"):
            if "minecraft-common" in entry and entry.endswith(".jar"):
                return pathlib.Path(entry)
    return old


MC_JAR = _mc_jar()
DF_PREFIX = "data/minecraft/worldgen/density_function/"


class Resolver:
    def __init__(self, overlay_dir: pathlib.Path, project_data: pathlib.Path | None = None):
        self.overlay = overlay_dir
        self.project_data = project_data or overlay_dir.parents[2]
        self.vanilla: dict[str, dict] = {}
        self._load_vanilla()
        self.missing: list[str] = []

    def _load_vanilla(self) -> None:
        with zipfile.ZipFile(MC_JAR) as z:
            for name in z.namelist():
                if name.startswith(DF_PREFIX) and name.endswith(".json"):
                    rel = name[len(DF_PREFIX):-len(".json")]
                    self.vanilla[rel] = json.loads(z.read(name).decode("utf-8-sig"))

    def get(self, ref: str) -> dict | None:
        # "minecraft:overworld/depth" -> "overworld/depth"
        rel = ref.split(":", 1)[1] if ":" in ref else ref
        local = self.overlay / f"{rel}.json"
        if local.exists():
            return json.loads(local.read_text(encoding="utf-8-sig"))
        # Fall back to the project's own data tree before vanilla, so overrides
        # living outside --overlay are still honoured.
        proj = self.project_data / "worldgen/density_function" / f"{rel}.json"
        if proj.exists():
            return json.loads(proj.read_text(encoding="utf-8-sig"))
        if rel in self.vanilla:
            return self.vanilla[rel]
        return None


def expand(node, res: Resolver, stack: tuple[str, ...] = ()):
    """Inline every density-function reference reachable from node."""
    if isinstance(node, str):
        # Only namespace-qualified strings that look like registry paths.
        if ":" in node and "/" in node and not node.startswith("#"):
            if node in stack:
                raise RuntimeError(f"cyclic reference: {' -> '.join(stack + (node,))}")
            target = res.get(node)
            if target is None:
                res.missing.append(node)
                return node
            return expand(target, res, stack + (node,))
        return node
    if isinstance(node, dict):
        return {k: expand(v, res, stack) for k, v in node.items()}
    if isinstance(node, list):
        return [expand(v, res, stack) for v in node]
    return node


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--settings", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--overlay", default="src/main/resources/data/minecraft/worldgen/density_function")
    args = ap.parse_args()

    project = pathlib.Path(__file__).resolve().parent.parent
    res = Resolver(project / args.overlay)

    settings = json.loads(pathlib.Path(args.settings).read_text(encoding="utf-8-sig"))
    settings["noise_router"] = expand(settings["noise_router"], res)

    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(settings, indent=2), encoding="utf-8")

    print(f"expanded -> {out}  ({out.stat().st_size} bytes)")
    if res.missing:
        print("UNRESOLVED references (left as strings):")
        for m in sorted(set(res.missing)):
            print("   ", m)
    else:
        print("all density-function references resolved")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
