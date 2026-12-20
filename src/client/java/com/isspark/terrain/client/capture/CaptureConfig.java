package com.isspark.terrain.client.capture;

import net.minecraft.client.Minecraft;

import java.nio.file.Path;
import java.nio.file.Paths;

/**
 * System-property switch for the promo capture pipeline.
 *
 * <p>Nothing in this package runs unless {@code -Dissparkterrain.capture=<shots.json>}
 * is present, so the shipped mod keeps its normal behaviour.
 *
 * <p>Relative paths are resolved against the game directory, not the process
 * working directory, so the capture scripts can pass {@code promo-shots.json}
 * while Gradle starts the client from the repository root.
 */
public final class CaptureConfig {
    public static final String PROP = "issparkterrain.capture";

    private CaptureConfig() {
    }

    public static boolean enabled() {
        String path = System.getProperty(PROP);
        return path != null && !path.isBlank();
    }

    public static Path shotsPath() {
        return resolve(System.getProperty(PROP));
    }

    /** One of {@code 16x9}, {@code 9x16}, {@code still16x9}, {@code still9x16}. */
    public static String pass() {
        return System.getProperty(PROP + ".pass", "16x9");
    }

    public static Path outRoot() {
        return resolve(System.getProperty(PROP + ".out", "promo"));
    }

    /**
     * Open this singleplayer save (under {@code saves/}) instead of joining a
     * dedicated server. Chunk streaming inside the integrated server avoids the
     * stalled loopback socket writes that freeze remote chunk delivery.
     */
    public static String world() {
        return System.getProperty(PROP + ".world", "");
    }

    /** Force the vanilla renderer even when Iris is installed. */
    public static boolean vanilla() {
        return Boolean.getBoolean(PROP + ".vanilla");
    }

    public static String encoder() {
        return System.getProperty(PROP + ".encoder", "libx264");
    }

    /**
     * Which surface frames are read from: {@code target} (the
     * {@code mainRenderTarget} framebuffer object, works even when the window is
     * occluded) or {@code window} (the default framebuffer, i.e. what is
     * presented on screen).
     */
    public static boolean readWindow() {
        return "window".equalsIgnoreCase(System.getProperty(PROP + ".fbo", "target"));
    }

    /** Hide the game window; capture reads the render target, so it stays valid. */
    public static boolean headless() {
        return !"false".equalsIgnoreCase(System.getProperty(PROP + ".headless", "true"));
    }

    /** Chunk radius around the camera that must be loaded before a take starts. */
    public static int chunkWaitRadius() {
        return Integer.getInteger(PROP + ".chunkRadius", 6);
    }

    /** Render distance forced at capture time; options.txt clamps it on load. */
    public static int renderDistance() {
        return Integer.getInteger(PROP + ".renderDistance", 20);
    }

    /** How far along the view ray the terrain gate waits for chunks. */
    public static double viewSpan() {
        return Double.parseDouble(System.getProperty(PROP + ".viewSpan", "240"));
    }

    private static Path resolve(String value) {
        Path path = Paths.get(value);
        if (path.isAbsolute()) {
            return path;
        }
        return Minecraft.getInstance().gameDirectory.toPath().resolve(path).normalize();
    }
}
