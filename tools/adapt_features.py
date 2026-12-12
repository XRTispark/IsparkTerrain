"""Re-anchor vanilla placed_feature heights for the 2048-block container.

Vanilla ore/underground placement rules use absolute or bottom-relative Y values
tuned for a 384-block world (-64..320, surface 63). With this mod's container
(-512..1535) those ranges fall outside the terrain:

    ore_diamond     trapezoid above_bottom -80..80  -> y -592..-432
    monster_room    uniform absolute 0 .. below_top 0
    spring_lava     very_biased_to_bottom above_bottom 0 .. below_top 8

Rewriting rule (plan decision D1), identical for `absolute` and `above_bottom`:

    SURFACE = 0                     # measured terrain p50 after the G1 lift
    k       = (SURFACE - min_y) / 127 = 4.0315
    y_new   = round(SURFACE + (y_van - 63) * k)
    y_new   = clamp(y_new, -512, 1535)
    anchor  = {"above_bottom": y_new + 512}

`below_top` keeps its value: it is relative to the container ceiling, so its
meaning survives the resize.

Only main-world ore and underground structural features are rewritten
(decision D2); surface decoration already tracks WORLD_SURFACE_WG and would
sink if re-anchored. Nether/end features are skipped.

Usage:
    python3 tools/adapt_features.py             # dry run, print table
    python3 tools/adapt_features.py --apply     # write override files
    python3 tools/adapt_features.py --check     # compare disk with a fresh pass
    python3 tools/adapt_features.py --only ore_ # limit to a prefix list

Written files land in
src/main/resources/data/minecraft/worldgen/placed_feature/<name>.json, and
only for features that actually changed.
"""

from __future__ import annotations

import argparse
import json
import math
import pathlib
import zipfile

from adapt_structures import dimension_of, _short

MC_JAR = pathlib.Path.home() / ".gradle/caches/fabric-loom/1.21.4/minecraft-common.jar"
try:
    import _javaenv
    resolved = _javaenv.minecraft_jar(required=False)
    if resolved is not None:
        MC_JAR = resolved
except ImportError:
    pass
FEATURE_PREFIX = "data/minecraft/worldgen/placed_feature/"
BIOME_PREFIX = "data/minecraft/worldgen/biome/"

VANILLA_BOTTOM = -64     # vanilla min_y
VANILLA_SURFACE = 63     # vanilla sea level, the anchor the vanilla bands assume
SURFACE = 0              # this container's measured surface p50 (post-G1)
K = (SURFACE - -512) / (VANILLA_SURFACE - VANILLA_BOTTOM)  # 4.0315
MIN_Y, MAX_Y = -512, 1535
# HeightProvider anchors are checked against [-2032, 2031] by the codec, so
# above_bottom can only reach 2031 (y=1519). Anything above that has to be
# expressed as below_top, otherwise the datapack fails to load
# ("Value 2047 outside of range [-2032:2031]"). ore_emerald hits this: vanilla
# uses below_top:0, i.e. the very top of the container.
MAX_ANCHOR = 2031

# decision D2: ore + underground structural features only
CATEGORIES = (
    ("ore", ("ore",)),
    ("underground", (
        "monster_room", "lake_lava", "spring_lava", "fossil_", "geode",
        "amethyst_geode",
    )),
)

ANCHORS = ("absolute", "above_bottom", "below_top")


def category_of(name: str) -> str | None:
    for label, prefixes in CATEGORIES:
        if name.startswith(prefixes):
            return label
    return None


def feature_biomes(zf: zipfile.ZipFile) -> dict[str, set[str]]:
    """Reverse-map each placed_feature id to the biomes that place it.

    A placed_feature file carries no `biomes` field in 1.21.4: the biome's own
    `features` list is the only place the dimension link shows up.
    """
    out: dict[str, set[str]] = {}
    for path in zf.namelist():
        if not (path.startswith(BIOME_PREFIX) and path.endswith(".json")):
            continue
        biome = _short(path[len(BIOME_PREFIX):-len(".json")])
        data = json.loads(zf.read(path))
        for layer in data.get("features", []):
            for ref in layer:
                out.setdefault(_short(ref), set()).add(biome)
    return out


