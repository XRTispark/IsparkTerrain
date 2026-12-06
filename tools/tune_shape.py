"""Tune the horizontal/vertical scale of the terrain-shaping noise.

Why this exists
---------------
Widening the container from vanilla's 384-block band to 2048 blocks and
affinely remapping every absolute-Y construct keeps the *relative* shape but
stretches the terrain vertically by HEIGHT/384 = 5.33x. Horizontal features stay
the same width, so slopes multiply by the same 5.33x: mountains become walls.

Measured at 256-block sampling, percentage of sampled neighbours steeper than
45 degrees:

    vanilla 384             0.0 %
    shipped 640             5.4 %
    naive 2048 affine      45.4 %   <- a wall, not a mountain

The fix is to widen the features by the same factor the container grew, i.e.
divide the xz_scale of the shaping noise by HEIGHT/384. This script sweeps that
divisor separately for the 3D base noise (which sets ridge/valley relief) and
for the 2D climate noise (which sets continent/ocean arrangement), writes each
variant as a self-contained expanded noise setting, and probes it.

Usage:
    python tools/tune_shape.py            # sweep and report
    python tools/tune_shape.py --apply D  # write variant D as the shipped data
"""

from __future__ import annotations

import argparse
import json
import pathlib
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from regen_worldgen import Remapper, MIN_Y_OLD, MC_JAR, DATA_ROOT  # noqa: E402

PROJECT = pathlib.Path(__file__).resolve().parent.parent
OUT = PROJECT / "build/shape"

CONTAINER_MIN_Y = -512
CONTAINER_HEIGHT = 2048
STRETCH = CONTAINER_HEIGHT / 384  # 5.3333

# Shaping variants. Each entry sets how far to widen the noise in each of the
# three families, as a divisor applied to the vanilla scale.
#
# History worth keeping: G (base_xz 2x, base_y 2x, climate 1x) gave the best
# slope profile (~15% columns over 45 deg, in line with the shipped 640 preset)
# with half the world as land. But widening the 3D relief horizontally also
# makes the same total relief taller, and G's summits landed at y=1528, seven
# blocks under a ceiling of 1535. Since final_density fades to zero in its top
# band, those peaks get clipped into flat plateaus -- not mountains.
# So the later variants trade a little height for headroom.
VARIANTS = [
    ("A", dict(base_xz=1.0, base_y=1.0, climate=1.0)),
    ("B", dict(base_xz=1.0, base_y=1.0, climate=STRETCH)),
    ("C", dict(base_xz=STRETCH, base_y=1.0, climate=1.0)),
    ("D", dict(base_xz=STRETCH, base_y=1.0, climate=STRETCH)),
    ("E", dict(base_xz=STRETCH, base_y=STRETCH, climate=STRETCH)),
    ("F", dict(base_xz=STRETCH * 2, base_y=STRETCH, climate=STRETCH)),
    ("G", dict(base_xz=STRETCH * 2, base_y=STRETCH * 2, climate=STRETCH)),
    ("H", dict(base_xz=STRETCH * 2, base_y=STRETCH * 3, climate=STRETCH * 2)),
    ("I", dict(base_xz=STRETCH * 3, base_y=STRETCH * 3, climate=STRETCH * 2)),
    ("J", dict(base_xz=STRETCH * 2, base_y=STRETCH * 1.5, climate=STRETCH)),
    ("K", dict(base_xz=STRETCH * 2, base_y=STRETCH * 1.25, climate=STRETCH)),
    ("L", dict(base_xz=STRETCH * 2.5, base_y=STRETCH * 1.5, climate=STRETCH * 1.5)),
    ("M", dict(base_xz=STRETCH * 1.5, base_y=STRETCH, climate=STRETCH)),
    ("N", dict(base_xz=STRETCH * 1.25, base_y=STRETCH * 0.75, climate=STRETCH)),
    ("O", dict(base_xz=STRETCH * 1.5, base_y=STRETCH * 1.5, climate=STRETCH)),
]

