package com.isspark.terrain.mixin;

import com.isspark.terrain.worldgen.StructureY;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.levelgen.structure.Structure;
import net.minecraft.world.level.levelgen.structure.pieces.StructurePiecesBuilder;
import net.minecraft.world.level.levelgen.structure.structures.StrongholdStructure;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.Redirect;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Places the finished stronghold at the surface-relative anchor instead of the
 * vanilla sea-level band. See {@link StructureY#placeAtAnchor}.
 *
 * <p>Unlike the mineshaft, {@code StrongholdStructure} hands the generator a
 * lazy {@link Structure.GenerationStub}, so {@code generatePieces} runs after
 * {@code findGenerationPoint} has returned. The anchor is therefore published
 * again here rather than relying on the one set by
 * {@link StructureYAnchorMixin}, which is already cleared by then.
 */
@Mixin(StrongholdStructure.class)
public class StrongholdPlacementMixin {

    @Inject(method = "generatePieces", at = @At("HEAD"))
    private static void isspark$publishAnchor(StructurePiecesBuilder builder,
                                              Structure.GenerationContext ctx,
                                              CallbackInfo ci) {
        StructureY.set(StructureY.compute(ctx, StructureY.STRONGHOLD_BELOW));
    }

    @Inject(method = "generatePieces", at = @At("RETURN"))
    private static void isspark$releaseAnchor(StructurePiecesBuilder builder,
                                              Structure.GenerationContext ctx,
                                              CallbackInfo ci) {
        StructureY.clear();
    }

    @Redirect(
            method = "generatePieces",
            at = @At(
                    value = "INVOKE",
                    target = "Lnet/minecraft/world/level/levelgen/structure/pieces/"
                            + "StructurePiecesBuilder;moveBelowSeaLevel(IILnet/minecraft/util/"
                            + "RandomSource;I)I"))
    private static int isspark$place(StructurePiecesBuilder builder, int seaLevel,
                                     int minY, RandomSource random, int offset) {
        return StructureY.placeAtAnchor(builder, seaLevel, minY, random, offset);
    }
}
