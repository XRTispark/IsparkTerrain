package com.isspark.terrain.client.config;

import net.minecraft.client.gui.components.AbstractSliderButton;
import net.minecraft.network.chat.Component;

import java.util.Locale;
import java.util.function.DoubleConsumer;

/** Slider that snaps to a step and prints the snapped value next to its label. */
public class ConfigSlider extends AbstractSliderButton {
    private final String label;
    private final double min;
    private final double max;
    private final double step;
    private final boolean integer;
    private final DoubleConsumer listener;

    public ConfigSlider(int x, int y, int width, int height, String label,
                        double min, double max, double step, boolean integer,
                        double initial, DoubleConsumer listener) {
        super(x, y, width, height, Component.empty(), toRatio(initial, min, max));
        this.label = label;
        this.min = min;
        this.max = max;
        this.step = step;
        this.integer = integer;
        this.listener = listener;
        updateMessage();
    }

    public double currentValue() {
        double raw = min + (max - min) * this.value;
        if (step > 0.0) {
            raw = Math.round(raw / step) * step;
        }
        return Math.max(min, Math.min(max, raw));
    }

    @Override
    protected void updateMessage() {
        setMessage(Component.literal(label + ": " + format(currentValue())));
    }

    @Override
    protected void applyValue() {
        listener.accept(currentValue());
        updateMessage();
    }

    private String format(double value) {
        if (integer) {
            return Long.toString(Math.round(value));
        }
        return String.format(Locale.ROOT, "%." + decimals() + "f", value);
    }

    private int decimals() {
        if (step >= 1.0) {
            return 0;
        }
        String text = Double.toString(step);
        int dot = text.indexOf('.');
        return dot < 0 ? 0 : Math.min(6, text.length() - dot - 1);
    }

    private static double toRatio(double value, double min, double max) {
        if (max <= min) {
            return 0.0;
        }
        return Math.max(0.0, Math.min(1.0, (value - min) / (max - min)));
    }
}
