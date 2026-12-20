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
            Coast coast,
            Relief relief,
            Peaks peaks) {

        public static final Landform DEFAULT = new Landform(
                0.0018, 5, 0.5, 1.1, 1800.0, -0.05, 0.45, 0.0012,
                Coast.DEFAULT, Relief.DEFAULT, Peaks.DEFAULT);

        public static final Codec<Landform> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.DOUBLE.optionalFieldOf("scale", 0.0018).forGetter(Landform::scale),
                Codec.intRange(1, 12).optionalFieldOf("octaves", 5).forGetter(Landform::octaves),
                Codec.DOUBLE.optionalFieldOf("persistence", 0.5).forGetter(Landform::persistence),
                Codec.DOUBLE.optionalFieldOf("ridge_sharpness", 1.1).forGetter(Landform::ridgeSharpness),
                Codec.DOUBLE.optionalFieldOf("amplitude", 1800.0).forGetter(Landform::amplitude),
                Codec.DOUBLE.optionalFieldOf("mountain_start", -0.05).forGetter(Landform::mountainStart),
                Codec.DOUBLE.optionalFieldOf("mountain_full", 0.45).forGetter(Landform::mountainFull),
                Codec.DOUBLE.optionalFieldOf("erosion_scale", 0.0012).forGetter(Landform::erosionScale),
                Coast.CODEC.optionalFieldOf("coast", Coast.DEFAULT).forGetter(Landform::coast),
                Relief.CODEC.optionalFieldOf("relief", Relief.DEFAULT).forGetter(Landform::relief),
                Peaks.CODEC.optionalFieldOf("peaks", Peaks.DEFAULT).forGetter(Landform::peaks)
        ).apply(instance, Landform::new));
    }

    /**
     * Optional realistic mountain model: low-frequency range mask links peaks into
     * mountain chains, several rotated ridged fields create multiple horns/arêtes
     * instead of one straight spine, a cirque mask hollows high basins and a broad
     * valley mask cuts flat-bottomed U-shaped troughs. Disabled by default so old
     * worlds keep the single ridged formula.
     */
    public record Peaks(
            boolean enabled,
            double rangeScale,
            double rangeStart,
            double rangeFull,
            double warpScale,
            double warpAmount,
            double peakScale,
            int peaks,
            double peakSharpness,
            double peakBase,
            double cirqueScale,
            double cirqueThreshold,
            double cirqueDepth,
            double valleyScale,
            double valleyWidth,
            double valleyFloor) {

        public static final Peaks DEFAULT = new Peaks(
                false, 0.0006, -0.35, 0.15, 0.0009, 120.0,
                0.0035, 3, 1.25, 0.6,
                0.0016, 0.25, 110.0,
                0.0010, 0.16, 45.0);

        public static final Codec<Peaks> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Peaks::enabled),
                Codec.DOUBLE.optionalFieldOf("range_scale", 0.0006).forGetter(Peaks::rangeScale),
                Codec.DOUBLE.optionalFieldOf("range_start", -0.35).forGetter(Peaks::rangeStart),
                Codec.DOUBLE.optionalFieldOf("range_full", 0.15).forGetter(Peaks::rangeFull),
                Codec.DOUBLE.optionalFieldOf("warp_scale", 0.0009).forGetter(Peaks::warpScale),
                Codec.DOUBLE.optionalFieldOf("warp_amount", 120.0).forGetter(Peaks::warpAmount),
                Codec.DOUBLE.optionalFieldOf("peak_scale", 0.0035).forGetter(Peaks::peakScale),
                Codec.intRange(1, 5).optionalFieldOf("peaks", 3).forGetter(Peaks::peaks),
                Codec.DOUBLE.optionalFieldOf("peak_sharpness", 1.25).forGetter(Peaks::peakSharpness),
                Codec.DOUBLE.optionalFieldOf("peak_base", 0.6).forGetter(Peaks::peakBase),
                Codec.DOUBLE.optionalFieldOf("cirque_scale", 0.0016).forGetter(Peaks::cirqueScale),
                Codec.DOUBLE.optionalFieldOf("cirque_threshold", 0.25).forGetter(Peaks::cirqueThreshold),
                Codec.DOUBLE.optionalFieldOf("cirque_depth", 110.0).forGetter(Peaks::cirqueDepth),
                Codec.DOUBLE.optionalFieldOf("valley_scale", 0.0010).forGetter(Peaks::valleyScale),
                Codec.DOUBLE.optionalFieldOf("valley_width", 0.16).forGetter(Peaks::valleyWidth),
                Codec.DOUBLE.optionalFieldOf("valley_floor", 45.0).forGetter(Peaks::valleyFloor)
        ).apply(instance, Peaks::new));
    }

    /**
     * Optional coastal profile: deep ocean floor → continental shelf → coastal terrace → land.
     * Also pushes the mountain mask inland so ranges do not drop straight into deep water.
     * Disabled by default so old worlds keep the single-step coast.
     */
    public record Coast(
            boolean enabled,
            double shelfWidth,
            double terrace,
            double inlandWidth,
            double hillRamp,
            double mountainMargin) {

        public static final Coast DEFAULT = new Coast(false, 0.27, 0.0, 0.14, 0.22, 0.14);

        public static final Codec<Coast> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Coast::enabled),
                Codec.DOUBLE.optionalFieldOf("shelf_width", 0.27).forGetter(Coast::shelfWidth),
                Codec.DOUBLE.optionalFieldOf("terrace", 0.0).forGetter(Coast::terrace),
                Codec.DOUBLE.optionalFieldOf("inland_width", 0.14).forGetter(Coast::inlandWidth),
                Codec.DOUBLE.optionalFieldOf("hill_ramp", 0.22).forGetter(Coast::hillRamp),
                Codec.DOUBLE.optionalFieldOf("mountain_margin", 0.14).forGetter(Coast::mountainMargin)
        ).apply(instance, Coast::new));
    }

    /**
     * Optional local relief pass: blends the height with an 8-neighbour ring average and
     * clips isolated spikes relative to the ring. A pure function of (x, z), so chunk order
     * does not matter.
     */
    public record Relief(boolean enabled, int radius, double smooth, double maxSlope) {

        public static final Relief DEFAULT = new Relief(false, 4, 0.45, 4.0);

        public static final Codec<Relief> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", false).forGetter(Relief::enabled),
                Codec.intRange(1, 16).optionalFieldOf("radius", 4).forGetter(Relief::radius),
                Codec.DOUBLE.optionalFieldOf("smooth", 0.45).forGetter(Relief::smooth),
                Codec.DOUBLE.optionalFieldOf("max_slope", 4.0).forGetter(Relief::maxSlope)
        ).apply(instance, Relief::new));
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
            boolean waterAboveSea,
            double sourceHeight,
            double sourceFade) {

        public static final Rivers DEFAULT = new Rivers(
                true, 0.0011, 0.02, 26.0, 0.0015, 60.0, 0.6, true, 0.0, 0.0);

        public static final Codec<Rivers> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", true).forGetter(Rivers::enabled),
                Codec.DOUBLE.optionalFieldOf("scale", 0.0011).forGetter(Rivers::scale),
                Codec.DOUBLE.optionalFieldOf("width", 0.02).forGetter(Rivers::width),
                Codec.DOUBLE.optionalFieldOf("depth", 26.0).forGetter(Rivers::depth),
                Codec.DOUBLE.optionalFieldOf("warp_scale", 0.0015).forGetter(Rivers::warpScale),
                Codec.DOUBLE.optionalFieldOf("warp_amount", 60.0).forGetter(Rivers::warpAmount),
                Codec.DOUBLE.optionalFieldOf("mountain_falloff", 0.6).forGetter(Rivers::mountainFalloff),
                Codec.BOOL.optionalFieldOf("water_above_sea", true).forGetter(Rivers::waterAboveSea),
                Codec.DOUBLE.optionalFieldOf("source_height", 0.0).forGetter(Rivers::sourceHeight),
                Codec.DOUBLE.optionalFieldOf("source_fade", 0.0).forGetter(Rivers::sourceFade)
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
            int snowDepth,
            double snowDepthScale,
            Blocks blocks) {

        public static final Surface DEFAULT = new Surface(
                true, 1, 4, 0.15, 620, 6, 1, 0.0, Blocks.DEFAULT);

        public static final Codec<Surface> CODEC = RecordCodecBuilder.create(instance -> instance.group(
                Codec.BOOL.optionalFieldOf("enabled", true).forGetter(Surface::enabled),
                Codec.intRange(1, 16).optionalFieldOf("top_depth", 1).forGetter(Surface::topDepth),
                Codec.intRange(0, 16).optionalFieldOf("filler_depth", 4).forGetter(Surface::fillerDepth),
                Codec.DOUBLE.optionalFieldOf("snow_temperature", 0.15).forGetter(Surface::snowTemperature),
                Codec.INT.optionalFieldOf("snow_line", 620).forGetter(Surface::snowLine),
                Codec.INT.optionalFieldOf("slope_stone", 6).forGetter(Surface::slopeStone),
                Codec.intRange(1, 32).optionalFieldOf("snow_depth", 1).forGetter(Surface::snowDepth),
                Codec.DOUBLE.optionalFieldOf("snow_depth_scale", 0.0)
                        .forGetter(Surface::snowDepthScale),
                Blocks.CODEC.optionalFieldOf("blocks", Blocks.DEFAULT).forGetter(Surface::blocks)
        ).apply(instance, Surface::new));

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
