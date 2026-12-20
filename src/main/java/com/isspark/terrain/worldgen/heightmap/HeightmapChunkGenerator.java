package com.isspark.terrain.worldgen.heightmap;

import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import com.isspark.terrain.config.IsparkConfig;
import com.isspark.terrain.worldgen.terrain.SurfaceKind;
import com.isspark.terrain.worldgen.terrain.TerrainType;
import com.isspark.terrain.worldgen.terrain.TerrainTypes;
import net.minecraft.Util;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderLookup;
import net.minecraft.server.level.WorldGenRegion;
import net.minecraft.util.KeyDispatchDataCodec;
import net.minecraft.world.level.LevelHeightAccessor;
import net.minecraft.world.level.NoiseColumn;
import net.minecraft.world.level.StructureManager;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.BiomeSource;
import net.minecraft.world.level.biome.Climate;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.chunk.ChunkGenerator;
import net.minecraft.world.level.chunk.ChunkGeneratorStructureState;
import net.minecraft.world.level.chunk.LevelChunkSection;
import net.minecraft.world.level.levelgen.DensityFunction;
import net.minecraft.world.level.levelgen.Heightmap;
import net.minecraft.world.level.levelgen.RandomState;
import net.minecraft.world.level.levelgen.blending.Blender;
import net.minecraft.world.level.levelgen.structure.StructureSet;

import java.util.List;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.DoubleBinaryOperator;

/**
 * Fully custom, data-parameterised overworld generator.
 *
 * <p>Unlike {@code NoiseBasedChunkGenerator}, nothing here is baked into
 * vanilla's density-function registry. A column is built in this order:
 *
 * <ol>
 *   <li><b>continents</b> — low-frequency 2D noise decides ocean floor vs land;</li>
 *   <li><b>landform</b> — ridged 2D noise adds hills and mountain ranges, masked
 *       by continentalness and an erosion field;</li>
 *   <li><b>rivers</b> — a warped 2D noise carves a branching network; the same
 *       mask also drives the biome climate so river biomes follow the carve;</li>
 *   <li><b>caves</b> — 3D cheese/spaghetti noise, sampled on a coarse grid and
 *       trilinearly interpolated;</li>
 *   <li><b>surface</b> — biome- and altitude-aware top/filler materials.</li>
 * </ol>
 *
 * <p>Everything is a pure function of (world seed, x, z) plus
 * {@link HeightmapSettings}, so chunks are deterministic regardless of
 * generation order and do not need neighbour blending.
 *
 * <p>The biome source is still the data pack's {@code multi_noise} list: this
 * generator only replaces the climate sampler with one derived from its own
 * fields (continentalness follows the actual land mass, depth is measured from
 * the local surface, weirdness is pinned to zero on carved rivers), so the
 * existing 134 biomes keep their meaning.
 */
public final class HeightmapChunkGenerator extends ChunkGenerator {

    public static final MapCodec<HeightmapChunkGenerator> CODEC = RecordCodecBuilder.mapCodec(instance ->
            instance.group(
                    HeightmapSettings.CODEC.fieldOf("settings")
                            .forGetter(HeightmapChunkGenerator::settings),
                    BiomeSource.CODEC.fieldOf("biome_source")
                            .forGetter(HeightmapChunkGenerator::getBiomeSource)
            ).apply(instance, HeightmapChunkGenerator::new));

    private static final double RIVER_BIOME_MASK = 0.7;
    private static final int MAX_CACHED_COLUMNS = 1 << 18;

    private final HeightmapSettings settings;
    private final ConcurrentHashMap<Long, ColumnInfo> columnCache = new ConcurrentHashMap<>();

    private volatile long worldSeed;
    private volatile Noises noises;
    private volatile long samplerSeed = Long.MIN_VALUE;
    private volatile Climate.Sampler climateSampler;

    public HeightmapChunkGenerator(HeightmapSettings settings, BiomeSource biomeSource) {
        super(biomeSource);
        // Terrain overrides only apply to a world that does not exist yet: an existing
        // world already serialised its settings into level.dat, and swapping them here
        // would leave a seam between old and newly generated chunks.
        this.settings = IsparkConfig.existingWorld()
                ? settings
                : IsparkConfig.get().applyTerrainOverrides(settings);
    }

    public HeightmapSettings settings() {
        return settings;
    }

    @Override
    protected MapCodec<? extends ChunkGenerator> codec() {
        return CODEC;
    }

    @Override
    public ChunkGeneratorStructureState createState(HolderLookup<StructureSet> structureSets,
                                                    RandomState randomState, long seed) {
        this.worldSeed = seed;
        this.noises = null;
        this.climateSampler = null;
        this.samplerSeed = Long.MIN_VALUE;
        this.columnCache.clear();
        return super.createState(structureSets, randomState, seed);
    }

    // ------------------------------------------------------------------
    // Column model
    // ------------------------------------------------------------------

    /** Cached per-column values; one evaluation feeds terrain, climate and surface. */
    public record ColumnInfo(double height, double uncarved, double riverMask,
                             double continentalness, double temperature,
                             double land, double mountain, double mountainMask, double shelf,
                             double rawContinent) {
    }

    public ColumnInfo columnInfo(int x, int z) {
        long key = key(x, z);
        ColumnInfo cached = columnCache.get(key);
        if (cached != null) {
            return cached;
        }
        ColumnInfo value = computeColumn(x, z);
        if (columnCache.size() > MAX_CACHED_COLUMNS) {
            columnCache.clear();
        }
        columnCache.putIfAbsent(key, value);
        return value;
    }

    /** Top solid Y of the finished terrain (before surface painting). */
    public int surfaceHeight(int x, int z) {
        return (int) Math.floor(columnInfo(x, z).height());
    }

