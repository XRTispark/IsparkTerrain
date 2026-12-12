package com.isspark.terrain.mixin;

import com.isspark.terrain.worldgen.StructureY;
import java.util.Optional;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.structures.MineshaftStructure;
import net.minecraft.world.level.levelgen.structure.structures.StrongholdStructure;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Publishes a surface-relative start Y for mineshafts and strongholds.
 *
 * <p>Both structures hardcode their Y as a bytecode constant ({@code bipush 50}
 * and {@code bipush 64}); this hook runs first, measures the local
 * {@code WORLD_SURFACE_WG} height and stores the replacement on the current
 * thread. The two {@code @ModifyConstant} mixins pick it up.
 */
@Mixin({MineshaftStructure.class, StrongholdStructure.class})
public class StructureYAnchorMixin {

    @Inject(method = "findGenerationPoint", at = @At("HEAD"))
    private void isspark$anchorY(Structure.GenerationContext ctx,
                                 CallbackInfoReturnable<Optional<Structure.GenerationStub>> cir) {
        boolean stronghold = (Object) this instanceof StrongholdStructure;
        StructureY.set(StructureY.compute(
                ctx, stronghold ? StructureY.STRONGHOLD_BELOW : StructureY.MINESHAFT_BELOW));
    }

    @Inject(method = "findGenerationPoint", at = @At("RETURN"))
    private void isspark$releaseY(Structure.GenerationContext ctx,
                                  CallbackInfoReturnable<Optional<Structure.GenerationStub>> cir) {
        StructureY.clear();
    }
}
