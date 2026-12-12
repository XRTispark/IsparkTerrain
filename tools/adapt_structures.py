"""Rewrite underground structure start heights for the 2048-block container.

Vanilla places underground structures at absolute Y values tuned for a
384-block world (ancient_city at -27, trial_chambers at -40..-20). This mod's
container runs -512..1535, so those starts land 448 blocks above where the new
terrain puts their biome layer, leaving them floating in mid-air.

Structures that project their start onto a heightmap (villages, pillager
outposts, trail ruins) must keep `absolute`: for those the value is an offset
added to the heightmap, so rewriting it would sink surface structures.

Rewrite rule, identical to tools/regen_worldgen.py's height_provider():
    {"absolute": Y} -> {"above_bottom": Y - (-64)} = Y + 64

Usage:
    python3 tools/adapt_structures.py            # dry run, print table
    python3 tools/adapt_structures.py --apply    # write override files

Only structures that are actually rewritten get written, to
src/main/resources/data/minecraft/worldgen/structure/<name>.json.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import zipfile

MC_JAR = pathlib.Path.home() / ".gradle/caches/fabric-loom/1.21.4/minecraft-common.jar"
try:
    import _javaenv
    resolved = _javaenv.minecraft_jar(required=False)
    if resolved is not None:
        MC_JAR = resolved
except ImportError:
    pass
STRUCT_PREFIX = "data/minecraft/worldgen/structure/"
BIOME_TAG_PREFIX = "data/minecraft/tags/worldgen/biome/"
VANILLA_BOTTOM = -64

NETHER_BIOMES = {
    "nether_wastes", "soul_sand_valley", "crimson_forest", "warped_forest",
    "basalt_deltas",
}
END_BIOMES = {
    "the_end", "small_end_islands", "end_midlands", "end_highlands", "end_barrens",
}


def _short(ref: str) -> str:
    return ref.split(":", 1)[1] if ":" in ref else ref


def resolve_biomes(zf: zipfile.ZipFile, ref: str, seen: set[str] | None = None) -> set[str]:
    """Expand a biome list / tag reference into plain biome ids."""
    seen = seen or set()
    if ref in seen:
        return set()
    seen.add(ref)
    if ref.startswith("#"):
        path = f"{BIOME_TAG_PREFIX}{_short(ref)}.json"
        if path not in zf.namelist():
            return set()
        tag = json.loads(zf.read(path))
        out: set[str] = set()
        for value in tag.get("values", []):
            if isinstance(value, dict):
                value = value["id"]
            out |= resolve_biomes(zf, value, seen)
        return out
    return {_short(ref)}


def dimension_of(zf: zipfile.ZipFile, biomes) -> str:
    if isinstance(biomes, str):
        resolved = resolve_biomes(zf, biomes)
    else:
        resolved = {_short(b) for b in biomes}
    if resolved and resolved <= NETHER_BIOMES:
        return "nether"
    if resolved and resolved <= END_BIOMES:
        return "end"
    return "overworld"


def convert(node):
    """Return the container-relative form of a height provider, or None."""
    if not isinstance(node, dict):
        return None
    if "absolute" in node:
        return {"above_bottom": node["absolute"] - VANILLA_BOTTOM}
    if node.get("type") == "minecraft:uniform":
        lo = convert(node.get("min_inclusive", {}))
        hi = convert(node.get("max_inclusive", {}))
        if lo is None or hi is None:
            return None
        return {
            "type": "minecraft:uniform",
            "max_inclusive": hi,
            "min_inclusive": lo,
        }
    return None


def describe(node) -> str:
    return json.dumps(node, sort_keys=True) if node is not None else "-"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the override files")
    args = ap.parse_args()

    project = pathlib.Path(__file__).resolve().parent.parent
    dest_dir = project / "src/main/resources/data/minecraft/worldgen/structure"

    rows = []
    rewritten = []
    with zipfile.ZipFile(MC_JAR) as zf:
        names = sorted(
            n for n in zf.namelist()
            if n.startswith(STRUCT_PREFIX) and n.endswith(".json")
        )
        for path in names:
            name = path[len(STRUCT_PREFIX):-len(".json")]
            if "/" in name:
                continue
            data = json.loads(zf.read(path))
            start = data.get("start_height")
            heightmap = data.get("project_start_to_heightmap")
            dim = dimension_of(zf, data.get("biomes", []))

            if dim != "overworld":
                action = f"skip ({dim})"
            elif heightmap:
                action = f"skip (heightmap {heightmap})"
            elif start is None:
                action = "skip (no start_height; code decides)"
            else:
                new = convert(start)
                if new is None:
                    action = "skip (no absolute value)"
                else:
                    action = "rewrite"
                    data["start_height"] = new
                    rewritten.append((name, new, data))

            rows.append((name, describe(start), heightmap or "-", dim, action))

    width = max(len(r[0]) for r in rows)
    print(f"{'structure'.ljust(width)}  {'start_height':46}  {'heightmap':22}  {'dim':9}  action")
    for name, start, hm, dim, action in rows:
        print(f"{name.ljust(width)}  {start:46}  {hm:22}  {dim:9}  {action}")

    print(f"\n{len(rewritten)} structure(s) rewritten, {len(rows) - len(rewritten)} skipped")
    for name, new, _ in rewritten:
        print(f"   {name}: start_height -> {describe(new)}")

    if args.apply:
        dest_dir.mkdir(parents=True, exist_ok=True)
        for name, _, data in rewritten:
            out = dest_dir / f"{name}.json"
            out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {out.relative_to(project)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
