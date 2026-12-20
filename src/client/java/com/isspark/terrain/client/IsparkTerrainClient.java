package com.isspark.terrain.client;

import com.isspark.terrain.IsparkTerrain;
import com.isspark.terrain.client.capture.CaptureBootstrap;
import com.isspark.terrain.client.config.IsparkTerrainConfigScreen;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandManager;
import net.fabricmc.fabric.api.client.command.v2.ClientCommandRegistrationCallback;
import net.minecraft.client.Minecraft;

public class IsparkTerrainClient implements ClientModInitializer {
    @Override
    public void onInitializeClient() {
        IsparkTerrain.LOGGER.info("Cloud height override: {} (property {})",
                CloudHeight.enabled() ? CloudHeight.height() : "off", CloudHeight.PROPERTY);

        // Fallback entry point for players who do not install Mod Menu. The config
        // screen itself is client-only and does not require any extra mod.
        ClientCommandRegistrationCallback.EVENT.register((dispatcher, registryAccess) ->
                dispatcher.register(ClientCommandManager.literal("issparkterrain")
                        .then(ClientCommandManager.literal("config")
                                .executes(context -> {
                                    Minecraft minecraft = Minecraft.getInstance();
                                    minecraft.setScreen(new IsparkTerrainConfigScreen(minecraft.screen));
                                    return 1;
                                }))));

        // Promo capture harness: inert unless -Dissparkterrain.capture=<shots.json> is set.
        CaptureBootstrap.register();
    }
}
