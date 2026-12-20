package com.isspark.terrain.client.capture;

import com.google.gson.Gson;

import java.io.IOException;
import java.io.Reader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/** Parsed {@code promo/shots.json}. Field names mirror the JSON verbatim. */
public final class ShotList {
    public Map<String, Pass> passes;
    public Defaults defaults;
    public List<Shot> shots;
    public List<Still> stills;

    public static ShotList load(Path file) throws IOException {
        try (Reader reader = Files.newBufferedReader(file)) {
            ShotList list = new Gson().fromJson(reader, ShotList.class);
            if (list == null) {
                throw new IOException("empty shot list: " + file);
            }
            if (list.defaults == null) {
                list.defaults = new Defaults();
            }
            return list;
        }
    }

    public Pass pass(String name) {
        if (passes == null) {
            return new Pass();
        }
        Pass pass = passes.get(name);
        return pass == null ? new Pass() : pass;
    }

    public static final class Pass {
        public int width = 1920;
        public int height = 1080;
        public int fps = 60;
        /** Vertical field of view; portrait passes use a wider one to keep the subject size. */
        public float fov = 70.0F;
    }

    public static final class Defaults {
        public float fov = 70.0F;
        public int time = 6000;
        public String weather = "clear";
        public int warmupFrames = 60;
    }

    public static final class Keyframe {
        public double t;
        public double[] pos;
        public float yaw;
        public float pitch;
    }

    public static final class Shot {
        public String id;
        /** {@code clip} (default) or {@code gui}. */
        public String type = "clip";
        public double duration;
        public Integer time;
        public String weather;
        public Float fov;
        public float fovOffset;
        public List<Keyframe> keyframes;
        public Double stillAt;
    }

    public static final class Still {
        public String id;
        public double[] pos;
        public float yaw;
        public float pitch;
        public Float fov;
        public Integer time;
        public String weather;
        /** Take the shot with the mod's config screen open instead of a world view. */
        public boolean gui;
    }
}
