package com.isspark.terrain.worldgen.heightmap;

import com.mojang.serialization.Codec;
import com.mojang.serialization.codecs.RecordCodecBuilder;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.resources.ResourceLocation;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.state.BlockState;

/**
 * Every knob the heightmap generator reads.
 *
 * <p>The point of this generator is that the terrain is no longer a function of
 * vanilla's frozen {@code noise_router} tree: the whole landscape is built from
 * these numbers, so a data pack can reshape it completely without touching Java
 * code. All fields are optional in JSON and fall back to the defaults below.
 *
 * <p>Field groups mirror the pipeline order used by
 * {@link HeightmapChunkGenerator}: continents (ocean basins / land masses) →
 * landform (hills and ridges) → rivers → caves → surface materials.
 */
public record HeightmapSettings(
        int minY,
        int height,
        int seaLevel,
        int lavaLevel,
        int bedrockThickness,
        int deepslateY,
        Continents continents,
        Landform landform,
        Rivers rivers,
        Caves caves,
        Surface surface,
        DeepDark deepDark) {

    public static final HeightmapSettings DEFAULT = new HeightmapSettings(
            -512, 2048, 165, -502, 4, 0,
            Continents.DEFAULT, Landform.DEFAULT, Rivers.DEFAULT,
            Caves.DEFAULT, Surface.DEFAULT, DeepDark.DEFAULT);

    public static final Codec<HeightmapSettings> CODEC = RecordCodecBuilder.create(instance -> instance.group(
            Codec.intRange(-2032, 2000).optionalFieldOf("min_y", -512).forGetter(HeightmapSettings::minY),
            Codec.intRange(16, 4064).optionalFieldOf("height", 2048).forGetter(HeightmapSettings::height),
            Codec.INT.optionalFieldOf("sea_level", 165).forGetter(HeightmapSettings::seaLevel),
            Codec.INT.optionalFieldOf("lava_level", -502).forGetter(HeightmapSettings::lavaLevel),
            Codec.intRange(0, 16).optionalFieldOf("bedrock_thickness", 4)
                    .forGetter(HeightmapSettings::bedrockThickness),
            Codec.INT.optionalFieldOf("deepslate_y", 0).forGetter(HeightmapSettings::deepslateY),
            Continents.CODEC.optionalFieldOf("continents", Continents.DEFAULT)
                    .forGetter(HeightmapSettings::continents),
            Landform.CODEC.optionalFieldOf("landform", Landform.DEFAULT)
                    .forGetter(HeightmapSettings::landform),
            Rivers.CODEC.optionalFieldOf("rivers", Rivers.DEFAULT).forGetter(HeightmapSettings::rivers),
            Caves.CODEC.optionalFieldOf("caves", Caves.DEFAULT).forGetter(HeightmapSettings::caves),
            Surface.CODEC.optionalFieldOf("surface", Surface.DEFAULT).forGetter(HeightmapSettings::surface),
            DeepDark.CODEC.optionalFieldOf("deep_dark", DeepDark.DEFAULT).forGetter(HeightmapSettings::deepDark)
    ).apply(instance, HeightmapSettings::new));

    /** 2D continentalness: decides where the ocean floor and the land mass are. */
    public record Continents(
            double scale,
            int octaves,
            double persistence,
            double lacunarity,
            double shore,
            double coastWidth,
            double oceanFloor,
            double landHeight,
            double hillScale,
            double hillAmplitude) {

        public static final Continents DEFAULT = new Continents(
                0.00075, 5, 0.55, 2.0, 0.02, 0.08, -420.0, 230.0, 0.004, 80.0);

        public static final Codec<Continents> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.DOUBLE.optionalFieldOf("scale", 0.00075).forGetter(Continents::scale),
                Codec.intRange(1, 12).optionalFieldOf("octaves", 5).forGetter(Continents::octaves),
                Codec.DOUBLE.optionalFieldOf("persistence", 0.55).forGetter(Continents::persistence),
                Codec.DOUBLE.optionalFieldOf("lacunarity", 2.0).forGetter(Continents::lacunarity),
                Codec.DOUBLE.optionalFieldOf("shore", 0.02).forGetter(Continents::shore),
                Codec.DOUBLE.optionalFieldOf("coast_width", 0.08).forGetter(Continents::coastWidth),
                Codec.DOUBLE.optionalFieldOf("ocean_floor", -420.0).forGetter(Continents::oceanFloor),
                Codec.DOUBLE.optionalFieldOf("land_height", 230.0).forGetter(Continents::landHeight),
                Codec.DOUBLE.optionalFieldOf("hill_scale", 0.004).forGetter(Continents::hillScale),
                Codec.DOUBLE.optionalFieldOf("hill_amplitude", 80.0).forGetter(Continents::hillAmplitude)
        ).apply(instance, Continents::new));
    }

    /** Ridged mountains layered on top of the land mass. */
    public record Landform(
            double scale,
            int octaves,
            double persistence,
            double ridgeSharpness,
            double amplitude,
            double mountainStart,
            double mountainFull,
            double erosionScale,
            Mountains mountains,
            Volumetric volumetric,
            Lowlands lowlands,
            Oceans oceans) {

        public static final Landform DEFAULT = new Landform(
                0.0018, 5, 0.5, 1.1, 1800.0, -0.05, 0.45, 0.0012,
                Mountains.DEFAULT, Volumetric.DEFAULT, Lowlands.DEFAULT, Oceans.DEFAULT);

        public static final Codec<Landform> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.DOUBLE.optionalFieldOf("scale", 0.0018).forGetter(Landform::scale),
                Codec.intRange(1, 12).optionalFieldOf("octaves", 5).forGetter(Landform::octaves),
                Codec.DOUBLE.optionalFieldOf("persistence", 0.5).forGetter(Landform::persistence),
                Codec.DOUBLE.optionalFieldOf("ridge_sharpness", 1.1).forGetter(Landform::ridgeSharpness),
                Codec.DOUBLE.optionalFieldOf("amplitude", 1800.0).forGetter(Landform::amplitude),
                Codec.DOUBLE.optionalFieldOf("mountain_start", -0.05).forGetter(Landform::mountainStart),
                Codec.DOUBLE.optionalFieldOf("mountain_full", 0.45).forGetter(Landform::mountainFull),
                Codec.DOUBLE.optionalFieldOf("erosion_scale", 0.0012).forGetter(Landform::erosionScale),
                Mountains.CODEC.optionalFieldOf("mountains", Mountains.DEFAULT)
                        .forGetter(Landform::mountains),
                Volumetric.CODEC.optionalFieldOf("volumetric", Volumetric.DEFAULT)
                        .forGetter(Landform::volumetric),
                Lowlands.CODEC.optionalFieldOf("lowlands", Lowlands.DEFAULT)
                        .forGetter(Landform::lowlands),
                Oceans.CODEC.optionalFieldOf("oceans", Oceans.DEFAULT)
                        .forGetter(Landform::oceans)
        ).apply(instance, Landform::new));
    }

    /**
     * Mountain range structure: connected ranges, sharp crests and a broad
     * foothill apron. Disabled by default so old worlds keep the classic
     * single-noise mountain.
     */
    public record Mountains(
            boolean enabled,
            double rangeScale,
            double rangeStart,
            double rangeFull,
            double crestScale,
            double crestSharpness,
            double peakAmplitude,
            double foothillWidth,
            double foothillHeight) {

        public static final Mountains DEFAULT = new Mountains(
                false, 0.00055, -0.1, 0.35, 0.0048, 1.6, 520.0, 0.18, 240.0);

        public static final Codec<Mountains> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Mountains::enabled),
                Codec.DOUBLE.optionalFieldOf("range_scale", 0.00055).forGetter(Mountains::rangeScale),
                Codec.DOUBLE.optionalFieldOf("range_start", -0.1).forGetter(Mountains::rangeStart),
                Codec.DOUBLE.optionalFieldOf("range_full", 0.35).forGetter(Mountains::rangeFull),
                Codec.DOUBLE.optionalFieldOf("crest_scale", 0.0048).forGetter(Mountains::crestScale),
                Codec.DOUBLE.optionalFieldOf("crest_sharpness", 1.6)
                        .forGetter(Mountains::crestSharpness),
                Codec.DOUBLE.optionalFieldOf("peak_amplitude", 520.0)
                        .forGetter(Mountains::peakAmplitude),
                Codec.DOUBLE.optionalFieldOf("foothill_width", 0.18)
                        .forGetter(Mountains::foothillWidth),
                Codec.DOUBLE.optionalFieldOf("foothill_height", 240.0)
                        .forGetter(Mountains::foothillHeight)
        ).apply(instance, Mountains::new));
    }

    /**
     * Voxel density used inside mountains so cliffs can overhang instead of
     * being a pure column. Only affects the top {@code depth} blocks.
     */
    public record Volumetric(
            boolean enabled,
            double strength,
            double depth,
            double scale,
            double verticalScale,
            double minMask) {

        public static final Volumetric DEFAULT = new Volumetric(
                false, 0.55, 56.0, 0.007, 0.012, 0.35);

        public static final Codec<Volumetric> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Volumetric::enabled),
                Codec.DOUBLE.optionalFieldOf("strength", 0.55).forGetter(Volumetric::strength),
                Codec.DOUBLE.optionalFieldOf("depth", 56.0).forGetter(Volumetric::depth),
                Codec.DOUBLE.optionalFieldOf("scale", 0.007).forGetter(Volumetric::scale),
                Codec.DOUBLE.optionalFieldOf("vertical_scale", 0.012)
                        .forGetter(Volumetric::verticalScale),
                Codec.DOUBLE.optionalFieldOf("min_mask", 0.35).forGetter(Volumetric::minMask)
        ).apply(instance, Volumetric::new));
    }

    /** Plains / hills / basins / plateaus layered on the lowlands. */
    public record Lowlands(Plains plains, Hills hills, Basins basins, Plateaus plateaus) {

        public static final Lowlands DEFAULT = new Lowlands(
                Plains.DEFAULT, Hills.DEFAULT, Basins.DEFAULT, Plateaus.DEFAULT);

        public static final Codec<Lowlands> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Plains.CODEC.optionalFieldOf("plains", Plains.DEFAULT).forGetter(Lowlands::plains),
                Hills.CODEC.optionalFieldOf("hills", Hills.DEFAULT).forGetter(Lowlands::hills),
                Basins.CODEC.optionalFieldOf("basins", Basins.DEFAULT).forGetter(Lowlands::basins),
                Plateaus.CODEC.optionalFieldOf("plateaus", Plateaus.DEFAULT)
                        .forGetter(Lowlands::plateaus)
        ).apply(instance, Lowlands::new));
    }

    public record Plains(boolean enabled, double scale, double flatten, double roughness) {

        public static final Plains DEFAULT = new Plains(false, 0.0009, 0.75, 8.0);

        public static final Codec<Plains> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Plains::enabled),
                Codec.DOUBLE.optionalFieldOf("scale", 0.0009).forGetter(Plains::scale),
                Codec.DOUBLE.optionalFieldOf("flatten", 0.75).forGetter(Plains::flatten),
                Codec.DOUBLE.optionalFieldOf("roughness", 8.0).forGetter(Plains::roughness)
        ).apply(instance, Plains::new));
    }

    public record Hills(boolean enabled, double warpScale, double warpAmount, int octaves) {

        public static final Hills DEFAULT = new Hills(false, 0.0015, 60.0, 4);

        public static final Codec<Hills> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Hills::enabled),
                Codec.DOUBLE.optionalFieldOf("warp_scale", 0.0015).forGetter(Hills::warpScale),
                Codec.DOUBLE.optionalFieldOf("warp_amount", 60.0).forGetter(Hills::warpAmount),
                Codec.intRange(1, 8).optionalFieldOf("octaves", 4).forGetter(Hills::octaves)
        ).apply(instance, Hills::new));
    }

    public record Basins(boolean enabled, double scale, double threshold, double depth,
                         boolean lake, double lakeFill) {

        public static final Basins DEFAULT = new Basins(
                false, 0.0011, -0.15, 45.0, true, 0.55);

        public static final Codec<Basins> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Basins::enabled),
                Codec.DOUBLE.optionalFieldOf("scale", 0.0011).forGetter(Basins::scale),
                Codec.DOUBLE.optionalFieldOf("threshold", -0.15).forGetter(Basins::threshold),
                Codec.DOUBLE.optionalFieldOf("depth", 45.0).forGetter(Basins::depth),
                Codec.BOOL.optionalFieldOf("lake", true).forGetter(Basins::lake),
                Codec.DOUBLE.optionalFieldOf("lake_fill", 0.55).forGetter(Basins::lakeFill)
        ).apply(instance, Basins::new));
    }

    public record Plateaus(boolean enabled, double scale, double rise, double roughness,
                           int terraceStep, double terraceStrength) {

        public static final Plateaus DEFAULT = new Plateaus(
                false, 0.0008, 260.0, 15.0, 20, 0.7);

        public static final Codec<Plateaus> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Plateaus::enabled),
                Codec.DOUBLE.optionalFieldOf("scale", 0.0008).forGetter(Plateaus::scale),
                Codec.DOUBLE.optionalFieldOf("rise", 260.0).forGetter(Plateaus::rise),
                Codec.DOUBLE.optionalFieldOf("roughness", 15.0).forGetter(Plateaus::roughness),
                Codec.intRange(0, 64).optionalFieldOf("terrace_step", 20)
                        .forGetter(Plateaus::terraceStep),
                Codec.DOUBLE.optionalFieldOf("terrace_strength", 0.7)
                        .forGetter(Plateaus::terraceStrength)
        ).apply(instance, Plateaus::new));
    }

    /** Full ocean profile: shelf, slope, abyssal plain, ridges, seamounts, trenches. */
    public record Oceans(
            boolean enabled,
            double shelfDepth,
            double shelfWidth,
            double slopeWidth,
            double abyssRoughness,
            double detailScale,
            double ridgeScale,
            double ridgeAmplitude,
            double seamountScale,
            double seamountAmplitude,
            double seamountThreshold,
            double trenchScale,
            double trenchWidth,
            double trenchDepth) {

        public static final Oceans DEFAULT = new Oceans(
                false, -70.0, 0.14, 0.23, 28.0, 0.0025,
                0.0012, 160.0, 0.0032, 140.0, 0.62,
                0.0011, 0.04, 60.0);

        public static final Codec<Oceans> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Oceans::enabled),
                Codec.DOUBLE.optionalFieldOf("shelf_depth", -70.0).forGetter(Oceans::shelfDepth),
                Codec.DOUBLE.optionalFieldOf("shelf_width", 0.14).forGetter(Oceans::shelfWidth),
                Codec.DOUBLE.optionalFieldOf("slope_width", 0.23).forGetter(Oceans::slopeWidth),
                Codec.DOUBLE.optionalFieldOf("abyss_roughness", 28.0)
                        .forGetter(Oceans::abyssRoughness),
                Codec.DOUBLE.optionalFieldOf("detail_scale", 0.0025).forGetter(Oceans::detailScale),
                Codec.DOUBLE.optionalFieldOf("ridge_scale", 0.0012).forGetter(Oceans::ridgeScale),
                Codec.DOUBLE.optionalFieldOf("ridge_amplitude", 160.0)
                        .forGetter(Oceans::ridgeAmplitude),
                Codec.DOUBLE.optionalFieldOf("seamount_scale", 0.0032)
                        .forGetter(Oceans::seamountScale),
                Codec.DOUBLE.optionalFieldOf("seamount_amplitude", 140.0)
                        .forGetter(Oceans::seamountAmplitude),
                Codec.DOUBLE.optionalFieldOf("seamount_threshold", 0.62)
                        .forGetter(Oceans::seamountThreshold),
                Codec.DOUBLE.optionalFieldOf("trench_scale", 0.0011).forGetter(Oceans::trenchScale),
                Codec.DOUBLE.optionalFieldOf("trench_width", 0.04).forGetter(Oceans::trenchWidth),
                Codec.DOUBLE.optionalFieldOf("trench_depth", 60.0).forGetter(Oceans::trenchDepth)
        ).apply(instance, Oceans::new));
    }

    /** Warped river network carved into the base height. */
    public record Rivers(
            boolean enabled,
            double scale,
            double width,
            double depth,
            double warpScale,
            double warpAmount,
            double mountainFalloff,
            boolean waterAboveSea) {

        public static final Rivers DEFAULT = new Rivers(
                true, 0.0011, 0.02, 26.0, 0.0015, 60.0, 0.6, true);

        public static final Codec<Rivers> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", true).forGetter(Rivers::enabled),
                Codec.DOUBLE.optionalFieldOf("scale", 0.0011).forGetter(Rivers::scale),
                Codec.DOUBLE.optionalFieldOf("width", 0.02).forGetter(Rivers::width),
                Codec.DOUBLE.optionalFieldOf("depth", 26.0).forGetter(Rivers::depth),
                Codec.DOUBLE.optionalFieldOf("warp_scale", 0.0015).forGetter(Rivers::warpScale),
                Codec.DOUBLE.optionalFieldOf("warp_amount", 60.0).forGetter(Rivers::warpAmount),
                Codec.DOUBLE.optionalFieldOf("mountain_falloff", 0.6).forGetter(Rivers::mountainFalloff),
                Codec.BOOL.optionalFieldOf("water_above_sea", true).forGetter(Rivers::waterAboveSea)
        ).apply(instance, Rivers::new));
    }

    /** 3D noise caves, sampled on a grid and trilinearly interpolated. */
    public record Caves(
            boolean enabled,
            double cheeseScale,
            double cheeseThreshold,
            double spaghettiScale,
            double spaghettiThreshold,
            int surfaceClearance,
            boolean legacyFlooded,
            boolean aquifers,
            double aquiferThreshold) {

        public static final Caves DEFAULT = new Caves(
                true, 0.0045, 0.58, 0.006, 0.12, 8, true, false, 0.72);

        public static final Codec<Caves> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", true).forGetter(Caves::enabled),
                Codec.DOUBLE.optionalFieldOf("cheese_scale", 0.0045).forGetter(Caves::cheeseScale),
                Codec.DOUBLE.optionalFieldOf("cheese_threshold", 0.58).forGetter(Caves::cheeseThreshold),
                Codec.DOUBLE.optionalFieldOf("spaghetti_scale", 0.006).forGetter(Caves::spaghettiScale),
                Codec.DOUBLE.optionalFieldOf("spaghetti_threshold", 0.12)
                        .forGetter(Caves::spaghettiThreshold),
                Codec.intRange(0, 64).optionalFieldOf("surface_clearance", 8)
                        .forGetter(Caves::surfaceClearance),
                // 0.5.0 worlds have no legacy_flooded field and must keep the old
                // all-caves-flooded behaviour at their chunk borders. New world
                // JSON sets this to false.
                Codec.BOOL.optionalFieldOf("legacy_flooded", true).forGetter(Caves::legacyFlooded),
                Codec.BOOL.optionalFieldOf("aquifers", false).forGetter(Caves::aquifers),
                Codec.DOUBLE.optionalFieldOf("aquifer_threshold", 0.72)
                        .forGetter(Caves::aquiferThreshold)
        ).apply(instance, Caves::new));
    }

    /** Top/filler materials. Any block can be replaced by id. */
    public record Surface(
            boolean enabled,
            int topDepth,
            int fillerDepth,
            double snowTemperature,
            int snowLine,
            int slopeStone,
            Blocks blocks,
            Alpine alpine) {

        public static final Surface DEFAULT = new Surface(
                true, 1, 4, 0.15, 620, 6, Blocks.DEFAULT, Alpine.DEFAULT);

        public static final Codec<Surface> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", true).forGetter(Surface::enabled),
                Codec.intRange(1, 16).optionalFieldOf("top_depth", 1).forGetter(Surface::topDepth),
                Codec.intRange(0, 16).optionalFieldOf("filler_depth", 4).forGetter(Surface::fillerDepth),
                Codec.DOUBLE.optionalFieldOf("snow_temperature", 0.15).forGetter(Surface::snowTemperature),
                Codec.INT.optionalFieldOf("snow_line", 620).forGetter(Surface::snowLine),
                Codec.INT.optionalFieldOf("slope_stone", 6).forGetter(Surface::slopeStone),
                Blocks.CODEC.optionalFieldOf("blocks", Blocks.DEFAULT).forGetter(Surface::blocks),
                Alpine.CODEC.optionalFieldOf("alpine", Alpine.DEFAULT).forGetter(Surface::alpine)
        ).apply(instance, Surface::new));

        /**
         * High-altitude materials and biome stamping: below {@code treeline}
         * nothing changes, between treeline and rock line grass survives on
         * gentle slopes, above the rock line bare banded rock, above the snow
         * line permanent snow.
         */
        public record Alpine(boolean enabled, int treeline, int rockLine, int snowLine,
                             int bandStep, double bandStrength, int rockSlope) {

            public static final Alpine DEFAULT = new Alpine(false, 520, 780, 980, 24, 0.55, 8);

            public static final Codec<Alpine> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                    Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Alpine::enabled),
                    Codec.INT.optionalFieldOf("treeline", 520).forGetter(Alpine::treeline),
                    Codec.INT.optionalFieldOf("rock_line", 780).forGetter(Alpine::rockLine),
                    Codec.INT.optionalFieldOf("snow_line", 980).forGetter(Alpine::snowLine),
                    Codec.intRange(1, 128).optionalFieldOf("band_step", 24)
                            .forGetter(Alpine::bandStep),
                    Codec.DOUBLE.optionalFieldOf("band_strength", 0.55)
                            .forGetter(Alpine::bandStrength),
                    Codec.intRange(0, 32).optionalFieldOf("rock_slope", 8)
                            .forGetter(Alpine::rockSlope)
            ).apply(instance, Alpine::new));
        }

        public record Blocks(
                ResourceLocation stone,
                ResourceLocation deepslate,
                ResourceLocation bedrock,
                ResourceLocation water,
                ResourceLocation lava,
                ResourceLocation grass,
                ResourceLocation dirt,
                ResourceLocation sand,
                ResourceLocation gravel,
                ResourceLocation sandstone,
                ResourceLocation terracotta,
                ResourceLocation snow,
                ResourceLocation mycelium,
                ResourceLocation podzol,
                ResourceLocation redSand) {

            public static final Blocks DEFAULT = new Blocks(
                    id("stone"), id("deepslate"), id("bedrock"), id("water"), id("lava"),
                    id("grass_block"), id("dirt"), id("sand"), id("gravel"),
                    id("sandstone"), id("terracotta"), id("snow_block"),
                    id("mycelium"), id("podzol"), id("red_sand"));

            public static final Codec<Blocks> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                    ResourceLocation.CODEC.optionalFieldOf("stone", id("stone")).forGetter(Blocks::stone),
                    ResourceLocation.CODEC.optionalFieldOf("deepslate", id("deepslate"))
                            .forGetter(Blocks::deepslate),
                    ResourceLocation.CODEC.optionalFieldOf("bedrock", id("bedrock"))
                            .forGetter(Blocks::bedrock),
                    ResourceLocation.CODEC.optionalFieldOf("water", id("water")).forGetter(Blocks::water),
                    ResourceLocation.CODEC.optionalFieldOf("lava", id("lava")).forGetter(Blocks::lava),
                    ResourceLocation.CODEC.optionalFieldOf("grass", id("grass_block"))
                            .forGetter(Blocks::grass),
                    ResourceLocation.CODEC.optionalFieldOf("dirt", id("dirt")).forGetter(Blocks::dirt),
                    ResourceLocation.CODEC.optionalFieldOf("sand", id("sand")).forGetter(Blocks::sand),
                    ResourceLocation.CODEC.optionalFieldOf("gravel", id("gravel")).forGetter(Blocks::gravel),
                    ResourceLocation.CODEC.optionalFieldOf("sandstone", id("sandstone"))
                            .forGetter(Blocks::sandstone),
                    ResourceLocation.CODEC.optionalFieldOf("terracotta", id("terracotta"))
                            .forGetter(Blocks::terracotta),
                    ResourceLocation.CODEC.optionalFieldOf("snow", id("snow_block"))
                            .forGetter(Blocks::snow),
                    ResourceLocation.CODEC.optionalFieldOf("mycelium", id("mycelium"))
                            .forGetter(Blocks::mycelium),
                    ResourceLocation.CODEC.optionalFieldOf("podzol", id("podzol"))
                            .forGetter(Blocks::podzol),
                    ResourceLocation.CODEC.optionalFieldOf("red_sand", id("red_sand"))
                            .forGetter(Blocks::redSand)
            ).apply(instance, Blocks::new));

            private static ResourceLocation id(String path) {
                return ResourceLocation.withDefaultNamespace(path);
            }

            public BlockState state(ResourceLocation id) {
                Block block = BuiltInRegistries.BLOCK.get(id)
                        .map(net.minecraft.core.Holder.Reference::value)
                        .orElse(net.minecraft.world.level.block.Blocks.STONE);
                return block.defaultBlockState();
            }
        }
    }

    /** Re-anchor {@code deep_dark} to a fixed distance below the local surface. */
    public record DeepDark(boolean enabled, int depth, boolean normalize) {

        public static final DeepDark DEFAULT = new DeepDark(true, 221, true);

        public static final Codec<DeepDark> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", true).forGetter(DeepDark::enabled),
                Codec.intRange(16, 1024).optionalFieldOf("depth", 221).forGetter(DeepDark::depth),
                Codec.BOOL.optionalFieldOf("normalize", true).forGetter(DeepDark::normalize)
        ).apply(instance, DeepDark::new));
    }

    public HeightmapSettings {
        if (height < 16 || height % 16 != 0) {
            throw new IllegalArgumentException("height must be a positive multiple of 16: " + height);
        }
        if (seaLevel < minY || seaLevel >= minY + height) {
            throw new IllegalArgumentException("sea_level outside the world: " + seaLevel);
        }
    }
}
