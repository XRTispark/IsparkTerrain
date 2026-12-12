"""First-person / map renders of a saved world box, for visual verification.

Reads blocks straight out of `region/*.mca` (no client needed), so it can be run
on a headless CI box after `gradlew runServer` + `forceload`.

    # eye-level shot from inside the box
    python tools/render_eye.py --box -3248 -3152 -4528 -4432 --y 40 240 \
        --cam -3178 172 -4458 --look -55 -16 -6 --out build/eye.png

    # top-down map (1 px = 1 block, scaled)
    python tools/render_eye.py --box ... --map --out build/top.png

    # vertical slice at a fixed z
    python tools/render_eye.py --box ... --slice -4480 --out build/slice.png

Things it does *not* do: lighting, textures, block models, water translucency
beyond a flat tint. It answers "what is the shape", not "how does the client look".
Anything outside the box renders as sky, so the horizon is the box edge.
"""

from __future__ import annotations

import argparse
import pathlib
import sys

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from read_world import read_region  # noqa: E402

CODE = {
    "minecraft:air": 0, "minecraft:cave_air": 0, "minecraft:void_air": 0,
    "minecraft:water": 2, "minecraft:lava": 9,
    "minecraft:stone": 1, "minecraft:granite": 1, "minecraft:diorite": 1,
    "minecraft:andesite": 1, "minecraft:deepslate": 1, "minecraft:tuff": 1,
    "minecraft:calcite": 1,
    "minecraft:gravel": 3, "minecraft:dirt": 4, "minecraft:coarse_dirt": 4,
    "minecraft:grass_block": 5, "minecraft:sand": 6,
    "minecraft:snow_block": 8, "minecraft:ice": 10,
}
COLOUR = {
    0: (150, 190, 230), 1: (128, 128, 128), 2: (30, 80, 150), 3: (150, 140, 120),
    4: (120, 86, 54), 5: (74, 122, 58), 6: (216, 207, 154), 7: (47, 107, 47),
    8: (240, 240, 245), 9: (208, 90, 32), 10: (168, 216, 240), 11: (106, 74, 42),
    12: (176, 176, 192), 13: (102, 102, 102),
}


def code_of(name: str) -> int:
    if name in CODE:
        return CODE[name]
    if name.endswith("_ore"):
        return 12
    if name.endswith("_leaves") or name.endswith("_sapling"):
        return 7
    if name.endswith("_log") or name.endswith("_wood"):
        return 11
    return 13


