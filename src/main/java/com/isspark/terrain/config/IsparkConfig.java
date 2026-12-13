package com.isspark.terrain.config;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.isspark.terrain.worldgen.heightmap.HeightmapSettings;
import com.mojang.serialization.JsonOps;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.Reader;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;

/**
 * Runtime and terrain knobs, persisted in {@code config/issparkterrain.json}.
 *
 * <p>Priority is: explicit system property ({@code -Dissparkterrain.*}) &gt; config file &gt;
 * built-in defaults, so the {@code -D} switches documented in the README keep working exactly
 * as before.
 *
 * <p>Two groups:
 * <ul>
 *   <li><b>runtime</b> — cloud height and the post-processing toggles. Read on every
 *       chunk/ frame, so a change applies to the next chunk and the next frame.</li>
 *   <li><b>terrain</b> — a JSON subset of {@code generator.settings} from
 *       {@code data/minecraft/dimension/overworld.json}. Only applied when a world is
 *       <em>created</em>: an existing world carries its settings in {@code level.dat}, and
 *       overriding them would create a seam between old and new chunks.</li>
 * </ul>
 */
public final class IsparkConfig {
    public static final String PROPERTY_CLOUD_HEIGHT = "issparkterrain.cloudHeight";
    public static final String PROPERTY_CLEAN_SHELLS = "issparkterrain.cleanShells";
    public static final String PROPERTY_MARK_RIVER_BIOMES = "issparkterrain.markRiverBiomes";
    public static final String PROPERTY_NORMALIZE_DEEP_DARK = "issparkterrain.normalizeDeepDark";
    public static final String PROPERTY_SURFACE_CACHE = "issparkterrain.surface.cache";
    public static final String PROPERTY_DEEP_DARK_DEPTH = "issparkterrain.deepDark.depth";

    public static final float DEFAULT_CLOUD_HEIGHT = 1024.0F;
    public static final int MAX_CLOUD_HEIGHT = 1536;
    public static final int DEFAULT_SURFACE_CACHE = 1 << 18;
    public static final int DEFAULT_DEEP_DARK_DEPTH = 221;

    private static final String FILE_NAME = "issparkterrain.json";
    private static final String BASELINE_RESOURCE = "/data/minecraft/dimension/overworld.json";
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().disableHtmlEscaping().create();
    private static final Logger LOGGER = LoggerFactory.getLogger("issparkterrain/config");

    private static volatile IsparkConfig instance;
    private static volatile JsonObject baseline;

    private volatile float cloudHeight = DEFAULT_CLOUD_HEIGHT;
    private volatile boolean cleanShells = true;
    private volatile boolean markRiverBiomes = true;
    private volatile boolean normalizeDeepDark = true;
    private volatile int surfaceCacheEntries = DEFAULT_SURFACE_CACHE;
    private volatile int deepDarkDepth = DEFAULT_DEEP_DARK_DEPTH;
    private volatile JsonObject terrain = new JsonObject();

    /**
     * Set by {@code LevelStorageAccessMixin}: {@code true} when the level already has a
     * {@code level.dat}. Defaults to {@code true} so an unknown state never overrides a world.
     * Static on purpose: the mixin may run before {@link #load()} assigns the instance.
     */
    private static volatile boolean existingWorld = true;

    private IsparkConfig() {
    }

    public static IsparkConfig get() {
        IsparkConfig local = instance;
        if (local == null) {
            load();
            local = instance;
        }
        return local;
    }

    public static synchronized void load() {
        IsparkConfig config = new IsparkConfig();
        Path file = file();
        if (Files.isRegularFile(file)) {
            try (Reader reader = Files.newBufferedReader(file, StandardCharsets.UTF_8)) {
                JsonElement root = JsonParser.parseReader(reader);
                if (root.isJsonObject()) {
                    config.read(root.getAsJsonObject());
                }
            } catch (Exception e) {
                LOGGER.warn("Failed to read {}; using defaults", file, e);
            }
        } else {
            config.save();
        }
        config.applySystemProperties();
        instance = config;
        LOGGER.info("Config {}: cloud_height={}, clean_shells={}, mark_river_biomes={}, "
                        + "normalize_deep_dark={}, surface_cache_entries={}, deep_dark_depth={}, "
                        + "terrain override keys={}",
                file, config.cloudHeight, config.cleanShells, config.markRiverBiomes,
                config.normalizeDeepDark, config.surfaceCacheEntries, config.deepDarkDepth,
                config.terrain.size());
    }

    public static Path file() {
        return FabricLoader.getInstance().getConfigDir().resolve(FILE_NAME);
    }

