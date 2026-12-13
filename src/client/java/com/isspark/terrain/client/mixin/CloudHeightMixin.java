package com.isspark.terrain.client.mixin;

import com.isspark.terrain.client.CloudHeight;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.CloudRenderer;
import net.minecraft.world.level.dimension.DimensionType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/**
 * Moves the vanilla cloud plane of the 2048-block overworld up to
 * {@link CloudHeight#DEFAULT} (Y=1024).
 *
 * <p>1.21.4 resolves the cloud height in {@code LevelRenderer} from
 * {@code DimensionSpecialEffects.getCloudHeight()} + 0.33F and passes it as the
 * {@code cloudHeight} argument of {@code CloudRenderer.render}. That argument is
 * the third parameter, i.e. the first {@code float} of the method.
 */
@Mixin(CloudRenderer.class)
public class CloudHeightMixin {
    @ModifyVariable(
            method = "render(ILnet/minecraft/client/CloudStatus;FLorg/joml/Matrix4f;Lorg/joml/Matrix4f;Lnet/minecraft/world/phys/Vec3;F)V",
            at = @At("HEAD"),
            argsOnly = true,
            ordinal = 0)
    private float issparkterrain$overrideCloudHeight(float cloudHeight) {
        if (!CloudHeight.enabled()) {
            return cloudHeight;
        }
        ClientLevel level = Minecraft.getInstance().level;
        if (level == null) {
            return cloudHeight;
        }
        DimensionType type = level.dimensionType();
        // Only the modded overworld; the nether and the end keep vanilla clouds.
        if (type.minY() != -512 || type.height() != 2048) {
            return cloudHeight;
        }
        float target = CloudHeight.height();
        if (target <= level.getMinY() || target >= level.getMaxY()) {
            return cloudHeight;
        }
        return target;
    }
}
