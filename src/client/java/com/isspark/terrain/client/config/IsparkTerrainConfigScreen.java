package com.isspark.terrain.client.config;

import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.isspark.terrain.config.IsparkConfig;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.util.Mth;

import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;

/**
 * Settings screen for the runtime knobs and the {@code generator.settings} terrain values.
 *
 * <p>Runtime changes take effect on the next chunk / next frame. Terrain changes are written
 * to {@code config/issparkterrain.json} and only applied when a world is created — an existing
 * world keeps the settings stored in its {@code level.dat}.
 *
 * <p>Editing happens on a local copy; {@code Done} writes it back and saves, {@code Cancel}
 * and {@code Esc} discard it.
 */
public class IsparkTerrainConfigScreen extends Screen {
    private static final int ROW_HEIGHT = 22;
    private static final int WIDGET_HEIGHT = 20;
    private static final int TAB_HEIGHT = 20;
    private static final int TAB_GAP = 2;
    private static final int TAB_COLUMNS = 4;

    private static final int[] CACHE_OPTIONS = {0, 65536, 131072, 262144, 524288};

    private final Screen parent;

    private float cloudHeight;
    private boolean cleanShells;
    private boolean markRiverBiomes;
    private boolean normalizeDeepDark;
    private int surfaceCacheEntries;
    private int deepDarkDepth;
    private JsonObject terrain;

    private String group = TerrainParam.RUNTIME;
    private double scroll;

    private final List<AbstractWidget> chrome = new ArrayList<>();
    private final List<AbstractWidget> rows = new ArrayList<>();

    private int listLeft;
    private int listTop;
    private int listRight;
    private int listBottom;

    public IsparkTerrainConfigScreen(Screen parent) {
        super(Component.literal("IsparkTerrain"));
        this.parent = parent;
        IsparkConfig config = IsparkConfig.get();
        this.cloudHeight = config.cloudHeight();
        this.cleanShells = config.cleanShells();
        this.markRiverBiomes = config.markRiverBiomes();
        this.normalizeDeepDark = config.normalizeDeepDark();
        this.surfaceCacheEntries = config.surfaceCacheEntries();
        this.deepDarkDepth = config.deepDarkDepth();
        this.terrain = config.terrainCopy();
    }

    @Override
    protected void init() {
        this.chrome.clear();
        this.rows.clear();
        this.listLeft = 8;
        this.listRight = this.width - 8;
        int tabRows = (TerrainParam.GROUPS.size() + TAB_COLUMNS - 1) / TAB_COLUMNS;
        this.listTop = 22 + TAB_HEIGHT * tabRows + TAB_GAP * (tabRows - 1) + 8;
        this.listBottom = Math.max(this.listTop + ROW_HEIGHT, this.height - 44);
        buildTabs();
        buildRows();
        buildFooter();
    }

    // ------------------------------------------------------------------
    // Layout
    // ------------------------------------------------------------------

    private void buildTabs() {
        int available = listRight - listLeft;
        int tabWidth = (available - (TAB_COLUMNS - 1) * TAB_GAP) / TAB_COLUMNS;
        List<String> groups = TerrainParam.GROUPS;
        for (int i = 0; i < groups.size(); i++) {
            String name = groups.get(i);
            int x = listLeft + (i % TAB_COLUMNS) * (tabWidth + TAB_GAP);
            int y = 22 + (i / TAB_COLUMNS) * (TAB_HEIGHT + TAB_GAP);
            Button tab = Button.builder(Component.literal(shortName(name)), button -> switchGroup(name))
                    .bounds(x, y, tabWidth, TAB_HEIGHT)
                    .build();
            tab.active = !name.equals(group);
            addChrome(tab);
        }
    }

    private void buildRows() {
        for (AbstractWidget widget : rows) {
            removeWidget(widget);
        }
        rows.clear();

        if (group.equals(TerrainParam.RUNTIME)) {
            addRow(new ConfigSlider(0, 0, 0, WIDGET_HEIGHT, "Cloud height", 0.0,
                    IsparkConfig.MAX_CLOUD_HEIGHT, 16.0, true, cloudHeight,
                    value -> cloudHeight = (float) value));
            addRow(toggle("Clean floating shells", cleanShells, value -> cleanShells = value));
            addRow(toggle("Mark river biomes", markRiverBiomes, value -> markRiverBiomes = value));
            addRow(toggle("Normalize deep_dark", normalizeDeepDark, value -> normalizeDeepDark = value));
            addRow(cacheButton());
            addRow(new ConfigSlider(0, 0, 0, WIDGET_HEIGHT, "Deep dark depth", 16.0, 1024.0, 1.0, true,
                    deepDarkDepth, value -> deepDarkDepth = (int) Math.round(value)));
        } else {
            for (TerrainParam param : TerrainParam.forGroup(group)) {
                if (param.kind() == TerrainParam.Kind.BOOL) {
                    addRow(toggle(param.label(), terrainBoolean(param.path()),
                            value -> setTerrainBoolean(param.path(), value)));
                } else {
                    boolean integer = param.kind() == TerrainParam.Kind.INT;
                    addRow(new ConfigSlider(0, 0, 0, WIDGET_HEIGHT, param.label(), param.min(),
                            param.max(), param.step(), integer, terrainNumber(param.path()),
                            value -> setTerrainNumber(param.path(), value, integer)));
                }
            }
        }
        layoutRows();
    }

