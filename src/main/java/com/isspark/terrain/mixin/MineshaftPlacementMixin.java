package com.isspark.terrain.mixin;

import com.isspark.terrain.worldgen.StructureY;
import net.minecraft.util.RandomSource;
import net.minecraft.world.level.levelgen.structure.pieces.StructurePiecesBuilder;
import net.minecraft.world.level.levelgen.structure.structures.MineshaftStructure;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

/**
 * Places the finished mineshaft at the surface-relative anchor instead of the
 * vanilla sea-level band.
 *
 * <p>{@code bipush 50} only sets the initial room; the final Y comes from
 * {@code moveBelowSeaLevel}, whose random range scales with the container height.
 */
@Mixin(MineshaftStructure.class)
public class MineshaftPlacementMixin {

    @Redirect(
            method = "generatePiecesAndAdjust",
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
