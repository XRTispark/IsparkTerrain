package com.isspark.terrain.worldgen;

import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.levelgen.structure.Structure;

/**
 * Surface-relative Y anchor for the two structures whose height is hardcoded in
 * vanilla code rather than in JSON.
 *
 * <p>Vanilla puts abandoned mineshafts at {@code y = 50} and the stronghold
 * start at {@code y = 64} as bytecode constants, tuned for a sea level of 63.
 * In this mod's 2048-block container (sea level 165, terrain median near y = 0..100)
 * a fixed Y either floats above the ground or ends up far too deep, so both are
 * re-anchored a fixed distance below the local worldgen surface.
 *
 * <p>{@code findGenerationPoint} sets the value on the generating thread,
 * {@code @ModifyConstant} rewrites the hardcoded constant, and {@code RETURN}
 * clears it again.
 */
public final class StructureY {

    /** Blocks below the local {@code WORLD_SURFACE_WG} for a mineshaft entrance. */
    public static final int MINESHAFT_BELOW = 40;
    /** Blocks below the local surface for the stronghold start room. */
    public static final int STRONGHOLD_BELOW = 96;

    private static final ThreadLocal<Integer> ANCHOR = new ThreadLocal<>();

    private StructureY() {
    }

    /** Local surface height minus {@code blocksBelow}, clamped inside the container. */
    public static int compute(Structure.GenerationContext ctx, int blocksBelow) {
        int x = ctx.chunkPos().getMiddleBlockX();
        int z = ctx.chunkPos().getMiddleBlockZ();
        int surface = ctx.chunkGenerator().getBaseHeight(
                x, z, Heightmap.Types.WORLD_SURFACE_WG,
                ctx.heightAccessor(), ctx.randomState());
        int minY = ctx.heightAccessor().getMinY();
        int maxY = ctx.heightAccessor().getMaxY();
        return Math.max(minY + 16, Math.min(maxY - 16, surface - blocksBelow));
    }

    public static void set(int y) {
        ANCHOR.set(y);
    }

    public static Integer get() {
        return ANCHOR.get();
    }

    public static void clear() {
        ANCHOR.remove();
    }
}
