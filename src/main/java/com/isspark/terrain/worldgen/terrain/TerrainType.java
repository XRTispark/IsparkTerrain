package com.isspark.terrain.worldgen.terrain;

import net.minecraft.resources.ResourceLocation;

import java.util.Objects;

/**
 * One registered terrain type: the generator-facing description of a biome's
 * surface behaviour.
 *
 * <p>Registered in the {@code issparkterrain:terrain_type} registry by
 * {@link TerrainTypes}. Unknown (e.g. modded) biomes never get an entry; they
 * are resolved through {@link TerrainTypes#defaultFor(String)} instead.
 *
 * @param id           registry id, e.g. {@code issparkterrain:plains}
 * @param category     coarse grouping used for management and diagnostics
 * @param surface      top/filler material rule
 * @param climateSnow  whether a cold base temperature turns the surface snowy
 * @param altitudeSnow whether columns above {@code surface.snow_line} turn snowy
 */
public record TerrainType(
        ResourceLocation id,
        TerrainCategory category,
        SurfaceKind surface,
        boolean climateSnow,
        boolean altitudeSnow) {

    public TerrainType {
        Objects.requireNonNull(id, "id");
        Objects.requireNonNull(category, "category");
        Objects.requireNonNull(surface, "surface");
    }

    /** Grass-like surface that still reacts to temperature and altitude. */
    public static TerrainType grass(ResourceLocation id, TerrainCategory category) {
        return new TerrainType(id, category, SurfaceKind.GRASS, true, true);
    }

    /** Fixed surface that ignores the snow overrides. */
    public static TerrainType fixed(ResourceLocation id, TerrainCategory category, SurfaceKind surface) {
        return new TerrainType(id, category, surface, false, false);
    }
}