def _anchor_y(node: dict) -> int | None:
    """Vanilla-space Y of a single-key anchor dict, or None for below_top."""
    if "absolute" in node:
        return node["absolute"]
    if "above_bottom" in node:
        return VANILLA_BOTTOM + node["above_bottom"]
    return None


def _is_anchor(node) -> bool:
    return (
        isinstance(node, dict)
        and len(node) == 1
        and next(iter(node)) in ANCHORS
        and isinstance(next(iter(node.values())), int)
    )


def convert_y(y_van: int) -> int:
    y = math.floor(SURFACE + (y_van - VANILLA_SURFACE) * K + 0.5)
    return max(MIN_Y, min(MAX_Y, y))


def rewrite(node):
    """Recursively re-anchor every `absolute`/`above_bottom` anchor in node.

    Returns (new_node, changed, notes). `notes` collects why something was left
    alone ("below_top").
    """
    if isinstance(node, list):
        out, changed, notes = [], False, []
        for item in node:
            new, c, note = rewrite(item)
            out.append(new)
            changed |= c
            notes += note
        return out, changed, notes

    if not isinstance(node, dict):
        return node, False, []

    if _is_anchor(node):
        y_van = _anchor_y(node)
        if y_van is None:
            return node, False, ["below_top"]
        y_new = convert_y(y_van)
        above = y_new - MIN_Y
        if above > MAX_ANCHOR:
            return {"below_top": MAX_Y - y_new}, True, []
        return {"above_bottom": above}, True, []

    out, changed, notes = {}, False, []
    for key, value in node.items():
        new, c, note = rewrite(value)
        out[key] = new
        changed |= c
        notes += note
    return out, changed, notes


def fmt(node) -> str:
    """One-line, prefix-free rendering of a height provider."""
    text = json.dumps(node, separators=(",", ":"), sort_keys=True)
    return text.replace("minecraft:", "").replace('"', "").replace("{", "").replace("}", "")


def height_ranges(data: dict):
    """Yield (placement_entry, height_provider) for height_range modifiers."""
    for entry in data.get("placement", []):
        if isinstance(entry, dict) and entry.get("type") == "minecraft:height_range":
            yield entry, entry.get("height")


def check_disk(dest_dir: pathlib.Path, rewritten, project: pathlib.Path) -> int:
    """Compare the override files on disk with a fresh in-memory pass."""
    expected = {name: data for name, data in rewritten}
    on_disk: dict[str, pathlib.Path] = {}
    if dest_dir.exists():
        for path in dest_dir.rglob("*.json"):
            key = path.relative_to(dest_dir).with_suffix("").as_posix()
            on_disk[key] = path

    problems: list[str] = []
    for name, data in expected.items():
        path = on_disk.pop(name, None)
        if path is None:
            problems.append(f"missing  {name}")
            continue
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append(f"bad json {name}: {exc}")
            continue
        if current != data:
            problems.append(f"differs  {name}")
    for name in sorted(on_disk):
        problems.append(f"stale    {name}")

    if problems:
        print(f"\ncheck: FAILED ({len(problems)} problem(s))")
        for problem in problems:
            print(f"   {problem}")
        print("re-run with --apply to regenerate, then delete stale files")
        return 1
    print(f"\ncheck: PASSED ({len(expected)} placed_feature override(s) match a fresh pass)")
    return 0


