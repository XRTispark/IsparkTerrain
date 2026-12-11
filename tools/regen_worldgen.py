"""Regenerate IsparkTerrain's worldgen data from pristine vanilla, remapped onto
the tall world container.

The vanilla overworld fills a 384-block band (min_y=-64). This project widens the
container to min_y=-128, height=640. Widening the container alone is not enough:
terrain height is driven by absolute-Y density functions, so the terrain still
stops at y=256 and the extra space stays empty air.

This script applies a single affine remap to every absolute-Y construct:

    y_new = MIN_Y_NEW + (y_old - MIN_Y_OLD) * (HEIGHT_NEW / HEIGHT_OLD)

with MIN_Y_OLD=-64, HEIGHT_OLD=384, MIN_Y_NEW=-128, HEIGHT_NEW=640.

Everything scales by the same factor, so the terrain keeps its vanilla character
(rivers, coasts, mountains) while standing 5/3 as tall. sea_level is remapped by
the same transform so oceans stay at the same relative depth.

Sources are always read from the vanilla jar, never from the project, so this is
idempotent and safe to re-run after changing the target height.

Usage:
    python tools/regen_worldgen.py [--height 640] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import sys
import tempfile
import zipfile

import _javaenv

MIN_Y_OLD = -64
HEIGHT_OLD = 384
SEA_LEVEL_OLD = 63

MC_JAR = (
    _javaenv.PROJECT
    / ".gradle-home/caches/fabric-loom/1.21.4/minecraft-common.jar"
)

DATA_ROOT = "data/minecraft/worldgen"

# Source terrain preset to build on.
#
# "overworld" is the default gentle terrain; scaled affinely to 640 it peaks
# around y=265 and leaves the top third of the container empty.
#
# "amplified" is vanilla's own mountainous preset. It raises the noise
# amplitudes and pushes the density fade-out from 240..256 up to 304..320, so
# after the same scaling it peaks near y=455 and fills the container. It shares
# surface_rule / aquifers / spawn_target / sea_level with the default preset, so
# switching to it only changes how tall the terrain gets.
PRESET = "amplified"
PRESET_PREFIX = "overworld" if PRESET == "overworld" else "overworld_amplified"
SETTINGS_FILE = "overworld.json" if PRESET == "overworld" else "amplified.json"

# Vanilla density-function files that encode absolute Y and therefore must be
# overridden alongside the noise settings. Established by scanning every
# overworld density function for y_clamped_gradient / range_choice-on-y.
DENSITY_FUNCTIONS = [
    "overworld/depth.json",
    "overworld/caves/entrances.json",
    "overworld/caves/spaghetti_2d.json",
    "overworld/caves/noodle.json",
]

# Files belonging to the chosen preset that the router references directly.
PRESET_FUNCTIONS = [
    "depth.json",
    "factor.json",
    "jaggedness.json",
    "offset.json",
    "sloped_cheese.json",
]


class Remapper:
    def __init__(self, min_y_new: int, height_new: int):
        self.min_y_new = min_y_new
        self.height_new = height_new
        self.scale = height_new / HEIGHT_OLD
        self.changes: list[str] = []

    def y(self, value: float, where: str) -> int:
        out = self.min_y_new + (float(value) - MIN_Y_OLD) * self.scale
        out = int(round(out))
        self.changes.append(f"{where}: {value} -> {out}")
        return out

    def walk(self, node, path: str):
        """Recursively remap absolute-Y constructs."""
        if isinstance(node, dict):
            t = node.get("type")

            if t == "minecraft:y_clamped_gradient":
                node["from_y"] = self.y(node["from_y"], f"{path}.from_y")
                node["to_y"] = self.y(node["to_y"], f"{path}.to_y")

            # range_choice on the raw Y coordinate, e.g. ore veins (-60..51).
            if t == "minecraft:range_choice" and node.get("input") == "minecraft:y":
                if isinstance(node.get("min_inclusive"), (int, float)):
                    node["min_inclusive"] = self.y(
                        node["min_inclusive"], f"{path}.min_inclusive"
                    )
                if isinstance(node.get("max_exclusive"), (int, float)):
                    node["max_exclusive"] = self.y(
                        node["max_exclusive"], f"{path}.max_exclusive"
                    )

            for k, v in node.items():
                if isinstance(v, (dict, list)):
                    self.walk(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                self.walk(v, f"{path}[{i}]")

    def height_provider(self, prov, where: str):
        """Remap a surface-rule HeightProvider.

        Surface rules pin their bands with one of three forms:
          {"absolute": Y}      an absolute world height anchored to vanilla's
                               min_y=-64, so it must follow the container
          {"above_bottom": N}  N blocks above min_y -- already container-relative
          {"below_top": N}     N blocks below the ceiling -- already relative

        Only "absolute" encodes vanilla's world floor, so only it is rewritten.
        It becomes "above_bottom" with the same distance from the floor, which
        keeps the band's vanilla thickness at any container height.
        """
        if not isinstance(prov, dict):
            return
        if "absolute" in prov and isinstance(prov["absolute"], (int, float)):
            old = prov["absolute"]
            above = int(round(old - MIN_Y_OLD))
            self.changes.append(f"{where}: absolute {old} -> above_bottom {above}")
            prov.clear()
            prov["above_bottom"] = above

    def walk_surface(self, node, path: str):
        """Remap absolute-Y constructs inside surface_rule trees."""
        if isinstance(node, dict):
            t = node.get("type")

            if t == "minecraft:vertical_gradient":
                for key in ("true_at_and_below", "false_at_and_above"):
                    self.height_provider(node.get(key), f"{path}.{key}")

            if t == "minecraft:y_clamped_gradient":
                node["from_y"] = self.y(node["from_y"], f"{path}.from_y")
                node["to_y"] = self.y(node["to_y"], f"{path}.to_y")

            for k, v in node.items():
                if isinstance(v, (dict, list)):
                    self.walk_surface(v, f"{path}.{k}")
        elif isinstance(node, list):
            for i, v in enumerate(node):
                self.walk_surface(v, f"{path}[{i}]")

    def remap(self, doc: dict, label: str) -> dict:
        self.walk(doc, label)
        return doc

    def remap_surface(self, doc: dict, label: str) -> dict:
        self.walk_surface(doc, label)
        return doc


def load_vanilla(tmp: pathlib.Path) -> pathlib.Path:
    """Extract the vanilla worldgen data we need and return its root."""
    if not MC_JAR.exists():
        raise SystemExit(f"vanilla jar not found: {MC_JAR}")

    root = tmp / "vanilla"
    with zipfile.ZipFile(MC_JAR) as z:
        for name in z.namelist():
            if name.startswith(DATA_ROOT + "/") and name.endswith(".json"):
                z.extract(name, root)
    return root


def write_json(path: pathlib.Path, doc: dict) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--height", type=int, default=640)
    ap.add_argument("--min-y", type=int, default=-128,
                    help="container bottom; the vanilla 384-band is anchored here")
    ap.add_argument("--preset", choices=["overworld", "amplified"], default=PRESET,
                    help="source terrain preset (default: %(default)s)")
    ap.add_argument("--size-horizontal", type=int, default=None,
                    help="NoiseSettings.size_horizontal (vanilla 1). Raise it to stretch "
                         "terrain horizontally so a tall container keeps sane slopes.")
    ap.add_argument("--size-vertical", type=int, default=None,
                    help="NoiseSettings.size_vertical (vanilla 2).")
    ap.add_argument("--sea-level", type=int, default=None,
                    help="override sea level instead of affine-remapping it")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.height % 16 != 0:
        print("height must be a multiple of 16", file=sys.stderr)
        return 2

    # Minecraft rejects min_y + height > 2032, and height must be <= 4064.
    if args.min_y + args.height > 2032:
        print(f"min_y + height = {args.min_y + args.height} exceeds Minecraft's 2032 limit",
              file=sys.stderr)
        return 2

    if args.preset == "overworld":
        prefix, settings_file = "overworld", "overworld.json"
    else:
        prefix, settings_file = "overworld_amplified", "amplified.json"

    min_y_new = args.min_y
    project = pathlib.Path(__file__).resolve().parent.parent
    resources = project / "src/main/resources/data/minecraft"

    remap = Remapper(min_y_new, args.height)

    with tempfile.TemporaryDirectory(dir=_javaenv.scratch_dir()) as td:
        root = load_vanilla(pathlib.Path(td))
        settings_src = root / DATA_ROOT / "noise_settings" / settings_file
        settings = json.loads(settings_src.read_text(encoding="utf-8-sig"))

        # --- container geometry -------------------------------------------------
        settings["noise"]["min_y"] = min_y_new
        settings["noise"]["height"] = args.height
        if args.size_horizontal is not None:
            settings["noise"]["size_horizontal"] = args.size_horizontal
        if args.size_vertical is not None:
            settings["noise"]["size_vertical"] = args.size_vertical

        # --- sea level follows the same affine map ------------------------------
        old_sea = settings["sea_level"]
        if args.sea_level is not None:
            new_sea = args.sea_level
        else:
            new_sea = int(round(min_y_new + (old_sea - MIN_Y_OLD) * remap.scale))
        settings["sea_level"] = new_sea

        # --- remap every absolute-Y density construct ---------------------------
        remap.remap(settings["noise_router"], "noise_router")

        # --- surface rules pin bands at absolute Y too --------------------------
        remap.remap_surface(settings["surface_rule"], "surface_rule")

        # --- spawn_target is in climate space, leave untouched ------------------

        print(f"preset: {args.preset} (settings/{settings_file}, fn prefix '{prefix}')")
        print(f"container: min_y={min_y_new} height={args.height} "
              f"(top={min_y_new + args.height - 1})")
        print(f"scale factor: {remap.scale:.4f}")
        print(f"sea_level: {old_sea} -> {new_sea}")
        print(f"Y remaps applied: {len(remap.changes)}")
        for c in remap.changes:
            print("   ", c)

        noise_path = resources / "worldgen/noise_settings/overworld.json"
        if args.dry_run:
            print(f"[dry] would write noise_settings ({len(json.dumps(settings))} chars)")
        else:
            n = write_json(noise_path, settings)
            print(f"wrote noise_settings ({n} bytes)")

        # --- density function overrides ----------------------------------------
        for rel in DENSITY_FUNCTIONS:
            src = root / DATA_ROOT / "density_function" / rel
            doc = json.loads(src.read_text(encoding="utf-8-sig"))
            before = len(remap.changes)
            remap.remap(doc, rel)
            touched = len(remap.changes) - before
            dest = resources / "worldgen/density_function" / rel
            if args.dry_run:
                print(f"[dry] would write density_function/{rel} ({touched} y-maps)")
                continue
            write_json(dest, doc)
            print(f"wrote density_function/{rel} ({touched} y-maps)")

        # --- preset-specific functions -----------------------------------------
        # These are referenced by id from the router, so they must be overridden
        # under the same namespace the router points at.
        if args.preset != "overworld":
            for name in PRESET_FUNCTIONS:
                src = root / DATA_ROOT / "density_function" / prefix / name
                if not src.exists():
                    print(f"  (skip missing {prefix}/{name})")
                    continue
                doc = json.loads(src.read_text(encoding="utf-8-sig"))
                before = len(remap.changes)
                remap.remap(doc, name)
                touched = len(remap.changes) - before
                dest = (resources / "worldgen/density_function" / prefix / name)
                if args.dry_run:
                    print(f"[dry] would write density_function/{prefix}/{name} ({touched} y-maps)")
                    continue
                write_json(dest, doc)
                print(f"wrote density_function/{prefix}/{name} ({touched} y-maps)")

        # --- dimension_type ----------------------------------------------------
        dt = {
            "ambient_light": 0.0,
            "bed_works": True,
            "coordinate_scale": 1.0,
            "effects": "minecraft:overworld",
            "has_ceiling": False,
            "has_raids": True,
            "has_skylight": True,
            "height": args.height,
            "infiniburn": "#minecraft:infiniburn_overworld",
            "logical_height": args.height,
            "min_y": min_y_new,
            "monster_spawn_block_light_limit": 0,
            "monster_spawn_light_level": {
                "type": "minecraft:uniform",
                "max_inclusive": 7,
                "min_inclusive": 0,
            },
            "natural": True,
            "piglin_safe": False,
            "respawn_anchor_works": False,
            "ultrawarm": False,
        }
        if not args.dry_run:
            write_json(resources / "dimension_type/overworld.json", dt)
        print(f"dimension_type: min_y={min_y_new} height={args.height} "
              f"logical_height={args.height}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
