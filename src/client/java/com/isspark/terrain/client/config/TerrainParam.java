package com.isspark.terrain.client.config;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/**
 * One editable terrain value: a dotted path into {@code generator.settings}.
 *
 * <p>Ranges mirror {@code HeightmapSettings}' codec bounds where they exist; the container
 * size ({@code min_y} / {@code height}) is deliberately absent because structures, the cloud
 * guard and the surface passes are anchored to it.
 */
public record TerrainParam(String group, String path, double min, double max, double step, Kind kind) {

    public enum Kind {
        DOUBLE,
        INT,
        BOOL
    }

    public static final String RUNTIME = "Runtime";
    public static final String WORLD = "World";
    public static final String CONTINENTS = "Continents";
    public static final String LANDFORM = "Landform";
    public static final String RIVERS = "Rivers";
    public static final String CAVES = "Caves";
    public static final String SURFACE = "Surface";
    public static final String DEEP_DARK = "Deep Dark";

    public static final List<String> GROUPS = List.of(
            RUNTIME, WORLD, CONTINENTS, LANDFORM, RIVERS, CAVES, SURFACE, DEEP_DARK);

    public static final List<TerrainParam> ALL = build();

    public static List<TerrainParam> forGroup(String group) {
        List<TerrainParam> result = new ArrayList<>();
        for (TerrainParam param : ALL) {
            if (param.group.equals(group)) {
                result.add(param);
            }
        }
        return result;
    }

    /** {@code land_height} -> {@code Land Height}. */
    public String label() {
        String key = path.substring(path.lastIndexOf('.') + 1);
        String[] parts = key.split("_");
        StringBuilder text = new StringBuilder();
        for (String part : parts) {
            if (text.length() > 0) {
                text.append(' ');
            }
            if (!part.isEmpty()) {
                text.append(Character.toUpperCase(part.charAt(0)))
                        .append(part.substring(1).toLowerCase(Locale.ROOT));
            }
        }
        return text.toString();
    }

