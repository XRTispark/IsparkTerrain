"""Read-only analysis of a river segment, with an optional no-carve control.

Consumes the CSV produced by ``terrain_probe.py --csv-out`` (``x,z,surface``).

Absolute mode answers the five questions from the P1.7 plan: water clusters,
cross-section width, depth below sea, bank slope at the sea-level contour, and
cliff runs (drop >= 8 between neighbouring columns).

``--control`` mode is the one that matters after 7.6: this world already has a
median 13-19 block step per 32 blocks, so absolute cliffs are everywhere and
say nothing about the carve. Comparing the carved build against the same grid
built without the carve isolates exactly what the river/step did:
``delta = surface_new - surface_old``, and a waterfall is a *jump in delta*
between neighbours, not a jump in surface.

Usage:
    python tools/river_segment.py --csv build/seg1.csv --sea 165 --report
    python tools/river_segment.py --csv build/seg1_new.csv --control build/seg1_old.csv \
        --sea 165 --report --out build/seg1.delta.csv
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import deque

NO_TERRAIN = -513  # terrain_probe writes min_y - 1 for columns with nothing solid


def pct(values, q):
    if not values:
        return float("nan")
    s = sorted(values)
    if len(s) == 1:
        return float(s[0])
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def fmt(v, nd=1):
    return "n/a" if v != v else f"{v:.{nd}f}"


def load(path):
    rows = []
    with open(path, newline="", encoding="utf-8") as fh:
        for rec in csv.DictReader(fh):
            rows.append((int(rec["x"]), int(rec["z"]), int(rec["surface"])))
    return rows


def neighbours(x, z, dx, dz):
    return ((x + dx, z), (x - dx, z), (x, z + dz), (x, z - dz))


def cluster_width(cells, dx, dz, step):
    """Narrow dimension of a cluster, in blocks (longest straight run each way)."""
    run_x = 0
    for (cx, cz) in cells:
        if (cx - dx, cz) in cells:
            continue
        n = 1
        while (cx + n * dx, cz) in cells:
            n += 1
        run_x = max(run_x, n)
    run_z = 0
    for (cx, cz) in cells:
        if (cx, cz - dz) in cells:
            continue
        n = 1
        while (cx, cz + n * dz) in cells:
            n += 1
        run_z = max(run_z, n)
    return min(run_x, run_z) * step


def components(keys, dx, dz):
    """4-connected components of a set of lattice keys."""
    seen, out = set(), []
    for start in keys:
        if start in seen:
            continue
        q, comp = deque([start]), []
        seen.add(start)
        while q:
            cx, cz = q.popleft()
            comp.append((cx, cz))
            for nb in neighbours(cx, cz, dx, dz):
                if nb in keys and nb not in seen:
                    seen.add(nb)
                    q.append(nb)
        out.append(comp)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--control", default=None, help="same grid, built without the carve")
    ap.add_argument("--sea", type=int, default=165)
    ap.add_argument("--min-y", type=int, default=-512)
    ap.add_argument("--spacing", type=int, default=None, help="infer from the grid when omitted")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--auto-sites", type=int, default=0, metavar="N",
                    help="print N candidate segment origins derived from the grid "
                         "(the old hand-picked 4 points)")
    ap.add_argument("--site-spacing", type=int, default=32,
                    help="spacing used by the printed probe command (default 32)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    rows = load(a.csv)
    grid = {(x, z): s for x, z, s in rows}
    xs = sorted({x for x, _, _ in rows})
    zs = sorted({z for _, z, _ in rows})
    dx = a.spacing or (xs[1] - xs[0] if len(xs) > 1 else 1)
    dz = a.spacing or (zs[1] - zs[0] if len(zs) > 1 else 1)
    step = min(dx, dz)

    void = {k for k, s in grid.items() if s <= a.min_y}
    solid = {k: s for k, s in grid.items() if k not in void}
    wet = {k: s for k, s in solid.items() if s < a.sea}

    if a.control:
        old_rows = load(a.control)
        old = {(x, z): s for x, z, s in old_rows}
        shared = [k for k in solid if k in old]
        delta = {k: solid[k] - old[k] for k in shared}

        # a waterfall is a *jump in the carve* between neighbours
        jump = {}
        for k in shared:
            d = delta[k]
            best = 0
            for nb in neighbours(k[0], k[1], dx, dz):
                if nb in delta:
                    best = max(best, abs(delta[nb] - d))
            jump[k] = best
        sharp = {k for k, v in jump.items() if v >= 8}
        cliffs = []
        for comp in components(sharp, dx, dz):
            if len(comp) < 3:
                continue
            top = max(solid[c] for c in comp)
            bot = min(solid[c] for c in comp)
            crossed = [c for c in comp if solid[c] < a.sea <= old[c]]
            cliffs.append({
                "n": len(comp),
                "at": comp[0],
                "top": top,
                "bottom": bot,
                "jump": max(jump[c] for c in comp),
                "carve": max(abs(delta[c]) for c in comp),
                "wet": bool(crossed),
            })

        if a.out:
            with open(a.out, "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["x", "z", "surface_old", "surface_new", "delta", "jump"])
                for x, z, s in rows:
                    old_s = old.get((x, z), "")
                    w.writerow([x, z, old_s, s, (s - old_s) if old_s != "" else "", jump.get((x, z), "")])
        if a.report:
            vals = list(delta.values())
            moved = [v for v in vals if abs(v) >= 1]
            deep = [v for v in vals if abs(v) >= 2]
            heavy = [v for v in vals if abs(v) >= 8]
            new_water = sum(1 for k in shared if solid[k] < a.sea <= old[k])
            lost_water = sum(1 for k in shared if old[k] < a.sea <= solid[k])
            wet_cliffs = [c for c in cliffs if c["wet"]]
            print(f"grid            : {len(xs)}x{len(zs)} @ {step}  ({len(rows)} columns)")
            print(f"changed         : >=1 {len(moved)} ({len(moved) / len(shared) * 100:.2f}%)  "
                  f">=2 {len(deep)} ({len(deep) / len(shared) * 100:.2f}%)  "
                  f">=8 {len(heavy)} ({len(heavy) / len(shared) * 100:.2f}%)")
            print(f"delta (blocks)  : min {min(vals)}  p50 {fmt(pct(vals, 0.5))}  p90 {fmt(pct(vals, 0.9))}  "
                  f"p99 {fmt(pct(vals, 0.99))}  max {max(vals)}")
            print(f"new water       : {new_water}    lost water: {lost_water}")
            print(f"carve cliffs    : {len(cliffs)} runs (jump>=8, >=3 cols), wet {len(wet_cliffs)}")
            for c in sorted(wet_cliffs, key=lambda c: -c["jump"])[:6]:
                print(f"  wet cliff at {c['at'][0]},{c['at'][1]}  cols {c['n']:3d}  "
                      f"surface {c['top']:5d} -> {c['bottom']:5d}  jump {c['jump']}  carve {c['carve']}")
            if not wet_cliffs:
                print("  (no wet cliff: none of the carve jumps crosses sea level in this segment)")

            # G9: how wide is the band the carve actually cuts? Measured on the
            # columns where |delta| >= 2, so it is the channel, not the coastline.
            bands = [c for c in components({k for k in shared if abs(delta[k]) >= 2}, dx, dz)
                     if len(c) >= 2]
            band_w = [cluster_width(set(c), dx, dz, step) for c in bands]
            if band_w:
                print(f"carve width     : p50 {fmt(pct(band_w, 0.5))}  "
                      f"p90 {fmt(pct(band_w, 0.9))}  max {fmt(max(band_w))}  "
                      f"blocks ({len(bands)} bands)")

        if a.auto_sites:
            # Rivers are where the carve *created* water; ranking the whole grid by
            # "surface < sea" is useless here because 92% of the world's columns
            # already sit below sea level (G1), so most of that set is underground.
            created = {k for k in shared if solid[k] < a.sea <= old[k]}
            sites = []
            for comp in components(created, dx, dz):
                if len(comp) < 2:
                    continue
                cx = sum(c[0] for c in comp) // len(comp)
                cz = sum(c[1] for c in comp) // len(comp)
                sites.append((len(comp), cx, cz, min(solid[c] for c in comp)))
            sites.sort(key=lambda s: -s[0])
            kinds = ["inundated"] * len(sites)
            # A narrow mask leaves few inundated clusters, so top the list up with
            # the deepest carve bands; those are the waterfall channels.
            for comp in sorted((c for c in bands if len(c) >= 2),
                               key=lambda c: -max(abs(delta[k]) for k in c)):
                if len(sites) >= a.auto_sites:
                    break
                cx = sum(c[0] for c in comp) // len(comp)
                cz = sum(c[1] for c in comp) // len(comp)
                if any(abs(cx - s[1]) <= 2 * step and abs(cz - s[2]) <= 2 * step for s in sites):
                    continue
                sites.append((len(comp), cx, cz, min(solid[c] for c in comp)))
                kinds.append("carved")
            report_sites(sites, a, "newly inundated / carved", kinds)
        return 0

    # ---- absolute mode (no control) ----------------------------------------
    widths = []
    for comp in components(set(wet), dx, dz):
        widths.append(cluster_width(set(comp), dx, dz, step))

    depths = [a.sea - s for s in wet.values()]
    bank = []
    for (cx, cz), s in solid.items():
        for nx, nz in ((cx + dx, cz), (cx, cz + dz)):
            if (nx, nz) not in solid:
                continue
            s2 = solid[(nx, nz)]
            if (s < a.sea) != (s2 < a.sea):
                bank.append(abs(s2 - s) / step)
    drop = {}
    for k, s in solid.items():
        drop[k] = max([abs(solid[nb] - s) for nb in neighbours(k[0], k[1], dx, dz) if nb in solid] or [0])

    if a.out:
        with open(a.out, "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["x", "z", "surface", "drop"])
            for x, z, s in rows:
                w.writerow([x, z, s, drop.get((x, z), "")])

    if a.report:
        clusters = components(set(wet), dx, dz)
        drops = list(drop.values())
        print(f"grid            : {len(xs)}x{len(zs)} @ {step}  ({len(rows)} columns)")
        print(f"no terrain      : {len(void)}")
        print(f"water columns   : {len(wet)}  ({len(wet) / max(1, len(solid)) * 100:.1f}% of solid)")
        print(f"clusters        : {len(clusters)}   largest {max((len(c) for c in clusters), default=0)} columns")
        if widths:
            print(f"width (blocks)  : p50 {fmt(pct(widths, 0.5))}  p90 {fmt(pct(widths, 0.9))}  max {fmt(max(widths))}")
        if depths:
            print(f"depth (blocks)  : p50 {fmt(pct(depths, 0.5))}  p90 {fmt(pct(depths, 0.9))}  max {fmt(max(depths))}")
        if bank:
            print(f"bank slope      : p50 {fmt(pct(bank, 0.5), 2)}  p90 {fmt(pct(bank, 0.9), 2)}  "
                  f"max {fmt(max(bank), 2)}  blocks/block ({len(bank)} crossings, "
                  f"steepest {fmt(math.degrees(math.atan(max(bank))), 1)} deg)")
        else:
            print("bank slope      : no sea-level crossing in this segment")
        print(f"drop (blocks)   : p50 {fmt(pct(drops, 0.5))}  p90 {fmt(pct(drops, 0.9))}  "
              f"p99 {fmt(pct(drops, 0.99))}  max {fmt(max(drops))}  "
              f"(absolute terrain step; noisy in this world)")

    if a.auto_sites:
        # The 4 segments used by P1.7 were hand-picked from a change list, which
        # made the acceptance numbers depend on those coordinates. Derive them
        # instead: a water body that does not touch the window border is an
        # enclosed pond/river, whereas the ocean always runs off the edge.
        report_sites(enclosed_sites(wet, solid, xs, zs, dx, dz), a, "enclosed water")
    return 0


def enclosed_sites(wet, solid, xs, zs, dx, dz):
    border = {k for k in wet if k[0] in (xs[0], xs[-1]) or k[1] in (zs[0], zs[-1])}
    sites = []
    for comp in components(set(wet), dx, dz):
        cells = set(comp)
        if cells & border or len(cells) < 3:
            continue
        cx = sum(c[0] for c in cells) // len(cells)
        cz = sum(c[1] for c in cells) // len(cells)
        sites.append((len(cells), cx, cz, min(solid[c] for c in cells)))
    sites.sort(key=lambda s: -s[0])
    return sites


def report_sites(sites, a, label, kinds=None):
    print()
    print(f"auto sites      : {len(sites)} {label} clusters (>=2 columns, not touching the border)")
    sp = a.site_spacing
    half = 16 * sp  # a 33x33 window at this spacing is centred like this
    for i, (n, cx, cz, low) in enumerate(sites[: a.auto_sites], 1):
        ox = ((cx - half) // sp) * sp
        oz = ((cz - half) // sp) * sp
        kind = kinds[i - 1] if kinds else label.split(" / ")[0]
        print(f"  {i}. {n:4d} cols  centre {cx},{cz}  depth {a.sea - low:3d}  "
              f"[{kind}]  origin {ox},{oz}")
        print(f"     python tools/terrain_probe.py --settings build/expanded.json "
              f"--min-y {a.min_y} --height 2048 --grid 33 --spacing {sp} "
              f"--origin-x {ox} --origin-z {oz} --quiet --csv-out build/seg{i}.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
