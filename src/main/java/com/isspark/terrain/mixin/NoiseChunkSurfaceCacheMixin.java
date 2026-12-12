package com.isspark.terrain.mixin;

import com.isspark.terrain.worldgen.PreliminarySurfaceCache;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.levelgen.Aquifer;
import net.minecraft.world.level.levelgen.DensityFunctions;
import net.minecraft.world.level.levelgen.NoiseChunk;
import net.minecraft.world.level.levelgen.NoiseGeneratorSettings;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.blending.Blender;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.util.concurrent.ConcurrentHashMap;

/**
 * Shares {@code NoiseChunk.preliminarySurfaceLevel} between chunks: see
 * {@link PreliminarySurfaceCache}. Only active for the tall container with an empty
 * blender (no density blending with pre-existing chunks), so cached values are exactly
 * the ones vanilla would compute for that column.
 */
@Mixin(NoiseChunk.class)
public abstract class NoiseChunkSurfaceCacheMixin {

    @Unique
    private ConcurrentHashMap<Long, Integer> isspark$surfaceCache;

    @Inject(method = "forChunk", at = @At("RETURN"))
    private static void isspark$attachSurfaceCache(ChunkAccess chunk, RandomState randomState,
                                                   DensityFunctions.BeardifierOrMarker beardifier,
                                                   NoiseGeneratorSettings settings,
                                                   Aquifer.FluidPicker fluidPicker,
                                                   Blender blender,
                                                   CallbackInfoReturnable<NoiseChunk> cir) {
        NoiseChunk noiseChunk = cir.getReturnValue();
        if (noiseChunk == null || blender != Blender.empty()) {
            return;
        }
        if (settings.noiseSettings().height() < 1024) {
            return;
        }
        ((NoiseChunkSurfaceCacheMixin) (Object) noiseChunk).isspark$surfaceCache =
                PreliminarySurfaceCache.forState(randomState);
    }

    @Inject(method = "preliminarySurfaceLevel", at = @At("HEAD"), cancellable = true)
    private void isspark$cachedSurface(int x, int z, CallbackInfoReturnable<Integer> cir) {
        ConcurrentHashMap<Long, Integer> cache = this.isspark$surfaceCache;
        if (cache == null) {
            return;
        }
        Integer value = cache.get(net.minecraft.server.level.ColumnPos.asLong(x, z));
        if (value != null) {
            PreliminarySurfaceCache.hit();
            cir.setReturnValue(value);
        }
    }

    @Inject(method = "preliminarySurfaceLevel", at = @At("RETURN"))
    private void isspark$storeSurface(int x, int z, CallbackInfoReturnable<Integer> cir) {
        int value = cir.getReturnValue();
        PreliminarySurfaceCache.record(x, z, value);
        ConcurrentHashMap<Long, Integer> cache = this.isspark$surfaceCache;
        if (cache == null) {
            return;
        }
        PreliminarySurfaceCache.miss();
        PreliminarySurfaceCache.put(cache, net.minecraft.server.level.ColumnPos.asLong(x, z), value);
    }
}
