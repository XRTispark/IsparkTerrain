package com.isspark.terrain.client.capture;

import com.isspark.terrain.IsparkTerrain;
import com.isspark.terrain.client.config.IsparkTerrainConfigScreen;
import com.mojang.blaze3d.pipeline.RenderTarget;
import net.minecraft.client.Minecraft;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.level.chunk.status.ChunkStatus;
import org.lwjgl.glfw.GLFW;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.time.Instant;
import java.util.List;

/**
 * Drives the shot list: teleports the spectator player, overrides the camera
 * pose, and feeds frames to ffmpeg.
 *
 * <p>Time is virtual: every captured frame advances the shot clock by 1/60 s,
 * so output is always 60 fps and each frame has a distinct pose even when the
 * real frame rate dips.
 */
public final class CaptureDirector {
    private static CaptureDirector instance;

    private final Minecraft minecraft = Minecraft.getInstance();
    private ShotList list;
    private ShotList.Pass pass;
    private boolean stillMode;
    private Path outRoot;
    private Path logPath;
    private Path doneFlag;

    private boolean started;
    private boolean worldReady;
    private boolean initDone;
    private boolean readyLogged;
    private Path readyFlag;
    private int index;
    private int frameInTake;
    private boolean takeOpen;
    private FrameSink sink;
    private List<ShotList.Keyframe> frames;
    private double duration;
    private double stillAt = -1;
    private boolean guiTake;
    private boolean stageReady;
    private int readyStreak;
    private int warmupLeft;
    private int pushed;
    private int gateWait;
    private String missingInfo = "";

    private CaptureDirector() {
    }

    public static CaptureDirector get() {
        if (instance == null) {
            instance = new CaptureDirector();
        }
        return instance;
    }

    public static void onFrame() {
        if (instance != null) {
            instance.frame();
        }
    }

    public void start() {
        try {
            list = ShotList.load(CaptureConfig.shotsPath());
        } catch (IOException e) {
            IsparkTerrain.LOGGER.error("promo capture: cannot read shot list {}", CaptureConfig.shotsPath(), e);
            return;
        }
        pass = list.pass(CaptureConfig.pass());
        stillMode = CaptureConfig.pass().startsWith("still");
        outRoot = CaptureConfig.outRoot();
        logPath = outRoot.resolve("capture/shots.log");
        doneFlag = outRoot.resolve("capture/done.flag");
        readyFlag = minecraft.gameDirectory.toPath().resolve("promo-ready.flag");
        try {
            Files.createDirectories(logPath.getParent());
            Files.deleteIfExists(doneFlag);
        } catch (IOException e) {
            IsparkTerrain.LOGGER.error("promo capture: cannot prepare output dir", e);
            return;
        }
        log(String.format("PASS %s %dx%d@%d shader=%s", CaptureConfig.pass(), pass.width, pass.height, pass.fps,
                CaptureConfig.vanilla() ? "vanilla" : "iris"));
        started = true;
    }

    private void frame() {
        if (!started) {
            return;
        }
        try {
            tick();
        } catch (Exception e) {
            IsparkTerrain.LOGGER.error("promo capture failed", e);
            finish();
        }
    }

    private void tick() throws IOException {
        if (minecraft.level == null || minecraft.player == null) {
            return;
        }
        if (!worldReady) {
            if (!CaptureConfig.world().isBlank()) {
                worldReady = true;
                initWorld();
            } else if (!Files.exists(readyFlag)) {
                // run-pass.ps1 grants the random dev username operator rights over RCON
                // and only then drops this flag, otherwise every command below is rejected.
                if (!readyLogged) {
                    readyLogged = true;
                    log("WAIT for " + readyFlag.getFileName());
                }
                return;
            } else {
                worldReady = true;
                initWorld();
            }
        }
        if (!initDone) {
            return;
        }
        int total = stillMode ? size(list.stills) : size(list.shots);
        if (index >= total) {
            finish();
            return;
        }
        if (!takeOpen) {
            beginTake();
            return;
        }
        frameInTake++;
        if (stillMode) {
            ShotList.Still still = list.stills.get(index);
            if (still.gui) {
                if (frameInTake == 3) {
                    grabStill();
                    endTake();
                }
                return;
            }
            if (!gateReady(still.pos[0], still.pos[2])) {
                return;
            }
            if (warmupLeft > 0) {
                warmupLeft--;
                return;
            }
            grabStill();
            endTake();
            return;
        }
        runClipFrame();
    }