    // ------------------------------------------------------------------
    // Runtime values
    // ------------------------------------------------------------------

    public float cloudHeight() {
        return cloudHeight;
    }

    public void setCloudHeight(float value) {
        this.cloudHeight = clampFloat(value, 0.0F, MAX_CLOUD_HEIGHT);
    }

    public boolean cleanShells() {
        return cleanShells;
    }

    public void setCleanShells(boolean value) {
        this.cleanShells = value;
    }

    public boolean markRiverBiomes() {
        return markRiverBiomes;
    }

    public void setMarkRiverBiomes(boolean value) {
        this.markRiverBiomes = value;
    }

    public boolean normalizeDeepDark() {
        return normalizeDeepDark;
    }

    public void setNormalizeDeepDark(boolean value) {
        this.normalizeDeepDark = value;
    }

    public int surfaceCacheEntries() {
        return surfaceCacheEntries;
    }

    public void setSurfaceCacheEntries(int value) {
        this.surfaceCacheEntries = Math.max(0, Math.min(524288, value));
    }

    public int deepDarkDepth() {
        return deepDarkDepth;
    }

    public void setDeepDarkDepth(int value) {
        this.deepDarkDepth = Math.max(16, Math.min(1024, value));
    }

    public static boolean existingWorld() {
        return existingWorld;
    }

    public static void setExistingWorld(boolean value) {
        existingWorld = value;
    }

    // ------------------------------------------------------------------
    // Terrain overrides
    // ------------------------------------------------------------------

    public JsonObject terrain() {
        return terrain;
    }

    public JsonObject terrainCopy() {
        return terrain.deepCopy();
    }

    public void setTerrain(JsonObject value) {
        this.terrain = value == null ? new JsonObject() : value.deepCopy();
    }

    /**
     * Merges the {@code terrain} overrides into {@code settings}.
     *
     * <p>Called from {@code HeightmapChunkGenerator}'s constructor only when the level has no
     * {@code level.dat} yet. A merge that fails validation (e.g. a sea level outside the
     * container) logs a warning and keeps the packaged settings untouched.
     */
    public HeightmapSettings applyTerrainOverrides(HeightmapSettings settings) {
        JsonObject overrides = terrain;
        if (overrides == null || overrides.isEmpty()) {
            return settings;
        }
        JsonElement encoded = HeightmapSettings.CODEC.encodeStart(JsonOps.INSTANCE, settings).result()
                .orElse(null);
        if (encoded == null || !encoded.isJsonObject()) {
            LOGGER.warn("Could not encode HeightmapSettings for terrain override merge");
            return settings;
        }
        JsonObject merged = encoded.getAsJsonObject().deepCopy();
        mergeInto(merged, overrides);
        HeightmapSettings result = HeightmapSettings.CODEC.parse(JsonOps.INSTANCE, merged).result()
                .orElse(null);
        if (result == null) {
            LOGGER.warn("Terrain overrides are invalid; keeping the packaged settings");
            return settings;
        }
        return result;
    }

    /** Packaged {@code generator.settings}, used as the UI baseline and merge source. */
    public static JsonObject baselineSettings() {
        JsonObject local = baseline;
        if (local != null) {
            return local;
        }
        synchronized (IsparkConfig.class) {
            if (baseline == null) {
                baseline = readBaseline();
            }
            return baseline;
        }
    }

    private static JsonObject readBaseline() {
        try (InputStream in = IsparkConfig.class.getResourceAsStream(BASELINE_RESOURCE)) {
            if (in != null) {
                try (Reader reader = new InputStreamReader(in, StandardCharsets.UTF_8)) {
                    JsonElement root = JsonParser.parseReader(reader);
                    if (root.isJsonObject()) {
                        JsonElement generator = root.getAsJsonObject().get("generator");
                        if (generator != null && generator.isJsonObject()) {
                            JsonElement settings = generator.getAsJsonObject().get("settings");
                            if (settings != null && settings.isJsonObject()) {
                                return settings.getAsJsonObject().deepCopy();
                            }
                        }
                    }
                }
            }
        } catch (Exception e) {
            LOGGER.warn("Could not read {}; using encoded defaults", BASELINE_RESOURCE, e);
        }
        JsonElement encoded = HeightmapSettings.CODEC
                .encodeStart(JsonOps.INSTANCE, HeightmapSettings.DEFAULT).result().orElse(null);
        return encoded != null && encoded.isJsonObject() ? encoded.getAsJsonObject() : new JsonObject();
    }

    // ------------------------------------------------------------------
    // Persistence
    // ------------------------------------------------------------------