    private void buildFooter() {
        int available = listRight - listLeft;
        int buttonWidth = (available - 8) / 3;
        int y = this.height - 26;
        addChrome(Button.builder(Component.literal("Done"), button -> saveAndClose())
                .bounds(listLeft, y, buttonWidth, WIDGET_HEIGHT).build());
        addChrome(Button.builder(Component.literal("Cancel"), button -> onClose())
                .bounds(listLeft + buttonWidth + 4, y, buttonWidth, WIDGET_HEIGHT).build());
        addChrome(Button.builder(Component.literal("Reset"), button -> resetAll())
                .bounds(listLeft + (buttonWidth + 4) * 2, y, buttonWidth, WIDGET_HEIGHT).build());
    }

    private void addChrome(AbstractWidget widget) {
        addRenderableWidget(widget);
        chrome.add(widget);
    }

    private void addRow(AbstractWidget widget) {
        addRenderableWidget(widget);
        rows.add(widget);
    }

    private void layoutRows() {
        int y = listTop - (int) scroll;
        int rowWidth = listRight - listLeft - 8;
        for (int i = 0; i < rows.size(); i++) {
            AbstractWidget widget = rows.get(i);
            int rowY = y + i * ROW_HEIGHT;
            widget.setX(listLeft + 4);
            widget.setY(rowY);
            widget.setWidth(rowWidth);
            widget.visible = rowY + WIDGET_HEIGHT > listTop && rowY < listBottom;
        }
    }

    // ------------------------------------------------------------------
    // Widgets
    // ------------------------------------------------------------------

    private Button toggle(String label, boolean initial, Consumer<Boolean> setter) {
        boolean[] state = {initial};
        Button button = Button.builder(toggleMessage(label, initial), widget -> {
            state[0] = !state[0];
            setter.accept(state[0]);
            widget.setMessage(toggleMessage(label, state[0]));
        }).bounds(0, 0, 0, WIDGET_HEIGHT).build();
        return button;
    }

    private Component toggleMessage(String label, boolean value) {
        return Component.literal(label + ": " + (value ? "On" : "Off"));
    }

    private Button cacheButton() {
        int[] index = {0};
        for (int i = 0; i < CACHE_OPTIONS.length; i++) {
            if (CACHE_OPTIONS[i] == surfaceCacheEntries) {
                index[0] = i;
            }
        }
        return Button.builder(cacheMessage(CACHE_OPTIONS[index[0]]), button -> {
            index[0] = (index[0] + 1) % CACHE_OPTIONS.length;
            surfaceCacheEntries = CACHE_OPTIONS[index[0]];
            button.setMessage(cacheMessage(surfaceCacheEntries));
        }).bounds(0, 0, 0, WIDGET_HEIGHT).build();
    }

    private Component cacheMessage(int entries) {
        return Component.literal("Surface cache: " + (entries <= 0 ? "Off" : Integer.toString(entries)));
    }

    private void switchGroup(String next) {
        this.group = next;
        this.scroll = 0;
        this.rebuildWidgets();
    }

    private void resetAll() {
        this.cloudHeight = IsparkConfig.DEFAULT_CLOUD_HEIGHT;
        this.cleanShells = true;
        this.markRiverBiomes = true;
        this.normalizeDeepDark = true;
        this.surfaceCacheEntries = IsparkConfig.DEFAULT_SURFACE_CACHE;
        this.deepDarkDepth = IsparkConfig.DEFAULT_DEEP_DARK_DEPTH;
        this.terrain = new JsonObject();
        this.scroll = 0;
        this.rebuildWidgets();
    }

    private void saveAndClose() {
        IsparkConfig config = IsparkConfig.get();
        config.setCloudHeight(this.cloudHeight);
        config.setCleanShells(this.cleanShells);
        config.setMarkRiverBiomes(this.markRiverBiomes);
        config.setNormalizeDeepDark(this.normalizeDeepDark);
        config.setSurfaceCacheEntries(this.surfaceCacheEntries);
        config.setDeepDarkDepth(this.deepDarkDepth);
        config.setTerrain(this.terrain);
        config.save();
        onClose();
    }

    @Override
    public void onClose() {
        if (this.minecraft != null) {
            this.minecraft.setScreen(this.parent);
        }
    }

