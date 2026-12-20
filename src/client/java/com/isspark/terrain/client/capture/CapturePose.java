package com.isspark.terrain.client.capture;

/**
 * Camera pose written by {@link CaptureDirector} and read by the camera mixin.
 *
 * <p>Kept in a separate class so the mixin does not have to pull the whole
 * director (and its ffmpeg process) into the camera code path.
 */
public final class CapturePose {
    public static volatile boolean active;
    public static volatile double x;
    public static volatile double y;
    public static volatile double z;
    public static volatile float yaw;
    public static volatile float pitch;

    private CapturePose() {
    }

    public static void set(double x, double y, double z, float yaw, float pitch) {
        CapturePose.x = x;
        CapturePose.y = y;
        CapturePose.z = z;
        CapturePose.yaw = yaw;
        CapturePose.pitch = pitch;
        active = true;
    }

    public static void clear() {
        active = false;
    }
}