    public synchronized void save() {
        JsonObject root = new JsonObject();
        root.addProperty("cloud_height", cloudHeight);
        root.addProperty("clean_shells", cleanShells);
        root.addProperty("mark_river_biomes", markRiverBiomes);
        root.addProperty("normalize_deep_dark", normalizeDeepDark);
        root.addProperty("surface_cache_entries", surfaceCacheEntries);
        root.addProperty("deep_dark_depth", deepDarkDepth);
        root.add("terrain", terrain.deepCopy());
        Path file = file();
        try {
            Files.createDirectories(file.getParent());
            try (Writer writer = Files.newBufferedWriter(file, StandardCharsets.UTF_8)) {
                GSON.toJson(root, writer);
            }
        } catch (Exception e) {
            LOGGER.warn("Failed to write {}", file, e);
        }
    }

    private void read(JsonObject root) {
        cloudHeight = clampFloat(floatValue(root, "cloud_height", cloudHeight), 0.0F, MAX_CLOUD_HEIGHT);
        cleanShells = booleanValue(root, "clean_shells", cleanShells);
        markRiverBiomes = booleanValue(root, "mark_river_biomes", markRiverBiomes);
        normalizeDeepDark = booleanValue(root, "normalize_deep_dark", normalizeDeepDark);
        setSurfaceCacheEntries(intValue(root, "surface_cache_entries", surfaceCacheEntries));
        setDeepDarkDepth(intValue(root, "deep_dark_depth", deepDarkDepth));
        JsonElement terrainElement = root.get("terrain");
        if (terrainElement != null && terrainElement.isJsonObject()) {
            terrain = terrainElement.getAsJsonObject().deepCopy();
        }
    }

    private void applySystemProperties() {
        String value;
        if ((value = System.getProperty(PROPERTY_CLOUD_HEIGHT)) != null) {
            try {
                setCloudHeight(Float.parseFloat(value));
            } catch (NumberFormatException e) {
                LOGGER.warn("Ignoring invalid {}={}", PROPERTY_CLOUD_HEIGHT, value);
            }
        }
        if ((value = System.getProperty(PROPERTY_CLEAN_SHELLS)) != null) {
            cleanShells = !"false".equalsIgnoreCase(value);
        }
        if ((value = System.getProperty(PROPERTY_MARK_RIVER_BIOMES)) != null) {
            markRiverBiomes = !"false".equalsIgnoreCase(value);
        }
        if ((value = System.getProperty(PROPERTY_NORMALIZE_DEEP_DARK)) != null) {
            normalizeDeepDark = !"false".equalsIgnoreCase(value);
        }
        if ((value = System.getProperty(PROPERTY_SURFACE_CACHE)) != null) {
            try {
                setSurfaceCacheEntries(Integer.parseInt(value));
            } catch (NumberFormatException e) {
                LOGGER.warn("Ignoring invalid {}={}", PROPERTY_SURFACE_CACHE, value);
            }
        }
        if ((value = System.getProperty(PROPERTY_DEEP_DARK_DEPTH)) != null) {
            try {
                setDeepDarkDepth(Integer.parseInt(value));
            } catch (NumberFormatException e) {
                LOGGER.warn("Ignoring invalid {}={}", PROPERTY_DEEP_DARK_DEPTH, value);
            }
        }
    }

    // ------------------------------------------------------------------
    // Helpers
    // ------------------------------------------------------------------

    private static void mergeInto(JsonObject target, JsonObject source) {
        for (Map.Entry<String, JsonElement> entry : source.entrySet()) {
            JsonElement value = entry.getValue();
            JsonElement current = target.get(entry.getKey());
            if (value.isJsonObject() && current != null && current.isJsonObject()) {
                mergeInto(current.getAsJsonObject(), value.getAsJsonObject());
            } else {
                target.add(entry.getKey(), value.deepCopy());
            }
        }
    }

    private static float floatValue(JsonObject root, String key, float fallback) {
        JsonElement value = root.get(key);
        try {
            return value == null ? fallback : value.getAsFloat();
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static int intValue(JsonObject root, String key, int fallback) {
        JsonElement value = root.get(key);
        try {
            return value == null ? fallback : value.getAsInt();
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static boolean booleanValue(JsonObject root, String key, boolean fallback) {
        JsonElement value = root.get(key);
        try {
            return value == null ? fallback : value.getAsBoolean();
        } catch (RuntimeException e) {
            return fallback;
        }
    }

    private static float clampFloat(float value, float min, float max) {
        return Float.isFinite(value) ? Math.max(min, Math.min(max, value)) : min;
    }
}
