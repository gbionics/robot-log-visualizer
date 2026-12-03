# Copyright (C) 2026 Istituto Italiano di Tecnologia (IIT). All rights reserved.
# Copyright (C) 2026 Generative Bionics S.R.L. All rights reserved.
# Released under the terms of the BSD 3-Clause License.

"""Helpers shared by the GUI tests."""


def contrast_ratio(foreground, background):
    def luminance(color):
        channels = (color.redF(), color.greenF(), color.blueF())
        values = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return sum(a * b for a, b in zip(values, (0.2126, 0.7152, 0.0722)))

    a, b = luminance(foreground), luminance(background)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def load_log(window, log, wait_until):
    assert window.open_file(str(log))
    wait_until(lambda: window.dataset_loaded and not window.is_loading, "The log was not loaded")