    private static List<TerrainParam> build() {
        List<TerrainParam> list = new ArrayList<>();
        // Player-facing anchor values.
        list.add(d(WORLD, "sea_level", -256, 1400, 1));
        list.add(d(WORLD, "lava_level", -512, 512, 1));
        list.add(d(WORLD, "bedrock_thickness", 0, 16, 1));
        list.add(d(WORLD, "deepslate_y", -256, 512, 1));
        // Continentalness.
        list.add(d(CONTINENTS, "continents.scale", 0.00005, 0.01, 0.00005));
        list.add(d(CONTINENTS, "continents.octaves", 1, 12, 1));
        list.add(d(CONTINENTS, "continents.persistence", 0.1, 1.0, 0.05));
        list.add(d(CONTINENTS, "continents.lacunarity", 1.0, 4.0, 0.1));
        list.add(d(CONTINENTS, "continents.shore", -1.0, 1.0, 0.01));
        list.add(d(CONTINENTS, "continents.coast_width", 0.0, 0.5, 0.01));
        list.add(d(CONTINENTS, "continents.ocean_floor", -512, 0, 4));
        list.add(d(CONTINENTS, "continents.land_height", -100, 800, 10));
        list.add(d(CONTINENTS, "continents.hill_scale", 0.0001, 0.02, 0.0001));
        list.add(d(CONTINENTS, "continents.hill_amplitude", 0, 400, 10));
        // Landform.
        list.add(d(LANDFORM, "landform.scale", 0.0001, 0.01, 0.0001));
        list.add(d(LANDFORM, "landform.octaves", 1, 12, 1));
        list.add(d(LANDFORM, "landform.persistence", 0.1, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.ridge_sharpness", 0.2, 3.0, 0.1));
        list.add(d(LANDFORM, "landform.amplitude", 0, 4000, 50));
        list.add(d(LANDFORM, "landform.mountain_start", -1.0, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.mountain_full", -1.0, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.erosion_scale", 0.0001, 0.01, 0.0001));
        // Coastal profile and inland mountain buffer.
        list.add(b(LANDFORM, "landform.coast.enabled"));
        list.add(d(LANDFORM, "landform.coast.shelf_width", 0.0, 1.0, 0.01));
        list.add(d(LANDFORM, "landform.coast.terrace", -50, 200, 0.5));
        list.add(d(LANDFORM, "landform.coast.inland_width", 0.0, 0.5, 0.01));
        list.add(d(LANDFORM, "landform.coast.hill_ramp", 0.0, 0.5, 0.01));
        list.add(d(LANDFORM, "landform.coast.mountain_margin", 0.0, 1.0, 0.05));
        // Local relief smoothing and spike limit.
        list.add(b(LANDFORM, "landform.relief.enabled"));
        list.add(d(LANDFORM, "landform.relief.radius", 1, 16, 1));
        list.add(d(LANDFORM, "landform.relief.smooth", 0.0, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.relief.max_slope", 0.0, 16.0, 0.5));
        // Realistic multi-horn mountains, cirques and U-shaped valleys.
        list.add(b(LANDFORM, "landform.peaks.enabled"));
        list.add(d(LANDFORM, "landform.peaks.range_scale", 0.0001, 0.01, 0.0001));
        list.add(d(LANDFORM, "landform.peaks.range_start", -1.0, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.peaks.range_full", -1.0, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.peaks.warp_scale", 0.0001, 0.01, 0.0001));
        list.add(d(LANDFORM, "landform.peaks.warp_amount", 0, 400, 10));
        list.add(d(LANDFORM, "landform.peaks.peak_scale", 0.0005, 0.02, 0.0005));
        list.add(d(LANDFORM, "landform.peaks.peaks", 1, 5, 1));
        list.add(d(LANDFORM, "landform.peaks.peak_sharpness", 0.5, 3.0, 0.05));
        list.add(d(LANDFORM, "landform.peaks.peak_base", 0.0, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.peaks.cirque_scale", 0.0001, 0.01, 0.0001));
        list.add(d(LANDFORM, "landform.peaks.cirque_threshold", -0.5, 1.0, 0.05));
        list.add(d(LANDFORM, "landform.peaks.cirque_depth", 0, 400, 10));
        list.add(d(LANDFORM, "landform.peaks.valley_scale", 0.0001, 0.01, 0.0001));
        list.add(d(LANDFORM, "landform.peaks.valley_width", 0.0, 0.5, 0.01));
        list.add(d(LANDFORM, "landform.peaks.valley_floor", -100, 400, 10));
        // Rivers.
        list.add(b(RIVERS, "rivers.enabled"));
        list.add(d(RIVERS, "rivers.scale", 0.0001, 0.01, 0.0001));
        list.add(d(RIVERS, "rivers.width", 0.0, 0.2, 0.005));
        list.add(d(RIVERS, "rivers.depth", 0, 120, 1));
        list.add(d(RIVERS, "rivers.warp_scale", 0.0001, 0.01, 0.0001));
        list.add(d(RIVERS, "rivers.warp_amount", 0, 200, 5));
        list.add(d(RIVERS, "rivers.mountain_falloff", 0.0, 1.0, 0.05));
        list.add(b(RIVERS, "rivers.water_above_sea"));
        list.add(d(RIVERS, "rivers.source_height", 0, 1536, 10));
        list.add(d(RIVERS, "rivers.source_fade", 0, 800, 10));
        // Caves.
        list.add(b(CAVES, "caves.enabled"));
        list.add(d(CAVES, "caves.cheese_scale", 0.001, 0.02, 0.0005));
        list.add(d(CAVES, "caves.cheese_threshold", 0.0, 1.0, 0.01));
        list.add(d(CAVES, "caves.spaghetti_scale", 0.001, 0.02, 0.0005));
        list.add(d(CAVES, "caves.spaghetti_threshold", 0.0, 1.0, 0.01));
        list.add(d(CAVES, "caves.surface_clearance", 0, 64, 1));
        list.add(b(CAVES, "caves.legacy_flooded"));
        list.add(b(CAVES, "caves.aquifers"));
        list.add(d(CAVES, "caves.aquifer_threshold", 0.0, 1.0, 0.01));
        // Surface.
        list.add(b(SURFACE, "surface.enabled"));
        list.add(d(SURFACE, "surface.top_depth", 1, 16, 1));
        list.add(d(SURFACE, "surface.filler_depth", 0, 16, 1));
        list.add(d(SURFACE, "surface.snow_temperature", -0.5, 0.5, 0.01));
        list.add(d(SURFACE, "surface.snow_line", 0, 1536, 10));
        list.add(d(SURFACE, "surface.slope_stone", 0, 32, 1));
        list.add(d(SURFACE, "surface.snow_depth", 1, 32, 1));
        list.add(d(SURFACE, "surface.snow_depth_scale", 0, 500, 5));
        // Deep dark.
        list.add(b(DEEP_DARK, "deep_dark.enabled"));
        list.add(d(DEEP_DARK, "deep_dark.depth", 16, 1024, 1));
        list.add(b(DEEP_DARK, "deep_dark.normalize"));
        return List.copyOf(list);
    }

    private static TerrainParam d(String group, String path, double min, double max, double step) {
        boolean integer = step >= 1.0 && Math.abs(step - Math.rint(step)) < 1.0E-9;
        return new TerrainParam(group, path, min, max, step, integer ? Kind.INT : Kind.DOUBLE);
    }

    private static TerrainParam b(String group, String path) {
        return new TerrainParam(group, path, 0.0, 1.0, 1.0, Kind.BOOL);
    }
}