    /** Raw terrain before the optional relief pass and river carving. */
    private record RawTerrain(double height, double continent, double land,
                              double mountainMask, double mountain, double shelf) {
    }

    private RawTerrain rawTerrain(int x, int z) {
        Noises n = noises();
        HeightmapSettings.Continents c = settings.continents();
        HeightmapSettings.Landform l = settings.landform();
        HeightmapSettings.Coast coast = l.coast();

        double continent = n.continent.fbm2(x * c.scale(), z * c.scale(),
                c.octaves(), c.persistence(), c.lacunarity());
        double land = smoothstep(c.shore() - c.coastWidth(), c.shore() + c.coastWidth(), continent);

        double shelf = 0.0;
        double base;
        double hillFactor = land;
        double mStart = l.mountainStart();
        double mFull = l.mountainFull();
        if (coast.enabled()) {
            shelf = smoothstep(c.shore() - coast.shelfWidth(), c.shore(), continent);
            double inland = smoothstep(c.shore(), c.shore() + coast.inlandWidth(), continent);
            double terraceY = settings.seaLevel() + coast.terrace();
            base = c.oceanFloor()
                    + (terraceY - c.oceanFloor()) * shelf
                    + (c.landHeight() - terraceY) * inland;
            hillFactor = smoothstep(c.shore(), c.shore() + coast.hillRamp(), continent);
            mStart = Math.max(mStart, c.shore() + coast.inlandWidth());
            mFull = Math.max(mFull, mStart + coast.mountainMargin());
        } else {
            base = c.oceanFloor() + (c.landHeight() - c.oceanFloor()) * land;
        }

        double hills = n.hills.fbm2(x * c.hillScale(), z * c.hillScale(), 4, 0.5, 2.0)
                * c.hillAmplitude() * hillFactor;
        double erosion = 0.5 + 0.5 * n.erosion.fbm2(x * l.erosionScale(), z * l.erosionScale(),
                3, 0.5, 2.0);
        double mountainMask = smoothstep(mStart, mFull, continent)
                * (0.35 + 0.65 * erosion) * land;
        double mountain;
        if (l.peaks().enabled()) {
            mountain = peaks(x, z, n, l, base + hills, mountainMask);
        } else {
            double ridge = n.mountain.ridged2(x * l.scale(), z * l.scale(),
                    l.octaves(), l.persistence(), 2.0);
            mountain = Math.pow(Math.max(0.0, ridge), l.ridgeSharpness())
                    * l.amplitude() * mountainMask;
        }
        return new RawTerrain(base + hills + mountain, continent, land,
                mountainMask, mountain, shelf);
    }

    /**
     * Multi-horn mountain model used when {@code landform.peaks.enabled} is set.
     *
     * <ul>
     *   <li>a low-frequency range mask joins individual uplifts into chains;</li>
     *   <li>several rotated/offset ridged fields are summed so crests form a network
     *       of horns and arêtes instead of one straight spine;</li>
     *   <li>cirque noise hollows high basins below headwalls;</li>
     *   <li>a broad valley mask cuts flat-bottomed U-shaped troughs toward a local floor.</li>
     * </ul>
     */
    private double peaks(int x, int z, Noises n, HeightmapSettings.Landform l,
                         double baseHills, double mountainMask) {
        HeightmapSettings.Peaks p = l.peaks();
        double wx = x + n.mountainWarp.fbm2(x * p.warpScale(), z * p.warpScale(), 2, 0.5, 2.0)
                * p.warpAmount();
        double wz = z + n.mountainWarp.fbm2(x * p.warpScale() + 137.0, z * p.warpScale() + 271.0,
                2, 0.5, 2.0) * p.warpAmount();

        double rangeNoise = n.range.fbm2(x * p.rangeScale(), z * p.rangeScale(), 3, 0.5, 2.0);
        // Keep a foothill floor so chains connect instead of leaving empty gaps.
        double range = 0.55 + 0.45 * smoothstep(p.rangeStart(), p.rangeFull(), rangeNoise);

        int count = Math.max(1, p.peaks());
        double hornSum = 0.0;
        for (int k = 0; k < count; k++) {
            double angle = Math.PI * k / count;
            double cs = Math.cos(angle);
            double sn = Math.sin(angle);
            double rx = wx * cs - wz * sn + k * 913.0;
            double rz = wx * sn + wz * cs + k * 577.0;
            double ridge = n.mountain.ridged2(rx * p.peakScale(), rz * p.peakScale(),
                    l.octaves(), l.persistence(), 2.0);
            hornSum += Math.pow(Math.max(0.0, ridge), p.peakSharpness());
        }
        double horn = hornSum / count;
        double peakBase = clamp(p.peakBase(), 0.0, 1.0);
        double hornShape = peakBase + (1.0 - peakBase) * horn;
        double massif = 0.85 + 0.15 * (0.5 + 0.5 * n.massif.fbm2(
                x * p.rangeScale() * 1.6, z * p.rangeScale() * 1.6, 3, 0.5, 2.0));
        double mountain = l.amplitude() * mountainMask * range * hornShape * massif;
        if (mountain <= 0.0) {
            return 0.0;
        }

        // Cirques: bowl-shaped hollows high on the massif, below the crest line.
        double total = baseHills + mountain;
        double cirqueNoise = n.cirque.fbm2(wx * p.cirqueScale(), wz * p.cirqueScale(),
                3, 0.5, 2.0);
        double cirqueMask = smoothstep(p.cirqueThreshold(), p.cirqueThreshold() + 0.25, cirqueNoise);
        double cirqueBand = smoothstep(settings.continents().landHeight() + 100.0,
                settings.continents().landHeight() + 320.0, total);
        mountain -= p.cirqueDepth() * cirqueMask * cirqueBand * mountainMask * range;
        if (mountain < 0.0) {
            mountain = 0.0;
        }

        // U-shaped valleys: flat-bottomed troughs cut through the uplift.
        double valleyNoise = n.valley.fbm2(wx * p.valleyScale(), wz * p.valleyScale(),
                2, 0.5, 2.0);
        double valleyMask = 1.0 - smoothstep(0.0, p.valleyWidth(), Math.abs(valleyNoise));
        double valleyT = smoothstep(0.25, 0.75, valleyMask);
        if (valleyT > 0.0) {
            double top = baseHills + mountain;
            double floor = baseHills + p.valleyFloor();
            double cut = top + (Math.min(top, floor) - top) * valleyT;
            mountain = Math.max(0.0, cut - baseHills);
        }
        return mountain;
    }