# Vanilla definitions we may patch, keyed by registry path.
BASE_3D = "overworld/base_3d_noise"
CLIMATE = ["overworld/continents", "overworld/erosion", "overworld/ridges"]
CLIMATE_SHIFTS = ["shift_x", "shift_z"]


def load_vanilla() -> dict[str, dict]:
    """Every vanilla density function, keyed by registry path."""
    prefix = DATA_ROOT + "/density_function/"
    out: dict[str, dict] = {}
    with zipfile.ZipFile(MC_JAR) as z:
        for name in z.namelist():
            if name.startswith(prefix) and name.endswith(".json"):
                rel = name[len(prefix):-len(".json")]
                out[rel] = json.loads(z.read(name).decode("utf-8-sig"))
    return out


def scale_xz(node, divisor: float):
    """Divide every xz_scale in a density-function tree by divisor."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "xz_scale" and isinstance(v, (int, float)):
                out[k] = round(v / divisor, 8)
            else:
                out[k] = scale_xz(v, divisor)
        return out
    if isinstance(node, list):
        return [scale_xz(v, divisor) for v in node]
    return node


def scale_y(node, divisor: float):
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "y_scale" and isinstance(v, (int, float)) and v:
                out[k] = round(v / divisor, 8)
            else:
                out[k] = scale_y(v, divisor)
        return out
    if isinstance(node, list):
        return [scale_y(v, divisor) for v in node]
    return node


def build_variant(vanilla: dict[str, dict], *, base_xz=1.0, base_y=1.0,
                  climate=1.0, tag: str) -> pathlib.Path:
    """Write one expanded, fully-inlined noise setting and return its path."""
    remap = Remapper(CONTAINER_MIN_Y, CONTAINER_HEIGHT)

    # Start from the project's own regenerated settings so the container, sea
    # level and Y remaps match what will actually ship.
    proj_settings = json.loads(
        (PROJECT / "src/main/resources/data/minecraft/worldgen/noise_settings/overworld.json")
        .read_text(encoding="utf-8-sig"))

    # Registry path -> patched definition.
    overrides: dict[str, dict] = {}
    if base_xz != 1.0 or base_y != 1.0:
        d = scale_xz(vanilla[BASE_3D], base_xz) if base_xz != 1.0 else vanilla[BASE_3D]
        if base_y != 1.0:
            d = scale_y(d, base_y)
        overrides[BASE_3D] = d
    if climate != 1.0:
        for path in CLIMATE + CLIMATE_SHIFTS:
            overrides[path] = scale_xz(vanilla[path], climate)

    # Inline everything, preferring our overrides, then the project's own
    # remapped density functions, then pristine vanilla.
    def resolve(ref: str, stack: tuple[str, ...] = ()):
        rel = ref.split(":", 1)[1] if ":" in ref else ref
        if rel in stack:
            raise RuntimeError(f"cycle: {' -> '.join(stack + (rel,))}")
        if rel in overrides:
            return inline(overrides[rel], stack + (rel,))
        proj = PROJECT / "src/main/resources/data/minecraft/worldgen/density_function" / f"{rel}.json"
        if proj.exists():
            return inline(json.loads(proj.read_text(encoding="utf-8-sig")), stack + (rel,))
        if rel in vanilla:
            return inline(vanilla[rel], stack + (rel,))
        raise KeyError(f"unresolved density function: {ref}")

    def inline(node, stack: tuple[str, ...] = ()):
        if isinstance(node, str):
            if ":" in node and "/" in node:
                return resolve(node, stack)
            return node
        if isinstance(node, dict):
            return {k: inline(v, stack) for k, v in node.items()}
        if isinstance(node, list):
            return [inline(v, stack) for v in node]
        return node

    settings = dict(proj_settings)
    settings["noise_router"] = inline(proj_settings["noise_router"])

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"shape_{tag}.json"
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    return path


def probe(path: pathlib.Path, grid: int, spacing: int) -> dict:
    r = subprocess.run(
        [sys.executable, str(PROJECT / "tools/terrain_probe.py"),
         "--settings", str(path),
         "--min-y", str(CONTAINER_MIN_Y),
         "--height", str(CONTAINER_HEIGHT),
         "--grid", str(grid), "--spacing", str(spacing), "--quiet"],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = r.stdout
    out: dict = {"raw": text}
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("surface max"):
            out["max"] = int(s.split(":")[1])
        elif s.startswith("surface p50"):
            out["p50"] = int(s.split(":")[1])
        elif s.startswith("ceiling used"):
            out["ceil"] = float(s.split(":")[1].strip().split("%")[0])
        elif s.startswith("columns steeper"):
            out["steep"] = float(s.split("=")[-1].strip().rstrip("%"))
        elif s.startswith("headroom"):
            out["head"] = int(s.split(":")[1].strip().split()[0])
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=12)
    ap.add_argument("--spacing", type=int, default=512)
    ap.add_argument("--apply", default=None,
                    help="variant tag whose shape should become the shipped data")
    ap.add_argument("--only", default=None,
                    help="comma-separated variant tags to probe (default: all)")
    args = ap.parse_args()

    vanilla = load_vanilla()

    if args.only:
        wanted = {t.strip().upper() for t in args.only.split(",")}
        variants = [v for v in VARIANTS if v[0] in wanted]
        if not variants:
            print(f"no matching variants for --only {args.only}", file=sys.stderr)
            return 2
    else:
        variants = VARIANTS

    print(f"container min_y={CONTAINER_MIN_Y} height={CONTAINER_HEIGHT} "
          f"top={CONTAINER_MIN_Y + CONTAINER_HEIGHT - 1}")
    print(f"vertical stretch vs vanilla: {STRETCH:.3f}x")
    print(f"probing {args.grid}x{args.grid} at {args.spacing}-block spacing\n")
    print(f"{'tag':4} {'base_xz':>8} {'base_y':>7} {'climate':>8} "
          f"{'max':>6} {'p50':>6} {'head':>6} {'ceil%':>7} {'steep%':>7}")

    results = {}
    for tag, cfg in variants:
        path = build_variant(vanilla, tag=tag, **cfg)
        m = probe(path, args.grid, args.spacing)
        results[tag] = (cfg, m)
        print(f"{tag:4} {cfg['base_xz']:8.3f} {cfg['base_y']:7.3f} {cfg['climate']:8.3f} "
              f"{m.get('max', -1):6} {m.get('p50', -1):6} {m.get('head', -1):6} "
              f"{m.get('ceil', -1):7.1f} {m.get('steep', -1):7.1f}")

    print("\nreference: vanilla 384 -> steep 0.0% ; shipped 640 -> steep 5.4%")

    if args.apply:
        cfg, _ = results[args.apply]
        print(f"\napplying variant {args.apply}: {cfg}")
        _write_shipped(vanilla, cfg)
    return 0


def _write_shipped(vanilla: dict[str, dict], cfg: dict) -> None:
    """Persist a chosen variant as project data (real references, not inlined)."""
    df_root = PROJECT / "src/main/resources/data/minecraft/worldgen/density_function"

    def write(rel: str, doc: dict) -> None:
        p = df_root / f"{rel}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  wrote density_function/{rel}.json")

    if cfg["base_xz"] != 1.0 or cfg["base_y"] != 1.0:
        d = scale_xz(vanilla[BASE_3D], cfg["base_xz"]) if cfg["base_xz"] != 1.0 else vanilla[BASE_3D]
        if cfg["base_y"] != 1.0:
            d = scale_y(d, cfg["base_y"])
        write(BASE_3D, d)

    if cfg["climate"] != 1.0:
        for rel in CLIMATE + CLIMATE_SHIFTS:
            write(rel, scale_xz(vanilla[rel], cfg["climate"]))


if __name__ == "__main__":
    raise SystemExit(main())
