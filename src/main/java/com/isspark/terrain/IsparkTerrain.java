package com.isspark.terrain;

import com.isspark.terrain.config.IsparkConfig;
import com.isspark.terrain.worldgen.WaterfallFeature;
import com.isspark.terrain.worldgen.heightmap.HeightmapChunkGenerator;
import com.isspark.terrain.worldgen.terrain.TerrainTypes;
import net.fabricmc.api.ModInitializer;
import net.fabricmc.fabric.api.biome.v1.BiomeModifications;
import net.fabricmc.fabric.api.biome.v1.BiomeSelectors;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.ResourceKey;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.levelgen.GenerationStep;
import net.minecraft.world.level.levelgen.placement.PlacedFeature;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class IsparkTerrain implements ModInitializer {
    public static final String MOD_ID = "issparkterrain";
    public static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    public static final WaterfallFeature WATERFALL = new WaterfallFeature();

    @Override
    public void onInitialize() {
        // Config first: every toggle below reads it, and the terrain overrides are
        // needed before the first world's chunk generator is decoded.
        IsparkConfig.load();

        LOGGER.info("IsparkTerrain initializing...");
        LOGGER.info("Floating-shell cleaner: {}", com.isspark.terrain.worldgen.ShellCleaner.enabled()
                ? "on" : "off");

        // Register world presets, dimension types, etc.
        // Data-driven content is loaded automatically from JSON files

        Registry.register(BuiltInRegistries.FEATURE,
                ResourceLocation.fromNamespaceAndPath(MOD_ID, "waterfall"), WATERFALL);

        // Register the code-level terrain registry before any world is loaded,
        // so buildSurface can look up surface rules instead of matching biome
        // path strings.
        TerrainTypes.bootstrap();

        // Custom, fully data-parameterised overworld generator. The dimension
        // JSON in data/minecraft/dimension/overworld.json selects it by id.
        Registry.register(BuiltInRegistries.CHUNK_GENERATOR,
                ResourceLocation.fromNamespaceAndPath(MOD_ID, "heightmap"),
                HeightmapChunkGenerator.CODEC);

        // Attach the waterfall pass to every overworld biome without overriding
        // 134 biome JSONs: Fabric injects it into the feature lists at registry
        // load, after the configured/placed feature JSON has been read.
        ResourceKey<PlacedFeature> waterfall = ResourceKey.create(
                Registries.PLACED_FEATURE,
                ResourceLocation.fromNamespaceAndPath(MOD_ID, "waterfall"));
        BiomeModifications.addFeature(BiomeSelectors.foundInOverworld(),
                GenerationStep.Decoration.TOP_LAYER_MODIFICATION, waterfall);

        LOGGER.info("IsparkTerrain initialized!");
    }
}
