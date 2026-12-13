package com.isspark.terrain.client;

/**
 * Client-side cloud layer override for the 2048-block overworld.
 *
 * <p>1.21.4 dimension types have no {@code cloud_height} field (added in 1.21.6),
 * so the vanilla cloud plane at Y=192 can only be moved from the client render
 * path. The value is read once from the {@code -Dissparkterrain.cloudHeight}
 * system property; a value of 0 or less disables the override.
 */
public final class CloudHeight {
    public static final String PROPERTY = "issparkterrain.cloudHeight";
    public static final float DEFAULT = 1024.0F;

    private static final float HEIGHT = read();

    private CloudHeight() {
    }

    public static boolean enabled() {
        return HEIGHT > 0.0F;
    }

    public static float height() {
        return HEIGHT;
    }

    private static float read() {
        String raw = System.getProperty(PROPERTY);
        if (raw == null || raw.isBlank()) {
            return DEFAULT;
        }
        try {
            float value = Float.parseFloat(raw.trim());
            return Float.isFinite(value) ? value : DEFAULT;
        } catch (NumberFormatException e) {
            return DEFAULT;
        }
    }
}
