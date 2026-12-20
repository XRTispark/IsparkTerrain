"""Generate promo/shots.json: 35 camera shots across the IsparkTerrain world.

    python tools/promo/build_shots.py

Camera positions are lifted against the probed heightmap
(``build/promo/heightmap.csv``, 128 block grid) so that no shot starts inside
the ground and the aim point is actually visible.  Total clip duration is
about 5 min 45 s (16:9 and 9:16 passes share the same list).
"""

from __future__ import annotations

import bisect
import csv
import json
import math
import pathlib

PASSES = {
    "16x9": {"width": 1920, "height": 1080, "fps": 60, "fov": 70.0},
    "9x16": {"width": 1080, "height": 1920, "fps": 60, "fov": 82.0},
    "still16x9": {"width": 3840, "height": 2160, "fps": 60, "fov": 70.0},
    "still9x16": {"width": 2160, "height": 3840, "fps": 60, "fov": 82.0},
}

WATER = 165.0
ROOT = pathlib.Path(__file__).resolve().parents[2]


def load_heightmap():
    path = ROOT / "build/promo/heightmap.csv"
    if not path.exists():
        return {}
    table = {}
    for row in csv.DictReader(path.open(newline="")):
        table[(int(row["x"]), int(row["z"]))] = float(row["height"])
    return table


HEIGHT = load_heightmap()
XS = sorted({p[0] for p in HEIGHT})
ZS = sorted({p[1] for p in HEIGHT})


def surface(x: float, z: float) -> float:
    """Bilinearly interpolated ground height (falls back to sea level)."""
    if not HEIGHT:
        return WATER
    x = min(max(x, XS[0]), XS[-1])
    z = min(max(z, ZS[0]), ZS[-1])
    i = max(0, min(len(XS) - 2, bisect.bisect_right(XS, x) - 1))
    j = max(0, min(len(ZS) - 2, bisect.bisect_right(ZS, z) - 1))
    fx = (x - XS[i]) / (XS[i + 1] - XS[i])
    fz = (z - ZS[j]) / (ZS[j + 1] - ZS[j])
    h00 = HEIGHT[(XS[i], ZS[j])]
    h10 = HEIGHT[(XS[i + 1], ZS[j])]
    h01 = HEIGHT[(XS[i], ZS[j + 1])]
    h11 = HEIGHT[(XS[i + 1], ZS[j + 1])]
    top = h00 * (1 - fx) + h10 * fx
    bottom = h01 * (1 - fx) + h11 * fx
    return top * (1 - fz) + bottom * fz


def clear_ray(cam, aim, clearance=10.0, steps=26) -> bool:
    # Only the first 55% of the line is checked: closer to the aim point the
    # terrain rises to the formation itself, which is meant to fill the frame.
    for k in range(1, steps):
        f = 0.55 * k / steps
        x = cam[0] + (aim[0] - cam[0]) * f
        y = cam[1] + (aim[1] - cam[1]) * f
        z = cam[2] + (aim[2] - cam[2]) * f
        if surface(x, z) + clearance > y:
            return False
    return True


def lift(cam, aim, clearance=18.0, above_water=True, max_lift=900.0):
    """Raise a camera until it is above the ground and can see its target."""
    x, y, z = cam
    y = max(y, surface(x, z) + clearance)
    if above_water:
        y = max(y, WATER + clearance)
    ceiling = y + max_lift
    while y <= ceiling:
        if clear_ray((x, y, z), aim, clearance=8.0):
            return (x, y, z)
        y += 12.0
    return (x, y, z)


def look(origin, target):
    dx = target[0] - origin[0]
    dy = target[1] - origin[1]
    dz = target[2] - origin[2]
    yaw = math.degrees(math.atan2(-dx, dz))
    yaw = (yaw + 540.0) % 360.0 - 180.0
    pitch = -math.degrees(math.atan2(dy, math.hypot(dx, dz)))
    return round(yaw, 2), round(pitch, 2)


def orbit_xy(center, radius, angle_deg):
    cx, cz = (center[0], center[2]) if len(center) >= 3 else center
    a = math.radians(angle_deg)
    x = min(max(cx + radius * math.cos(a), XS[0] + 24), XS[-1] - 24)
    z = min(max(cz + radius * math.sin(a), ZS[0] + 24), ZS[-1] - 24)
    return x, z


MAX_SIGHT = 270.0


