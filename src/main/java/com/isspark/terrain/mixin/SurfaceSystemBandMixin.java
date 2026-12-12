package com.isspark.terrain.mixin;

import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.SurfaceSystem;
import net.minecraft.world.level.levelgen.synth.NormalNoise;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Keeps the badlands clay bands index inside the array in the 2048-tall container.
 *
 * <p>Vanilla computes {@code (y + offset + len) % len}, which only stays
 * non-negative because the world floor is -64 and {@code len} is 192. This
 * container starts at -512, so any badlands surface below y ~ -192 makes the
 * remainder negative and worldgen dies with
 * {@code ArrayIndexOutOfBoundsException: Index -1 out of bounds for length 192}.
 *
 * <p>{@code floorMod} is identical to the vanilla expression for every y the
 * vanilla container can reach, so this only changes the deep columns.
 */
@Mixin(SurfaceSystem.class)
public class SurfaceSystemBandMixin {

    @Shadow
    @Final
    private BlockState[] clayBands;

    @Shadow
    @Final
    private NormalNoise clayBandsOffsetNoise;

    @Inject(method = "getBand", at = @At("HEAD"), cancellable = true)
    private void isspark$floorModBand(int x, int y, int z,
                                      CallbackInfoReturnable<BlockState> cir) {
        int offset = (int) Math.round(this.clayBandsOffsetNoise.getValue(x, 0.0, z) * 4.0);
        cir.setReturnValue(this.clayBands[Math.floorMod(y + offset, this.clayBands.length)]);
    }
}
