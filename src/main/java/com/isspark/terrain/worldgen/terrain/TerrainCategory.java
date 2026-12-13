package com.isspark.terrain.worldgen.terrain;

/**
 * Coarse grouping for a registered terrain type.
 *
 * <p>This is metadata: the generator itself only needs
 * {@link TerrainType#surface()}, but grouping makes the registry browsable and
 * gives future passes (features, structures, diagnostics) one place to ask
 * "what kind of place is this biome?".
 */
public enum TerrainCategory {
    OCEAN,
    BEACH,
    RIVER,
    LAND,
    MOUNTAIN,
    CAVE,
    DEEP_DARK,
    SPECIAL
}
