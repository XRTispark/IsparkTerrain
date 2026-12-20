package com.isspark.terrain.client.capture;

import org.lwjgl.opengl.GL11;
import org.lwjgl.opengl.GL30;

import com.isspark.terrain.IsparkTerrain;

import javax.imageio.ImageIO;
import java.awt.image.BufferedImage;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.ByteBuffer;
import java.nio.channels.Channels;
import java.nio.channels.WritableByteChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/**
 * Reads the game's main framebuffer and either pipes raw RGBA frames into
 * ffmpeg (video) or writes a single PNG (still).
 *
 * <p>Uses {@code glReadPixels} against the main render target's framebuffer
 * (OpenGL 1.1/3.0 calls only) so it works on the 3.2 core context Minecraft
 * requests, and keeps capture independent of the window position, desktop
 * resolution and other applications: a 4K or portrait window may be larger
 * than the monitor and still produce complete frames.
 */
public final class FrameSink implements AutoCloseable {
    private final Process process;
    private final WritableByteChannel channel;
    private final ByteBuffer buffer;
    private final int framebufferId;
    private final int width;
    private final int height;
    private final String name;
    private int frames;
    private long bytes;

    private FrameSink(Process process, int framebufferId, int width, int height, String name) {
        this.process = process;
        this.channel = Channels.newChannel(process.getOutputStream());
        this.buffer = ByteBuffer.allocateDirect(width * height * 4);
        this.framebufferId = framebufferId;
        this.width = width;
        this.height = height;
        this.name = name;
    }

    public static FrameSink open(Path out, int framebufferId, int width, int height) throws IOException {
        Files.createDirectories(out.getParent());
        String encoder = CaptureConfig.encoder();
        ProcessBuilder builder;
        if ("h264_qsv".equals(encoder)) {
            builder = new ProcessBuilder(
                    ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "rawvideo", "-pixel_format", "rgba",
                    "-video_size", width + "x" + height, "-framerate", "60", "-i", "-",
                    "-vf", "vflip,format=nv12",
                    "-c:v", "h264_qsv", "-global_quality", "18", "-preset", "veryfast",
                    "-movflags", "+faststart", out.toString());
        } else {
            builder = new ProcessBuilder(
                    ffmpeg(), "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "rawvideo", "-pixel_format", "rgba",
                    "-video_size", width + "x" + height, "-framerate", "60", "-i", "-",
                    "-vf", "vflip",
                    "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                    "-pix_fmt", "yuv420p", "-movflags", "+faststart", out.toString());
        }
        builder.redirectError(ProcessBuilder.Redirect.PIPE);
        Process process = builder.start();
        String name = out.getFileName().toString();
        String label = name;
        Thread errors = new Thread(() -> {
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(process.getErrorStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    if (!line.isBlank()) {
                        IsparkTerrain.LOGGER.warn("[promo] ffmpeg {}: {}", label, line);
                    }
                }
            } catch (IOException ignored) {
                // the process exiting closes the pipe
            }
        }, "promo-ffmpeg-" + name);
        errors.setDaemon(true);
        errors.start();
        return new FrameSink(process, framebufferId, width, height, name);
    }

    private static String ffmpeg() {
        String override = System.getProperty(CaptureConfig.PROP + ".ffmpeg");
        return override == null || override.isBlank() ? "ffmpeg" : override;
    }

    public int width() {
        return width;
    }

    public int height() {
        return height;
    }

    /** Copy the frame buffer into the pixel buffer and append it to the video. */
    public void push() throws IOException {
        readPixels(buffer);
        // glReadPixels writes through the buffer and leaves position/limit alone,
        // so the buffer already spans the whole frame: no flip() here, it would
        // set the limit to the untouched position and write zero bytes.
        while (buffer.hasRemaining()) {
            bytes += channel.write(buffer);
        }
        frames++;
    }

    private void readPixels(ByteBuffer target) {
        int previous = GL11.glGetInteger(GL30.GL_READ_FRAMEBUFFER_BINDING);
        int source = CaptureConfig.readWindow() ? 0 : framebufferId;
        if (source == 0) {
            GL30.glBindFramebuffer(GL30.GL_READ_FRAMEBUFFER, 0);
            GL11.glReadBuffer(GL11.GL_BACK);
        } else {
            GL30.glBindFramebuffer(GL30.GL_READ_FRAMEBUFFER, source);
        }
        target.clear();
        GL11.glReadPixels(0, 0, width, height, GL11.GL_RGBA, GL11.GL_UNSIGNED_BYTE, target);
        GL30.glBindFramebuffer(GL30.GL_READ_FRAMEBUFFER, previous);
        target.position(0).limit(width * height * 4);
        if (frames == 0) {
            int error = GL11.glGetError();
            int sample = target.get(((height / 2) * width + width / 2) * 4) & 0xFF;
            IsparkTerrain.LOGGER.info("[promo] first frame source={} targetFbo={} error=0x{} centerRed={}",
                    source, framebufferId, Integer.toHexString(error), sample);
        }
    }

    /** Copy the frame buffer into a PNG (one-off, used for stills). */
    public static void writePng(int framebufferId, int width, int height, Path out) throws IOException {
        ByteBuffer pixels = ByteBuffer.allocateDirect(width * height * 4);
        int previous = GL11.glGetInteger(GL30.GL_READ_FRAMEBUFFER_BINDING);
        int source = CaptureConfig.readWindow() ? 0 : framebufferId;
        if (source == 0) {
            GL30.glBindFramebuffer(GL30.GL_READ_FRAMEBUFFER, 0);
            GL11.glReadBuffer(GL11.GL_BACK);
        } else {
            GL30.glBindFramebuffer(GL30.GL_READ_FRAMEBUFFER, source);
        }
        pixels.clear();
        GL11.glReadPixels(0, 0, width, height, GL11.GL_RGBA, GL11.GL_UNSIGNED_BYTE, pixels);
        GL30.glBindFramebuffer(GL30.GL_READ_FRAMEBUFFER, previous);
        pixels.rewind();

        BufferedImage image = new BufferedImage(width, height, BufferedImage.TYPE_INT_ARGB);
        int[] row = new int[width];
        for (int y = height - 1; y >= 0; y--) {
            for (int x = 0; x < width; x++) {
                int r = pixels.get() & 0xFF;
                int g = pixels.get() & 0xFF;
                int b = pixels.get() & 0xFF;
                int a = pixels.get() & 0xFF;
                row[x] = (a << 24) | (r << 16) | (g << 8) | b;
            }
            image.setRGB(0, height - 1 - y, width, 1, row, 0, width);
        }
        Files.createDirectories(out.getParent());
        ImageIO.write(image, "png", out.toFile());
    }

    @Override
    public void close() {
        try {
            channel.close();
        } catch (IOException ignored) {
            // ffmpeg may already have exited
        }
        try {
            process.getOutputStream().close();
        } catch (IOException ignored) {
            // see above
        }
        int exit = -1;
        try {
            exit = process.waitFor();
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
        IsparkTerrain.LOGGER.info("[promo] ffmpeg {} frames={} bytes={} exit={}", name, frames, bytes, exit);
    }
}