    private void initWorld() {
        // The auto-connect leaves the title screen in place even though the level
        // is loaded; while it stays open the game renders the menu, not the world.
        minecraft.setScreen(null);
        minecraft.options.hideGui = true;
        minecraft.options.bobView().set(false);
        minecraft.options.pauseOnLostFocus = false;
        // options.txt is rewritten on exit and the game clamps the render distance
        // on load (it dropped 24 back to 12), so force the capture settings here.
        minecraft.options.renderDistance().set(CaptureConfig.renderDistance());
        minecraft.options.setServerRenderDistance(CaptureConfig.renderDistance());
        minecraft.options.cloudStatus().set(net.minecraft.client.CloudStatus.OFF);
        setWindow(pass.width, pass.height);
        log(String.format("WINDOW requested=%dx%d framebuffer=%s headless=%s local=%s renderDistance=%d effective=%d",
                pass.width, pass.height, framebufferSize(), CaptureConfig.headless(),
                !CaptureConfig.world().isBlank(),
                minecraft.options.renderDistance().get(), minecraft.options.getEffectiveRenderDistance()));
        send("gamemode spectator");
        send("gamerule doDaylightCycle false");
        send("gamerule doWeatherCycle false");
        send("gamerule doMobSpawning false");
        send("gamerule randomTickSpeed 0");
        send("gamerule doFireTick false");
        initDone = true;
    }

    private void beginTake() {
        frameInTake = 0;
        takeOpen = true;
        guiTake = false;
        stageReady = false;
        readyStreak = 0;
        gateWait = 0;
        warmupLeft = list.defaults.warmupFrames;
        pushed = 0;
        CapturePose.clear();
        if (stillMode) {
            ShotList.Still still = list.stills.get(index);
            applyStill(still);
            return;
        }
        ShotList.Shot shot = list.shots.get(index);
        frames = shot.keyframes;
        duration = shot.duration;
        stillAt = shot.stillAt == null ? -1 : shot.stillAt;
        guiTake = "gui".equals(shot.type);
        if (guiTake) {
            minecraft.setScreen(new IsparkTerrainConfigScreen(null));
            log("START " + shot.id + " gui");
            return;
        }
        CameraRig.Pose pose = CameraRig.poseAt(frames, 0);
        applyPose(pose);
        applyScene(shot.time, shot.weather);
        applyFov(pass.fov);
        teleport(pose);
        log("START " + shot.id + " " + Instant.now());
        log("STATE level=" + (minecraft.level != null)
                + " screen=" + (minecraft.screen == null ? "none" : minecraft.screen.getClass().getSimpleName())
                + " noRender=" + minecraft.noRender
                + " active=" + minecraft.isWindowActive()
                + " camera=" + String.format("%.1f/%.1f/%.1f", CapturePose.x, CapturePose.y, CapturePose.z));
    }

