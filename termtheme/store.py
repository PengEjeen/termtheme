"""Themes: builtins defined here, user themes and builtin tweaks as JSON in the data dir."""
from __future__ import annotations

import json
import math
import os
import re
import secrets
import time

from PIL import Image

from . import palette, patterns
from .settings_io import data_dir

BACKGROUNDS = ("pattern", "image", "both", "none")
_RANGES = {"scale": (0.5, 2.0, 1.0), "density": (0.0, 1.0, 0.5), "strength": (0.0, 1.0, 0.5)}
_HEX = re.compile(r"#[0-9a-fA-F]{6}\Z")

# id, name, mode, background, foreground, accents, pattern kind, strength, scale, seed
_BUILTINS = (
    ("hologram", "홀로그램", "dark", "#0b0e1f", "#e4ecff", ["#35e0ff", "#ff5ec8", "#9dffb0"], "hologram", 0.7, 1.0, 3),
    ("violet-night", "보랏빛 밤", "dark", "#140f2a", "#e9e4ff", ["#a78bfa", "#f0abfc", "#fde68a"], "stars", 0.8, 1.0, 11),
    ("deep-forest", "깊은 숲", "dark", "#0b1913", "#dfeee3", ["#4fbf7b", "#2f8f8a", "#b9d46a"], "bamboo", 0.45, 1.0, 4),
    ("red-armor", "붉은 갑옷", "dark", "#1a0c0d", "#f5e6da", ["#e0453a", "#d9a441", "#8f2f2f"], "seigaiha", 0.45, 1.1, 1),
    ("clear-day", "맑은 낮", "light", "#f3f9ff", "#17293d", ["#2f7fd1", "#3aa7b8", "#e0a030"], "clouds", 0.6, 1.0, 9),
    ("cherry", "벚꽃", "light", "#fff4f6", "#3a2129", ["#e56b8d", "#c04a70", "#8fbf7f"], "petals", 0.55, 1.0, 5),
    ("ink-wash", "수묵화", "light", "#f4f1ea", "#1f1e1c", ["#3c3f45", "#a94c3b", "#6b7075"], "mountains", 0.55, 1.0, 8),
    ("dancheong", "단청", "dark", "#0f1d1b", "#f2ead8", ["#2fa58a", "#d8523c", "#e3b23c", "#4b78c4"], "dancheong", 0.4, 1.0, 2),
    ("hanji", "한지 창살", "light", "#f6efe0", "#2c241a", ["#7a5230", "#b4513a", "#5c7a52"], "changsal", 0.4, 1.0, 6),
    ("hanji-ivory", "미색 한지", "light", "#f4ecd9", "#33261a", ["#8a6c48", "#cf6f82", "#718a4c"], "hanji", 0.8, 1.0, 14),
    ("hanji-indigo", "쪽빛 한지", "dark", "#142440", "#e4ecf7", ["#8fb1dc", "#c99ab8", "#6fa3a6"], "hanji", 0.8, 1.0, 27),
    ("hanji-ink", "먹색 한지", "dark", "#1f1c19", "#ece4d5", ["#b7a488", "#b9876a", "#8b9373"], "hanji", 0.8, 1.0, 33),
    ("giwa", "기와 지붕", "dark", "#11161d", "#dfe6ee", ["#7d93ad", "#c9a86a", "#566a85"], "giwa", 0.5, 1.0, 1),
    ("open-sea", "먼 바다", "dark", "#081826", "#dcecf7", ["#2e9fd6", "#45d0c0", "#8fa8ff"], "waves", 0.5, 1.0, 12),
    ("old-map", "옛 지도", "dark", "#1a1610", "#eee3c8", ["#c99b52", "#7a8f5a", "#b5653f"], "contours", 0.45, 1.0, 21),
)


def _clamp(value, key):
    low, high, default = _RANGES[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return default
    return float(min(high, max(low, value)))


def clean_pattern(raw, base=None):
    """Merge `raw` over `base` and force every field into the contract's range."""
    merged = dict(base or {})
    merged.update(raw if isinstance(raw, dict) else {})
    kind = merged.get("kind")
    seed = merged.get("seed")
    colors = [c for c in merged.get("colors") or [] if isinstance(c, str) and _HEX.match(c)][:4]
    if len(colors) < 2:
        colors = (colors + ["#7aa2f7", "#bb9af7"])[:2]
    out = {"kind": kind if kind in patterns.KINDS else "waves", "colors": colors,
           "seed": seed % 2 ** 32 if isinstance(seed, int) else 1}
    for key in _RANGES:
        out[key] = _clamp(merged.get(key), key)
    return out


def _builtin(row):
    ident, name, mode, bg, fg, accents, kind, strength, scale, seed = row
    return {"id": ident, "name": name, "builtin": True, "mode": mode,
            "scheme": palette.make_scheme(bg, fg, accents, mode),
            "pattern": clean_pattern({"kind": kind, "strength": strength, "scale": scale,
                                      "seed": seed, "colors": accents}),
            "source_image": None, "background": "pattern"}


BUILTINS = {row[0]: _builtin(row) for row in _BUILTINS}
for _ident, _density in (("hanji-ivory", 0.75), ("hanji-indigo", 0.5), ("hanji-ink", 0.2)):
    BUILTINS[_ident]["pattern"]["density"] = _density


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def list_themes():
    themes = []
    for ident, theme in BUILTINS.items():
        tweak = _read_json(data_dir() / "themes" / (ident + ".json")) or {}
        themes.append(dict(theme,
                           pattern=clean_pattern(tweak.get("pattern"), theme["pattern"]),
                           background=tweak.get("background", theme["background"])))
    for path in sorted((data_dir() / "themes").glob("u-*.json")):
        theme = _read_json(path)
        if theme:
            themes.append(theme)
    return themes


def get(ident):
    return next((t for t in list_themes() if t["id"] == ident), None)


def new_id():
    return "u-%012x%s" % (int(time.time() * 1000), secrets.token_hex(2))


def save(theme):
    """Persist a user theme, or just the adjustable part of a builtin."""
    value = theme
    if theme["id"] in BUILTINS:
        value = {"pattern": theme["pattern"], "background": theme["background"]}
    _write_json(data_dir() / "themes" / (theme["id"] + ".json"), value)


def delete(theme):
    if theme["id"] in BUILTINS:
        raise ValueError("builtin themes cannot be deleted")
    (data_dir() / "themes" / (theme["id"] + ".json")).unlink()
    if theme.get("source_image"):
        source = data_dir() / "sources" / os.path.basename(theme["source_image"])
        if source.exists():
            source.unlink()


def save_source(ident, img):
    folder = data_dir() / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    img.save(folder / (ident + ".png"))
    return ident + ".png"


def load_source(theme):
    if not theme.get("source_image"):
        return None
    try:
        with Image.open(data_dir() / "sources" / os.path.basename(theme["source_image"])) as img:
            img.load()
            return img
    except OSError:
        return None
