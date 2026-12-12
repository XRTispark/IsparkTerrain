package com.isspark.terrain.mixin;

import com.isspark.terrain.debug.GenProfile;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.ChunkGenerator;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Feature-decoration phase hook for the opt-in worldgen profiler
 * ({@link GenProfile}). Inert unless a {@code -Disspark.profile.*} flag is set.
 */
@Mixin(ChunkGenerator.class)
public abstract class ChunkGeneratorProfileMixin {

    @Inject(method = "applyBiomeDecoration", at = @At("HEAD"), cancellable = true)
    private void isspark$profileFeatures(WorldGenLevel level, ChunkAccess chunk,
                                         StructureManager structureManager, CallbackInfo ci) {
        if (GenProfile.SKIP_FEATURES) {
            ci.cancel();
            return;
        }
        if (GenProfile.TIMING) {
            GenProfile.begin();
        }
    }

    @Inject(method = "applyBiomeDecoration", at = @At("RETURN"))
    private void isspark$profileFeaturesEnd(WorldGenLevel level, ChunkAccess chunk,
                                            StructureManager structureManager, CallbackInfo ci) {
        if (GenProfile.TIMING) {
            GenProfile.addFeature(GenProfile.elapsed());
        }
    }
}