    private void runClipFrame() throws IOException {
        ShotList.Shot shot = list.shots.get(index);
        // The virtual clock only advances on captured frames, so the take is
        // exactly duration * 60 frames no matter how long chunk loading took.
        double t = pushed / 60.0;
        CameraRig.Pose pose = CameraRig.poseAt(frames, Math.min(t, duration));
        applyPose(pose);
        if (guiTake) {
            if (t >= duration) {
                endTake();
            }
            return;
        }
        // Chunks are generated on demand, so the first frames of a teleported
        // shot would only show fog. Wait until the terrain around the camera is
        // actually there before the first frame goes into the encoder.
        if (!gateReady(pose.x, pose.z)) {
            return;
        }
        if (warmupLeft > 0) {
            warmupLeft--;
            return;
        }
        if (sink == null) {
            Path out = outRoot.resolve("clips").resolve(CaptureConfig.pass()).resolve(shot.id + ".mp4");
            RenderTarget target = minecraft.getMainRenderTarget();
            sink = FrameSink.open(out, target.frameBufferId, target.width, target.height);
            log("FILE " + shot.id + " " + out + " " + target.width + "x" + target.height);
        }
        sink.push();
        pushed++;
        if (stillAt > 0 && Math.abs(t - stillAt) < (1.0 / 60.0)) {
            grabStillFor(shot.id);
        }
        if (pushed >= Math.round(duration * 60)) {
            endTake();
        }
    }

    /** True once the chunks around the camera and along its view stay loaded. */
    private boolean gateReady(double x, double z) {
        if (stageReady) {
            return true;
        }
        gateWait++;
        if (!terrainReady(x, z)) {
            readyStreak = 0;
            if (gateWait % 120 == 0) {
                log("WAIT terrain chunks=" + loadedChunks()
                        + " missing=" + missingInfo
                        + " " + chunkBounds()
                        + " viewDist=" + serverViewDistance()
                        + " srvPos=" + serverPlayerPos()
                        + " window=" + (2 * CaptureConfig.chunkWaitRadius() + 1) + "x"
                        + (2 * CaptureConfig.chunkWaitRadius() + 1));
            }
            if (gateWait > 7200) {
                // Never stall the whole pass forever on one stubborn chunk.
                log("GATE-TIMEOUT chunks=" + loadedChunks());
                stageReady = true;
                return true;
            }
            return false;
        }
        if (++readyStreak < 3) {
            return false;
        }
        stageReady = true;
        log("READY chunks=" + loadedChunks() + " waited=" + gateWait);
        return true;
    }

    /**
     * Chunks stream in from the server over a second or two after a teleport:
     * the camera's own 13x13 window can be complete while the ridge it is
     * aiming at two hundred blocks away is still only fog.  So the whole
     * camera-to-subject corridor has to be there before a take starts.
     */
    private boolean terrainReady(double x, double z) {
        if (minecraft.level == null) {
            return false;
        }
        int radius = CaptureConfig.chunkWaitRadius();
        if (!squareLoaded(x, z, radius, "cam")) {
            return false;
        }
        double yaw = Math.toRadians(CapturePose.yaw);
        double pitch = Math.toRadians(CapturePose.pitch);
        double span = CaptureConfig.viewSpan();
        double dirX = -Math.sin(yaw) * Math.cos(pitch);
        double dirZ = Math.cos(yaw) * Math.cos(pitch);
        for (double d = 48.0; d <= span; d += 48.0) {
            // A 5x5 chunk window along the corridor stays well inside the 20
            // chunk view distance the server actually sends chunks for.
            if (!squareLoaded(x + dirX * d, z + dirZ * d, 2, "ray@" + (int) d)) {
                return false;
            }
        }
        return true;
    }

    private boolean squareLoaded(double x, double z, int radius, String label) {
        int centerX = (int) Math.floor(x) >> 4;
        int centerZ = (int) Math.floor(z) >> 4;
        for (int dx = -radius; dx <= radius; dx++) {
            for (int dz = -radius; dz <= radius; dz++) {
                int cx = centerX + dx;
                int cz = centerZ + dz;
                if (minecraft.level.getChunkSource().getChunk(cx, cz, ChunkStatus.FULL, false) == null) {
                    net.minecraft.world.level.chunk.ChunkAccess probe =
                            minecraft.level.getChunkSource().getChunk(cx, cz, ChunkStatus.EMPTY, false);
                    missingInfo = label + "(" + cx + "," + cz + ")"
                            + (probe == null ? " absent" : " present:" + probe.getPersistedStatus());
                    return false;
                }
            }
        }
        return true;
    }

