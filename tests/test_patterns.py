import time

import numpy as np
import pytest
from PIL import Image

from termtheme import patterns

COLORS = ["#ff6ac1", "#57c7ff", "#f3f99d", "#5af78e"]
DARK = {"background": "#101018", "foreground": "#e8e8f0"}
LIGHT = {"background": "#f6f3ec", "foreground": "#22201c"}
# worst case for readability: pure white/black pattern colours at full strength
HARSH = ["#ffffff", "#000000"]


def source():
    rng = np.random.default_rng(3)
    return Image.fromarray(rng.integers(0, 256, (120, 200, 3), np.uint8)).resize((600, 360))


def pat(kind, **kw):
    return dict({"kind": kind, "scale": 1.0, "density": 0.5, "strength": 1.0, "seed": 7,
                 "colors": COLORS}, **kw)


def test_at_least_12_kinds_and_labels():
    assert len(patterns.KINDS) >= 12 and "image_tile" in patterns.KINDS
    assert set(patterns.LABELS) == set(patterns.KINDS)


@pytest.mark.parametrize("kind", patterns.KINDS)
def test_deterministic_readable_and_visible(kind):
    for scheme in (DARK, LIGHT):
        for colors in (COLORS, HARSH):
            img = patterns.render(pat(kind, colors=colors), scheme, (640, 360))
            assert img.mode == "RGB" and img.size == (640, 360)
            assert patterns.readable_fraction(np.asarray(img), scheme["foreground"]) >= 0.99
    a = patterns.render(pat(kind), DARK, (640, 360))
    assert a.tobytes() == patterns.render(pat(kind), DARK, (640, 360)).tobytes()
    assert np.asarray(a).std() > 2  # something was actually drawn


def test_seed_changes_output():
    assert (patterns.render(pat("stars"), DARK, (320, 180)).tobytes()
            != patterns.render(pat("stars", seed=8), DARK, (320, 180)).tobytes())


@pytest.mark.parametrize("background", ["image", "both", "none", "pattern"])
@pytest.mark.parametrize("src", [None, "rgb", "rgba"])
def test_backgrounds(background, src):
    img = {None: None, "rgb": source(), "rgba": source().convert("RGBA")}[src]
    for kind in ("image_tile", "waves"):
        out = patterns.render(pat(kind), DARK, (320, 180), img, background)
        assert patterns.readable_fraction(np.asarray(out), DARK["foreground"]) >= 0.99
    if background == "none":
        assert np.ptp(np.asarray(out), axis=(0, 1)).max() == 0


def test_full_size_speed():
    src = source()
    for kind in patterns.KINDS:
        start = time.perf_counter()
        img = patterns.render(pat(kind), DARK, source=src, background="both")
        took = time.perf_counter() - start
        assert img.size == (2560, 1440)
        assert patterns.readable_fraction(np.asarray(img), DARK["foreground"]) >= 0.99
        assert took < 4, (kind, took)  # target is ~3 s; slack for a busy machine


def test_hanji_density_and_contrast():
    def draw(density, scheme):
        return np.asarray(patterns.render(pat("hanji", density=density, strength=0.8), scheme, (640, 360)), np.int16)

    for scheme in (DARK, LIGHT):
        sparse, full = draw(0.2, scheme), draw(0.9, scheme)
        assert np.abs(full - sparse).max() > 20
        assert sparse.std() > 2  # still paper, not washed out by the readability limit
