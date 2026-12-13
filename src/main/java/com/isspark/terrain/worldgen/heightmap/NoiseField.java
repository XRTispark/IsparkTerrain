package com.isspark.terrain.worldgen.heightmap;

/**
 * Small, self-contained gradient noise so the terrain does not depend on
 * Minecraft's noise registry. Every instance is a pure function of its seed:
 * two clients that know the world seed and the settings compute the same
 * column, in any order and on any thread.
 */
final class NoiseField {

    private final int[] perm = new int[512];

    NoiseField(long seed) {
        int[] p = new int[256];
        for (int i = 0; i < 256; i++) {
            p[i] = i;
        }
        long state = seed;
        for (int i = 255; i > 0; i--) {
            state = mix(state);
            int j = (int) Math.floorMod(state >>> 11, i + 1);
            int tmp = p[i];
            p[i] = p[j];
            p[j] = tmp;
        }
        for (int i = 0; i < 512; i++) {
            perm[i] = p[i & 255];
        }
    }

    private static long mix(long value) {
        long z = value + 0x9E3779B97F4A7C15L;
        z = (z ^ (z >>> 30)) * 0xBF58476D1CE4E5B9L;
        z = (z ^ (z >>> 27)) * 0x94D049BB133111EBL;
        return z ^ (z >>> 31);
    }

    /** 2D gradient noise in roughly [-1, 1]. */
    double noise2(double x, double z) {
        int xi = fastFloor(x);
        int zi = fastFloor(z);
        double xf = x - xi;
        double zf = z - zi;
        int x0 = xi & 255;
        int z0 = zi & 255;
        double u = fade(xf);
        double v = fade(zf);

        int a = perm[x0] + z0;
        int b = perm[x0 + 1] + z0;
        double n00 = grad2(perm[a], xf, zf);
        double n10 = grad2(perm[b], xf - 1.0, zf);
        double n01 = grad2(perm[a + 1], xf, zf - 1.0);
        double n11 = grad2(perm[b + 1], xf - 1.0, zf - 1.0);
        return lerp(v, lerp(u, n00, n10), lerp(u, n01, n11));
    }

    /** 3D gradient noise in roughly [-1, 1]. */
    double noise3(double x, double y, double z) {
        int xi = fastFloor(x);
        int yi = fastFloor(y);
        int zi = fastFloor(z);
        double xf = x - xi;
        double yf = y - yi;
        double zf = z - zi;
        int x0 = xi & 255;
        int y0 = yi & 255;
        int z0 = zi & 255;
        double u = fade(xf);
        double v = fade(yf);
        double w = fade(zf);

        int a = perm[x0] + y0;
        int aa = perm[a] + z0;
        int ab = perm[a + 1] + z0;
        int b = perm[x0 + 1] + y0;
        int ba = perm[b] + z0;
        int bb = perm[b + 1] + z0;

        double x1 = lerp(w, grad3(perm[aa], xf, yf, zf), grad3(perm[ba], xf - 1.0, yf, zf));
        double x2 = lerp(w, grad3(perm[ab], xf, yf - 1.0, zf), grad3(perm[bb], xf - 1.0, yf - 1.0, zf));
        double x3 = lerp(w, grad3(perm[aa + 1], xf, yf, zf - 1.0),
                grad3(perm[ba + 1], xf - 1.0, yf, zf - 1.0));
        double x4 = lerp(w, grad3(perm[ab + 1], xf, yf - 1.0, zf - 1.0),
                grad3(perm[bb + 1], xf - 1.0, yf - 1.0, zf - 1.0));
        return lerp(v, lerp(u, x1, x2), lerp(u, x3, x4));
    }

    /** Fractal sum of {@link #noise2}, normalised back to [-1, 1]. */
    double fbm2(double x, double z, int octaves, double persistence, double lacunarity) {
        double sum = 0.0;
        double amplitude = 1.0;
        double norm = 0.0;
        for (int i = 0; i < octaves; i++) {
            sum += noise2(x, z) * amplitude;
            norm += amplitude;
            amplitude *= persistence;
            x *= lacunarity;
            z *= lacunarity;
        }
        return norm == 0.0 ? 0.0 : sum / norm;
    }

    /** Ridged fractal noise in [0, 1]; sharp crests, useful for mountains. */
    double ridged2(double x, double z, int octaves, double persistence, double lacunarity) {
        double sum = 0.0;
        double amplitude = 1.0;
        double norm = 0.0;
        for (int i = 0; i < octaves; i++) {
            double n = 1.0 - Math.abs(noise2(x, z));
            sum += n * n * amplitude;
            norm += amplitude;
            amplitude *= persistence;
            x *= lacunarity;
            z *= lacunarity;
        }
        return norm == 0.0 ? 0.0 : sum / norm;
    }

    double fbm3(double x, double y, double z, int octaves, double persistence, double lacunarity) {
        double sum = 0.0;
        double amplitude = 1.0;
        double norm = 0.0;
        for (int i = 0; i < octaves; i++) {
            sum += noise3(x, y, z) * amplitude;
            norm += amplitude;
            amplitude *= persistence;
            x *= lacunarity;
            y *= lacunarity;
            z *= lacunarity;
        }
        return norm == 0.0 ? 0.0 : sum / norm;
    }

    private static int fastFloor(double value) {
        int i = (int) value;
        return value < i ? i - 1 : i;
    }

    private static double fade(double t) {
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0);
    }

    private static double lerp(double t, double a, double b) {
        return a + t * (b - a);
    }

    private static double grad2(int hash, double x, double y) {
        return switch (hash & 7) {
            case 0 -> x + y;
            case 1 -> -x + y;
            case 2 -> x - y;
            case 3 -> -x - y;
            case 4 -> x;
            case 5 -> -x;
            case 6 -> y;
            default -> -y;
        };
    }

    private static double grad3(int hash, double x, double y, double z) {
        return switch (hash & 15) {
            case 0 -> x + y;
            case 1 -> -x + y;
            case 2 -> x - y;
            case 3 -> -x - y;
            case 4 -> x + z;
            case 5 -> -x + z;
            case 6 -> x - z;
            case 7 -> -x - z;
            case 8 -> y + z;
            case 9 -> -y + z;
            case 10 -> y - z;
            case 11 -> -y - z;
            case 12 -> x + y;
            case 13 -> -x + y;
            case 14 -> y + z;
            default -> -y - z;
        };
    }
}
