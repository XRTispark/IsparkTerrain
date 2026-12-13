package com.isspark.terrain.client;

import com.isspark.terrain.IsparkTerrain;
import net.fabricmc.api.ClientModInitializer;

public class IsparkTerrainClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        IsparkTerrain.LOGGER.info("Cloud height override: {} (property {})",
                CloudHeight.enabled() ? CloudHeight.height() : "off", CloudHeight.PROPERTY);
    }
}
