"""Read real surface heights out of a generated world's region files.

This is the end-to-end check that closes the loop: the offline probe replays the
density functions through Minecraft's own codec, but only a real generated world
proves the mod's data packs load and the terrain actually lands where expected.

Region format (Anvil): <region>/r.<rx>.<rz>.mca, 32x32 chunks, each chunk a
4 KiB-aligned sector. Header is two 4096-entry tables: 4-byte location
(3-byte sector offset + 1-byte sector count) then 4-byte timestamps. Each chunk
is a zlib/gzip-compressed NBT compound. We only need the heightmaps, which
Minecraft stores as a MOTION_BLOCKING long array, plus the chunk's y positions.

Usage:
    python tools/read_world.py --world run/terrain2048 [--csv out.csv]
"""

from __future__ import annotations

import argparse
import gzip
import io
import pathlib
import struct
import sys
import zlib

# NBT tag ids
TAG_END, TAG_BYTE, TAG_SHORT, TAG_INT, TAG_LONG = 0, 1, 2, 3, 4
TAG_FLOAT, TAG_DOUBLE, TAG_BYTE_ARRAY, TAG_STRING = 5, 6, 7, 8
TAG_LIST, TAG_COMPOUND, TAG_INT_ARRAY, TAG_LONG_ARRAY = 9, 10, 11, 12


class Reader:
    def __init__(self, data: bytes):
        self.d = data
        self.i = 0

    def u1(self) -> int:
        v = self.d[self.i]
        self.i += 1
        return v

    def u2(self) -> int:
        v = struct.unpack_from(">H", self.d, self.i)[0]
        self.i += 2
        return v

    def i4(self) -> int:
        v = struct.unpack_from(">i", self.d, self.i)[0]
        self.i += 4
        return v

    def i8(self) -> int:
        v = struct.unpack_from(">q", self.d, self.i)[0]
        self.i += 8
        return v

    def f4(self) -> float:
        v = struct.unpack_from(">f", self.d, self.i)[0]
        self.i += 4
        return v

    def f8(self) -> float:
        v = struct.unpack_from(">d", self.d, self.i)[0]
        self.i += 8
        return v

    def string(self) -> str:
        n = self.u2()
        v = self.d[self.i:self.i + n].decode("utf-8", "replace")
        self.i += n
        return v


def parse_payload(r: Reader, tag: int):
    if tag == TAG_BYTE:
        return r.u1()
    if tag == TAG_SHORT:
        return r.u2()
    if tag == TAG_INT:
        return r.i4()
    if tag == TAG_LONG:
        return r.i8()
    if tag == TAG_FLOAT:
        return r.f4()
    if tag == TAG_DOUBLE:
        return r.f8()
    if tag == TAG_BYTE_ARRAY:
        n = r.i4()
        v = r.d[r.i:r.i + n]
        r.i += n
        return v
    if tag == TAG_STRING:
        return r.string()
    if tag == TAG_LIST:
        sub = r.u1()
        n = r.i4()
        return [parse_payload(r, sub) for _ in range(n)]
    if tag == TAG_COMPOUND:
        out = {}
        while True:
            t = r.u1()
            if t == TAG_END:
                return out
            name = r.string()
            out[name] = parse_payload(r, t)
    if tag == TAG_INT_ARRAY:
        n = r.i4()
        v = struct.unpack_from(f">{n}i", r.d, r.i)
        r.i += 4 * n
        return v
    if tag == TAG_LONG_ARRAY:
        n = r.i4()
        v = struct.unpack_from(f">{n}q", r.d, r.i)
        r.i += 8 * n
        return v
    raise ValueError(f"bad tag {tag}")


def parse_nbt(raw: bytes) -> dict:
    r = Reader(raw)
    t = r.u1()
    if t != TAG_COMPOUND:
        return {}
    r.string()
    return parse_payload(r, TAG_COMPOUND)


def decode_chunk(blob: bytes) -> dict | None:
    for opener in (lambda b: zlib.decompress(b), lambda b: gzip.decompress(b)):
        try:
            data = opener(blob)
            break
        except Exception:
            data = None
    if data is None:
        return None
    try:
        return parse_nbt(data)
    except Exception:
        return None


