package com.isspark.terrain.mixin;

import com.isspark.terrain.worldgen.StructureY;
import net.minecraft.world.level.levelgen.structure.structures.StrongholdPieces;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.Constant;
import org.spongepowered.asm.mixin.injection.ModifyConstant;

/**
 * Replaces the hardcoded stronghold start Y ({@code bipush 64} in the
 * {@code StairsDown} constructor used by {@code StrongholdPieces.StartPiece})
 * with the surface-relative one.
 */
@Mixin(StrongholdPieces.StairsDown.class)
public class StrongholdYConstantMixin {

    @ModifyConstant(method = "<init>", constant = @Constant(intValue = 64))
    private static int isspark$y(int original) {
        Integer y = StructureY.get();
        return y != null ? y : original;
    }
}
