package com.isspark.terrain.worldgen;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.level.WorldGenLevel;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.levelgen.feature.Feature;
import net.minecraft.world.level.levelgen.feature.FeaturePlaceContext;
import net.minecraft.world.level.levelgen.feature.configurations.NoneFeatureConfiguration;

/**
 * Places a vertical water sheet against a cliff face that crosses sea level.
 *
 * <p>The aquifer stops at {@code sea_level}, so above it there is no standing
 * water and the carved "waterfall steps" (river_surface_window) only ever show a
 * dry drop plus a pool at the bottom. This feature looks for a column whose
 * top is at or below the water line with a steep neighbour above it, then fills
 * the air between the pool surface and the cliff top with water source blocks.
 *
 * <p>Deliberately conservative: it only runs where the low side is already at
 * or below sea level, refuses drops taller than {@link #MAX_DROP}, and only
 * replaces air, so it can never flood a hillside or bury terrain.
 */
public class WaterfallFeature extends Feature<NoneFeatureConfiguration> {

    private static final BlockState WATER = Blocks.WATER.defaultBlockState();
    private static final int MAX_DROP = 48;
    private static final int MIN_CLIFF = 4;
    private static final int MAX_BASE_DEPTH = 64;
    private static final Direction[] HORIZONTAL = {
            Direction.NORTH, Direction.SOUTH, Direction.WEST, Direction.EAST,
    };

    public WaterfallFeature() {
        super(NoneFeatureConfiguration.CODEC);
    }

    @Override
    public boolean place(FeaturePlaceContext<NoneFeatureConfiguration> ctx) {
        WorldGenLevel level = ctx.level();
        BlockPos origin = ctx.origin();
        int sea = ctx.chunkGenerator().getSeaLevel();
        int x = origin.getX();
        int z = origin.getZ();

        // WORLD_SURFACE_WG returns the first free y, so the top solid/water block is one below.
        int top = level.getHeight(Heightmap.Types.WORLD_SURFACE_WG, x, z) - 1;
        if (top > sea - 1 || top < sea - MAX_BASE_DEPTH) {
            // Not a shallow column at the water line: either dry ground above sea or a
            // deep (possibly stale-heightmap) reading. Both are skipped.
            return false;
        }

        int cliffTop = sea + MIN_CLIFF;
        for (Direction dir : HORIZONTAL) {
            int nx = x + dir.getStepX();
            int nz = z + dir.getStepZ();
            int neighbour = level.getHeight(Heightmap.Types.WORLD_SURFACE_WG, nx, nz) - 1;
            if (neighbour > cliffTop && neighbour <= sea + MAX_DROP) {
                cliffTop = neighbour;
            }
        }
        if (cliffTop <= sea + MIN_CLIFF) {
            return false;  // no steep neighbour high enough
        }

        boolean placed = false;
        for (int y = sea; y < cliffTop; y++) {
            BlockPos pos = new BlockPos(x, y, z);
            if (level.getBlockState(pos).isAir()) {
                level.setBlock(pos, WATER, 2);
                placed = true;
            }
        }
        return placed;
    }
}
