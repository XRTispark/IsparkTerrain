package com.isspark.terrain.client;

import com.isspark.terrain.config.IsparkConfig;

/**
 * Client-side cloud layer override for the 2048-block overworld.
 *
 * <p>1.21.4 dimension types have no {@code cloud_height} field (added in 1.21.6),
 * so the vanilla cloud plane at Y=192 can only be moved from the client render
 * path. The value comes from {@code config/issparkterrain.json} (editable in the
 * mod's config screen) or {@code -Dissparkterrain.cloudHeight}; a value of 0 or
 * less disables the override.
 */
public final class CloudHeight {
    public static final String PROPERTY = IsparkConfig.PROPERTY_CLOUD_HEIGHT;
    public static final float DEFAULT = IsparkConfig.DEFAULT_CLOUD_HEIGHT;

    private CloudHeight() {
    }

    public static boolean enabled() {
        return IsparkConfig.get().cloudHeight() > 0.0F;
    }

    public static float height() {
        return IsparkConfig.get().cloudHeight();
    }
}
