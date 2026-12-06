package com.isspark.terrain;

import net.fabricmc.api.ModInitializer;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class IsparkTerrain implements ModInitializer {
    public static final String MOD_ID = "issparkterrain";
    public static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    @Override
    public void onInitialize() {
        LOGGER.info("IsparkTerrain initializing...");

        // Register world presets, dimension types, etc.
        // Data-driven content is loaded automatically from JSON files

        LOGGER.info("IsparkTerrain initialized!");
    }
}