    private ColumnInfo computeColumn(int x, int z) {
        Noises n = noises();
        HeightmapSettings.Continents c = settings.continents();
        HeightmapSettings.Landform l = settings.landform();
        HeightmapSettings.Rivers r = settings.rivers();

        RawTerrain raw = rawTerrain(x, z);
        double continent = raw.continent();
        double uncarved = raw.height();
        if (l.relief().enabled()) {
            uncarved = relief(x, z, uncarved, l.relief());
        }

        double riverMask = 0.0;
        if (r.enabled()) {
            double wx = x + n.warp.fbm2(x * r.warpScale(), z * r.warpScale(), 2, 0.5, 2.0)
                    * r.warpAmount();
            double wz = z + n.warp.fbm2(x * r.warpScale() + 137.0, z * r.warpScale() + 271.0,
                    2, 0.5, 2.0) * r.warpAmount();
            double riverNoise = Math.abs(n.river.fbm2(wx * r.scale(), wz * r.scale(),
                    3, 0.5, 2.0));
            riverMask = 1.0 - smoothstep(0.0, r.width(), riverNoise);
            riverMask *= 1.0 - r.mountainFalloff() * smoothstep(0.2, 0.8, continent);
            if (r.sourceFade() > 0.0) {
                // Rivers should not originate on high mountain tops: fade the mask out
                // above source_height over source_fade blocks of elevation.
                riverMask *= 1.0 - smoothstep(r.sourceHeight(),
                        r.sourceHeight() + r.sourceFade(), uncarved);
            }
        }
        double height = uncarved - r.depth() * Math.pow(riverMask, 0.75);
        height = clamp(height, settings.minY() + 16, settings.minY() + settings.height() - 16);

        double temperature = clamp(n.temperature.fbm2(x / 700.0, z / 700.0, 4, 0.5, 2.0) * 1.4,
                -1.0, 1.0);
        // Map the terrain landness onto multi_noise's continentalness axis.
        // Below the shoreline the axis follows the terrain 1:1 (so a deep
        // ocean floor can never pick a forest biome); above it the axis is
        // stretched so mountain biomes still see high continentalness.
        double landStart = c.shore() + c.coastWidth();
        double biomeContinent;
        if (continent < landStart) {
            biomeContinent = -0.11 + (continent - landStart);
        } else {
            biomeContinent = -0.11 + (continent - landStart) * 1.6;
        }
        biomeContinent = clamp(biomeContinent, -1.05, 1.0);
        return new ColumnInfo(height, uncarved, riverMask, biomeContinent, temperature,
                raw.land(), raw.mountain(), raw.mountainMask(), raw.shelf(), continent);
    }

    /**
     * Local relief pass: blend with an 8-neighbour ring average, then clip isolated
     * spikes relative to the ring min/max. Monotone slopes are untouched, so a
     * coastal cliff stays intact if the profile produced one; the ring mainly removes
     * block-scale jaggedness and needle peaks.
     */
    private double relief(int x, int z, double rawHeight, HeightmapSettings.Relief rel) {
        int radius = rel.radius();
        if (radius <= 0) {
            return rawHeight;
        }
        double sum = 0.0;
        double min = Double.POSITIVE_INFINITY;
        double max = Double.NEGATIVE_INFINITY;
        double maxDist = 0.0;
        for (int i = -1; i <= 1; i++) {
            for (int j = -1; j <= 1; j++) {
                if (i == 0 && j == 0) {
                    continue;
                }
                int dx = i * radius;
                int dz = j * radius;
                double neighbor = rawTerrain(x + dx, z + dz).height();
                sum += neighbor;
                if (neighbor < min) {
                    min = neighbor;
                }
                if (neighbor > max) {
                    max = neighbor;
                }
                double dist = Math.hypot(dx, dz);
                if (dist > maxDist) {
                    maxDist = dist;
                }
            }
        }
        double average = sum / 8.0;
        double smoothed = rawHeight + (average - rawHeight) * rel.smooth();
        if (rel.maxSlope() > 0.0) {
            double limit = rel.maxSlope() * maxDist;
            smoothed = clamp(smoothed, min - limit, max + limit);
        }
        return smoothed;
    }

    /** Water surface: vanilla sea level, optionally lifted into an inland river bed. */
    private int waterLevel(ColumnInfo info) {
        double level = settings.seaLevel();
        HeightmapSettings.Rivers r = settings.rivers();
        if (r.enabled() && r.waterAboveSea() && info.riverMask() > 0.5) {
            double local = info.uncarved() - r.depth() * 0.45;
            level = Math.max(level, Math.min(local, info.uncarved() - 1.0));
        }
        return (int) Math.floor(level);
    }

    // ------------------------------------------------------------------
    // Terrain
    // ------------------------------------------------------------------

    @Override
    public CompletableFuture<ChunkAccess> fillFromNoise(Blender blender, RandomState randomState,
                                                        StructureManager structureManager,
                                                        ChunkAccess chunk) {
        return CompletableFuture.supplyAsync(() -> {
            generate(chunk);
            return chunk;
        }, Util.backgroundExecutor());
    }

