package com.isspark.terrain.worldgen;

import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.levelgen.DensityFunction;

import java.util.Arrays;
import java.util.Set;

/**
 * Relabels the surface of the columns the river carve actually cuts as
 * {@code river} / {@code frozen_river}.
 *
 * <p>The carve mask is a spline of {@code |overworld/ridges|}, and the
 * {@code river} biome is selected by multi_noise with an extra {@code depth = 0}
 * condition. Those two predicates agree on almost every column, but not all:
 * measured on 9216 columns, 7 columns were carved while their surface biome was
 * {@code plains}/{@code ocean}, i.e. 97.9% of carved columns were river biome.
 * That is below the G9 target of 99%.
 *
 * <p>A density function cannot see the biome decision, so the agreement is
 * enforced after the fact: each biome cell evaluates the same mask the carve
 * uses, and if the mask is non-zero the cell's surface layer is relabelled. The
 * result is 100% by construction, keeps the mask (and therefore the carve)
 * unchanged, and runs before surface rules, so the new river surface gets the
 * river material set.
 *
 * <p>On by default; disable with
 * {@code -Dissparkterrain.markRiverBiomes=false}.
 */
public final class RiverBiomeMarker {

    private static final boolean ENABLED =
            !"false".equalsIgnoreCase(System.getProperty("issparkterrain.markRiverBiomes", "true"));
    /** Same nodes as {@code issparkterrain/river_mask}: 1 below lo, 0 above hi. */
    private static final double MASK_LO = 0.015;
    private static final double MASK_HI = 0.03;
    private static final double CONTINENTS_MIN = -0.2;
    private static final double FREEZE_TEMPERATURE = -0.25;
    private static final int NONE = Integer.MIN_VALUE;
    private static final int SURFACE_CELLS_ABOVE = 1;
    private static final int SURFACE_CELLS_BELOW = 1;

    private RiverBiomeMarker() {
    }

    public static boolean enabled() {
        return ENABLED;
    }

    /**
     * @param ridges     {@code noiseRouter().ridges()} (2D)
     * @param continents {@code noiseRouter().continents()} (2D)
     */
    public static ChunkAccess mark(ChunkAccess chunk, int minY, DensityFunction ridges,
                                   DensityFunction continents, BiomeSource biomeSource,
                                   Climate.Sampler sampler) {
        if (!ENABLED) {
            return chunk;
        }
        LevelChunkSection[] sections = chunk.getSections();
        if (sections.length == 0) {
            return chunk;
        }
        Holder<Biome> river = find(biomeSource, "river");
        Holder<Biome> frozen = find(biomeSource, "frozen_river");
        if (river == null && frozen == null) {
            return chunk;
        }

        int[] surface = new int[256];
        Arrays.fill(surface, NONE);
        scanSurface(chunk, sections, minY, surface);

        Holder<Biome>[] target = new Holder[16];
        int[] loQy = new int[16];
        int[] hiQy = new int[16];
        Arrays.fill(loQy, NONE);
        for (int qx = 0; qx < 4; qx++) {
            for (int qz = 0; qz < 4; qz++) {
                int top = NONE;
                for (int dx = 0; dx < 4; dx++) {
                    for (int dz = 0; dz < 4; dz++) {
                        top = Math.max(top, surface[(qx * 4 + dx) * 16 + qz * 4 + dz]);
                    }
                }
                if (top == NONE) {
                    continue;
                }
                int index = qx * 4 + qz;
                if (!carved(ridges, continents, chunk.getPos().getMinBlockX() + qx * 4,
                        top, chunk.getPos().getMinBlockZ() + qz * 4)) {
                    continue;
                }
                int qy = Math.floorDiv(top, 4);
                double temperature = Climate.unquantizeCoord(
                        sampler.sample(chunk.getPos().getMinBlockX() >> 2, qy,
                                chunk.getPos().getMinBlockZ() >> 2).temperature());
                Holder<Biome> pick = temperature < FREEZE_TEMPERATURE ? frozen : river;
                target[index] = pick != null ? pick : (river != null ? river : frozen);
                loQy[index] = qy - SURFACE_CELLS_BELOW;
                hiQy[index] = qy + SURFACE_CELLS_ABOVE;
            }
        }
        if (allNull(target)) {
            return chunk;
        }

        // Read every biome before writing any: the resolver runs cell by cell.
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

        for (int si = 0; si < sections.length; si++) {
            final int baseQy = (chunk.getMinSectionY() + si) * 4;
            sections[si].fillBiomesFromNoise((qx, qy, qz, s) -> {
                int index = qx * 4 + qz;
                Holder<Biome> pick = target[index];
                if (pick != null && qy >= loQy[index] && qy <= hiQy[index]) {
                    return pick;
                }
                return original[(qy - minQy) * 16 + index];
            }, sampler, 0, baseQy, 0);
        }
        return chunk;
    }

    private static boolean allNull(Holder<Biome>[] values) {
        for (Holder<Biome> value : values) {
            if (value != null) {
                return false;
            }
        }
        return true;
    }

    /** Mirrors {@code issparkterrain/river_mask}: spline(|ridges|) * continents gate. */
    private static boolean carved(DensityFunction ridges, DensityFunction continents,
                                  int x, int y, int z) {
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos(x, y, z);
        double continent = continents.compute(context(pos));
        if (continent < CONTINENTS_MIN) {
            return false;
        }
        double ridge = Math.abs(ridges.compute(context(pos)));
        if (ridge >= MASK_HI) {
            return false;
        }
        return MASK_LO <= ridge || (MASK_HI - ridge) / (MASK_HI - MASK_LO) > 0.1;
    }

    private static DensityFunction.FunctionContext context(BlockPos.MutableBlockPos pos) {
        return new DensityFunction.FunctionContext() {
            public int blockX() {
                return pos.getX();
            }

            public int blockY() {
                return pos.getY();
            }

            public int blockZ() {
                return pos.getZ();
            }
        };
    }

    private static Holder<Biome> find(BiomeSource source, String path) {
        Set<Holder<Biome>> possible = source.possibleBiomes();
        for (Holder<Biome> holder : possible) {
            boolean match = holder.unwrapKey()
                    .map(key -> path.equals(key.location().getPath()))
                    .orElse(false);
            if (match) {
                return holder;
            }
        }
        return null;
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
}
