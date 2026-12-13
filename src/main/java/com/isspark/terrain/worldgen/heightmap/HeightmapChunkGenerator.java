package com.isspark.terrain.worldgen.heightmap;

import com.mojang.serialization.MapCodec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import com.isspark.terrain.config.IsparkConfig;
import com.isspark.terrain.worldgen.terrain.SurfaceKind;
import com.isspark.terrain.worldgen.terrain.TerrainCategory;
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
                             double mountainMask, double mountain,
                             double plainsMask, double basinMask, double basinWater,
                             double plateauMask, double oceanShelf) {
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

    private ColumnInfo computeColumn(int x, int z) {
        Noises n = noises();
        HeightmapSettings.Continents c = settings.continents();
        HeightmapSettings.Landform l = settings.landform();
        HeightmapSettings.Rivers r = settings.rivers();
        HeightmapSettings.Lowlands low = l.lowlands();

        double continent = n.continent.fbm2(x * c.scale(), z * c.scale(),
                c.octaves(), c.persistence(), c.lacunarity());
        double land = smoothstep(c.shore() - c.coastWidth(), c.shore() + c.coastWidth(), continent);
        double erosion = 0.5 + 0.5 * n.erosion.fbm2(x * l.erosionScale(), z * l.erosionScale(),
                3, 0.5, 2.0);
        double mountainMask = smoothstep(l.mountainStart(), l.mountainFull(), continent)
                * (0.35 + 0.65 * erosion) * land;

        // 1) Ocean profile or the classic ocean-floor/land blend.
        double oceanShelf = 0.0;
        double base;
        if (l.oceans().enabled()) {
            OceanProfile profile = oceanProfile(x, z, continent);
            base = profile.base();
            oceanShelf = profile.shelf();
        } else {
            base = c.oceanFloor() + (c.landHeight() - c.oceanFloor()) * land;
        }

        // 2) Hills, optionally domain-warped.
        double hills = hills(x, z, land, c, low.hills());

        // 3) Plains flatten the hill band without touching the continental base.
        double plainsMask = 0.0;
        if (low.plains().enabled()) {
            plainsMask = plainsMask(x, z, land, low.plains());
            hills = plainsApply(hills, x, z, plainsMask, low.plains());
        }
        double surface2d = base + hills;

        // 4) Basins, 5) plateaus: both are suppressed inside mountain cores.
        double basinMask = 0.0;
        double basinWater = 0.0;
        if (low.basins().enabled()) {
            BasinResult basin = basin(x, z, surface2d, base, hills, land, mountainMask,
                    low.basins());
            surface2d = basin.height();
            basinMask = basin.mask();
            basinWater = basin.water();
        }
        double plateauMask = 0.0;
        if (low.plateaus().enabled()) {
            PlateauResult plateau = plateau(x, z, surface2d, base, land, mountainMask,
                    plainsMask, low.plateaus());
            surface2d = plateau.height();
            plateauMask = plateau.mask();
        }

        // 6) Mountains and their foothills, then 7) river carving.
        double mountain = mountain(x, z, continent, land, erosion, mountainMask, plainsMask, l, n);
        double uncarved = surface2d + mountain;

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
                mountainMask, mountain, plainsMask, basinMask, basinWater,
                plateauMask, oceanShelf);
    }

    /**
     * Shelf → slope → abyssal plain → ridges/seamounts → trench. The result is
     * blended back to {@code land_height} with the continental landness, so the
     * coastline stays continuous.
     */
    private OceanProfile oceanProfile(int x, int z, double continent) {
        HeightmapSettings.Continents c = settings.continents();
        HeightmapSettings.Oceans o = settings.landform().oceans();
        Noises n = noises();
        double land = smoothstep(c.shore() - c.coastWidth(), c.shore() + c.coastWidth(), continent);
        double dist = Math.max(0.0, c.shore() - continent);
        double shelf = 1.0 - smoothstep(o.shelfWidth(), o.shelfWidth() + o.slopeWidth(), dist);
        double deep = 1.0 - shelf;

        double abyss = c.oceanFloor() + o.abyssRoughness()
                * n.oceanDetail.fbm2(x * o.detailScale(), z * o.detailScale(), 3, 0.5, 2.0);
        double shelfFloor = o.shelfDepth() + o.abyssRoughness() * 0.3
                * n.oceanDetail.fbm2(x * o.detailScale() * 2.0, z * o.detailScale() * 2.0,
                        2, 0.5, 2.0);
        double floor = abyss + (shelfFloor - abyss) * shelf;

        double ridge = n.oceanRidge.ridged2(x * o.ridgeScale(), z * o.ridgeScale(),
                3, 0.5, 2.0);
        floor += o.ridgeAmplitude() * Math.pow(Math.max(0.0, ridge), 3.0) * deep;

        double seamount = smoothstep(o.seamountThreshold(), 1.0,
                n.oceanSeamount.fbm2(x * o.seamountScale(), z * o.seamountScale(),
                        3, 0.5, 2.0));
        floor += o.seamountAmplitude() * seamount * seamount * deep;

        double trench = 1.0 - smoothstep(0.0, o.trenchWidth(),
                Math.abs(n.oceanTrench.fbm2(x * o.trenchScale(), z * o.trenchScale(),
                        3, 0.5, 2.0)));
        floor -= o.trenchDepth() * Math.pow(Math.max(0.0, trench), 2.0) * deep;

        floor = Math.max(settings.lavaLevel() + 8, floor);
        double base = floor + (c.landHeight() - floor) * land;
        return new OceanProfile(base, shelf);
    }

    private double mountain(int x, int z, double continent, double land, double erosion,
                            double mountainMask, double plainsMask,
                            HeightmapSettings.Landform l, Noises n) {
        if (!l.mountains().enabled()) {
            double ridge = n.mountain.ridged2(x * l.scale(), z * l.scale(),
                    l.octaves(), l.persistence(), 2.0);
            return Math.pow(Math.max(0.0, ridge), l.ridgeSharpness())
                    * l.amplitude() * mountainMask;
        }
        HeightmapSettings.Mountains m = l.mountains();
        double rangeNoise = n.mountainRange.fbm2(x * m.rangeScale(), z * m.rangeScale(),
                3, 0.5, 2.0);
        double rangeMask = smoothstep(m.rangeStart(), m.rangeFull(), rangeNoise);
        double plainsSuppress = smoothstep(0.25, 0.5, plainsMask);
        double core = mountainMask * rangeMask * (1.0 - plainsSuppress);

        double ridge = n.mountain.ridged2(x * l.scale(), z * l.scale(),
                l.octaves(), l.persistence(), 2.0);
        double body = Math.pow(Math.max(0.0, ridge), l.ridgeSharpness())
                * l.amplitude() * core;

        double crest = n.mountainCrest.ridged2(x * m.crestScale(), z * m.crestScale(),
                3, 0.5, 2.0);
        double peaks = Math.pow(Math.max(0.0, crest), m.crestSharpness())
                * m.peakAmplitude() * core * (0.4 + 0.6 * erosion);

        double foothillMask = smoothstep(l.mountainStart() - m.foothillWidth(),
                l.mountainStart(), continent) * land * (1.0 - core)
                * (1.0 - plainsSuppress);
        double foothillNoise = n.foothill.fbm2(x * m.rangeScale() * 4.0,
                z * m.rangeScale() * 4.0, 3, 0.5, 2.0);
        double foothill = m.foothillHeight() * (0.5 + 0.5 * foothillNoise) * foothillMask;
        return body + peaks + foothill;
    }

    private double hills(int x, int z, double land, HeightmapSettings.Continents c,
                         HeightmapSettings.Hills h) {
        Noises n = noises();
        if (!h.enabled()) {
            return n.hills.fbm2(x * c.hillScale(), z * c.hillScale(), 4, 0.5, 2.0)
                    * c.hillAmplitude() * land;
        }
        double wx = x + n.hillWarp.fbm2(x * h.warpScale(), z * h.warpScale(),
                2, 0.5, 2.0) * h.warpAmount();
        double wz = z + n.hillWarp.fbm2(x * h.warpScale() + 137.0,
                z * h.warpScale() + 271.0, 2, 0.5, 2.0) * h.warpAmount();
        return n.hills.fbm2(wx * c.hillScale(), wz * c.hillScale(),
                h.octaves(), 0.5, 2.0) * c.hillAmplitude() * land;
    }

    private double plainsMask(int x, int z, double land, HeightmapSettings.Plains p) {
        double noise = noises().plains.fbm2(x * p.scale(), z * p.scale(), 3, 0.5, 2.0);
        return smoothstep(-0.1, 0.25, noise) * land;
    }

    private double plainsApply(double hills, int x, int z, double mask,
                               HeightmapSettings.Plains p) {
        double detail = noises().plainsDetail.fbm2(x * 0.012, z * 0.012, 2, 0.5, 2.0)
                * p.roughness();
        return hills * (1.0 - p.flatten() * mask) + detail * mask;
    }

    private BasinResult basin(int x, int z, double surface2d, double base, double hills,
                              double land, double mountainMask, HeightmapSettings.Basins b) {
        double noise = noises().basin.fbm2(x * b.scale(), z * b.scale(), 3, 0.5, 2.0);
        double mask = (1.0 - smoothstep(b.threshold(), b.threshold() + 0.25, noise))
                * land * (1.0 - mountainMask);
        double floor = base + hills * 0.2 - b.depth();
        double height = surface2d - b.depth() * mask;
        height = lerp(height, floor, 0.55 * mask);
        double lakeLevel = Math.min(floor + b.depth() * b.lakeFill(), surface2d - 1.0);
        double water = (b.lake() && mask > 0.8 && lakeLevel > height) ? lakeLevel : 0.0;
        return new BasinResult(height, mask, water);
    }

    private PlateauResult plateau(int x, int z, double surface2d, double base, double land,
                                  double mountainMask, double plainsMask,
                                  HeightmapSettings.Plateaus p) {
        double noise = noises().plateau.fbm2(x * p.scale(), z * p.scale(), 3, 0.5, 2.0);
        double mask = smoothstep(-0.05, 0.2, noise) * land
                * (1.0 - mountainMask) * (1.0 - smoothstep(0.25, 0.5, plainsMask));
        double target = base + p.rise()
                + noises().plateauDetail.fbm2(x * 0.006, z * 0.006, 2, 0.5, 2.0)
                * p.roughness();
        double height = lerp(surface2d, target, mask);
        if (p.terraceStep() > 0) {
            double stepped = Math.floor(height / p.terraceStep()) * p.terraceStep();
            height = lerp(height, stepped, p.terraceStrength() * mask);
        }
        return new PlateauResult(height, mask);
    }

    private record OceanProfile(double base, double shelf) {
    }

    private record BasinResult(double height, double mask, double water) {
    }

    private record PlateauResult(double height, double mask) {
    }

    private static double lerp(double a, double b, double t) {
        return a + (b - a) * t;
    }

    /** Water surface: vanilla sea level, optionally lifted into an inland river bed. */
    private int waterLevel(ColumnInfo info) {
        double level = settings.seaLevel();
        HeightmapSettings.Rivers r = settings.rivers();
        if (r.enabled() && r.waterAboveSea() && info.riverMask() > 0.5) {
            double local = info.uncarved() - r.depth() * 0.45;
            level = Math.max(level, Math.min(local, info.uncarved() - 1.0));
        }
        if (settings.landform().lowlands().basins().enabled() && info.basinWater() > level) {
            level = info.basinWater();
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
                    boolean overhang = y <= surface && !cave
                            && overhangAir(baseX + lx, y, baseZ + lz, surface,
                            info.mountainMask());
                    if (y <= surface && !cave && !overhang) {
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
        applyAlpineBiomes(chunk);
        applyCaveBiomes(chunk);
        applyDeepDark(chunk);
    }

    /**
     * Stamps alpine biomes near high surfaces so a peak is not painted with a
     * forest biome just because multi_noise chose one. Below the treeline the
     * original biome is kept; the band above the rock line becomes
     * {@code stony_peaks} and above the snow line {@code frozen_peaks}.
     */
    private void applyAlpineBiomes(ChunkAccess chunk) {
        HeightmapSettings.Surface.Alpine alpine = settings.surface().alpine();
        if (!alpine.enabled()) {
            return;
        }
        Holder<Biome> slopes = findBiome("snowy_slopes");
        Holder<Biome> peaks = findBiome("frozen_peaks");
        Holder<Biome> stony = findBiome("stony_peaks");
        if (slopes == null && peaks == null && stony == null) {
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
                int top = surface[qx * 4 + qz];
                if (top < alpine.treeline()) {
                    return original[(qy - minQy) * 16 + qx * 4 + qz];
                }
                int y = qy * 4 + 2;
                if (y < top - 8) {
                    return original[(qy - minQy) * 16 + qx * 4 + qz];
                }
                if (top >= alpine.snowLine() && peaks != null) {
                    return peaks;
                }
                if (top >= alpine.rockLine() && stony != null) {
                    return stony;
                }
                if (slopes != null) {
                    return slopes;
                }
                return original[(qy - minQy) * 16 + qx * 4 + qz];
            }, null, 0, baseQy, 0);
        }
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

    /**
     * Voxel-level cliff detail: only the top {@code volumetric.depth} blocks of
     * a mountain column are re-evaluated, so ledges can undercut while the body
     * below stays solid. Removed cells that sit under a solid shelf form the
     * overhang silhouette.
     */
    private boolean overhangAir(int x, int y, int z, int surface, double mask) {
        HeightmapSettings.Volumetric v = settings.landform().volumetric();
        if (!v.enabled() || mask < v.minMask()) {
            return false;
        }
        double depth = Math.max(1.0, v.depth());
        double fromTop = surface - y;
        if (fromTop < 0.0 || fromTop > depth) {
            return false;
        }
        double t = fromTop / depth;
        double noise = noises().overhang.fbm3(x * v.scale(), y * v.verticalScale(),
                z * v.scale(), 2, 0.5, 2.0);
        return t - 0.15 + noise * v.strength() * mask <= 0.0;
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
        BlockState deepslate = blocks.state(blocks.deepslate());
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

                SurfaceKind kind = chooseSurfaceKind(info, terrain, temperature, y, slope, x, z);

                BlockState top;
                BlockState filler;
                switch (kind) {
                    case OCEAN -> {
                        top = y < settings.seaLevel() - 24 ? gravel : sand;
                        filler = sand;
                    }
                    case DEEPSLATE -> {
                        top = deepslate;
                        filler = deepslate;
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
            }
        }
    }

    /**
     * One place that decides the top/filler rule so the classic heightmap and
     * the volumetric mountains stay consistent. Ocean depth, basin lakes and
     * the alpine treeline are resolved here before the biome surface rule.
     */
    private SurfaceKind chooseSurfaceKind(ColumnInfo info, TerrainType terrain, double temperature,
                                          int y, int slope, int x, int z) {
        HeightmapSettings.Surface s = settings.surface();
        HeightmapSettings.Landform l = settings.landform();
        TerrainCategory category = terrain.category();

        if (l.oceans().enabled() && category == TerrainCategory.OCEAN) {
            return oceanKind(info, y);
        }
        if (l.lowlands().basins().enabled() && info.basinMask() > 0.5) {
            return info.basinWater() > 0.0 ? SurfaceKind.OCEAN : SurfaceKind.SAND;
        }

        SurfaceKind kind = terrain.surface();
        HeightmapSettings.Surface.Alpine alpine = s.alpine();
        if (alpine.enabled() && category != TerrainCategory.OCEAN
                && category != TerrainCategory.RIVER && y >= alpine.treeline()) {
            if (y >= alpine.snowLine()) {
                return SurfaceKind.SNOW;
            }
            if (y >= alpine.rockLine() || slope >= alpine.rockSlope()) {
                return alpineBand(x, z, y, alpine);
            }
        }

        if (kind == SurfaceKind.GRASS) {
            boolean snowy = (terrain.climateSnow() && temperature < s.snowTemperature())
                    || (terrain.altitudeSnow() && y > s.snowLine());
            if (snowy) {
                kind = SurfaceKind.SNOW;
            } else if (slope > s.slopeStone()) {
                kind = SurfaceKind.STONE;
            }
        }
        return kind;
    }

    /** Alternating stone/gravel strata above the rock line. */
    private SurfaceKind alpineBand(int x, int z, int y, HeightmapSettings.Surface.Alpine alpine) {
        int band = Math.floorDiv(y, Math.max(1, alpine.bandStep()));
        int hash = ((x * 73856093) ^ (z * 19349663) ^ (y * 83492791)) & 7;
        double jitter = hash / 7.0;
        boolean stone = ((band & 1) == 0) == (jitter < alpine.bandStrength());
        return stone ? SurfaceKind.STONE : SurfaceKind.GRAVEL;
    }

    private SurfaceKind oceanKind(ColumnInfo info, int y) {
        HeightmapSettings.Oceans o = settings.landform().oceans();
        int depth = settings.seaLevel() - y;
        double shelfTop = settings.seaLevel() - o.shelfDepth();
        double abyssTop = settings.seaLevel() - settings.continents().oceanFloor();
        if (info.oceanShelf() > 0.55 && depth < shelfTop * 1.1) {
            return SurfaceKind.SAND;
        }
        if (depth < shelfTop * 0.6) {
            return SurfaceKind.SAND;
        }
        if (depth < shelfTop) {
            return SurfaceKind.GRAVEL;
        }
        if (depth < abyssTop * 0.85) {
            return SurfaceKind.GRAVEL;
        }
        return SurfaceKind.DEEPSLATE;
    }

    private int slope(int x, int z) {
        int h = surfaceHeight(x, z);
        int dx = Math.abs(surfaceHeight(x + 1, z) - h);
        int dz = Math.abs(surfaceHeight(x, z + 1) - h);
        return Math.max(dx, dz);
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
                + " top=" + String.format("%.1f", info.height())
                + " mountain=" + String.format("%.1f", info.mountain())
                + " mask=" + String.format("%.2f", info.mountainMask())
                + " continent=" + String.format("%.2f", info.continentalness())
                + " river=" + String.format("%.2f", info.riverMask())
                + " plains=" + String.format("%.2f", info.plainsMask())
                + " basin=" + String.format("%.2f", info.basinMask())
                + " lake=" + String.format("%.1f", info.basinWater())
                + " plateau=" + String.format("%.2f", info.plateauMask())
                + " shelf=" + String.format("%.2f", info.oceanShelf())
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
                        new NoiseField(seed + 0xE16D8FA02C345791L),
                        new NoiseField(seed + 0xF27E90A13D456802L),
                        new NoiseField(seed + 0x038FA1B24E567913L),
                        new NoiseField(seed + 0x1490B2C35F678A24L),
                        new NoiseField(seed + 0x25A1C3D46A789B35L),
                        new NoiseField(seed + 0x36B2D4E57B89AC46L),
                        new NoiseField(seed + 0x47C3E5F68C9ABD57L),
                        new NoiseField(seed + 0x58D4F6079DABCE68L),
                        new NoiseField(seed + 0x69E50718AECDF079L),
                        new NoiseField(seed + 0x7AF61829BFCDE08AL),
                        new NoiseField(seed + 0x8B07293AC0DEF19BL),
                        new NoiseField(seed + 0x9C183A4BD1EF020CL),
                        new NoiseField(seed + 0xAD294B5CE2F0131DL),
                        new NoiseField(seed + 0xBE3A5C6DF301242EL));
            }
            return noises;
        }
    }

    private record Noises(NoiseField continent, NoiseField hills, NoiseField mountain,
                          NoiseField erosion, NoiseField river, NoiseField warp,
                          NoiseField temperature, NoiseField humidity, NoiseField climateErosion,
                          NoiseField weirdness, NoiseField caveCheese,
                          NoiseField caveSpaghetti1, NoiseField caveSpaghetti2,
                          NoiseField mountainRange, NoiseField mountainCrest, NoiseField foothill,
                          NoiseField overhang,
                          NoiseField plains, NoiseField plainsDetail, NoiseField hillWarp,
                          NoiseField basin, NoiseField plateau, NoiseField plateauDetail,
                          NoiseField oceanDetail, NoiseField oceanRidge, NoiseField oceanSeamount,
                          NoiseField oceanTrench) {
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