    private void generate(ChunkAccess chunk) {
        HeightmapSettings.Surface.Blocks blocks = settings.surface().blocks();
        BlockState stone = blocks.state(blocks.stone());
        BlockState deepslate = blocks.state(blocks.deepslate());
        BlockState bedrock = blocks.state(blocks.bedrock());
        BlockState water = blocks.state(blocks.water());
        BlockState lava = blocks.state(blocks.lava());

        int minY = settings.minY();
        int bedrockTop = minY + settings.bedrockThickness();
        int minSectionY = chunk.getMinSectionY();
        LevelChunkSection[] sections = chunk.getSections();
        int baseX = chunk.getPos().getMinBlockX();
        int baseZ = chunk.getPos().getMinBlockZ();
        int ySamples = settings.height() / 8 + 1;
        double[] caveGrid = buildCaveGrid(baseX, baseZ, ySamples);

        for (int lx = 0; lx < 16; lx++) {
            for (int lz = 0; lz < 16; lz++) {
                ColumnInfo info = columnInfo(baseX + lx, baseZ + lz);
                int surface = (int) Math.floor(info.height());
                int waterLevel = waterLevel(info);
                int top = Math.max(surface, waterLevel);
                for (int y = minY; y <= top; y++) {
                    BlockState state;
                    boolean cave = caveGrid != null && y > bedrockTop
                            && y <= surface
                            && isCave(caveGrid, ySamples, lx, y, lz, surface);
                    if (y <= surface && !cave) {
                        if (y < bedrockTop) {
                            state = bedrock;
                        } else if (y == bedrockTop && bedrockJitter(baseX + lx, y, baseZ + lz)) {
                            state = bedrock;
                        } else if (y < settings.deepslateY()) {
                            state = deepslate;
                        } else {
                            state = stone;
                        }
                    } else if (y <= settings.lavaLevel()) {
                        state = lava;
                    } else if (y > surface && y <= waterLevel) {
                        // Surface water only: ocean, river, or a basin below sea level.
                        state = water;
                    } else if (settings.caves().legacyFlooded()
                            && y < surface && y <= waterLevel) {
                        // 0.5.0 compatibility: old worlds flooded every cave below sea level.
                        state = water;
                    } else if (settings.caves().aquifers()
                            && y < surface && y <= waterLevel
                            && aquiferAt(baseX + lx, y, baseZ + lz)) {
                        // Sparse underground water, opt-in so caves stay walkable by default.
                        state = water;
                    } else {
                        continue;
                    }
                    setBlock(sections, minSectionY, lx, y, lz, state);
                }
            }
        }
        applyCaveBiomes(chunk);
        applyDeepDark(chunk);
    }

    /**
     * Stamps lush/dripstone cave biomes into underground air cells. The
     * multi_noise parameter set alone leaves large underground volumes on the
     * surface biome because its cave points occupy a narrow climate corner; this
     * pass guarantees that actual cave air gets a cave biome.
     */
    private void applyCaveBiomes(ChunkAccess chunk) {
        HeightmapSettings.Caves caves = settings.caves();
        if (!caves.enabled()) {
            return;
        }
        Holder<Biome> lush = findBiome("lush_caves");
        Holder<Biome> dripstone = findBiome("dripstone_caves");
        if (lush == null && dripstone == null) {
            return;
        }
        LevelChunkSection[] sections = chunk.getSections();
        if (sections.length == 0) {
            return;
        }
        int minQy = chunk.getMinSectionY() * 4;
        int totalQy = sections.length * 4;
        @SuppressWarnings("unchecked")
        Holder<Biome>[] original = new Holder[totalQy * 16];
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

        int baseX = chunk.getPos().getMinBlockX();
        int baseZ = chunk.getPos().getMinBlockZ();
        int[] surface = new int[16];
        for (int qx = 0; qx < 4; qx++) {
            for (int qz = 0; qz < 4; qz++) {
                surface[qx * 4 + qz] = surfaceHeight(baseX + qx * 4 + 2, baseZ + qz * 4 + 2);
            }
        }
        for (int si = 0; si < sections.length; si++) {
            int baseQy = minQy + si * 4;
            sections[si].fillBiomesFromNoise((qx, qy, qz, sampler) -> {
                int y = qy * 4 + 2;
                int top = surface[qx * 4 + qz];
                if (y >= top - caves.surfaceClearance()
                        || y <= top - settings.deepDark().depth()) {
                    // Near-surface and deep_dark bands keep their own biomes.
                    return original[(qy - minQy) * 16 + qx * 4 + qz];
                }
                int x = baseX + qx * 4 + 2;
                int z = baseZ + qz * 4 + 2;
                if (!chunk.getBlockState(new net.minecraft.core.BlockPos(x, y, z)).isAir()) {
                    return original[(qy - minQy) * 16 + qx * 4 + qz];
                }
                double value = noises().caveCheese.noise3(x * 0.006, y * 0.012, z * 0.006);
                double temperature = columnInfo(x, z).temperature();
                if (value > 0.18 && temperature > -0.5 && temperature < 0.6 && lush != null) {
                    return lush;
                }
                if (value < -0.18 && temperature > 0.4 && dripstone != null) {
                    return dripstone;
                }
                return original[(qy - minQy) * 16 + qx * 4 + qz];
            }, null, 0, baseQy, 0);
        }
    }

    private Holder<Biome> findBiome(String path) {
        return getBiomeSource().possibleBiomes().stream()
                .filter(holder -> holder.unwrapKey()
                        .map(key -> path.equals(key.location().getPath()))
                        .orElse(false))
                .findFirst()
                .orElse(null);
    }

