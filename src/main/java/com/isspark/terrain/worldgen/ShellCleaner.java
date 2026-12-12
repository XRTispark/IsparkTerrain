package com.isspark.terrain.worldgen;

import net.minecraft.core.BlockPos;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;

/**
 * Removes floating thin shells after the density pass.
 *
 * <p>The 2048-block container is built from {@code base_3d_noise}, and near the
 * zero crossing of its density the sign can flip several times above the
 * ground. The result is a thin lid of stone hanging in the air, separated from
 * the main body by a cave or an aquifer pocket. In the 96x96 offline sample
 * this showed up in 8.65% of columns (G13).
 *
 * <p>Vanilla has the same phenomenon but hides it: the vanilla container is
 * only 384 blocks tall and the surface is carved, so lids are rare. Here the
 * lid is the topmost positive cell of the density function and surface rules
 * paint grass on it, which makes an obviously floating island.
 *
 * <p>This pass runs on the chunk right after {@code fillFromNoise}, i.e. after
 * aquifers have placed fluids but before surface rules and carvers. For every
 * column it walks down from the top and drops a solid run when all of these
 * hold:
 *
 * <ul>
 *   <li>the run is thinner than {@code maxThickness} (a thick plate is a real
 *       overhang / arch, not a shell);</li>
 *   <li>it is separated from the next solid run by at least {@code minGap}
 *       air cells (a 1-2 block gap is ordinary surface roughness);</li>
 *   <li>another solid run follows below it;</li>
 *   <li>the whole run lies above sea level -- below the water line the same
 *       plate is a submerged shelf, and punching air into the ocean would
 *       create the very internal cavities G10 measures.</li>
 * </ul>
 *
 * Only stone/air is touched: the flag is checked once more per block so water
 * and lava are never overwritten. The pass is on by default and can be turned
 * off with {@code -Dissparkterrain.cleanShells=false}.
 */
public final class ShellCleaner {

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("issparkterrain.cleanShells", "true"));
    private static final int MAX_SHELL =
            Integer.getInteger("issparkterrain.shell.maxThickness", 63);
    private static final int MIN_GAP =
            Integer.getInteger("issparkterrain.shell.minGap", 8);
    /** Cap the gap scan; anything at or above MIN_GAP is equivalent to us. */
    private static final int GAP_CAP = 16;

    private ShellCleaner() {
    }

    public static boolean enabled() {
        return ENABLED;
    }

    /** @return the same chunk, with floating thin shells removed. */
    public static ChunkAccess clean(ChunkAccess chunk, int seaLevel) {
        if (!ENABLED) {
            return chunk;
        }
        int maxY = chunk.getMaxY();
        if (seaLevel >= maxY) {
            return chunk;
        }
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        for (int x = 0; x < 16; x++) {
            for (int z = 0; z < 16; z++) {
                cleanColumn(chunk, x, z, seaLevel, maxY, pos);
            }
        }
        return chunk;
    }

    private static void cleanColumn(ChunkAccess chunk, int x, int z, int seaLevel, int maxY,
                                    BlockPos.MutableBlockPos pos) {
        int y = maxY;
        while (y > seaLevel) {
            // Top of the next solid run.
            while (y > seaLevel && !isTerrain(chunk, pos, x, y, z)) {
                y--;
            }
            if (y <= seaLevel) {
                return;
            }
            int runTop = y;
            while (y > seaLevel && isTerrain(chunk, pos, x, y, z)) {
                y--;
            }
            int runBottom = y + 1;
            int thickness = runTop - runBottom + 1;

            // Gap below the run, capped: we only need "at least MIN_GAP".
            int gap = 0;
            int gapY = runBottom - 1;
            while (gapY > seaLevel && gap < GAP_CAP && !isTerrain(chunk, pos, x, gapY, z)) {
                gap++;
                gapY--;
            }
            boolean hasBodyBelow = gapY > seaLevel && isTerrain(chunk, pos, x, gapY, z);

            if (thickness <= MAX_SHELL && gap >= MIN_GAP && hasBodyBelow) {
                for (int yy = runBottom; yy <= runTop; yy++) {
                    if (!isTerrain(chunk, pos, x, yy, z)) {
                        continue;  // never touch water/lava left by an aquifer
                    }
                    chunk.setBlockState(pos.set(x, yy, z), Blocks.AIR.defaultBlockState(), false);
                }
                y = gapY;  // resume at the top of the body
            } else {
                return;    // attached to the body (or below the water line): leave it
            }
        }
    }

    private static boolean isTerrain(ChunkAccess chunk, BlockPos.MutableBlockPos pos,
                                     int x, int y, int z) {
        BlockState state = chunk.getBlockState(pos.set(x, y, z));
        if (state.isAir()) {
            return false;
        }
        return state.getFluidState().isEmpty();
    }
}
