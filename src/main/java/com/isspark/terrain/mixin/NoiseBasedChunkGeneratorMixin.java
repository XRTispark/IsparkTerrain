package com.isspark.terrain.mixin;

import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.levelgen.Aquifer;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Vanilla hardcodes the lava sea level at y = -54 in
 * {@code NoiseBasedChunkGenerator.createFluidPicker}, which is only 10 blocks above
 * the vanilla dimension floor of y = -64.
 *
 * <p>This mod uses a 2048-block-tall overworld container with min_y = -512. Left alone,
 * every air column below y = -54 would be filled with lava instead of water, which
 * turns all deep oceans into lava lakes and shifts the effective sea floor by hundreds
 * of blocks. Re-anchoring the lava line to {@code min_y + 10} restores the vanilla
 * "lava is a thin layer just above bedrock" behaviour regardless of container height.
 */
@Mixin(NoiseBasedChunkGenerator.class)
public abstract class NoiseBasedChunkGeneratorMixin {

    /** Distance above the dimension floor at which the lava sea sits, matching vanilla. */
    private static final int ISSPARK_LAVA_OFFSET = 10;

    @Inject(method = "createFluidPicker", at = @At("HEAD"), cancellable = true)
    private static void isspark$reanchorLavaLine(NoiseGeneratorSettings settings,
                                                 CallbackInfoReturnable<Aquifer.FluidPicker> cir) {
        int lavaLevel = settings.noiseSettings().minY() + ISSPARK_LAVA_OFFSET;
        int seaLevel = settings.seaLevel();

        Aquifer.FluidStatus lava = new Aquifer.FluidStatus(lavaLevel, Blocks.LAVA.defaultBlockState());
        Aquifer.FluidStatus fluid = new Aquifer.FluidStatus(seaLevel, settings.defaultFluid());

        // Same shape as vanilla: below the lava line -> lava, otherwise the default fluid.
        cir.setReturnValue((x, y, z) -> y < Math.min(lavaLevel, seaLevel) ? lava : fluid);
    }
}