    /** Sparse, deterministic underground water pockets (opt-in via caves.aquifers). */
    private boolean aquiferAt(int x, int y, int z) {
        return noises().caveCheese.noise3(x * 0.012, y * 0.012, z * 0.012)
                > settings.caves().aquiferThreshold();
    }

    /**
     * Writes a deterministic {@code deep_dark} band at
     * {@code surface - deep_dark.depth}. multi_noise alone cannot express a
     * surface-relative band (its climate axes are absolute), so the band is
     * stamped after the terrain exists. Columns keep their biomes above the
     * limit; below it they are deep_dark for every column, which is the custom
     * generator's replacement for the old density normaliser.
     */
    private void applyDeepDark(ChunkAccess chunk) {
        HeightmapSettings.DeepDark dd = settings.deepDark();
        if (!dd.enabled() || !dd.normalize()) {
            return;
        }
        Holder<Biome> deepDark = getBiomeSource().possibleBiomes().stream()
                .filter(holder -> holder.unwrapKey()
                        .map(key -> "deep_dark".equals(key.location().getPath()))
                        .orElse(false))
                .findFirst()
                .orElse(null);
        if (deepDark == null) {
            return;
        }
        LevelChunkSection[] sections = chunk.getSections();
        if (sections.length == 0) {
            return;
        }
        int minQy = chunk.getMinSectionY() * 4;
        int totalQy = sections.length * 4;
        @SuppressWarnings("unchecked")
        Holder<Biome>[] original = new Holder[totalQy * 16];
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

        int baseX = chunk.getPos().getMinBlockX();
        int baseZ = chunk.getPos().getMinBlockZ();
        int[] limit = new int[16];
        for (int qx = 0; qx < 4; qx++) {
            for (int qz = 0; qz < 4; qz++) {
                int surface = surfaceHeight(baseX + qx * 4 + 2, baseZ + qz * 4 + 2);
                limit[qx * 4 + qz] = Math.floorDiv(surface - dd.depth(), 4);
            }
        }
        for (int si = 0; si < sections.length; si++) {
            int baseQy = minQy + si * 4;
            sections[si].fillBiomesFromNoise((qx, qy, qz, sampler) -> {
                if (qy <= limit[qx * 4 + qz]) {
                    return deepDark;
                }
                return original[(qy - minQy) * 16 + qx * 4 + qz];
            }, null, 0, baseQy, 0);
        }
    }

    private static boolean bedrockJitter(int x, int y, int z) {
        return ((x * 73856093) ^ (z * 19349663) ^ (y * 83492791)) % 3 == 0;
    }

    private static void setBlock(LevelChunkSection[] sections, int minSectionY,
                                 int x, int y, int z, BlockState state) {
        int index = (y >> 4) - minSectionY;
        if (index < 0 || index >= sections.length) {
            return;
        }
        LevelChunkSection section = sections[index];
        if (section == null) {
            return;
        }
        section.setBlockState(x & 15, y & 15, z & 15, state);
    }

    // ------------------------------------------------------------------
    // Caves
    // ------------------------------------------------------------------

    private double[] buildCaveGrid(int baseX, int baseZ, int ySamples) {
        HeightmapSettings.Caves cave = settings.caves();
        if (!cave.enabled()) {
            return null;
        }
        Noises n = noises();
        double[] grid = new double[5 * ySamples * 5];
        for (int ix = 0; ix < 5; ix++) {
            for (int iy = 0; iy < ySamples; iy++) {
                for (int iz = 0; iz < 5; iz++) {
                    int x = baseX + ix * 4;
                    int y = settings.minY() + iy * 8;
                    int z = baseZ + iz * 4;
                    double cheese = n.caveCheese.fbm3(x * cave.cheeseScale(),
                            y * cave.cheeseScale() * 2.0, z * cave.cheeseScale(),
                            2, 0.5, 2.0) * 1.8 - cave.cheeseThreshold();
                    double s1 = n.caveSpaghetti1.noise3(x * cave.spaghettiScale(),
                            y * cave.spaghettiScale() * 2.0, z * cave.spaghettiScale());
                    double s2 = n.caveSpaghetti2.noise3(x * cave.spaghettiScale(),
                            y * cave.spaghettiScale() * 2.0, z * cave.spaghettiScale());
                    double tunnel = cave.spaghettiThreshold()
                            - Math.sqrt(s1 * s1 + s2 * s2);
                    grid[(ix * ySamples + iy) * 5 + iz] = Math.max(cheese, tunnel);
                }
            }
        }
        return grid;
    }

    private boolean isCave(double[] grid, int ySamples, int lx, int y, int lz, int surface) {
        int clearance = settings.caves().surfaceClearance();
        if (surface - y < clearance) {
            return false;
        }
        double fx = lx / 4.0;
        double fy = (y - settings.minY()) / 8.0;
        double fz = lz / 4.0;
        int x0 = (int) Math.floor(fx);
        int y0 = (int) Math.floor(fy);
        int z0 = (int) Math.floor(fz);
        if (x0 < 0 || x0 >= 4 || z0 < 0 || z0 >= 4 || y0 < 0 || y0 + 1 >= ySamples) {
            return false;
        }
        double tx = fx - x0;
        double ty = fy - y0;
        double tz = fz - z0;
        int strideY = 5;
        int base = x0 * ySamples * strideY + y0 * strideY + z0;
        double c000 = grid[base];
        double c100 = grid[base + ySamples * strideY];
        double c001 = grid[base + 1];
        double c101 = grid[base + ySamples * strideY + 1];
        double c010 = grid[base + strideY];
        double c110 = grid[base + ySamples * strideY + strideY];
        double c011 = grid[base + strideY + 1];
        double c111 = grid[base + ySamples * strideY + strideY + 1];
        double c00 = c000 + (c100 - c000) * tx;
        double c10 = c010 + (c110 - c010) * tx;
        double c01 = c001 + (c101 - c001) * tx;
        double c11 = c011 + (c111 - c011) * tx;
        double c0 = c00 + (c10 - c00) * ty;
        double c1 = c01 + (c11 - c01) * ty;
        return c0 + (c1 - c0) * tz > 0.0;
    }

