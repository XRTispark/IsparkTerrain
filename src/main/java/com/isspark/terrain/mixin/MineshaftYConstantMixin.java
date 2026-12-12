package com.isspark.terrain.mixin;

import com.isspark.terrain.worldgen.StructureY;
import net.minecraft.world.level.levelgen.structure.structures.MineshaftStructure;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.Constant;
import org.spongepowered.asm.mixin.injection.ModifyConstant;

/** Replaces the hardcoded mineshaft start Y ({@code bipush 50}) with the surface-relative one. */
@Mixin(MineshaftStructure.class)
public class MineshaftYConstantMixin {

    @ModifyConstant(method = "findGenerationPoint", constant = @Constant(intValue = 50))
    private static int isspark$y(int original) {
        Integer y = StructureY.get();
        return y != null ? y : original;
    }
}
