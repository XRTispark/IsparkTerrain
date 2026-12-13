package com.isspark.terrain.worldgen.terrain;

import com.isspark.terrain.IsparkTerrain;
import net.fabricmc.fabric.api.event.registry.FabricRegistryBuilder;
import net.minecraft.core.Holder;
import net.minecraft.core.Registry;
import net.minecraft.resources.ResourceKey;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.biome.Biome;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * The {@code issparkterrain:terrain_type} registry.
 *
 * <p>Every overworld biome used by {@code data/minecraft/dimension/overworld.json}
 * is registered here once, with its category and surface rule. The chunk
 * generator no longer string-matches biome paths; it asks this registry what to
 * paint. Modded or otherwise unseen biomes never mutate the frozen registry:
 * they are resolved through {@link #defaultFor(String)} and cached.
 */
public final class TerrainTypes {

    /** Number of unique biome ids in the mod's overworld dimension JSON. */
    public static final int EXPECTED_OVERWORLD_TYPES = 53;

    public static final ResourceKey<Registry<TerrainType>> REGISTRY_KEY =
            ResourceKey.createRegistryKey(
                    ResourceLocation.fromNamespaceAndPath(IsparkTerrain.MOD_ID, "terrain_type"));

    private static final Map<String, TerrainType> FALLBACKS = new ConcurrentHashMap<>();

    private static Registry<TerrainType> registry;

    private TerrainTypes() {
    }

    public static void bootstrap() {
        Registry<TerrainType> reg = FabricRegistryBuilder.createSimple(REGISTRY_KEY).buildAndRegister();
        registry = reg;

        // --- oceans -------------------------------------------------------
        define(reg, "ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "cold_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "deep_cold_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "deep_frozen_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "deep_lukewarm_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "deep_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "frozen_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "lukewarm_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        define(reg, "warm_ocean", TerrainCategory.OCEAN, SurfaceKind.OCEAN);

        // --- beaches ------------------------------------------------------
        define(reg, "beach", TerrainCategory.BEACH, SurfaceKind.OCEAN);
        define(reg, "snowy_beach", TerrainCategory.BEACH, SurfaceKind.OCEAN);
        // stony shores keep the grass rule; the slope threshold exposes stone.
        defineGrass(reg, "stony_shore", TerrainCategory.BEACH);

        // --- rivers -------------------------------------------------------
        define(reg, "river", TerrainCategory.RIVER, SurfaceKind.OCEAN);
        define(reg, "frozen_river", TerrainCategory.RIVER, SurfaceKind.OCEAN);

        // --- caves --------------------------------------------------------
        defineGrass(reg, "lush_caves", TerrainCategory.CAVE);
        defineGrass(reg, "dripstone_caves", TerrainCategory.CAVE);
        defineGrass(reg, "deep_dark", TerrainCategory.DEEP_DARK);

        // --- mountains ----------------------------------------------------
        define(reg, "frozen_peaks", TerrainCategory.MOUNTAIN, SurfaceKind.SNOW);
        define(reg, "jagged_peaks", TerrainCategory.MOUNTAIN, SurfaceKind.SNOW);
        define(reg, "snowy_slopes", TerrainCategory.MOUNTAIN, SurfaceKind.SNOW);
        define(reg, "grove", TerrainCategory.MOUNTAIN, SurfaceKind.SNOW);
        defineGrass(reg, "stony_peaks", TerrainCategory.MOUNTAIN);
        defineGrass(reg, "windswept_hills", TerrainCategory.MOUNTAIN);
        defineGrass(reg, "windswept_forest", TerrainCategory.MOUNTAIN);
        defineGrass(reg, "windswept_gravelly_hills", TerrainCategory.MOUNTAIN);
        defineGrass(reg, "windswept_savanna", TerrainCategory.MOUNTAIN);
        defineGrass(reg, "meadow", TerrainCategory.MOUNTAIN);
        defineGrass(reg, "cherry_grove", TerrainCategory.MOUNTAIN);

        // --- cold lowlands ------------------------------------------------
        define(reg, "snowy_plains", TerrainCategory.LAND, SurfaceKind.SNOW);
        define(reg, "snowy_taiga", TerrainCategory.LAND, SurfaceKind.SNOW);
        define(reg, "ice_spikes", TerrainCategory.LAND, SurfaceKind.SNOW);

        // --- special ------------------------------------------------------
        define(reg, "mushroom_fields", TerrainCategory.SPECIAL, SurfaceKind.MYCELIUM);

        // --- badlands -----------------------------------------------------
        define(reg, "badlands", TerrainCategory.LAND, SurfaceKind.RED_SAND);
        define(reg, "eroded_badlands", TerrainCategory.LAND, SurfaceKind.RED_SAND);
        define(reg, "wooded_badlands", TerrainCategory.LAND, SurfaceKind.RED_SAND);

        // --- podzol taigas ------------------------------------------------
        define(reg, "old_growth_pine_taiga", TerrainCategory.LAND, SurfaceKind.PODZOL);
        define(reg, "old_growth_spruce_taiga", TerrainCategory.LAND, SurfaceKind.PODZOL);

        // --- desert -------------------------------------------------------
        define(reg, "desert", TerrainCategory.LAND, SurfaceKind.DESERT);

        // --- temperate land ----------------------------------------------
        defineGrass(reg, "plains", TerrainCategory.LAND);
        defineGrass(reg, "sunflower_plains", TerrainCategory.LAND);
        defineGrass(reg, "forest", TerrainCategory.LAND);
        defineGrass(reg, "flower_forest", TerrainCategory.LAND);
        defineGrass(reg, "birch_forest", TerrainCategory.LAND);
        defineGrass(reg, "old_growth_birch_forest", TerrainCategory.LAND);
        defineGrass(reg, "dark_forest", TerrainCategory.LAND);
        defineGrass(reg, "taiga", TerrainCategory.LAND);
        defineGrass(reg, "swamp", TerrainCategory.LAND);
        defineGrass(reg, "mangrove_swamp", TerrainCategory.LAND);
        defineGrass(reg, "jungle", TerrainCategory.LAND);
        defineGrass(reg, "sparse_jungle", TerrainCategory.LAND);
        defineGrass(reg, "bamboo_jungle", TerrainCategory.LAND);
        defineGrass(reg, "savanna", TerrainCategory.LAND);
        defineGrass(reg, "savanna_plateau", TerrainCategory.LAND);

        if (reg.size() != EXPECTED_OVERWORLD_TYPES) {
            IsparkTerrain.LOGGER.warn("Registered {} terrain types, expected {} overworld biomes",
                    reg.size(), EXPECTED_OVERWORLD_TYPES);
        } else {
            IsparkTerrain.LOGGER.info("Registered {} terrain types ({} / {} overworld biomes)",
                    reg.size(), reg.size(), EXPECTED_OVERWORLD_TYPES);
        }
    }

    private static void define(Registry<TerrainType> reg, String path,
                               TerrainCategory category, SurfaceKind surface) {
        ResourceLocation id = id(path);
        Registry.register(reg, id, TerrainType.fixed(id, category, surface));
    }

    private static void defineGrass(Registry<TerrainType> reg, String path, TerrainCategory category) {
        ResourceLocation id = id(path);
        Registry.register(reg, id, TerrainType.grass(id, category));
    }

    private static ResourceLocation id(String biomePath) {
        return ResourceLocation.fromNamespaceAndPath(IsparkTerrain.MOD_ID, biomePath);
    }

    /** Resolves a biome holder, falling back for biomes unknown at bootstrap. */
    public static TerrainType get(Holder<Biome> biome) {
        String path = biome.unwrapKey()
                .map(key -> key.location().getPath())
                .orElse("");
        return get(path);
    }

    /** Resolves a biome path, falling back for biomes unknown at bootstrap. */
    public static TerrainType get(String biomePath) {
        Registry<TerrainType> reg = registry;
        if (reg != null) {
            TerrainType registered = reg.get(id(biomePath)).map(Holder::value).orElse(null);
            if (registered != null) {
                return registered;
            }
        }
        return FALLBACKS.computeIfAbsent(biomePath, TerrainTypes::defaultFor);
    }

    /**
     * Derives a type for a biome that has no registration.
     *
     * <p>Ordering mirrors the old hard-coded {@code buildSurface} chain so
     * unknown biomes keep the same materials they had before the registry:
     * ocean/river/beach first, then the special surfaces, then climate snow.
     */
    public static TerrainType defaultFor(String biomePath) {
        ResourceLocation id = id(biomePath);
        if (biomePath.contains("ocean")) {
            return TerrainType.fixed(id, TerrainCategory.OCEAN, SurfaceKind.OCEAN);
        }
        if (biomePath.contains("river")) {
            return TerrainType.fixed(id, TerrainCategory.RIVER, SurfaceKind.OCEAN);
        }
        if (biomePath.contains("beach")) {
            return TerrainType.fixed(id, TerrainCategory.BEACH, SurfaceKind.OCEAN);
        }
        if (biomePath.contains("mushroom")) {
            return TerrainType.fixed(id, TerrainCategory.SPECIAL, SurfaceKind.MYCELIUM);
        }
        if (biomePath.contains("badlands")) {
            return TerrainType.fixed(id, TerrainCategory.LAND, SurfaceKind.RED_SAND);
        }
        if (biomePath.contains("old_growth")
                && (biomePath.contains("spruce") || biomePath.contains("pine"))) {
            return TerrainType.fixed(id, TerrainCategory.LAND, SurfaceKind.PODZOL);
        }
        if (biomePath.contains("desert")) {
            return TerrainType.fixed(id, TerrainCategory.LAND, SurfaceKind.DESERT);
        }
        if (biomePath.contains("snow") || biomePath.contains("frozen")) {
            return TerrainType.fixed(id, TerrainCategory.LAND, SurfaceKind.SNOW);
        }
        return TerrainType.grass(id, TerrainCategory.LAND);
    }
}
