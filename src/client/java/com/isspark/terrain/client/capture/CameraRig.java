package com.isspark.terrain.client.capture;

import java.util.List;

/**
 * Smooth camera path through keyframes.
 *
 * <p>Positions use Catmull-Rom (so the path does not stop dead at each key),
 * yaw takes the shortest arc, pitch is linear, and every segment is eased with
 * smoothstep so a shot starts and ends without a jolt.
 */
public final class CameraRig {
    private CameraRig() {
    }

    public static Pose poseAt(List<ShotList.Keyframe> frames, double t) {
        if (frames == null || frames.isEmpty()) {
            return new Pose(0, 0, 0, 0, 0);
        }
        if (frames.size() == 1) {
            ShotList.Keyframe only = frames.get(0);
            return new Pose(only.pos[0], only.pos[1], only.pos[2], only.yaw, only.pitch);
        }
        ShotList.Keyframe first = frames.get(0);
        if (t <= first.t) {
            return new Pose(first.pos[0], first.pos[1], first.pos[2], first.yaw, first.pitch);
        }
        for (int i = 0; i < frames.size() - 1; i++) {
            ShotList.Keyframe a = frames.get(i);
            ShotList.Keyframe b = frames.get(i + 1);
            if (t > b.t) {
                continue;
            }
            double span = Math.max(1.0e-6, b.t - a.t);
            double u = clamp((t - a.t) / span, 0, 1);
            double eased = u * u * (3 - 2 * u);
            ShotList.Keyframe p0 = frames.get(Math.max(0, i - 1));
            ShotList.Keyframe p3 = frames.get(Math.min(frames.size() - 1, i + 2));
            double x = catmull(p0.pos[0], a.pos[0], b.pos[0], p3.pos[0], eased);
            double y = catmull(p0.pos[1], a.pos[1], b.pos[1], p3.pos[1], eased);
            double z = catmull(p0.pos[2], a.pos[2], b.pos[2], p3.pos[2], eased);
            return new Pose(x, y, z, lerpAngle(a.yaw, b.yaw, eased), lerp(a.pitch, b.pitch, eased));
        }
        ShotList.Keyframe last = frames.get(frames.size() - 1);
        return new Pose(last.pos[0], last.pos[1], last.pos[2], last.yaw, last.pitch);
    }

    private static double catmull(double p0, double p1, double p2, double p3, double u) {
        double u2 = u * u;
        double u3 = u2 * u;
        return 0.5 * ((2 * p1)
                + (-p0 + p2) * u
                + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u2
                + (-p0 + 3 * p1 - 3 * p2 + p3) * u3);
    }

    private static float lerp(float a, float b, double u) {
        return (float) (a + (b - a) * u);
    }

    private static float lerpAngle(float a, float b, double u) {
        double delta = ((b - a + 540.0) % 360.0) - 180.0;
        return (float) (a + delta * u);
    }

    private static double clamp(double value, double lo, double hi) {
        return value < lo ? lo : Math.min(value, hi);
    }

    public static final class Pose {
        public final double x;
        public final double y;
        public final double z;
        public final float yaw;
        public final float pitch;

        public Pose(double x, double y, double z, float yaw, float pitch) {
            this.x = x;
            this.y = y;
            this.z = z;
            this.yaw = yaw;
            this.pitch = pitch;
        }
    }
}
