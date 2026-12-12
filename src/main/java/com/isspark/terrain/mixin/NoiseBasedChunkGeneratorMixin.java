package com.isspark.terrain.mixin;

import com.isspark.terrain.debug.GenProfile;
import com.isspark.terrain.worldgen.BiomeDepthNormalizer;
import com.isspark.terrain.worldgen.RiverBiomeMarker;
import com.isspark.terrain.worldgen.ShellCleaner;
import net.minecraft.server.level.WorldGenRegion;
import net.minecraft.world.level.biome.BiomeManager;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.levelgen.Aquifer;
import net.minecraft.world.level.levelgen.NoiseBasedChunkGenerator;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.blending.Blender;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.util.concurrent.CompletableFuture;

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

    /**
     * Drops floating thin shells before surface rules and carvers run (see
     * {@link ShellCleaner}). {@code fillFromNoise} is the point where aquifers
     * have already placed water, so the water line is known and a submerged
     * shelf can be told apart from a lid hanging in the air.
     */
    @Inject(method = "fillFromNoise", at = @At("RETURN"), cancellable = true)
    private void isspark$afterNoise(Blender blender, RandomState randomState,
                                    StructureManager structureManager, ChunkAccess chunk,
                                    CallbackInfoReturnable<CompletableFuture<ChunkAccess>> cir) {
        CompletableFuture<ChunkAccess> future = cir.getReturnValue();
        if (future == null) {
            return;
        }
        NoiseGeneratorSettings settings =
                ((NoiseBasedChunkGenerator) (Object) this).generatorSettings().value();
        // Only this mod's tall container produces the floating-crust artifact; leave
        // vanilla-height dimensions (nether/end/other mods) untouched.
        if (settings.noiseSettings().height() < 1024) {
            return;
        }
        boolean clean = ShellCleaner.enabled();
        long started = System.nanoTime();
        cir.setReturnValue(future.thenApply(c -> {
            if (GenProfile.TIMING) {
                GenProfile.addNoise(System.nanoTime() - started);
            }
            ChunkAccess out = clean ? ShellCleaner.clean(c, settings.seaLevel()) : c;
            if (RiverBiomeMarker.enabled()) {
                RiverBiomeMarker.mark(out, settings.noiseSettings().minY(),
                        randomState.router().ridges(), randomState.router().continents(),
                        ((NoiseBasedChunkGenerator) (Object) this).getBiomeSource(),
                        randomState.sampler());
            }
            if (BiomeDepthNormalizer.enabled()) {
                BiomeDepthNormalizer.normalize(out, settings.noiseSettings().minY());
            }
            GenProfile.chunkDone();
            return out;
        }));
    }

    @Inject(method = "applyCarvers", at = @At("HEAD"), cancellable = true)
    private void isspark$profileCarvers(WorldGenRegion region, long seed, RandomState randomState,
                                        BiomeManager biomeManager, StructureManager structureManager,
                                        ChunkAccess chunk, CallbackInfo ci) {
        if (GenProfile.SKIP_CARVERS) {
            ci.cancel();
            return;
        }
        if (GenProfile.TIMING) {
            GenProfile.begin();
        }
    }

    @Inject(method = "applyCarvers", at = @At("RETURN"))
    private void isspark$profileCarversEnd(WorldGenRegion region, long seed, RandomState randomState,
                                           BiomeManager biomeManager, StructureManager structureManager,
                                           ChunkAccess chunk, CallbackInfo ci) {
        if (GenProfile.TIMING) {
            GenProfile.addCarve(GenProfile.elapsed());
        }
    }

    @Inject(method = "buildSurface(Lnet/minecraft/server/level/WorldGenRegion;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/levelgen/RandomState;Lnet/minecraft/world/level/chunk/ChunkAccess;)V", at = @At("HEAD"), cancellable = true)
    private void isspark$profileSurface(WorldGenRegion region, StructureManager structureManager,
                                        RandomState randomState, ChunkAccess chunk, CallbackInfo ci) {
        if (GenProfile.SKIP_SURFACE) {
            ci.cancel();
            return;
        }
        if (GenProfile.TIMING) {
            GenProfile.begin();
        }
    }

    @Inject(method = "buildSurface(Lnet/minecraft/server/level/WorldGenRegion;Lnet/minecraft/world/level/StructureManager;Lnet/minecraft/world/level/levelgen/RandomState;Lnet/minecraft/world/level/chunk/ChunkAccess;)V", at = @At("RETURN"))
    private void isspark$profileSurfaceEnd(WorldGenRegion region, StructureManager structureManager,
                                           RandomState randomState, ChunkAccess chunk, CallbackInfo ci) {
        if (GenProfile.TIMING) {
            GenProfile.addSurface(GenProfile.elapsed());
        }
    }
}