    private int loadedChunks() {
        return minecraft.level == null ? 0 : minecraft.level.getChunkSource().getLoadedChunksCount();
    }

    /** Loaded-chunk footprint around the player chunk, for gate diagnostics. */
    private String chunkBounds() {
        if (minecraft.player == null) {
            return "bbox=none";
        }
        int px = minecraft.player.chunkPosition().x;
        int pz = minecraft.player.chunkPosition().z;
        int minX = Integer.MAX_VALUE;
        int maxX = Integer.MIN_VALUE;
        int minZ = Integer.MAX_VALUE;
        int maxZ = Integer.MIN_VALUE;
        int n = 0;
        for (int dx = -26; dx <= 26; dx++) {
            for (int dz = -26; dz <= 26; dz++) {
                if (minecraft.level.getChunkSource().getChunk(px + dx, pz + dz, ChunkStatus.FULL, false) != null) {
                    n++;
                    minX = Math.min(minX, px + dx);
                    maxX = Math.max(maxX, px + dx);
                    minZ = Math.min(minZ, pz + dz);
                    maxZ = Math.max(maxZ, pz + dz);
                }
            }
        }
        return "bbox=" + (n == 0 ? "empty" : minX + ".." + maxX + "/" + minZ + ".." + maxZ + " n=" + n)
                + " pchunk=" + px + "," + pz;
    }

    private String serverPlayerPos() {
        net.minecraft.server.MinecraftServer server = minecraft.getSingleplayerServer();
        if (server == null || server.getPlayerList().getPlayers().isEmpty()) {
            return "?";
        }
        net.minecraft.server.level.ServerPlayer sp = server.getPlayerList().getPlayers().get(0);
        return String.format("%.0f/%.0f/%.0f", sp.getX(), sp.getY(), sp.getZ());
    }

    private String serverViewDistance() {
        net.minecraft.server.MinecraftServer server = minecraft.getSingleplayerServer();
        if (server == null) {
            return "?";
        }
        return server.getPlayerList().getViewDistance() + "/sim" + server.getPlayerList().getSimulationDistance();
    }

    private void endTake() {
        String id = stillMode ? list.stills.get(index).id : list.shots.get(index).id;
        if (sink != null) {
            sink.close();
            sink = null;
        }
        if (guiTake) {
            minecraft.setScreen(null);
        }
        log("END " + id + " frames=" + (stillMode ? frameInTake : pushed));
        takeOpen = false;
        index++;
        CapturePose.clear();
    }

    private void applyStill(ShotList.Still still) {
        guiTake = still.gui;
        applyScene(still.time, still.weather);
        applyFov(pass.fov);
        if (still.gui) {
            minecraft.setScreen(new IsparkTerrainConfigScreen(null));
            log("START " + still.id + " gui");
            return;
        }
        CameraRig.Pose pose = new CameraRig.Pose(still.pos[0], still.pos[1], still.pos[2], still.yaw, still.pitch);
        applyPose(pose);
        teleport(pose);
        log("START " + still.id + " " + Instant.now());
    }

    private void grabStill() throws IOException {
        String id = stillMode ? list.stills.get(index).id : list.shots.get(index).id;
        grabStillFor(id);
        if (guiTake) {
            minecraft.setScreen(null);
        }
    }

    private void grabStillFor(String id) throws IOException {
        RenderTarget target = minecraft.getMainRenderTarget();
        Path out = outRoot.resolve("stills").resolve(CaptureConfig.pass()).resolve(id + ".png");
        FrameSink.writePng(target.frameBufferId, target.width, target.height, out);
        log("STILL " + id + " " + out + " " + target.width + "x" + target.height);
    }