    // ------------------------------------------------------------------
    // Surface
    // ------------------------------------------------------------------

    @Override
    public void buildSurface(WorldGenRegion region, StructureManager structureManager,
                             RandomState randomState, ChunkAccess chunk) {
        HeightmapSettings.Surface surfaceSettings = settings.surface();
        if (!surfaceSettings.enabled()) {
            return;
        }
        HeightmapSettings.Surface.Blocks blocks = surfaceSettings.blocks();
        BlockState stone = blocks.state(blocks.stone());
        BlockState grass = blocks.state(blocks.grass());
        BlockState dirt = blocks.state(blocks.dirt());
        BlockState sand = blocks.state(blocks.sand());
        BlockState gravel = blocks.state(blocks.gravel());
        BlockState sandstone = blocks.state(blocks.sandstone());
        BlockState terracotta = blocks.state(blocks.terracotta());
        BlockState snow = blocks.state(blocks.snow());
        BlockState mycelium = blocks.state(blocks.mycelium());
        BlockState podzol = blocks.state(blocks.podzol());
        BlockState redSand = blocks.state(blocks.redSand());

        int baseX = chunk.getPos().getMinBlockX();
        int baseZ = chunk.getPos().getMinBlockZ();
        int minY = chunk.getMinY();
        for (int lx = 0; lx < 16; lx++) {
            for (int lz = 0; lz < 16; lz++) {
                int x = baseX + lx;
                int z = baseZ + lz;
                ColumnInfo info = columnInfo(x, z);
                int y = Math.min((int) Math.floor(info.height()), chunk.getMaxY());
                while (y > minY && chunk.getBlockState(new net.minecraft.core.BlockPos(lx, y, lz)).isAir()) {
                    y--;
                }
                if (y <= minY) {
                    continue;
                }
                Holder<Biome> biome = chunk.getNoiseBiome((x & 15) >> 2, y >> 2, (z & 15) >> 2);
                TerrainType terrain = TerrainTypes.get(biome);
                double temperature = biome.value().getBaseTemperature();
                int slope = slope(x, z);

                SurfaceKind kind = terrain.surface();
                if (kind == SurfaceKind.GRASS) {
                    boolean snowy = (terrain.climateSnow()
                            && temperature < surfaceSettings.snowTemperature())
                            || (terrain.altitudeSnow() && y > surfaceSettings.snowLine());
                    if (snowy) {
                        kind = SurfaceKind.SNOW;
                    } else if (slope > surfaceSettings.slopeStone()) {
                        kind = SurfaceKind.STONE;
                    }
                }

                BlockState top;
                BlockState filler;
                switch (kind) {
                    case OCEAN -> {
                        top = y < settings.seaLevel() - 24 ? gravel : sand;
                        filler = sand;
                    }
                    case MYCELIUM -> {
                        top = mycelium;
                        filler = dirt;
                    }
                    case RED_SAND -> {
                        top = redSand;
                        filler = terracotta;
                    }
                    case PODZOL -> {
                        top = podzol;
                        filler = dirt;
                    }
                    case DESERT -> {
                        top = sand;
                        filler = sandstone;
                    }
                    case SNOW -> {
                        top = snow;
                        filler = dirt;
                    }
                    case STONE -> {
                        top = stone;
                        filler = stone;
                    }
                    case SAND -> {
                        top = sand;
                        filler = sand;
                    }
                    case GRAVEL -> {
                        top = gravel;
                        filler = gravel;
                    }
                    case GRASS -> {
                        top = grass;
                        filler = dirt;
                    }
                    default -> throw new IllegalStateException("Unhandled surface kind: " + kind);
                }

                int depth = surfaceSettings.topDepth() + surfaceSettings.fillerDepth();
                for (int i = 0; i < depth; i++) {
                    int yy = y - i;
                    if (yy <= minY + settings.bedrockThickness()) {
                        break;
                    }
                    BlockState existing = chunk.getBlockState(new net.minecraft.core.BlockPos(lx, yy, lz));
                    if (existing.isAir() || !existing.getFluidState().isEmpty()) {
                        break;
                    }
                    chunk.setBlockState(new net.minecraft.core.BlockPos(lx, yy, lz),
                            i < surfaceSettings.topDepth() ? top : filler, false);
                }
                if (kind == SurfaceKind.SNOW) {
                    // Snow cap thickness grows with elevation above the snow line.
                    int snowThickness = snowThickness(surfaceSettings, y);
                    for (int i = 1; i < snowThickness; i++) {
                        int yy = y + i;
                        if (yy > chunk.getMaxY()) {
                            break;
                        }
                        net.minecraft.core.BlockPos pos = new net.minecraft.core.BlockPos(lx, yy, lz);
                        if (!chunk.getBlockState(pos).isAir()) {
                            break;
                        }
                        chunk.setBlockState(pos, snow, false);
                    }
                }
            }
        }
    }

    private int slope(int x, int z) {
        int h = surfaceHeight(x, z);
        int dx = Math.abs(surfaceHeight(x + 1, z) - h);
        int dz = Math.abs(surfaceHeight(x, z + 1) - h);
        return Math.max(dx, dz);
    }