    // ------------------------------------------------------------------
    // Render
    // ------------------------------------------------------------------

    @Override
    public void render(GuiGraphics graphics, int mouseX, int mouseY, float partialTick) {
        layoutRows();
        this.renderBackground(graphics, mouseX, mouseY, partialTick);
        graphics.drawCenteredString(this.font, this.title, this.width / 2, 8, 0xFFFFFF);
        for (AbstractWidget widget : chrome) {
            widget.render(graphics, mouseX, mouseY, partialTick);
        }
        graphics.enableScissor(listLeft, listTop, listRight, listBottom);
        for (AbstractWidget widget : rows) {
            widget.render(graphics, mouseX, mouseY, partialTick);
        }
        graphics.disableScissor();
        if (!group.equals(TerrainParam.RUNTIME)) {
            graphics.drawString(this.font,
                    "Terrain values apply to NEW worlds only (saved to config/issparkterrain.json)",
                    listLeft, listBottom + 4, 0xA0A0A0);
        }
        drawScrollbar(graphics);
    }

    private void drawScrollbar(GuiGraphics graphics) {
        int view = listBottom - listTop;
        int content = rows.size() * ROW_HEIGHT;
        if (content <= view || view <= 0) {
            return;
        }
        int barHeight = Math.max(12, view * view / content);
        int maxScroll = content - view;
        int barY = listTop + (int) ((view - barHeight) * (scroll / maxScroll));
        graphics.fill(listRight - 2, listTop, listRight, listBottom, 0x40000000);
        graphics.fill(listRight - 2, barY, listRight, barY + barHeight, 0x80FFFFFF);
    }

    @Override
    public boolean mouseScrolled(double mouseX, double mouseY, double horizontal, double vertical) {
        if (mouseY >= listTop && mouseY <= listBottom) {
            this.scroll = Mth.clamp(this.scroll - vertical * ROW_HEIGHT * 2, 0, maxScroll());
            layoutRows();
            return true;
        }
        return super.mouseScrolled(mouseX, mouseY, horizontal, vertical);
    }

    private int maxScroll() {
        return Math.max(0, rows.size() * ROW_HEIGHT - (listBottom - listTop));
    }

    // ------------------------------------------------------------------
    // Terrain JSON helpers
    // ------------------------------------------------------------------

    private double terrainNumber(String path) {
        JsonElement own = lookup(terrain, path);
        if (own != null) {
            try {
                return own.getAsDouble();
            } catch (RuntimeException ignored) {
                // fall through to the packaged value
            }
        }
        JsonElement base = lookup(IsparkConfig.baselineSettings(), path);
        try {
            return base == null ? 0.0 : base.getAsDouble();
        } catch (RuntimeException e) {
            return 0.0;
        }
    }

    private boolean terrainBoolean(String path) {
        JsonElement own = lookup(terrain, path);
        if (own != null) {
            try {
                return own.getAsBoolean();
            } catch (RuntimeException ignored) {
                // fall through to the packaged value
            }
        }
        JsonElement base = lookup(IsparkConfig.baselineSettings(), path);
        try {
            return base != null && base.getAsBoolean();
        } catch (RuntimeException e) {
            return false;
        }
    }

    private void setTerrainNumber(String path, double value, boolean integer) {
        store(terrain, path, new JsonPrimitive(integer ? (long) Math.round(value) : value));
    }

    private void setTerrainBoolean(String path, boolean value) {
        store(terrain, path, new JsonPrimitive(value));
    }

    private static JsonElement lookup(JsonObject root, String path) {
        JsonObject current = root;
        String[] parts = path.split("\\.");
        for (int i = 0; i < parts.length - 1; i++) {
            JsonElement next = current.get(parts[i]);
            if (next == null || !next.isJsonObject()) {
                return null;
            }
            current = next.getAsJsonObject();
        }
        return current.get(parts[parts.length - 1]);
    }

    private static void store(JsonObject root, String path, JsonElement value) {
        JsonObject current = root;
        String[] parts = path.split("\\.");
        for (int i = 0; i < parts.length - 1; i++) {
            JsonElement next = current.get(parts[i]);
            if (next == null || !next.isJsonObject()) {
                JsonObject created = new JsonObject();
                current.add(parts[i], created);
                current = created;
            } else {
                current = next.getAsJsonObject();
            }
        }
        current.add(parts[parts.length - 1], value);
    }

    private static String shortName(String name) {
        return switch (name) {
            case TerrainParam.CONTINENTS -> "Cont.";
            case TerrainParam.LANDFORM -> "Land";
            case TerrainParam.MOUNTAINS -> "Mtn";
            case TerrainParam.SURFACE -> "Surf.";
            case TerrainParam.LOWLANDS -> "Low";
            case TerrainParam.OCEANS -> "Ocean";
            case TerrainParam.DEEP_DARK -> "Deep";
            default -> name;
        };
    }
}
