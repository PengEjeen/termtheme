"""Image -> Windows Terminal colour scheme, with contrast repair.

extract_scheme(img, mode=None) -> (scheme, mode, accents)
make_scheme(background, foreground, accents, mode) -> scheme
ensure_contrast(scheme) -> scheme (a repaired copy)
"""
from __future__ import annotations

import colorsys

import numpy as np
from PIL import Image

HUE_SLOTS = ("red", "green", "yellow", "blue", "purple", "cyan")
# slot: (preferred hue, allowed centre, allowed half width), degrees
HUES = {
    "red": (356, 0, 25),
    "green": (125, 120, 45),
    "yellow": (45, 48, 18),
    "blue": (218, 220, 32),
    "purple": (285, 295, 38),
    "cyan": (184, 185, 16),
}


def _rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in rgb)


def _hls(colour):
    h, l, s = colorsys.rgb_to_hls(*(v / 255 for v in _rgb(colour)))
    return h * 360, l, s


def _from_hls(h, l, s):
    return _hex(v * 255 for v in colorsys.hls_to_rgb((h % 360) / 360, l, s))


def luminance(colour):
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
               for c in (v / 255 for v in _rgb(colour)))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + 0.05) / (lo + 0.05)


def _reach(colour, ok, end):
    """Move lightness toward `end` (0 or 1) just far enough for ok(colour), keeping hue."""
    if ok(colour):
        return colour
    h, l, s = _hls(colour)
    best = "#ffffff" if end else "#000000"
    lo, hi = 0.0, 1.0
    for _ in range(16):
        t = (lo + hi) / 2
        candidate = _from_hls(h, l + (end - l) * t, s)
        if ok(candidate):
            best, hi = candidate, t
        else:
            lo = t
    return best


def ensure_contrast(scheme):
    out = dict(scheme)
    dark = contrast(out["background"], "#ffffff") >= contrast(out["background"], "#000000")
    if dark:
        bg = _reach(out["background"], lambda c: luminance(c) <= 0.06, 0)
    else:
        bg = _reach(out["background"], lambda c: luminance(c) >= 0.70, 1)
    out["background"] = bg
    end = 1 if dark else 0

    for slot in HUE_SLOTS:
        _, centre, half = HUES[slot]
        for key in (slot, "bright" + slot.title()):
            h, l, s = _hls(out[key])
            offset = (h - centre + 180) % 360 - 180
            if s < 0.25 or not 0.1 <= l <= 0.9:  # grey or near black/white has no usable hue
                out[key] = _from_hls(centre, max(0.3, min(0.7, l)), 0.5)
            elif abs(offset) > half + 1:
                out[key] = _from_hls(centre + max(-half, min(half, offset)), l, s)

    targets = {"foreground": 7.0, "cursorColor": 3.0, "white": 4.5}
    for slot in HUE_SLOTS:
        targets[slot] = targets["bright" + slot.title()] = 4.5
    if dark:  # `black` naturally matches the background and is left alone
        targets.update(brightBlack=3.0, brightWhite=4.5)
    else:  # `brightWhite` is the slot closest to the background here
        targets.update(black=4.5, brightBlack=4.5, brightWhite=3.0)
    for key, ratio in targets.items():
        out[key] = _reach(out[key], lambda c: contrast(c, bg) >= ratio, end)

    fg = out["foreground"]
    out["selectionBackground"] = _reach(
        out["selectionBackground"], lambda c: contrast(fg, c) >= 4.5, 1 - end)
    return out


def make_scheme(background, foreground, accents, mode):
    """Full 21-key scheme from a background, a foreground and accent colours."""
    dark = mode == "dark"
    if dark:
        background = _reach(background, lambda c: luminance(c) <= 0.06, 0)
    else:
        background = _reach(background, lambda c: luminance(c) >= 0.70, 1)
    bg_h, bg_l, bg_s = _hls(background)
    tint_h, _, _ = _hls(accents[0])
    sats = [_hls(a)[2] for a in accents]
    sat = max(0.45, min(0.85, sum(sats) / len(sats)))
    tinted = max(sats) > 0.2

    scheme = {
        "name": "TermTheme",
        "background": background,
        "foreground": foreground,
        "cursorColor": accents[0],
        "selectionBackground": _from_hls(tint_h, 0.28 if dark else 0.82, sat * 0.7 if tinted else 0.1),
        "black": _from_hls(bg_h, bg_l + 0.08 if dark else 0.14, min(bg_s, 0.3)),
        "brightBlack": _from_hls(bg_h, 0.50 if dark else 0.36, min(bg_s, 0.18)),
        "white": _from_hls(bg_h, 0.78 if dark else 0.34, min(bg_s, 0.15)),
        "brightWhite": _from_hls(bg_h, 0.95 if dark else 0.50, min(bg_s, 0.15)),
    }
    for slot in HUE_SLOTS:
        hue = HUES[slot][0]
        if tinted:
            hue += max(-10, min(10, ((tint_h - hue + 180) % 360 - 180) * 0.2))
        scheme[slot] = _from_hls(hue, 0.66 if dark else 0.36, sat)
        scheme["bright" + slot.title()] = _from_hls(hue, 0.76 if dark else 0.30, min(0.95, sat + 0.1))
    return ensure_contrast(scheme)


def extract_scheme(img, mode=None):
    small = img.convert("RGBA")
    small.thumbnail((160, 160))
    data = np.asarray(small).reshape(-1, 4)
    pixels = data[data[:, 3] > 127][:, :3]
    if not len(pixels):
        pixels = np.full((1, 3), 128, np.uint8)

    quant = Image.fromarray(pixels.reshape(1, -1, 3).copy(), "RGB").quantize(12)
    table = quant.getpalette()
    found = []  # (share, hue, lightness, saturation, chroma)
    for count, index in sorted(quant.getcolors(), reverse=True):
        colour = _hex(table[index * 3:index * 3 + 3])
        rgb = _rgb(colour)
        found.append((count / len(pixels), *_hls(colour), (max(rgb) - min(rgb)) / 255))

    if mode not in ("dark", "light"):
        mode = "dark" if sum(f[0] * f[2] for f in found) < 0.55 else "light"
    dark = mode == "dark"

    base = max(found, key=lambda f: f[0] * (0.2 + f[4]))
    picked = []  # (hue, saturation)
    for f in sorted((f for f in found if f[4] > 0.12), key=lambda f: -f[4] * f[0] ** 0.5):
        if all(abs((f[1] - h + 180) % 360 - 180) >= 30 for h, _ in picked):
            picked.append((f[1], max(0.4, min(0.9, f[3]))))
        if len(picked) == 4:
            break
    if not picked:  # greyscale image: quiet slate accents
        picked = [(215, 0.16), (200, 0.12), (235, 0.14)]
    first_h, first_s = picked[0]
    for shift in (35, -35):
        if len(picked) < 3:
            picked.append((first_h + shift, first_s))

    levels = (0.64, 0.55, 0.72, 0.5) if dark else (0.45, 0.55, 0.38, 0.6)
    accents = [_from_hls(h, levels[i], s) for i, (h, s) in enumerate(picked)]

    base_h, base_s = base[1], (base[3] if base[4] > 0.05 else 0.0)
    background = _from_hls(base_h, 0.09 if dark else 0.955, min(base_s, 0.4))
    foreground = _from_hls(base_h, 0.88 if dark else 0.14, min(base_s, 0.25))
    return make_scheme(background, foreground, accents, mode), mode, accents