    private void applyPose(CameraRig.Pose pose) {
        CapturePose.set(pose.x, pose.y, pose.z, pose.yaw, pose.pitch);
    }

    private void applyScene(Integer time, String weather) {
        if (time != null) {
            send("time set " + time);
        }
        send("weather " + (weather == null ? list.defaults.weather : weather));
    }

    private void applyFov(float fov) {
        minecraft.options.fov().set(Math.round(fov));
    }

    private void teleport(CameraRig.Pose pose) {
        send(String.format("tp @s %.2f %.2f %.2f", pose.x, pose.y, pose.z));
        LocalPlayer player = minecraft.player;
        if (player != null) {
            player.setPos(pose.x, pose.y, pose.z);
            player.setDeltaMovement(0, 0, 0);
        }
    }

    private void send(String command) {
        // In a singleplayer save the integrated server runs in this process, so
        // commands go straight to its command dispatcher with full permission and
        // never depend on op state or allowCommands in level.dat.
        net.minecraft.server.MinecraftServer server = minecraft.getSingleplayerServer();
        if (server != null && server.isRunning() && !server.getPlayerList().getPlayers().isEmpty()) {
            net.minecraft.server.level.ServerPlayer local = server.getPlayerList().getPlayers().get(0);
            server.execute(() -> {
                net.minecraft.commands.CommandSourceStack source = server.createCommandSourceStack()
                        .withEntity(local)
                        .withPosition(local.position())
                        .withRotation(local.getRotationVector())
                        .withPermission(4);
                server.getCommands().performPrefixedCommand(source, command);
            });
            return;
        }
        LocalPlayer player = minecraft.player;
        if (player == null || player.connection == null) {
            return;
        }
        try {
            player.connection.sendCommand(command);
        } catch (Exception e) {
            IsparkTerrain.LOGGER.warn("promo capture: command failed: {}", command, e);
        }
    }

    private void setWindow(int width, int height) {
        long handle = minecraft.getWindow().getWindow();
        if (CaptureConfig.headless()) {
            // Headless: the window still owns the GL context and the framebuffer,
            // it is just not mapped to the desktop, so nothing can cover it and no
            // window manager can clamp the size. Frames are read from the render
            // target, never from the swap chain.
            GLFW.glfwHideWindow(handle);
        } else {
            GLFW.glfwShowWindow(handle);
            GLFW.glfwRestoreWindow(handle);
        }
        GLFW.glfwSetWindowSize(handle, width, height);
        GLFW.glfwSetWindowPos(handle, 0, 0);
        if (!CaptureConfig.headless()) {
            GLFW.glfwFocusWindow(handle);
        }
    }

    private String framebufferSize() {
        long handle = minecraft.getWindow().getWindow();
        int[] width = new int[1];
        int[] height = new int[1];
        GLFW.glfwGetFramebufferSize(handle, width, height);
        return width[0] + "x" + height[0];
    }

    private void finish() {
        if (!started) {
            return;
        }
        started = false;
        CapturePose.clear();
        if (sink != null) {
            sink.close();
            sink = null;
        }
        log("DONE");
        try {
            Files.writeString(doneFlag, "done\n");
        } catch (IOException e) {
            IsparkTerrain.LOGGER.error("promo capture: cannot write done flag", e);
        }
        IsparkTerrain.LOGGER.info("promo capture finished; output under {}", outRoot.toAbsolutePath());
    }

    private void log(String line) {
        IsparkTerrain.LOGGER.info("[promo] {}", line);
        try {
            Files.writeString(logPath, line + System.lineSeparator(),
                    StandardOpenOption.CREATE, StandardOpenOption.APPEND);
        } catch (IOException ignored) {
            // logging must never abort a take
        }
    }

    private static int size(List<?> values) {
        return values == null ? 0 : values.size();
    }
}