    /** Snow cap thickness: 1 block at/below the snow line, growing with height up to snow_depth. */
    private static int snowThickness(HeightmapSettings.Surface surface, int y) {
        if (surface.snowDepth() <= 1 || surface.snowDepthScale() <= 0.0 || y <= surface.snowLine()) {
            return 1;
        }
        int extra = (int) Math.floor((y - surface.snowLine()) / surface.snowDepthScale());
        return Math.min(surface.snowDepth(), 1 + Math.max(0, extra));
    }

    // ------------------------------------------------------------------
    // Biomes
    // ------------------------------------------------------------------

    @Override
    public CompletableFuture<ChunkAccess> createBiomes(RandomState randomState, Blender blender,
                                                       StructureManager structureManager,
                                                       ChunkAccess chunk) {
        Climate.Sampler sampler = climateSampler();
        return CompletableFuture.supplyAsync(() -> {
            chunk.fillBiomesFromNoise(getBiomeSource(), sampler);
            return chunk;
        }, Util.backgroundExecutor());
    }

    private Climate.Sampler climateSampler() {
        long seed = worldSeed;
        Climate.Sampler sampler = climateSampler;
        if (sampler != null && samplerSeed == seed) {
            return sampler;
        }
        synchronized (this) {
            if (climateSampler != null && samplerSeed == seed) {
                return climateSampler;
            }
            DensityFunction temperature = density2d((x, z) ->
                    clamp(noises().temperature.fbm2(x / 700.0, z / 700.0, 4, 0.5, 2.0) * 1.4,
                            -1.0, 1.0));
            DensityFunction humidity = density2d((x, z) ->
                    clamp(noises().humidity.fbm2(x / 520.0, z / 520.0, 4, 0.5, 2.0) * 1.5,
                            -1.0, 1.0));
            DensityFunction continentalness = density2d((x, z) ->
                    columnInfo((int) x, (int) z).continentalness());
            DensityFunction erosion = density2d((x, z) ->
                    clamp(noises().climateErosion.fbm2(x / 900.0, z / 900.0, 4, 0.5, 2.0) * 1.5,
                            -1.0, 1.0));
            DensityFunction weirdness = density2d((x, z) -> {
                ColumnInfo info = columnInfo((int) x, (int) z);
                if (info.riverMask() > RIVER_BIOME_MASK) {
                    return 0.0;
                }
                double value = clamp(noises().weirdness.fbm2(x / 450.0, z / 450.0, 3, 0.5, 2.0)
                        * 1.6, -1.0, 1.0);
                return value >= 0.0 ? Math.max(0.05, value) : Math.min(-0.05, value);
            });
            DensityFunction depth = new DensityFunction() {
                @Override
                public double compute(FunctionContext ctx) {
                    return (fieldHeight(ctx.blockX(), ctx.blockZ()) - ctx.blockY())
                            / (settings.height() * 0.5);
                }

                @Override
                public void fillArray(double[] array, ContextProvider provider) {
                    provider.fillAllDirectly(array, this);
                }

                @Override
                public DensityFunction mapAll(Visitor visitor) {
                    return this;
                }

                @Override
                public double minValue() {
                    return -1.0;
                }

                @Override
                public double maxValue() {
                    return 1.0;
                }

                @Override
                public KeyDispatchDataCodec<? extends DensityFunction> codec() {
                    return KeyDispatchDataCodec.of(MapCodec.unit(this));
                }
            };

            List<Climate.ParameterPoint> spawnTarget = List.of(
                    Climate.parameters(Climate.Parameter.span(-1.0f, 1.0f),
                            Climate.Parameter.span(-1.0f, 1.0f),
                            Climate.Parameter.span(-0.11f, 1.0f),
                            Climate.Parameter.span(-1.0f, 1.0f),
                            Climate.Parameter.span(0.0f, 0.0f),
                            Climate.Parameter.span(-1.0f, -0.16f), 0.0f),
                    Climate.parameters(Climate.Parameter.span(-1.0f, 1.0f),
                            Climate.Parameter.span(-1.0f, 1.0f),
                            Climate.Parameter.span(-0.11f, 1.0f),
                            Climate.Parameter.span(-1.0f, 1.0f),
                            Climate.Parameter.span(0.0f, 0.0f),
                            Climate.Parameter.span(0.16f, 1.0f), 0.0f));

            sampler = new Climate.Sampler(temperature, humidity, continentalness, erosion,
                    depth, weirdness, spawnTarget);
            climateSampler = sampler;
            samplerSeed = seed;
            return sampler;
        }
    }

    private double fieldHeight(int x, int z) {
        return columnInfo(x, z).height();
    }

    private DensityFunction density2d(DoubleBinaryOperator function) {
        return new DensityFunction() {
            @Override
            public double compute(FunctionContext ctx) {
                return function.applyAsDouble(ctx.blockX(), ctx.blockZ());
            }

            @Override
            public void fillArray(double[] array, ContextProvider provider) {
                provider.fillAllDirectly(array, this);
            }

            @Override
            public DensityFunction mapAll(Visitor visitor) {
                return this;
            }

            @Override
            public double minValue() {
                return -1.0;
            }

            @Override
            public double maxValue() {
                return 1.0;
            }

            @Override
            public KeyDispatchDataCodec<? extends DensityFunction> codec() {
                return KeyDispatchDataCodec.of(MapCodec.unit(this));
            }
        };
    }

    // ------------------------------------------------------------------
    // ChunkGenerator contract
    // ------------------------------------------------------------------

    @Override
    public void applyCarvers(WorldGenRegion region, long seed, RandomState randomState,
                             net.minecraft.world.level.biome.BiomeManager biomeManager,
                             StructureManager structureManager, ChunkAccess chunk) {
        // Caves are generated directly in fillFromNoise; vanilla carvers are not used.
    }

    @Override
    public void spawnOriginalMobs(WorldGenRegion region) {
    }

    @Override
    public int getGenDepth() {
        return settings.height();
    }

