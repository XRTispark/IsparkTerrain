package com.isspark.terrain.client.mixin;

import com.isspark.terrain.client.capture.CapturePose;
import net.minecraft.client.Camera;
import net.minecraft.world.level.BlockGetter;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Overrides the vanilla camera pose while a promo shot is running. */
@Mixin(Camera.class)
public abstract class CameraPoseMixin {
    @Shadow
    protected abstract void setPosition(double x, double y, double z);

    @Shadow
    protected abstract void setRotation(float yaw, float pitch);

    @Inject(method = "setup", at = @At("TAIL"))
    private void issparkterrain$applyCapturePose(BlockGetter level, Entity entity,
            boolean detached, boolean thirdPersonReverse, float partialTick, CallbackInfo ci) {
        if (!CapturePose.active) {
            return;
        }
        setPosition(CapturePose.x, CapturePose.y, CapturePose.z);
        setRotation(CapturePose.yaw, CapturePose.pitch);
    }
}