def main() -> int:
    global SURFACE, K
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="write the override files")
    ap.add_argument("--check", action="store_true",
                    help="recompute in memory and compare against the files on disk "
                         "(exit 1 on any missing/differing/stale override)")
    ap.add_argument("--only",
        default="",
        help="comma separated name prefixes to process (default: all)",
    )
    ap.add_argument("--surface", type=int, default=SURFACE,
                    help="container surface median the vanilla bands anchor to "
                         f"(default {SURFACE}); pass the freshly measured p50 after a "
                         "height-profile change")
    ap.add_argument("--k", type=float, default=None,
                    help="vertical scale; default (surface - min_y) / 127 so vanilla's "
                         "bottom (-64) maps onto this container's bottom")
    args = ap.parse_args()

    SURFACE = args.surface
    K = args.k if args.k is not None else (SURFACE - MIN_Y) / (VANILLA_SURFACE - VANILLA_BOTTOM)
    print(f"anchor: SURFACE={SURFACE}  k={K:.4f}  "
          f"(vanilla bottom {VANILLA_BOTTOM} -> {convert_y(VANILLA_BOTTOM)}, "
          f"sea {VANILLA_SURFACE} -> {convert_y(VANILLA_SURFACE)})")
    only = tuple(p.strip() for p in args.only.split(",") if p.strip())

    project = pathlib.Path(__file__).resolve().parent.parent
    dest_dir = project / "src/main/resources/data/minecraft/worldgen/placed_feature"

    rows, rewritten, skipped = [], [], []
    counts: dict[str, int] = {}
    with zipfile.ZipFile(MC_JAR) as zf:
        biomes = feature_biomes(zf)
        names = sorted(
            n for n in zf.namelist()
            if n.startswith(FEATURE_PREFIX) and n.endswith(".json")
        )
        for path in names:
            name = path[len(FEATURE_PREFIX):-len(".json")]
            base = name.rsplit("/", 1)[-1]
            data = json.loads(zf.read(path))
            owners = biomes.get(base)
            dim = dimension_of(zf, owners) if owners else "unknown"
            cat = category_of(base)
            heights = list(height_ranges(data))

            if only and not base.startswith(only):
                continue
            if dim != "overworld":
                action = f"skip ({dim})"
            elif cat is None:
                action = "skip (not ore/underground)"
            elif not heights:
                action = "skip (no height_range)"
            else:
                changed_any = False
                for entry, height in heights:
                    before = json.dumps(height, sort_keys=True)
                    old_fmt = fmt(height)
                    new, changed, notes = rewrite(height)
                    if json.dumps(new, sort_keys=True) != before:
                        entry["height"] = new
                        rows.append((name, cat, old_fmt, fmt(new), "rewrite"))
                        changed_any = True
                    else:
                        note = ",".join(sorted(set(notes))) or "no-op"
                        rows.append((name, cat, old_fmt, fmt(new), f"keep ({note})"))
                if changed_any:
                    rewritten.append((name, data))
                    counts[cat] = counts.get(cat, 0) + 1
                else:
                    skipped.append((name, cat, "keep (unchanged)"))
                continue

            skipped.append((name, cat or "-", action))
            rows.append((name, cat or "-", "-", "-", action))

    width = max([len(r[0]) for r in rows] + [9])
    print(f"{'placed_feature'.ljust(width)}  {'class':12}  {'vanilla height':56}  {'new height':56}  action")
    for name, cat, old, new, action in rows:
        print(f"{name.ljust(width)}  {cat:12}  {old:56}  {new:56}  {action}")

    print(f"\n{len(rewritten)} feature file(s) rewritten, {len(skipped)} skipped")
    for cat, _ in CATEGORIES:
        if counts.get(cat):
            print(f"   rewritten {cat}: {counts[cat]}")

    reasons: dict[str, int] = {}
    for _, _, action in skipped:
        reasons[action] = reasons.get(action, 0) + 1
    for action, n in sorted(reasons.items(), key=lambda kv: -kv[1]):
        print(f"   {action}: {n}")

    if args.apply:
        dest_dir.mkdir(parents=True, exist_ok=True)
        for name, data in rewritten:
            out = dest_dir / f"{name}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {out.relative_to(project)}")
    if args.check:
        return check_disk(dest_dir, rewritten, project)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