def read_region(path: pathlib.Path) -> list[tuple[int, int, dict]]:
    """Yield (chunk_x, chunk_z, nbt) for every present chunk in one region file."""
    out = []
    if not path.exists() or path.stat().st_size == 0:
        return out
    rx, rz = [int(v) for v in path.stem.split(".")[1:3]]
    with path.open("rb") as fh:
        header = fh.read(4096)
        if len(header) < 4096:
            return out
        for idx in range(1024):
            off = int.from_bytes(header[idx * 4:idx * 4 + 3], "big")
            count = header[idx * 4 + 3]
            if off == 0 or count == 0:
                continue
            fh.seek(off * 4096)
            length = struct.unpack(">i", fh.read(4))[0]
            comp = fh.read(1)
            # comp is a 1-byte compression id: 1 gzip, 2 zlib, 3 raw deflate.
            if length <= 1 or comp not in (b"\x01", b"\x02", b"\x03"):
                continue
            blob = fh.read(length - 1)
            nbt = decode_chunk(blob)
            if not nbt:
                continue
            cx = int(nbt.get("xPos", rx * 32 + (idx % 32)))
            cz = int(nbt.get("zPos", rz * 32 + (idx // 32)))
            out.append((cx, cz, nbt))
    return out


def surface_heights(nbt: dict, height: int = 2048, map_name: str = "OCEAN_FLOOR") -> list[int]:
    """Terrain-surface heights per column, from a stored heightmap.

    1.21 stores heightmaps as packed long arrays whose bit width is chosen from
    the world height: bits = ceil(log2(height + 1)), so a 2048-tall world uses
    12 bits and packs 5 columns per long. The stored value is one past the last
    matching block, i.e. the first air block, so the surface is value - 1.

    map_name matters when comparing against the density probe:
      OCEAN_FLOOR / OCEAN_FLOOR_WG  top solid block, water ignored  <- default
      MOTION_BLOCKING               top solid block *or water*
    The offline probe asks where final_density turns positive, which is the top
    solid block, so OCEAN_FLOOR is the like-for-like choice. Comparing against
    MOTION_BLOCKING makes every ocean column look ~80 blocks too high.
    """
    # NB: NBT keys are capitalised -- "Heightmaps", "yPos", not lowercase.
    hm = nbt.get("Heightmaps") or nbt.get("heightmaps") or {}
    longs = hm.get(map_name)
    if longs is None:
        longs = hm.get("OCEAN_FLOOR")
    if longs is None:
        longs = hm.get("WORLD_SURFACE")
    if not longs:
        return []

    # Lowest section index * 16 is the world floor.
    min_y = int(nbt.get("yPos", -4)) * 16

    bits = max(1, (height).bit_length())
    per_long = 64 // bits
    mask = (1 << bits) - 1
    out = []
    for i in range(256):
        li = i // per_long
        if li >= len(longs):
            break
        shift = (i % per_long) * bits
        v = (longs[li] >> shift) & mask
        out.append(min_y + v - 1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--world", required=True)
    ap.add_argument("--csv", default=None)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--grid", type=int, default=0,
                    help="if set, sample the same grid as terrain_probe.py")
    ap.add_argument("--spacing", type=int, default=16)
    ap.add_argument("--origin-x", type=int, default=0)
    ap.add_argument("--origin-z", type=int, default=0)
    ap.add_argument("--compare", default=None,
                    help="a probe CSV (x,z,surface) to diff against column by column")
    args = ap.parse_args()

    world = pathlib.Path(args.world)
    regions = sorted((world / "region").glob("r.*.*.mca"))
    if not regions:
        print(f"no region files under {world/'region'}", file=sys.stderr)
        return 1

    # world column (x,z) -> surface height
    grid_heights: dict[tuple[int, int], int] = {}
    all_heights: list[int] = []
    chunks = 0

    for rp in regions:
        for cx, cz, nbt in read_region(rp):
            h = surface_heights(nbt, 2048)
            if not h:
                continue
            chunks += 1
            all_heights.extend(h)
            base_x, base_z = cx * 16, cz * 16
            for i, v in enumerate(h):
                dx, dz = i % 16, i // 16
                grid_heights[(base_x + dx, base_z + dz)] = v
            if args.limit and chunks >= args.limit:
                break
        if args.limit and chunks >= args.limit:
            break

    if not all_heights:
        print("no heightmap data found (world may not have been saved yet)", file=sys.stderr)
        return 1

    if args.compare:
        return compare_with_probe(grid_heights, args.compare, args)

    if args.grid:
        sampled = []
        grid_rows: list[tuple[int, int, int]] = []
        for gz in range(args.grid):
            for gx in range(args.grid):
                x = args.origin_x + gx * args.spacing
                z = args.origin_z + gz * args.spacing
                if (x, z) in grid_heights:
                    v = grid_heights[(x, z)]
                    sampled.append(v)
                    grid_rows.append((x, z, v))
        all_heights = sampled
        print(f"sampled from grid: origin=({args.origin_x},{args.origin_z}) "
              f"spacing={args.spacing} grid={args.grid} -> {len(sampled)} columns found")
        if args.csv:
            out = pathlib.Path(args.csv)
            out.parent.mkdir(parents=True, exist_ok=True)
            body = "\n".join(f"{x},{z},{v}" for x, z, v in grid_rows)
            out.write_text("x,z,surface\n" + body + "\n", encoding="utf-8")
            print(f"wrote {out}")
            return 0

    all_heights.sort()
    n = len(all_heights)

    def pct(p: float) -> int:
        return all_heights[min(n - 1, int(n * p))]

    print(f"chunks read     : {chunks}")
    print(f"columns         : {n}")
    print(f"surface min     : {min(all_heights)}")
    print(f"surface p50     : {pct(0.50)}")
    print(f"surface p90     : {pct(0.90)}")
    print(f"surface p99     : {pct(0.99)}")
    print(f"surface max     : {max(all_heights)}")

    if args.csv:
        out = pathlib.Path(args.csv)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("height\n" + "\n".join(str(h) for h in all_heights), encoding="utf-8")
        print(f"wrote {out}")
    return 0


def compare_with_probe(world_heights: dict[tuple[int, int], int],
                       probe_csv: str, args) -> int:
    """Diff generated terrain against the offline density-function prediction."""
    rows = []
    for line in pathlib.Path(probe_csv).read_text(encoding="utf-8").splitlines()[1:]:
        if not line.strip():
            continue
        x, z, h = line.split(",")
        rows.append((int(x), int(z), int(h)))

    diffs = []
    missing = 0
    for x, z, predicted in rows:
        actual = world_heights.get((x, z))
        if actual is None:
            missing += 1
            continue
        diffs.append(actual - predicted)

    if not diffs:
        print("no overlapping columns between world and probe CSV", file=sys.stderr)
        return 1

    diffs.sort()
    n = len(diffs)
    exact = sum(1 for d in diffs if d == 0)
    close = sum(1 for d in diffs if abs(d) <= 2)
    print(f"compared columns : {n}   (probe columns missing from world: {missing})")
    print(f"exact matches    : {exact} ({exact/n*100:.1f}%)")
    print(f"within +-2 blocks: {close} ({close/n*100:.1f}%)")
    print(f"difference min   : {diffs[0]}")
    print(f"difference p50   : {diffs[n//2]}")
    print(f"difference p99   : {diffs[min(n-1, int(n*0.99))]}")
    print(f"difference max   : {diffs[-1]}")
    worst = sorted(((abs(a - p), x, z, p, a)
                    for (x, z, p) in rows
                    for a in [world_heights.get((x, z))] if a is not None), reverse=True)[:5]
    if worst and worst[0][0] > 2:
        print("largest mismatches (|d|, x, z, predicted, actual):")
        for d, x, z, p, a in worst:
            print(f"   {d:4}  x={x:6} z={z:6}  predicted={p:5} actual={a:5}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
