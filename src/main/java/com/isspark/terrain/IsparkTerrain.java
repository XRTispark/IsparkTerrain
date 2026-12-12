package com.isspark.terrain;

import com.isspark.terrain.worldgen.WaterfallFeature;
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
        LOGGER.info("IsparkTerrain initializing...");
        LOGGER.info("Floating-shell cleaner: {}", com.isspark.terrain.worldgen.ShellCleaner.enabled()
                ? "on" : "off");

        // Register world presets, dimension types, etc.
        // Data-driven content is loaded automatically from JSON files

        Registry.register(BuiltInRegistries.FEATURE,
                ResourceLocation.fromNamespaceAndPath(MOD_ID, "waterfall"), WATERFALL);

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
