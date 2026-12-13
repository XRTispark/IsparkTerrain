package com.isspark.terrain.client.config;

import com.terraformersmc.modmenu.api.ConfigScreenFactory;
import com.terraformersmc.modmenu.api.ModMenuApi;

/**
 * Mod Menu entry point.
 *
 * <p>Loaded reflectively by Mod Menu only, so this class must never be referenced from
 * {@code IsparkTerrainClient}: the mod does not depend on Mod Menu at runtime.
 */
public class ModMenuIntegration implements ModMenuApi {
    @Override
    public ConfigScreenFactory<?> getModConfigScreenFactory() {
        return IsparkTerrainConfigScreen::new;
    }
}
