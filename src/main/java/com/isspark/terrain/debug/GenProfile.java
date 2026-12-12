package com.isspark.terrain.debug;

import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Opt-in worldgen phase profiler, off unless the JVM is started with
 * {@code -Disspark.profile.timing=true} (aggregate timings) or one of the
 * {@code -Disspark.profile.skip*} flags (leave a phase out entirely, so the
 * wall-clock cost of chunk generation attributable to it can be measured).
 *
 * <p>Kept in the jar because it is inert by default and is the only way to
 * attribute the 2048-container cost between the noise pass, surface rules,
 * carvers and feature decoration without a profiler attached to the server.
 */
public final class GenProfile {

    private static final Logger LOGGER = LoggerFactory.getLogger("issparkterrain/profile");

    public static final boolean TIMING = Boolean.getBoolean("isspark.profile.timing");
    public static final boolean SKIP_CARVERS = Boolean.getBoolean("isspark.profile.skipCarvers");
    public static final boolean SKIP_SURFACE = Boolean.getBoolean("isspark.profile.skipSurface");
    public static final boolean SKIP_FEATURES = Boolean.getBoolean("isspark.profile.skipFeatures");

    private static final AtomicLong NOISE_NS = new AtomicLong();
    private static final AtomicLong SURFACE_NS = new AtomicLong();
    private static final AtomicLong CARVE_NS = new AtomicLong();
    private static final AtomicLong FEATURE_NS = new AtomicLong();
    private static final AtomicInteger CHUNKS = new AtomicInteger();

    private GenProfile() {
    }

    public static void addNoise(long ns) {
        NOISE_NS.addAndGet(ns);
    }

    private static final ThreadLocal<long[]> START = ThreadLocal.withInitial(() -> new long[1]);

    public static void begin() {
        if (TIMING) {
            START.get()[0] = System.nanoTime();
        }
    }

    public static long elapsed() {
        return System.nanoTime() - START.get()[0];
    }

    public static void addSurface(long ns) {
        SURFACE_NS.addAndGet(ns);
    }

    public static void addCarve(long ns) {
        CARVE_NS.addAndGet(ns);
    }

    public static void addFeature(long ns) {
        FEATURE_NS.addAndGet(ns);
    }

    /** Called once per finished chunk; logs an aggregate every 64 chunks. */
    public static void chunkDone() {
        if (!TIMING) {
            return;
        }
        int done = CHUNKS.incrementAndGet();
        if (done > 3 && done % 32 != 0) {
            return;
        }
        double ms = 1_000_000.0;
        LOGGER.info("chunks={} noise={}ms surface={}ms carvers={}ms features={}ms",
                done,
                String.format("%.0f", NOISE_NS.get() / ms),
                String.format("%.0f", SURFACE_NS.get() / ms),
                String.format("%.0f", CARVE_NS.get() / ms),
                String.format("%.0f", FEATURE_NS.get() / ms));
    }
}
