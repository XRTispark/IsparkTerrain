package com.isspark.terrain.client.mixin;

import com.isspark.terrain.client.capture.CaptureDirector;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.renderer.GameRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Captures one frame after the whole frame (world + GUI) has been rendered.
 *
 * <p>Hooked at the end of {@code GameRenderer.render} rather than in a world
 * render event so GUI-only shots (the config screen) are captured as well.
 */
@Mixin(GameRenderer.class)
public class GameRendererCaptureMixin {
    @Inject(method = "render(Lnet/minecraft/client/DeltaTracker;Z)V", at = @At("RETURN"))
    private void issparkterrain$afterRender(DeltaTracker deltaTracker, boolean renderLevel, CallbackInfo ci) {
        CaptureDirector.onFrame();
    }
}