    @Override
    public int getSeaLevel() {
        return settings.seaLevel();
    }

    @Override
    public int getMinY() {
        return settings.minY();
    }

    @Override
    public int getBaseHeight(int x, int z, Heightmap.Types type,
                             LevelHeightAccessor level, RandomState randomState) {
        ColumnInfo info = columnInfo(x, z);
        int surface = (int) Math.floor(info.height());
        int water = waterLevel(info);
        boolean includeWater = type == Heightmap.Types.WORLD_SURFACE_WG
                || type == Heightmap.Types.WORLD_SURFACE
                || type == Heightmap.Types.MOTION_BLOCKING
                || type == Heightmap.Types.MOTION_BLOCKING_NO_LEAVES;
        int top = includeWater ? Math.max(surface, water) : surface;
        int result = top + 1;
        return level == null ? result : Math.min(level.getMaxY(), result);
    }

    @Override
    public NoiseColumn getBaseColumn(int x, int z, LevelHeightAccessor level, RandomState randomState) {
        int minY = settings.minY();
        int height = settings.height();
        BlockState[] column = new BlockState[height];
        HeightmapSettings.Surface.Blocks blocks = settings.surface().blocks();
        BlockState stone = blocks.state(blocks.stone());
        BlockState deepslate = blocks.state(blocks.deepslate());
        BlockState bedrock = blocks.state(blocks.bedrock());
        BlockState water = blocks.state(blocks.water());
        BlockState lava = blocks.state(blocks.lava());
        ColumnInfo info = columnInfo(x, z);
        int surface = (int) Math.floor(info.height());
        int waterLevel = waterLevel(info);
        int bedrockTop = minY + settings.bedrockThickness();
        for (int i = 0; i < height; i++) {
            int y = minY + i;
            if (y <= surface) {
                if (y < bedrockTop) {
                    column[i] = bedrock;
                } else {
                    column[i] = y < settings.deepslateY() ? deepslate : stone;
                }
            } else if (y <= settings.lavaLevel()) {
                column[i] = lava;
            } else if (y <= waterLevel) {
                column[i] = water;
            } else {
                column[i] = Blocks.AIR.defaultBlockState();
            }
        }
        return new NoiseColumn(minY, column);
    }

    @Override
    public void addDebugScreenInfo(List<String> lines, RandomState randomState,
                                   net.minecraft.core.BlockPos pos) {
        ColumnInfo info = columnInfo(pos.getX(), pos.getZ());
        lines.add("Heightmap: h=" + String.format("%.1f", info.height())
                + " continent=" + String.format("%.2f", info.continentalness())
                + " river=" + String.format("%.2f", info.riverMask())
                + " mountain=" + String.format("%.1f", info.mountain())
                + " mask=" + String.format("%.2f", info.mountainMask())
                + " shelf=" + String.format("%.2f", info.shelf())
                + " sea=" + settings.seaLevel()
                + " caves=" + settings.caves().enabled());
    }

    // ------------------------------------------------------------------
    // Noise bank
    // ------------------------------------------------------------------

    private Noises noises() {
        Noises current = noises;
        if (current != null) {
            return current;
        }
        synchronized (this) {
            if (noises == null) {
                long seed = worldSeed;
                noises = new Noises(
                        new NoiseField(seed + 0x1F3A5C7D9B2E4A61L),
                        new NoiseField(seed + 0x2B4D6F8A0C1E3579L),
                        new NoiseField(seed + 0x3C5E7A9B1D2F4680L),
                        new NoiseField(seed + 0x4D6F8B0C2E3A5791L),
                        new NoiseField(seed + 0x5E7A9C1D3F4B6802L),
                        new NoiseField(seed + 0x6F8B0D2E4A5C7913L),
                        new NoiseField(seed + 0x7A9C1E3F5B6D8024L),
                        new NoiseField(seed + 0x8B0D2F4A6C7E9135L),
                        new NoiseField(seed + 0x9C1E3A5B7D8F0246L),
                        new NoiseField(seed + 0xAD2F4B6C8E901357L),
                        new NoiseField(seed + 0xBE3A5C7D9F012468L),
                        new NoiseField(seed + 0xCF4B6D8E0A123579L),
                        new NoiseField(seed + 0xDA5C7E9F1B234680L),
                        new NoiseField(seed + 0xE16F8A0B2C3D4E5FL),
                        new NoiseField(seed + 0xF27A9B1C3D4E5F60L),
                        new NoiseField(seed + 0x0F8B2C3D4E5F6071L),
                        new NoiseField(seed + 0x1A9C3D4E5F607182L),
                        new NoiseField(seed + 0x2B0D4E5F60718293L));
            }
            return noises;
        }
    }

    private record Noises(NoiseField continent, NoiseField hills, NoiseField mountain,
                          NoiseField erosion, NoiseField river, NoiseField warp,
                          NoiseField temperature, NoiseField humidity, NoiseField climateErosion,
                          NoiseField weirdness, NoiseField caveCheese,
                          NoiseField caveSpaghetti1, NoiseField caveSpaghetti2,
                          NoiseField mountainWarp, NoiseField range, NoiseField cirque,
                          NoiseField valley, NoiseField massif) {
    }

    private static long key(int x, int z) {
        return ((long) x & 0xFFFFFFFFL) | (((long) z & 0xFFFFFFFFL) << 32);
    }

    private static double smoothstep(double edge0, double edge1, double value) {
        if (edge0 == edge1) {
            return value < edge0 ? 0.0 : 1.0;
        }
        double t = clamp((value - edge0) / (edge1 - edge0), 0.0, 1.0);
        return t * t * (3.0 - 2.0 * t);
    }

    private static double clamp(double value, double min, double max) {
        return value < min ? min : Math.min(value, max);
    }
}
