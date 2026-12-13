package com.isspark.terrain.worldgen;

import com.isspark.terrain.config.IsparkConfig;
import net.minecraft.world.level.levelgen.RandomState;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.Collections;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicLong;

/**
 * World-level cache for {@code NoiseChunk.computePreliminarySurfaceLevel}.
 *
 * <p>The 2048-block-tall container makes that scan expensive: the aquifer asks for the
 * preliminary surface of a whole 5x5-chunk neighbourhood, so every chunk re-scans up to
 * 13 columns of ~190 vertical steps through the full density tree. The value depends only
 * on (x, z, seed, settings) and is therefore shared by every chunk that queries it.
 *
 * <p>Chunks generated next to pre-existing terrain run this scan with density blending
 * active, where the result legitimately differs per chunk; the mixin only enables the
 * cache when the chunk's blender is {@link net.minecraft.world.level.levelgen.blending.Blender#empty()}.
 *
 * <p>{@code -Dissparkterrain.surface.cache=<n>} sets the entry cap (default 262144 columns,
 * about 12 MB); 0 disables the cache.
 */
public final class PreliminarySurfaceCache {

    private static final Logger LOGGER = LoggerFactory.getLogger("issparkterrain/surface-cache");

    private static final boolean REPORT = Boolean.getBoolean("isspark.profile.timing");

    /** Diagnostic: every computed column is appended to this file (see {@code -Dissparkterrain.surface.dump}). */
    private static final String DUMP_PATH = System.getProperty("issparkterrain.surface.dump");
    private static final Object DUMP_LOCK = new Object();
    private static java.io.PrintWriter dump;

    private static final Map<RandomState, ConcurrentHashMap<Long, Integer>> CACHES =
            Collections.synchronizedMap(new WeakHashMap<>());

    private static final AtomicLong HITS = new AtomicLong();
    private static final AtomicLong MISSES = new AtomicLong();

    private PreliminarySurfaceCache() {
    }

    /** Per-{@link RandomState} (one per level) surface map, or {@code null} when disabled. */
    public static ConcurrentHashMap<Long, Integer> forState(RandomState state) {
        if (IsparkConfig.get().surfaceCacheEntries() <= 0) {
            return null;
        }
        synchronized (CACHES) {
            return CACHES.computeIfAbsent(state, key -> new ConcurrentHashMap<>(4096));
        }
    }

    public static void put(ConcurrentHashMap<Long, Integer> cache, long key, int value) {
        int maxEntries = IsparkConfig.get().surfaceCacheEntries();
        if (maxEntries <= 0) {
            return;
        }
        if (cache.size() >= maxEntries) {
            cache.clear();
        }
        cache.put(key, value);
    }

    /** Called for every freshly computed column; only writes when the dump property is set. */
    public static void record(int x, int z, int value) {
        if (DUMP_PATH == null) {
            return;
        }
        synchronized (DUMP_LOCK) {
            if (dump == null) {
                try {
                    dump = new java.io.PrintWriter(new java.io.BufferedWriter(
                            java.nio.file.Files.newBufferedWriter(java.nio.file.Path.of(DUMP_PATH))));
                    Runtime.getRuntime().addShutdownHook(new Thread(() -> {
                        synchronized (DUMP_LOCK) {
                            if (dump != null) {
                                dump.flush();
                                dump.close();
                                dump = null;
                            }
                        }
                    }));
                } catch (java.io.IOException e) {
                    LOGGER.warn("cannot open surface dump {}", DUMP_PATH, e);
                    return;
                }
            }
            dump.println(x + "," + z + "," + value);
        }
    }

    public static void hit() {
        if (REPORT) {
            long n = HITS.incrementAndGet() + MISSES.get();
            if (n % 1024 == 0) {
                log();
            }
        }
    }

    public static void miss() {
        if (REPORT) {
            long n = HITS.get() + MISSES.incrementAndGet();
            if (n % 1024 == 0) {
                log();
            }
        }
    }

    private static void log() {
        long h = HITS.get();
        long m = MISSES.get();
        LOGGER.info("preliminary surface cache hits={} misses={} hitRate={}%",
                h, m, String.format("%.1f", 100.0 * h / Math.max(1, h + m)));
    }
}