class Builder:
    def __init__(self):
        self.shots = []
        self.stills = []
        self.report = []

    def key(self, t, cam, aim, underwater=False):
        # Keep the subject inside the 20 chunk render distance; a camera 350
        # blocks out only ever sees fog where the summit should be.
        dx = cam[0] - aim[0]
        dz = cam[2] - aim[2]
        dist = math.hypot(dx, dz)
        if dist > MAX_SIGHT:
            k = MAX_SIGHT / dist
            cam = (aim[0] + dx * k, aim[1] + (cam[1] - aim[1]) * k, aim[2] + dz * k)
        if underwater:
            ground = surface(cam[0], cam[2])
            y = max(cam[1], ground + 14.0)
            y = min(y, WATER - 6.0)
            cam = (cam[0], y, cam[2])
        else:
            cam = lift(cam, aim)
        yaw, pitch = look(cam, aim)
        return {"t": round(float(t), 2), "pos": [round(v, 2) for v in cam],
                "yaw": yaw, "pitch": pitch}

    def clip(self, shot_id, duration, keys, time, weather="clear", still_pick=None,
             underwater=False):
        self.shots.append({
            "id": shot_id,
            "type": "clip",
            "duration": float(duration),
            "time": time,
            "weather": weather,
            "keyframes": keys,
        })
        pick = keys[len(keys) // 2] if still_pick is None else still_pick
        self.stills.append({
            "id": shot_id,
            "pos": pick["pos"],
            "yaw": pick["yaw"],
            "pitch": pick["pitch"],
            "time": time,
            "weather": weather,
        })
        self.report.append((shot_id, duration, [(k["pos"][1], k["pitch"]) for k in keys]))

    def orbit(self, shot_id, duration, center, radius, y, angles, aim_y, time,
              weather="clear", underwater=False, still_angle=None):
        cx, cz = (center[0], center[2]) if len(center) >= 3 else center
        keys = []
        n = len(angles)
        for i, angle in enumerate(angles):
            t = duration * i / (n - 1)
            x, z = orbit_xy(center, radius, angle)
            aim = (cx, aim_y, cz)
            keys.append(self.key(t, (x, y, z), aim, underwater=underwater))
        self.clip(shot_id, duration, keys, time, weather, underwater=underwater)

    def fly(self, shot_id, duration, points, aim_fn, time, weather="clear",
            underwater=False):
        """points: list of (t, (x, y, z)); aim_fn(x, y, z) -> aim point."""
        keys = []
        for t, cam in points:
            aim = aim_fn(*cam)
            keys.append(self.key(t, cam, aim, underwater=underwater))
        self.clip(shot_id, duration, keys, time, weather, underwater=underwater)


def main() -> int:
    B = Builder()

    # Anchors: summit uses the fine probe position from sites.json (the 128
    # block grid is too coarse for the tip of the spire); the others are grid
    # cells whose heights are exact heightmap samples.
    P1 = (-2368.0, -4672.0)   # 1299  highest summit (hero)
    P1b = (-1152.0, -4608.0)  # 1103  crest ridge
    CL = (-2688.0, -4992.0)   # 462   cliff
    CO = (-3200.0, -4608.0)   # 405   coast
    P2 = (-4992.0, -1664.0)   # 1296  north-west summit
    P2b = (-5120.0, -2176.0)  # 1239  north-west needle
    P3 = (1920.0, 896.0)      # 1264  central massif
    P3b = (1664.0, 512.0)     # 1198
    P4 = (3328.0, 3328.0)     # 1246  south-east massif
    P4b = (3712.0, 3328.0)    # 1216
    P5 = (-3328.0, 1536.0)    # 1148  west peak
    P6 = (640.0, 2944.0)      # 1168  southern peak
    M = (5504.0, 2304.0)      # 169   river mouth
    FINE = {P1: 1299.0, P1b: 1103.0}

    def H(anchor):
        return FINE.get(anchor, surface(anchor[0], anchor[1]))
    LAKE = (64.0, -1024.0)    # water basin next to the lake hills
    SHELF = (-5980.0, -3150.0)
    TRENCH = (2048.0, 2688.0) # seabed -446

    # ---------------- Region 1: hero summit (P1) ----------------
    p1h = H(P1)
    aim1 = (P1[0], p1h - 40.0, P1[1])
    B.clip("01-hero-sunrise", 12.0, [
        B.key(0.0, (P1[0] + 340 * math.cos(math.radians(145)), p1h + 50, P1[1] + 340 * math.sin(math.radians(145))), aim1),
        B.key(12.0, (P1[0] + 230 * math.cos(math.radians(138)), p1h + 15, P1[1] + 230 * math.sin(math.radians(138))), aim1),
    ], 0)

    B.orbit("02-peak-orbit", 12.0, P1, 300.0, p1h + 20.0, [0, 120, 240, 360], p1h - 30.0, 3000)

    B.clip("03-peak-climb", 10.0, [
        B.key(0.0, (P1[0] + 320 * math.cos(math.radians(60)), surface(P1[0] + 230, P1[1] - 280) + 60, P1[1] + 320 * math.sin(math.radians(60))), aim1),
        B.key(10.0, (P1[0] + 110 * math.cos(math.radians(60)), p1h + 10, P1[1] + 110 * math.sin(math.radians(60))), aim1),
    ], 1000)

    B.clip("04-cloud-dive", 8.0, [
        B.key(0.0, (P1[0] + 190 * math.cos(math.radians(100)), p1h + 240, P1[1] + 190 * math.sin(math.radians(100))), aim1),
        B.key(8.0, (P1[0] + 150 * math.cos(math.radians(104)), p1h + 20, P1[1] + 150 * math.sin(math.radians(104))), aim1),
    ], 1500)

    B.orbit("13-snowline-band", 10.0, P1, 360.0, p1h + 10.0, [160, 115, 65, 20], p1h - 30.0, 3000)

    B.clip("16-sunset-ridge", 12.0, [
        B.key(0.0, (P1[0] + 380 * math.cos(math.radians(120)), p1h + 10, P1[1] + 380 * math.sin(math.radians(120))), aim1),
        B.key(12.0, (P1[0] + 220 * math.cos(math.radians(126)), p1h - 10, P1[1] + 220 * math.sin(math.radians(126))), aim1),
    ], 12800)

    B.clip("17-night-stars", 8.0, [
        B.key(0.0, (P1[0] + 160 * math.cos(math.radians(40)), p1h + 80, P1[1] + 160 * math.sin(math.radians(40))), (P1[0], p1h + 420, P1[1])),
        B.key(8.0, (P1[0] + 150 * math.cos(math.radians(46)), p1h + 85, P1[1] + 150 * math.sin(math.radians(46))), (P1[0], p1h + 440, P1[1])),
    ], 18000)

    # ---------------- Region 2: crest ridge, cliff, coast ----------------
    c_h = H(P1b)
    # 05: fly along the ridge (east-west), looking ahead and slightly down
    ridge = [(-1400.0, -4736.0), (-1150.0, -4736.0), (-900.0, -4736.0), (-650.0, -4736.0)]
    pts = []
    for i, (x, z) in enumerate(ridge):
        t = 12.0 * i / (len(ridge) - 1)
        base = max(surface(x, z) + 55.0, WATER + 45.0)
        pts.append((t, (x, base, z)))
    B.fly("05-ridge-traverse", 12.0, pts,
          lambda x, y, z: (x + 150.0, max(surface(x + 150.0, z) + 25.0, WATER + 10.0), z), 2000)

    cl_h = H(CL)
    B.orbit("06-cliff-profile", 10.0, CL, 230.0, cl_h + 120.0, [175, 120, 65, 10], cl_h - 20.0, 4000)

    co_h = H(CO)
    B.orbit("07-coast-cliff", 10.0, CO, 260.0, co_h + 110.0, [150, 185, 220, 255], co_h - 20.0, 2400)

    B.orbit("08-shore-skim", 8.0, CO, 300.0, WATER + 10.0, [190, 205, 220], co_h - 70.0, 1200)

    B.orbit("19-crest-arch", 10.0, P1b, 340.0, c_h + 30.0, [220, 280, 340, 400], c_h - 40.0, 3800)

    B.clip("20-coast-pullback", 10.0, [
        B.key(0.0, (CO[0] + 120 * math.cos(math.radians(215)), co_h + 40, CO[1] + 120 * math.sin(math.radians(215))), (CO[0], co_h - 40, CO[1])),
        B.key(10.0, (CO[0] + 360 * math.cos(math.radians(215)), co_h + 160, CO[1] + 360 * math.sin(math.radians(215))), (CO[0], co_h - 40, CO[1])),
    ], 2600)

    # ---------------- Region 3: north-west summits ----------------
    p2h = H(P2)
    aim2 = (P2[0], p2h - 30.0, P2[1])
    B.orbit("21-nw-peak-orbit", 12.0, P2, 340.0, p2h + 30.0, [30, 90, 150, 210], p2h - 30.0, 600)
    B.clip("22-nw-ridge-rise", 10.0, [
        B.key(0.0, (P2[0] + 360 * math.cos(math.radians(300)), surface(P2[0] + 250, P2[1] - 310) + 70, P2[1] + 360 * math.sin(math.radians(300))), aim2),
        B.key(10.0, (P2[0] + 170 * math.cos(math.radians(320)), p2h - 20, P2[1] + 170 * math.sin(math.radians(320))), aim2),
    ], 2200)
    B.clip("23-nw-descend", 8.0, [
        B.key(0.0, (P2[0] + 220 * math.cos(math.radians(80)), p2h + 140, P2[1] + 220 * math.sin(math.radians(80))), aim2),
        B.key(8.0, (P2[0] + 200 * math.cos(math.radians(84)), p2h + 10, P2[1] + 200 * math.sin(math.radians(84))), aim2),
    ], 3400)
    p2bh = H(P2b)
    B.orbit("24-nw-needle-dolly", 10.0, P2b, 320.0, p2bh + 20.0, [90, 130, 170, 210], p2bh - 30.0, 5000)
    B.clip("25-nw-sunset", 12.0, [
        B.key(0.0, (P2[0] + 400 * math.cos(math.radians(250)), p2h + 40, P2[1] + 400 * math.sin(math.radians(250))), aim2),
        B.key(12.0, (P2[0] + 220 * math.cos(math.radians(246)), p2h, P2[1] + 220 * math.sin(math.radians(246))), aim2),
    ], 12600)

    # ---------------- Region 4: central massif and lake basin ----------------
    p3h = H(P3)
    aim3 = (P3[0], p3h - 30.0, P3[1])
    B.orbit("26-central-orbit", 12.0, P3, 320.0, p3h + 30.0, [300, 360, 420, 480], p3h - 30.0, 900)
    B.clip("27-central-climb", 10.0, [
        B.key(0.0, (P3[0] + 340 * math.cos(math.radians(135)), surface(P3[0] - 240, P3[1] + 240) + 70, P3[1] + 340 * math.sin(math.radians(135))), aim3),
        B.key(10.0, (P3[0] + 140 * math.cos(math.radians(150)), p3h - 10, P3[1] + 140 * math.sin(math.radians(150))), aim3),
    ], 1600)

    # 10: low flight along the water channel next to the lake basin
    valley = [(64.0, -1408.0), (64.0, -1260.0), (64.0, -1110.0), (64.0, -960.0)]
    pts = []
    for i, (x, z) in enumerate(valley):
        t = 10.0 * i / (len(valley) - 1)
        y = max(WATER + 22.0, surface(x, z) + 18.0)
        pts.append((t, (x, y, z)))
    B.fly("10-lake-valley", 10.0, pts,
          lambda x, y, z: (x, max(WATER + 6.0, surface(x, z + 150.0) + 8.0), z + 150.0), 6000)

    lh = surface(LAKE[0], LAKE[1])
    B.orbit("12-lake-basin", 10.0, LAKE, 150.0, WATER + 85.0, [0, 60, 120, 180],
            max(lh - 40.0, WATER - 20.0), 4000)
    B.orbit("28-lake-reflection", 8.0, LAKE, 170.0, WATER + 8.0, [150, 180, 210],
            WATER + 2.0, 2400)

    # ---------------- Region 5: south-east massif and river mouth ----------------
    p4h = H(P4)
    aim4 = (P4[0], p4h - 30.0, P4[1])
    B.orbit("29-se-massif-orbit", 12.0, P4, 340.0, p4h + 40.0, [0, 60, 120, 180], p4h - 30.0, 1000)
    B.clip("30-se-massif-rise", 10.0, [
        B.key(0.0, (P4[0] + 360 * math.cos(math.radians(200)), surface(P4[0] - 340, P4[1] - 120) + 70, P4[1] + 360 * math.sin(math.radians(200))), aim4),
        B.key(10.0, (P4[0] + 180 * math.cos(math.radians(180)), p4h + 10, P4[1] + 180 * math.sin(math.radians(180))), aim4),
    ], 1800)
    p4bh = H(P4b)
    B.orbit("31-se-lateral", 10.0, P4b, 300.0, p4bh + 20.0, [60, 120, 180, 240], p4bh - 30.0, 4200)

    mh = H(M)
    aim_m = (M[0], mh - 30.0, M[1])
    B.orbit("11-river-mouth", 10.0, M, 260.0, WATER + 60.0, [30, 60, 90, 120], mh, 2400)
    B.clip("32-mouth-pullback", 10.0, [
        B.key(0.0, (M[0] + 140 * math.cos(math.radians(75)), WATER + 40, M[1] + 140 * math.sin(math.radians(75))), aim_m),
        B.key(10.0, (M[0] + 360 * math.cos(math.radians(75)), WATER + 120, M[1] + 360 * math.sin(math.radians(75))), aim_m),
    ], 5200)

    # ---------------- Region 6: ocean shelf, trench, west/south peaks ----------------
    # 14: underwater glide above the continental shelf
    shelf_path = [(-5980.0, -3150.0), (-5700.0, -3130.0), (-5420.0, -3110.0), (-5140.0, -3090.0)]
    pts = []
    for i, (x, z) in enumerate(shelf_path):
        t = 10.0 * i / (len(shelf_path) - 1)
        seabed = surface(x, z)
        pts.append((t, (x, max(seabed + 30.0, -110.0), z)))
    B.fly("14-ocean-shelf", 10.0, pts,
          lambda x, y, z: (x + 120.0, max(surface(x + 120.0, z) + 12.0, y - 35.0), z + 10.0),
          2000, underwater=True)

    th = surface(TRENCH[0], TRENCH[1])
    B.clip("15-ocean-trench", 8.0, [
        B.key(0.0, (TRENCH[0] + 70, -80.0, TRENCH[1] - 40), (TRENCH[0], th + 20.0, TRENCH[1]), underwater=True),
        B.key(8.0, (TRENCH[0] + 45, -340.0, TRENCH[1] - 25), (TRENCH[0], th + 20.0, TRENCH[1]), underwater=True),
    ], 2000)

    # 33: shallow reef glide (second underwater route near the shelf edge)
    reef_path = [(-5260.0, -2820.0), (-5010.0, -2870.0), (-4760.0, -2920.0), (-4520.0, -2970.0)]
    pts = []
    for i, (x, z) in enumerate(reef_path):
        t = 10.0 * i / (len(reef_path) - 1)
        seabed = surface(x, z)
        pts.append((t, (x, max(seabed + 24.0, WATER - 120.0), z)))
    B.fly("33-reef-glide", 10.0, pts,
          lambda x, y, z: (x + 110.0, max(surface(x + 110.0, z - 10.0) + 8.0, y - 30.0), z - 12.0),
          3200, underwater=True)

    p5h = H(P5)
    B.orbit("34-west-peak-orbit", 10.0, P5, 320.0, p5h + 40.0, [20, 80, 140, 200], p5h - 40.0, 1200)
    p6h = H(P6)
    aim6 = (P6[0], p6h - 30.0, P6[1])
    B.clip("35-south-peak-rise", 10.0, [
        B.key(0.0, (P6[0] + 340 * math.cos(math.radians(240)), surface(P6[0] - 170, P6[1] - 290) + 70, P6[1] + 340 * math.sin(math.radians(240))), aim6),
        B.key(10.0, (P6[0] + 180 * math.cos(math.radians(230)), p6h + 10, P6[1] + 180 * math.sin(math.radians(230))), aim6),
    ], 3000)

    B.clip("36-deep-descent", 8.0, [
        B.key(0.0, (TRENCH[0] - 60, -200.0, TRENCH[1] + 50), (TRENCH[0], th + 20.0, TRENCH[1]), underwater=True),
        B.key(8.0, (TRENCH[0] - 30, -330.0, TRENCH[1] + 25), (TRENCH[0], th + 20.0, TRENCH[1]), underwater=True),
    ], 9000)

    # GUI shot (config screen), no world camera
    B.shots.append({"id": "18-config-ui", "type": "gui", "duration": 6.0, "time": 6000, "weather": "clear"})
    B.stills.append({"id": "18-config-ui", "gui": True, "pos": [0, 0, 0], "yaw": 0, "pitch": 0})

    duration = sum(s["duration"] for s in B.shots)
    payload = {
        "version": 1,
        "passes": PASSES,
        "defaults": {"fov": 70.0, "time": 6000, "weather": "clear", "warmupFrames": 150},
        "shots": B.shots,
        "stills": B.stills,
    }
    out = ROOT / "promo/shots.json"
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {out}: {len(B.shots)} shots, {len(B.stills)} stills, total {duration:.1f}s")
    for shot_id, dur, info in B.report:
        lowest = min(y for y, _ in info)
        print(f"  {shot_id:22s} {dur:5.1f}s  minY={lowest:7.1f}  lifts={len(info)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
