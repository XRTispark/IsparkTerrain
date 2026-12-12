package com.isspark.terrain.worldgen;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunkSection;

import java.util.Arrays;

/**
 * Puts the {@code deep_dark} band at a fixed distance below the local surface.
 *
 * <p>G2 asked for {@code (deep_dark top - surface)} to sit at -221 with a narrow
 * spread. That cannot be expressed as a climate parameter: {@code deep_dark}
 * only wins where another underground biome is not closer on the temperature /
 * humidity / erosion axes, so the crossover moves with those axes. Measured on
 * 726 columns the vanilla boundary landed at -528 with a 399 block spread even
 * after the depth band was pulled up (see docs/OPEN-GAPS.md, G2).
 *
 * <p>The fix is therefore a post-pass: the surface is read directly from the
 * blocks the density pass just wrote, and every column whose bottom biome is
 * {@code deep_dark} gets its band re-anchored to {@code surface - depth}. The
 * horizontal shape of {@code deep_dark} (which columns have it at all) is left
 * exactly as multi_noise chose it.
 *
 * <p>It runs inside the same {@code fillFromNoise} injection as
 * {@link ShellCleaner}, i.e. before surface rules, carvers and decoration, so
 * those stages see the normalised biomes. Biome resolution is 4 blocks, hence
 * the boundary is quantised to 4. On by default, disable with
 * {@code -Dissparkterrain.normalizeDeepDark=false}; the offset is
 * {@code -Dissparkterrain.deepDark.depth=221}.
 */
public final class BiomeDepthNormalizer {

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("issparkterrain.normalizeDeepDark", "true"));
    private static final int TARGET_DEPTH =
            Integer.getInteger("issparkterrain.deepDark.depth", 221);
    private static final int NONE = Integer.MIN_VALUE;

    private BiomeDepthNormalizer() {
    }

    public static boolean enabled() {
        return ENABLED;
    }

    /** @return the same chunk, with {@code deep_dark} re-anchored to the local surface. */
    public static ChunkAccess normalize(ChunkAccess chunk, int minY) {
        if (!ENABLED) {
            return chunk;
        }
        LevelChunkSection[] sections = chunk.getSections();
        if (sections.length == 0) {
            return chunk;
        }

        int[] surface = new int[256];
        Arrays.fill(surface, NONE);
        scanSurface(chunk, sections, minY, surface);

        // Bottom biome per biome column: that is where vanilla always keeps deep_dark.
        LevelChunkSection bottom = sections[0];
        Holder<Biome> deepDark = null;
        int[] qLimit = new int[16];
        Arrays.fill(qLimit, NONE);
        for (int qx = 0; qx < 4; qx++) {
            for (int qz = 0; qz < 4; qz++) {
                Holder<Biome> biome = bottom.getNoiseBiome(qx, 0, qz);
                if (!isDeepDark(biome)) {
                    continue;
                }
                deepDark = biome;
                int top = NONE;
                for (int dx = 0; dx < 4; dx++) {
                    for (int dz = 0; dz < 4; dz++) {
                        top = Math.max(top, surface[(qx * 4 + dx) * 16 + qz * 4 + dz]);
                    }
                }
                if (top == NONE) {
                    continue;
                }
                qLimit[qx * 4 + qz] = Math.floorDiv(top - TARGET_DEPTH, 4);
            }
        }
        if (deepDark == null) {
            return chunk;
        }

        // Read every biome before writing any: the resolver below runs cell by cell
        // and ChunkAccess#getNoiseBiome would otherwise return half-rewritten data.
        int minQy = chunk.getMinSectionY() * 4;
        int height = sections.length * 4;
        @SuppressWarnings("unchecked")
        Holder<Biome>[] original = new Holder[height * 16];
        for (int si = 0; si < sections.length; si++) {
            LevelChunkSection section = sections[si];
            for (int y = 0; y < 4; y++) {
                int row = (si * 4 + y) * 16;
                for (int x = 0; x < 4; x++) {
                    for (int z = 0; z < 4; z++) {
                        original[row + x * 4 + z] = section.getNoiseBiome(x, y, z);
                    }
                }
            }
        }

        final Holder<Biome> deep = deepDark;
        for (int si = 0; si < sections.length; si++) {
            final int baseQy = (chunk.getMinSectionY() + si) * 4;
            sections[si].fillBiomesFromNoise((qx, qy, qz, sampler) -> {
                int column = qx * 4 + qz;
                int limit = qLimit[column];
                if (limit != NONE && qy <= limit) {
                    return deep;
                }
                return original[(qy - minQy) * 16 + column];
            }, null, 0, baseQy, 0);
        }
        return chunk;
    }

    private static void scanSurface(ChunkAccess chunk, LevelChunkSection[] sections, int minY,
                                    int[] surface) {
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        int minSectionY = chunk.getMinSectionY();
        for (int si = sections.length - 1; si >= 0; si--) {
            LevelChunkSection section = sections[si];
            if (section == null || section.hasOnlyAir()) {
                continue;
            }
            int baseY = (minSectionY + si) * 16;
            for (int y = baseY + 15; y >= baseY && y >= minY; y--) {
                for (int x = 0; x < 16; x++) {
                    for (int z = 0; z < 16; z++) {
                        int index = x * 16 + z;
                        if (surface[index] == NONE && isTerrain(chunk, pos, x, y, z)) {
                            surface[index] = y;
                        }
                    }
                }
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

    private static boolean isDeepDark(Holder<Biome> biome) {
        return biome.unwrapKey()
                .map(key -> "deep_dark".equals(key.location().getPath()))
                .orElse(false);
    }
}
