import numpy as np
import pytest
from PIL import Image

from termtheme import palette as p

KEYS = {"name", "background", "foreground", "cursorColor", "selectionBackground"} | {
    k for s in ("black", "red", "green", "yellow", "blue", "purple", "cyan", "white")
    for k in (s, "bright" + s.title())}


def noise():
    return Image.fromarray(np.random.default_rng(1).integers(0, 256, (90, 120, 3), np.uint8))


IMAGES = {
    "black": Image.new("RGB", (40, 30)),
    "white": Image.new("RGB", (40, 30), "white"),
    "single": Image.new("RGB", (40, 30), (200, 30, 90)),
    "rgba_transparent": Image.new("RGBA", (20, 20), (0, 0, 0, 0)),
    "rgba": Image.new("RGBA", (20, 20), (10, 120, 200, 180)),
    "palette": noise().convert("P"),
    "grey": Image.new("L", (10, 10), 127),
    "noise": noise(),
}


def check(scheme, mode):
    assert set(scheme) == KEYS
    bg = scheme["background"]
    assert p.contrast(scheme["foreground"], bg) >= 7
    assert p.contrast(scheme["foreground"], scheme["selectionBackground"]) >= 4.5
    text = [k for s in p.HUE_SLOTS for k in (s, "bright" + s.title())] + ["white"]
    text += ["brightWhite"] if mode == "dark" else ["black", "brightBlack"]
    for key in text:
        assert p.contrast(scheme[key], bg) >= 4.5, key
    assert p.contrast(scheme["brightBlack" if mode == "dark" else "brightWhite"], bg) >= 3
    for slot in p.HUE_SLOTS:  # hue stays recognisable
        _, centre, half = p.HUES[slot]
        hue = p._hls(scheme[slot])[0]
        assert abs((hue - centre + 180) % 360 - 180) <= half + 4, slot


@pytest.mark.parametrize("name", IMAGES)
@pytest.mark.parametrize("mode", [None, "dark", "light"])
def test_extract(name, mode):
    scheme, got, accents = p.extract_scheme(IMAGES[name], mode)
    assert got == (mode or got) and got in ("dark", "light")
    assert 2 <= len(accents) <= 4
    check(scheme, got)
    assert (scheme, got, accents) == p.extract_scheme(IMAGES[name], mode)


def test_auto_mode():
    assert p.extract_scheme(IMAGES["black"])[1] == "dark"
    assert p.extract_scheme(IMAGES["white"])[1] == "light"


@pytest.mark.parametrize("bg", ["#000000", "#ffffff", "#808080", "#ff0000"])
def test_repairs_hopeless_input_without_mutating(bg):
    scheme = {k: bg for k in KEYS}
    scheme["name"] = "x"
    before = dict(scheme)
    out = p.ensure_contrast(scheme)
    assert scheme == before
    check(out, "dark" if p.luminance(out["background"]) < 0.2 else "light")
