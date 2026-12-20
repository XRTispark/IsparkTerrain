package com.isspark.terrain.client.capture;

import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.ConnectScreen;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.multiplayer.resolver.ServerAddress;

/**
 * Registers the capture pipeline when {@code -Dissparkterrain.capture} is set
 * and joins the dev server when {@code -Dissparkterrain.capture.server} is set.
 *
 * <p>The render hook lives in {@code GameRendererCaptureMixin}; this class only
 * starts the director and performs the one-shot auto-connect.
 */
public final class CaptureBootstrap {
    private static boolean registered;
    private static boolean connectStarted;
    private static String lastScreen;

    private CaptureBootstrap() {
    }

    public static void register() {
        if (registered || !CaptureConfig.enabled()) {
            return;
        }
        registered = true;
        CaptureDirector.get().start();
        ClientTickEvents.END_CLIENT_TICK.register(CaptureBootstrap::tryConnect);
    }

    private static void tryConnect(Minecraft minecraft) {
        if (minecraft.level == null && minecraft.screen != null) {
            String name = minecraft.screen.getClass().getName();
            if (!name.equals(lastScreen)) {
                lastScreen = name;
                com.isspark.terrain.IsparkTerrain.LOGGER.info("[promo] screen {}", name);
            }
        }
        String world = CaptureConfig.world();
        if (!world.isBlank()) {
            tryOpenWorld(minecraft, world);
            return;
        }
        String server = System.getProperty(CaptureConfig.PROP + ".server", "");
        if (connectStarted || server.isBlank() || minecraft.level != null) {
            return;
        }
        // The first launch shows the narrator/accessibility onboarding screen before
        // the title screen, so accept any screen except the connect screen itself.
        if (minecraft.screen == null || minecraft.screen instanceof ConnectScreen) {
            return;
        }
        connectStarted = true;
        ServerAddress address = ServerAddress.parseString(server);
        com.isspark.terrain.IsparkTerrain.LOGGER.info("[promo] connecting to {}", server);
        ConnectScreen.startConnecting(minecraft.screen, minecraft, address,
                new ServerData("promo", server, ServerData.Type.OTHER), false, null);
    }

    private static void tryOpenWorld(Minecraft minecraft, String world) {
        if (connectStarted || minecraft.level != null) {
            return;
        }
        // A headless window has no focus, so the vanilla pause-on-focus-loss
        // would freeze the integrated server as soon as the save opens.
        minecraft.options.pauseOnLostFocus = false;
        if (!(minecraft.screen instanceof net.minecraft.client.gui.screens.TitleScreen)) {
            return;
        }
        connectStarted = true;
        com.isspark.terrain.IsparkTerrain.LOGGER.info("[promo] opening singleplayer save {}", world);
        minecraft.createWorldOpenFlows().openWorld(world, () -> minecraft.setScreen(null));
    }
}
