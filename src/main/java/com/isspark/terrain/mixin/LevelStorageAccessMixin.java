package com.isspark.terrain.mixin;

import com.isspark.terrain.config.IsparkConfig;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.level.storage.LevelStorageSource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Records whether the level being opened already exists.
 *
 * <p>{@code LevelStorageAccess} is constructed before the world's chunk generator is
 * decoded, so this is the earliest reliable point to tell "creating a new world" from
 * "loading an existing one". {@code IsparkConfig} only applies terrain overrides when no
 * {@code level.dat} exists, which keeps existing worlds byte-for-byte untouched.
 */
@Mixin(LevelStorageSource.LevelStorageAccess.class)
public abstract class LevelStorageAccessMixin {

    @Shadow
    public abstract Path getLevelPath(LevelResource resource);

    @Inject(method = "<init>", at = @At("TAIL"))
    private void issparkterrain$detectExistingWorld(LevelStorageSource source, String levelId, Path path,
                                                    CallbackInfo ci) {
        IsparkConfig.setExistingWorld(Files.exists(getLevelPath(LevelResource.LEVEL_DATA_FILE)));
    }
}
