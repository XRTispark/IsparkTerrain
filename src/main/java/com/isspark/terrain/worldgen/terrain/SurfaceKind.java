package com.isspark.terrain.worldgen.terrain;

/**
 * Which top/filler material rule a terrain type uses.
 *
 * <p>The mapping from {@code SurfaceKind} to actual blocks lives in
 * {@code HeightmapChunkGenerator#buildSurface}; this enum only names the rule so
 * terrain types can be described declaratively.
 */
public enum SurfaceKind {
    /** Grass on top, dirt below; cold or high columns turn into {@link #SNOW}. */
    GRASS,
    /** Plain sand over sand. */
    SAND,
    /** Gravel over gravel. */
    GRAVEL,
    /** Bare stone (steep slopes). */
    STONE,
    /** Snow layer over dirt. */
    SNOW,
    /** Mycelium over dirt. */
    MYCELIUM,
    /** Podzol over dirt. */
    PODZOL,
    /** Red sand over terracotta. */
    RED_SAND,
    /** Sand over sandstone. */
    DESERT,
    /**
     * Ocean / river / beach floor: sand, switching to gravel on deep floors.
     * The depth switch needs the column's Y, so it is resolved per column
     * rather than per type.
     */
    OCEAN,
    /** Abyssal ocean floor: bare deepslate. */
    DEEPSLATE
}