def load_box(world: pathlib.Path, x0: int, x1: int, z0: int, z1: int, y0: int, y1: int):
    box = np.zeros((x1 - x0, z1 - z0, y1 - y0), dtype=np.uint8)
    chunks: dict[tuple[int, int], dict] = {}
    for cx in range(x0 >> 4, ((x1 - 1) >> 4) + 1):
        for cz in range(z0 >> 4, ((z1 - 1) >> 4) + 1):
            key = (cx >> 5, cz >> 5)
            if key not in chunks:
                path = world / "region" / f"r.{key[0]}.{key[1]}.mca"
                for cxx, czz, nbt in (read_region(path) if path.exists() else []):
                    chunks[(cxx, czz)] = nbt
                chunks.setdefault(key, {})  # remember the region was scanned
            nbt = chunks.get((cx, cz))
            if not isinstance(nbt, dict) or "sections" not in nbt:
                continue
            for section in nbt["sections"]:
                raw_y = section.get("Y")
                if raw_y is None:
                    continue
                base = (raw_y - 256 if raw_y > 127 else raw_y) * 16
                if base + 16 <= y0 or base >= y1:
                    continue
                states = section.get("block_states") or {}
                palette = states.get("palette") or []
                if not palette:
                    continue
                codes = np.array([code_of(p.get("Name", "?")) for p in palette], dtype=np.uint8)
                data = states.get("data")
                if data is None:
                    sec = np.full((16, 16, 16), codes[0], dtype=np.uint8)
                else:
                    bits = max(4, (len(palette) - 1).bit_length())
                    per, mask = 64 // bits, (1 << bits) - 1
                    idx = np.arange(4096)
                    longs = np.array(data, dtype=np.int64).view(np.uint64)
                    pi = (longs[idx // per] >> ((idx % per) * bits).astype(np.uint64)) & np.uint64(mask)
                    sec = codes[np.minimum(pi.astype(np.int64), len(codes) - 1)].reshape(16, 16, 16)
                for ly in range(16):
                    y = base + ly
                    if not y0 <= y < y1:
                        continue
                    # section order is (y, z, x)
                    box[(cx << 4) - x0:(cx << 4) - x0 + 16,
                        (cz << 4) - z0:(cz << 4) - z0 + 16, y - y0] = sec[ly].T
    return box


def shade(codes, ys):
    col = np.zeros(codes.shape + (3,), dtype=float)
    for c, rgb in COLOUR.items():
        col[codes == c] = rgb
    col[(codes == 11)] = COLOUR[11]
    col[(codes != 0) & (codes != 2) & (codes != 1) & (codes > 13)] = (110, 110, 110)
    return col * (0.55 + 0.45 * np.clip((ys - 100) / 200.0, 0, 1))[:, None]


def eye(box, x0, z0, y0, cam, look, w, h, out, step=0.7, far=420.0):
    fov = np.radians(70)
    look = np.array(look, dtype=float)
    look /= np.linalg.norm(look)
    right = np.cross(look, np.array([0.0, 1.0, 0.0]))
    right /= np.linalg.norm(right)
    up = np.cross(right, look)

    sx = (np.arange(w) + 0.5) / w * 2 - 1
    sy = 1 - (np.arange(h) + 0.5) / h * 2
    gx, gy = np.meshgrid(sx, sy)
    tanh = np.tan(fov / 2)
    dirs = look[None, None, :] + gx[..., None] * tanh * right + gy[..., None] * tanh * up
    dirs /= np.linalg.norm(dirs, axis=2, keepdims=True)

    pos = np.broadcast_to(np.array(cam, dtype=float), dirs.shape).copy()
    img = np.tile(np.array([196.0, 220.0, 236.0]), (h, w, 1))
    hit = np.zeros((h, w), bool)
    water = np.zeros((h, w))
    ny = box.shape[2]

    for _ in range(int(far / step)):
        pos += dirs * step
        p = np.floor(pos).astype(int)
        ix, iz, iy = p[..., 0] - x0, p[..., 2] - z0, p[..., 1] - y0
        valid = ((ix >= 0) & (ix < box.shape[0]) & (iz >= 0) & (iz < box.shape[1])
                 & (iy >= 0) & (iy < ny))
        codes = np.zeros((h, w), np.uint8)
        codes[valid] = box[ix[valid], iz[valid], iy[valid]]
        solid = valid & (codes != 0) & (codes != 2) & (codes != 9) & ~hit
        if solid.any():
            img[solid] = shade(codes[solid], pos[..., 1][solid])
            hit |= solid
        water[valid & (codes == 2) & ~hit] += 0.08
        if hit.all():
            break

    depth = np.clip(1 - np.linalg.norm(pos - np.array(cam, float), axis=2) / far, 0, 1)
    img *= (0.78 + 0.22 * depth[..., None])
    a = np.clip(water, 0, 0.92)[..., None]
    img = img * (1 - a) + np.array([32.0, 84.0, 150.0]) * a
    grad = np.linspace(0, 1, h)[:, None, None]
    sky = np.array([120.0, 170.0, 220.0]) * (1 - grad) + np.array([196.0, 220.0, 236.0]) * grad
    img = np.where((~hit)[..., None] & (a < 0.05), sky, img)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(out)


def top(box, y0, sea, out, scale=4):
    nx, nz, _ = box.shape
    img = Image.new("RGB", (nx * scale, nz * scale))
    px = img.load()
    for i in range(nx):
        for j in range(nz):
            col = box[i, j]
            solid = np.nonzero((col != 0) & (col != 2))[0]
            h = (int(solid[-1]) + y0) if len(solid) else None
            if h is None or h < sea:
                c = (30, 80, 150)
            else:
                d = min(1.0, (h - sea) / 120)
                c = (int(70 + 120 * d), int(110 + 90 * d), int(60 + 40 * d))
            for a in range(scale):
                for b in range(scale):
                    px[i * scale + a, j * scale + b] = c
    img.save(out)


def slice_(box, x0, z0, y0, z, sea, out, scale=4):
    nx, ny = box.shape[0], box.shape[2]
    j = z - z0
    im = Image.new("RGB", (nx * scale, ny * scale), (12, 12, 12))
    d = ImageDraw.Draw(im)
    for i in range(nx):
        y = ny - 1
        while y >= 0:
            c = int(box[i, j, y])
            if c == 0:
                y -= 1
                continue
            y2 = y
            while y2 >= 0 and int(box[i, j, y2]) == c:
                y2 -= 1
            col = tuple(min(255, int(v * (0.75 + 0.25 * y / ny))) for v in COLOUR.get(c, (102, 102, 102)))
            d.rectangle([i * scale, (ny - 1 - y) * scale, i * scale + scale - 1,
                         (ny - 1 - y2) * scale - 1], fill=col)
            y = y2
        if y0 <= sea < y0 + ny:
            yy = (ny - 1 - (sea - y0)) * scale
            d.line([i * scale, yy, i * scale + scale - 1, yy], fill=(255, 255, 255))
    im.save(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", default="run/terrain2048")
    ap.add_argument("--box", nargs=4, type=int, required=True,
                    metavar=("X0", "X1", "Z0", "Z1"))
    ap.add_argument("--y", nargs=2, type=int, default=[40, 240], metavar=("Y0", "Y1"))
    ap.add_argument("--sea", type=int, default=165)
    ap.add_argument("--cam", nargs=3, type=float, help="eye position x y z")
    ap.add_argument("--look", nargs=3, type=float, help="look direction dx dy dz")
    ap.add_argument("--size", nargs=2, type=int, default=[480, 270], metavar=("W", "H"))
    ap.add_argument("--map", action="store_true")
    ap.add_argument("--slice", type=int, help="fixed world Z for a vertical slice")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    x0, x1, z0, z1 = a.box
    y0, y1 = a.y
    box = load_box(pathlib.Path(a.world), x0, x1, z0, z1, y0, y1)
    if a.map:
        top(box, y0, a.sea, a.out)
    elif a.slice is not None:
        slice_(box, x0, z0, y0, a.slice, a.sea, a.out)
    else:
        if not a.cam or not a.look:
            raise SystemExit("--cam and --look are required unless --map/--slice")
        eye(box, x0, z0, y0, a.cam, a.look, a.size[0], a.size[1], a.out)
    print(f"wrote {a.out}  box {x1 - x0}x{z1 - z0}x{y1 - y0}  "
          f"filled columns {int((box != 0).any(axis=2).sum())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
