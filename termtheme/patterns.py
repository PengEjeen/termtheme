"""Raster background patterns drawn with Pillow and numpy.

render(pattern, scheme, size=(2560, 1440), source=None, background='pattern') -> RGB image

Each drawer returns an (h, w, 3) float array; render() keeps its difference from the
scheme background, scaled down until the text stays readable.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

SS = 2  # supersampling factor for drawn shapes
TAU = math.tau


def _rgb(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _mix(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


class _Ctx:
    def __init__(self, pattern, scheme, size, source):
        self.w, self.h = size
        self.bg = _rgb(scheme["background"])
        self.colors = [_rgb(c) for c in pattern.get("colors") or []] or [_rgb(scheme["foreground"])]
        self.density = min(1.0, max(0.0, float(pattern.get("density", 0.5))))
        scale = min(2.0, max(0.5, float(pattern.get("scale", 1.0))))
        # shrink features less than the canvas so thumbnails stay legible
        self.unit = scale * max(self.h / 1440, 0.02) ** 0.75
        self.rng = np.random.default_rng(int(pattern.get("seed", 0)) & 0xFFFFFFFF)
        self.source = source

    def c(self, i):
        return self.colors[i % len(self.colors)]

    def canvas(self):
        """Supersampled canvas: (image, draw, width, height, unit)."""
        im = Image.new("RGB", (self.w * SS, self.h * SS), self.bg)
        return im, ImageDraw.Draw(im, "RGBA"), self.w * SS, self.h * SS, self.unit * SS


def _array(im):
    return np.asarray(im, np.float32)


def _done(im):
    return _array(im.reduce(SS))


def _width(u, n):
    return max(SS, int(round(n * u)))


def _area(w, h, u):
    """Canvas area relative to a 2560x1440 canvas at unit 1, for element counts."""
    return w * h / (u * u) / (2560 * 1440)


# --- drawers -----------------------------------------------------------------

def _seigaiha(ctx):
    im, d, w, h, u = ctx.canvas()
    r = 96 * u
    rings = 3 + round(ctx.density * 3)
    lw = _width(u, 4.5)
    for row in range(int(h / (r / 2)) + 4):
        cy = row * r / 2
        tone = ctx.c(row // 2)
        x = -r + (r if row % 2 else 0)
        while x < w + 2 * r:
            d.ellipse((x - r, cy - r, x + r, cy + r), fill=_mix(ctx.bg, tone, 0.16))
            for k in range(rings):
                q = r * (1 - k / rings)
                d.ellipse((x - q, cy - q, x + q, cy + q),
                          outline=_mix(ctx.bg, tone, 0.95 - 0.35 * k / rings), width=lw)
            x += 2 * r
    return _done(im)


def _waves(ctx):
    im, d, w, h, u = ctx.canvas()
    n = 10 + round(ctx.density * 18)
    phase = ctx.rng.uniform(0, TAU, 4)
    xs = np.arange(-20 * u, w + 30 * u, max(4.0, 8 * u))
    gap = h * 1.2 / n
    for i in range(n):
        ys = (-0.1 * h + gap * i
              + 62 * u * np.sin(xs / (330 * u) + phase[0] + i * 0.33)
              + 30 * u * np.sin(xs / (150 * u) + phase[1] - i * 0.21)
              + 14 * u * np.sin(xs / (71 * u) + phase[2] + i * 0.5))
        pts = list(zip(xs.tolist(), ys.tolist()))
        tone = ctx.c(i * len(ctx.colors) // n)
        d.polygon(pts + [(w + 30 * u, h + 9), (-20 * u, h + 9)], fill=tone + (14,))
        d.line(pts, fill=tone + (255,), width=_width(u, 9), joint="curve")
        d.line([(x, y + 14 * u) for x, y in pts], fill=tone + (130,), width=_width(u, 4), joint="curve")
    return _done(im)


def _poly(d, pts, fill, outline=None, width=1):
    # not polygon(width=...): older Pillow allocates a canvas-sized mask for every such call
    d.polygon(pts, fill=fill)
    if outline:
        d.line(pts + pts[:2], fill=outline, width=width, joint="curve")


def _spiral(cx, cy, r, turn, start=0.0, loops=2.0):
    t = np.linspace(0, 1, 90)
    a = start + turn * t * loops * TAU
    q = r * (0.12 + 0.88 * t)
    return list(zip((cx + q * np.cos(a)).tolist(), (cy + q * np.sin(a)).tolist()))


def _cloud(d, ctx, cx, cy, s, tone, flip):
    lw = _width(s, 6)
    line, fill = _mix(ctx.bg, tone, 0.95), _mix(ctx.bg, tone, 0.2)
    puffs = [(0, -18, 62), (-78, 14, 44), (76, 10, 48), (-30, 30, 40), (34, 32, 40)]
    # tapering tail behind the puffs
    t = np.linspace(0, 1, 40)
    tx = cx + flip * s * (-60 - 230 * t)
    ty = cy + s * (40 + 22 * np.sin(t * math.pi * 1.6))
    half = s * 24 * (1 - t) ** 1.2
    top = list(zip(tx.tolist(), (ty - half).tolist()))
    bottom = list(zip(tx.tolist(), (ty + half).tolist()))
    _poly(d, top + bottom[::-1], fill, line, max(1, lw // 2))
    # outline of the union: oversized discs in line colour, then discs in fill colour
    for grow, colour in ((lw, line), (0, fill)):
        for px, py, pr in puffs:
            x, y, r = cx + flip * px * s, cy + py * s, pr * s + grow
            d.ellipse((x - r, y - r, x + r, y + r), fill=colour)
    for px, py, pr in puffs[:3]:
        turn = flip if px >= 0 else -flip
        d.line(_spiral(cx + flip * px * s, cy + py * s, pr * s * 0.78, turn, math.pi / 2, 1.7),
               fill=line, width=lw, joint="curve")


def _clouds(ctx):
    im, d, w, h, u = ctx.canvas()
    step_x = (640 - 220 * ctx.density) * u
    step_y = (330 - 100 * ctx.density) * u
    for row in range(int(h / step_y) + 2):
        for col in range(-1, int(w / step_x) + 2):
            jx, jy, size = ctx.rng.random(3)
            _cloud(d, ctx, (col + 0.5 * (row % 2) + 0.35 * jx) * step_x,
                   (row + 0.35 * jy) * step_y, u * (0.7 + 0.5 * size),
                   ctx.c(row + col), 1 if row % 2 else -1)
    return _done(im)


def _giwa(ctx):
    im, d, w, h, u = ctx.canvas()
    pitch = (210 - 80 * ctx.density) * u
    band = pitch * 2.5
    half = pitch * 0.27
    tone, accent = ctx.c(0), ctx.c(1)
    lw = _width(u, 4)
    shadow = _mix(ctx.bg, (0, 0, 0), 0.45)
    for b in range(int(h / band) + 2):
        y0 = b * band - pitch * 0.4
        y1 = y0 + band * 0.76
        shift = (b % 2) * pitch / 2
        for i in range(-1, int(w / pitch) + 2):
            x = i * pitch + shift
            # concave tiles: stacked arcs between the ridges
            y = y0
            while y < y1 - pitch * 0.15:
                d.arc((x + half, y - pitch * 0.2, x + pitch - half, y + pitch * 0.22), 0, 180,
                      fill=_mix(ctx.bg, tone, 0.75), width=lw)
                y += pitch * 0.3
            # convex ridge tile, shaded like a half cylinder
            for k in range(8):
                q = half * (1 - k / 8)
                off = -half * 0.25 * k / 8
                d.rectangle((x - q + off, y0, x + q + off, y1), fill=_mix(ctx.bg, tone, 0.14 + 0.08 * k))
            y = y0 + pitch * 0.55
            while y < y1 - half:
                d.arc((x - half, y - half * 0.7, x + half, y + half * 0.35), 0, 180, fill=shadow, width=lw * 2)
                y += pitch * 0.55
            # drooping eave tile between two caps
            box = (x + half, y1 - pitch * 0.3, x + pitch - half, y1 + pitch * 0.3)
            d.chord(box, 0, 180, fill=_mix(ctx.bg, accent, 0.4), outline=_mix(ctx.bg, accent, 1.0), width=lw)
            d.arc((box[0] + half * 0.35, box[1], box[2] - half * 0.35, box[3] - half * 0.4), 0, 180,
                  fill=_mix(ctx.bg, accent, 0.9), width=lw)
        for i in range(-1, int(w / pitch) + 2):  # round end caps lie above the eave tiles
            x, r = i * pitch + shift, half * 1.4
            _disc(d, x, y1 + r * 0.16, r, fill=shadow)
            _disc(d, x, y1, r, fill=_mix(ctx.bg, tone, 0.45), outline=_mix(ctx.bg, tone, 1.0), width=lw * 2)
            for k in range(8):
                a = k * TAU / 8
                _disc(d, x + r * 0.5 * math.cos(a), y1 + r * 0.5 * math.sin(a), r * 0.17,
                      fill=_mix(ctx.bg, accent, 0.95))
            _disc(d, x, y1, r * 0.22, fill=accent)
        # ridge beam above the next roof
        top = y0 + band - pitch * 0.22
        d.rectangle((0, top, w, top + pitch * 0.2), fill=_mix(ctx.bg, tone, 0.3))
        for k in (0.03, 0.1, 0.17):
            d.line((0, top + pitch * k, w, top + pitch * k), fill=_mix(ctx.bg, tone, 0.85), width=lw)
    return _done(im)


def _petal_ring(d, cx, cy, n, inner, outer, width, rot, fill, outline, lw):
    t = np.linspace(0, 1, 16)
    radius = inner + (outer - inner) * t
    side = width * np.sin(math.pi * t ** 0.85) ** 0.8
    lx = np.concatenate([radius, radius[::-1]])
    ly = np.concatenate([side, -side[::-1]])
    for k in range(n):
        a = rot + k * TAU / n
        pts = list(zip((cx + lx * math.cos(a) - ly * math.sin(a)).tolist(),
                       (cy + lx * math.sin(a) + ly * math.cos(a)).tolist()))
        _poly(d, pts, fill, outline, lw)


def _disc(d, x, y, r, **kw):
    d.ellipse((x - r, y - r, x + r, y + r), **kw)


def _dancheong(ctx):
    im, d, w, h, u = ctx.canvas()
    r = (170 - 60 * ctx.density) * u
    step_x, step_y = r * 2.05, r * 1.8
    lw = _width(u, 3)

    def tint(i, t):
        return _mix(ctx.bg, ctx.c(i), t)

    for row in range(-1, int(h / step_y) + 2):
        for col in range(-1, int(w / step_x) + 2):
            x, y = (col + 0.5 * (row % 2)) * step_x, row * step_y
            # filler flower in the gap between rosettes
            fx, fy = x + step_x / 2, y + step_y * 0.36
            _petal_ring(d, fx, fy, 4, 0, r * 0.34, r * 0.11, math.pi / 4, tint(2, 0.35), tint(2, 0.9), lw)
            _disc(d, fx, fy, r * 0.07, fill=tint(3, 1))
            _petal_ring(d, x, y, 12, r * 0.55, r, r * 0.17, 0, tint(0, 0.35), tint(0, 0.95), lw)
            _petal_ring(d, x, y, 12, r * 0.55, r * 0.82, r * 0.08, 0, tint(1, 0.55), None, lw)
            _disc(d, x, y, r * 0.62, fill=tint(2, 0.25), outline=tint(2, 0.95), width=lw * 2)
            _petal_ring(d, x, y, 8, r * 0.14, r * 0.55, r * 0.14, math.pi / 8, tint(1, 0.4), tint(1, 0.95), lw)
            _petal_ring(d, x, y, 8, r * 0.14, r * 0.38, r * 0.07, math.pi / 8, tint(3, 0.7), None, lw)
            _disc(d, x, y, r * 0.17, fill=tint(0, 0.5), outline=tint(3, 1), width=lw)
            for k in range(6):
                a = k * TAU / 6
                _disc(d, x + r * 0.09 * math.cos(a), y + r * 0.09 * math.sin(a), r * 0.025, fill=tint(3, 1))
    return _done(im)


def _petal_shape():
    """Notched cherry petal outline in [-1, 1], tip at the top."""
    ctrl = np.array([(0, 1), (-0.42, 0.62), (-0.74, 0.05), (-0.68, -0.58), (-0.36, -0.96),
                     (0, -0.7), (0.36, -0.96), (0.68, -0.58), (0.74, 0.05), (0.42, 0.62)], float)
    pts = []
    n = len(ctrl)
    for i in range(n):  # Catmull-Rom, with sharp base and notch
        p0, p1, p2, p3 = (ctrl[(i + k - 1) % n] for k in range(4))
        m1 = np.zeros(2) if i in (0, 5) else (p2 - p0) / 2
        m2 = np.zeros(2) if (i + 1) % n in (0, 5) else (p3 - p1) / 2
        for t in np.linspace(0, 1, 7)[:-1]:
            t2, t3 = t * t, t * t * t
            pts.append((2 * t3 - 3 * t2 + 1) * p1 + (t3 - 2 * t2 + t) * m1
                       + (-2 * t3 + 3 * t2) * p2 + (t3 - t2) * m2)
    return np.array(pts)


def _petals(ctx):
    im, d, w, h, u = ctx.canvas()
    shape = _petal_shape()
    rng = ctx.rng

    def place(x, y, size, a, squash, fill):
        px, py = shape[:, 0] * size * squash, shape[:, 1] * size
        d.polygon(list(zip((x + px * math.cos(a) - py * math.sin(a)).tolist(),
                           (y + px * math.sin(a) + py * math.cos(a)).tolist())), fill=fill)

    count = int((260 + 520 * ctx.density) * _area(w, h, u)) + 12
    for i in range(count):
        x, y, s, a, q, alpha = rng.random(6)
        size = (10 + 30 * s * s) * u
        tone = _mix(ctx.c(int(q * 997)), (255, 255, 255), 0.25 * s)
        place(x * w, y * h, size, a * TAU, 0.45 + 0.55 * q, tone + (int(80 + 160 * alpha),))
    for _ in range(int((14 + 22 * ctx.density) * _area(w, h, u)) + 3):
        x, y, s, a = rng.random(4)
        x, y, size = x * w, y * h, (24 + 30 * s) * u
        for k in range(5):
            ang = a * TAU + k * TAU / 5
            place(x + size * 0.92 * math.sin(ang), y - size * 0.92 * math.cos(ang), size,
                  ang, 0.95, ctx.c(0) + (200,))
        for k in range(7):
            ang = a * TAU + k * TAU / 7
            px, py = x + size * 0.55 * math.sin(ang), y - size * 0.55 * math.cos(ang)
            d.line((x, y, px, py), fill=ctx.c(1) + (255,), width=_width(u, 3))
            _disc(d, px, py, size * 0.09, fill=ctx.c(1) + (255,))
    return _done(im)


def _fbm(rng, n, cells, octaves):
    """1-D fractal noise in roughly [-1, 1] sampled at n points."""
    x = np.linspace(0, 1, n)
    out = np.zeros(n)
    amp, total = 1.0, 0.0
    for o in range(octaves):
        k = cells * 2 ** o
        out += amp * np.interp(x * k, np.arange(k + 2), rng.uniform(-1, 1, k + 2))
        total += amp
        amp *= 0.52
    return out / total


def _noise2(rng, w, h, cell):
    """Smooth 2-D noise in [-1, 1] with features about `cell` pixels wide."""
    gw, gh = max(2, int(round(w / cell)) + 1), max(2, int(round(h / cell)) + 1)
    grid = Image.fromarray(rng.uniform(-1, 1, (gh + 2, gw + 2)).astype(np.float32))
    return np.asarray(grid.resize((w, h), Image.BICUBIC, box=(1, 1, gw, gh)), np.float32)


def _paint(img, alpha, colour):
    img += alpha[..., None] * (np.asarray(colour, np.float32) - img)


def _mountains(ctx):
    w, h, u, rng = ctx.w, ctx.h, ctx.unit, ctx.rng
    img = np.empty((h, w, 3), np.float32)
    img[:] = ctx.bg
    # moon, computed only inside its halo
    mx, my, mr = w * rng.uniform(0.68, 0.84), h * rng.uniform(0.14, 0.24), 95 * u
    x0, x1 = max(0, int(mx - mr * 4)), min(w, int(mx + mr * 4) + 1)
    y0, y1 = max(0, int(my - mr * 4)), min(h, int(my + mr * 4) + 1)
    yy, xx = np.ogrid[y0:y1, x0:x1]
    dist = np.hypot(xx - mx, yy - my).astype(np.float32)
    moon = img[y0:y1, x0:x1]
    _paint(moon, np.clip(mr - dist + 0.5, 0, 1) * 0.75, ctx.c(1))
    _paint(moon, np.exp(-np.clip(dist - mr, 0, None) / (mr * 0.7)) * 0.16, ctx.c(1))
    wash = _noise2(rng, w, h, max(4.0, 70 * u))
    layers = 4 + round(ctx.density * 3)
    for i in range(layers):
        depth = i / (layers - 1)
        base = h * (0.40 + 0.48 * depth)
        noise = _fbm(rng, w, max(2, int(w / (460 * u))), 6)
        ridge = (base - (1 - np.abs(noise)) ** 2 * h * (0.27 - 0.13 * depth) + h * 0.07).astype(np.float32)
        top = max(0, int(ridge.min() - 6 * u - 2))
        part = img[top:]
        below = np.arange(top, h, dtype=np.float32)[:, None] - ridge[None, :]
        body = np.clip(below + 0.5, 0, 1)
        mist = 0.12 + 0.88 * np.exp(-np.clip(below, 0, None) / (h * 0.11))
        alpha = body * np.clip(mist * (0.45 + 0.5 * depth) + wash[top:] * 0.07, 0, 1)
        # cover what lies behind before laying this wash, so ridges do not show through
        _paint(part, body * 0.8, ctx.bg)
        _paint(part, alpha, ctx.c(0 if i < layers - 1 else 2))
        rim = np.clip(1 - np.abs(below - 2 * u) / (3.5 * u + 0.5), 0, 1)
        _paint(part, rim * (0.35 + 0.4 * depth), ctx.c(0))
    return img


def _changsal(ctx):
    im, d, w, h, u = ctx.canvas()
    panel = 520 * u
    bar = (86 - 34 * ctx.density) * u
    wood, flower, knot = ctx.c(0), ctx.c(1), ctx.c(2)
    thin, thick = _width(u, 7), _width(u, 26)
    body = _mix(ctx.bg, wood, 0.75)
    for p in range(int(w / panel) + 2):
        x0 = p * panel - panel * 0.25
        x1 = x0 + panel
        cols = max(2, round(panel / bar))
        step = panel / cols
        if p % 2:  # ttisal: upright bars with three bands of rails
            for i in range(1, cols):
                d.line((x0 + i * step, 0, x0 + i * step, h), fill=body, width=thin)
            for centre in (0.14, 0.5, 0.86):
                for k in range(-2, 3):
                    y = h * centre + k * step * 0.7
                    d.line((x0, y, x1, y), fill=body, width=thin)
                for i in range(1, cols, 2):
                    _disc(d, x0 + i * step, h * centre, 9 * u, fill=knot)
        else:  # kkotsal: diagonal lattice with a flower on each crossing
            for k in range(-int(h / step) - 1, cols + 1):
                for sign, start in ((1, x0 + k * step), (-1, x1 - k * step)):
                    # clip the 45 degree bar to its panel
                    lo, hi = sorted(((x0 - start) * sign, (x1 - start) * sign))
                    t0, t1 = max(0.0, lo), min(h, hi)
                    if t1 > t0:
                        d.line((start + sign * t0, t0, start + sign * t1, t1), fill=body, width=thin)
            for j in range(int(2 * h / step) + 1):
                y = j * step / 2
                for i in range(j % 2, 2 * cols + 1, 2):
                    x = x0 + i * step / 2
                    if x0 + step * 0.4 < x < x1 - step * 0.4:
                        _petal_ring(d, x, y, 4, 0, step * 0.3, step * 0.11, 0,
                                    _mix(ctx.bg, flower, 0.8), None, 1)
                        _disc(d, x, y, step * 0.07, fill=knot)
        d.line((x0, 0, x0, h), fill=_mix(ctx.bg, wood, 0.95), width=thick)
        d.line((x0, 0, x0, h), fill=_mix(ctx.bg, (0, 0, 0), 0.3), width=max(1, thick // 5))
    return _done(im)


def _triangles(ctx):
    im, d, w, h, u = ctx.canvas()
    step = (210 - 100 * ctx.density) * u
    cols, rows = int(w / step) + 3, int(h / step) + 3
    pts = np.stack(np.meshgrid(np.arange(cols) - 1, np.arange(rows) - 1), -1) * step
    pts = pts + ctx.rng.uniform(-0.36, 0.36, pts.shape) * step
    edge = _mix(ctx.bg, ctx.c(0), 0.6)
    n = len(ctx.colors)
    for r in range(rows - 1):
        for c in range(cols - 1):
            a, b, e, f = (tuple(pts[r + i, c + j]) for i, j in ((0, 0), (0, 1), (1, 0), (1, 1)))
            tris = ((a, b, f), (a, f, e)) if (r + c) % 2 else ((a, b, e), (b, f, e))
            for tri in tris:
                pos = min(0.999, max(0.0, 0.65 * tri[0][0] / w + 0.35 * tri[0][1] / h)) * (n - 1)
                i = int(pos)
                tone = _mix(ctx.c(i), ctx.c(min(i + 1, n - 1)), pos - i)
                shade = 0.08 + 0.62 * ctx.rng.random() ** 2
                _poly(d, list(tri), _mix(ctx.bg, tone, shade), edge, _width(u, 1.5))
    return _done(im)


def _stars(ctx):
    im, d, w, h, u = ctx.canvas()
    rng = ctx.rng
    area = _area(w, h, u)

    def glow(x, y, r, tone):
        for k, alpha in ((4.5, 14), (3.0, 26), (1.9, 55)):
            _disc(d, x, y, r * k, fill=tone + (alpha,))
        _disc(d, x, y, r, fill=_mix(tone, (255, 255, 255), 0.5) + (255,))

    for _ in range(int((1800 + 4000 * ctx.density) * area) + 40):
        x, y, s, a = rng.random(4)
        _disc(d, x * w, y * h, max(1.0, (0.8 + 2.4 * s ** 3) * u),
              fill=ctx.c(int(s * 991)) + (int(70 + 185 * a),))
    cell_x, cell_y = 560 * u, 440 * u
    for row in range(int(h / cell_y) + 1):
        for col in range(int(w / cell_x) + 1):
            n = int(rng.integers(5, 9))
            pts = (rng.random((n, 2)) * 0.82 + 0.09) * (cell_x, cell_y) + (col * cell_x, row * cell_y)
            pts = pts[np.argsort(pts[:, 0])]
            tone = ctx.c(row + col)
            d.line([tuple(p) for p in pts], fill=tone + (150,), width=_width(u, 2.5), joint="curve")
            for x, y in pts:
                glow(x, y, (3.5 + 4 * rng.random()) * u, tone)
            x, y = pts[int(rng.integers(n))]
            arm, slim = 34 * u, 4 * u
            d.polygon([(x - arm, y), (x - slim, y - slim), (x, y - arm), (x + slim, y - slim),
                       (x + arm, y), (x + slim, y + slim), (x, y + arm), (x - slim, y + slim)],
                      fill=_mix(tone, (255, 255, 255), 0.4) + (210,))
    return _done(im)


def _contours(ctx):
    w, h, u, rng = ctx.w, ctx.h, ctx.unit, ctx.rng
    cell = max(6.0, 460 * u)
    field = _noise2(rng, w, h, cell) + 0.3 * _noise2(rng, w, h, cell / 2.3)
    v = field * (7 + 10 * ctx.density)
    gy, gx = np.gradient(v)
    level = np.round(v)
    dist = np.abs(v - level) / np.maximum(np.hypot(gx, gy), 1e-6)
    major = (level.astype(np.int32) % 5) == 0
    half = np.where(major, 2.6 * u, 1.1 * u) + 0.15
    line = np.clip(half + 0.5 - dist, 0, 1)
    img = np.empty((h, w, 3), np.float32)
    img[:] = ctx.bg
    height = np.clip((np.floor(v) - v.min()) / max(1.0, float(np.ptp(v))), 0, 1)
    _paint(img, height * 0.22, ctx.c(1))
    _paint(img, line * np.where(major, 0.95, 0.6), ctx.c(0))
    return img


def _bamboo(ctx):
    im, d, w, h, u = ctx.canvas()
    rng = ctx.rng

    def leaf(x, y, length, angle, fill):
        t = np.linspace(0, 1, 18)
        lx = t * length
        half = length * 0.11 * np.sin(math.pi * t ** 0.65) * (1 - 0.3 * t)
        bend = length * 0.1 * t * t * (1 if math.cos(angle) > 0 else -1)
        xs = np.concatenate([lx, lx[::-1]])
        ys = np.concatenate([bend + half, (bend - half)[::-1]])
        d.polygon(list(zip((x + xs * math.cos(angle) - ys * math.sin(angle)).tolist(),
                           (y + xs * math.sin(angle) + ys * math.cos(angle)).tolist())), fill=fill)

    count = int((3.5 + 6 * ctx.density) * w / (2560 * u)) + 3
    for layer, (scale, strength) in enumerate(((0.6, 0.4), (1.0, 0.85))):
        for i in range(count):
            x = (i + rng.uniform(0.1, 0.9)) * w / count
            lean = rng.uniform(-0.09, 0.09)
            thick = (20 + 20 * rng.random()) * u * scale
            tone = _mix(ctx.bg, ctx.c(layer), strength)
            dark = _mix(ctx.bg, ctx.c(layer), strength * 0.55)
            light = _mix(ctx.bg, ctx.c(layer), min(1.0, strength * 1.2))
            y = h + rng.uniform(0, 200) * u
            nodes = []
            while y > -100 * u:
                seg = (170 + 110 * rng.random()) * u * scale
                xa, xb = x + lean * (h - y), x + lean * (h - y + seg)
                top = y - seg + 7 * u
                d.polygon([(xa - thick / 2, y), (xa + thick / 2, y),
                           (xb + thick * 0.46, top), (xb - thick * 0.46, top)], fill=tone)
                d.line((xa - thick * 0.22, y, xb - thick * 0.22, top), fill=light, width=_width(u, 3 * scale))
                d.line((xb - thick * 0.66, top, xb + thick * 0.66, top), fill=dark, width=_width(u, 7 * scale))
                nodes.append((xb, top))
                y -= seg
            for nx, ny in nodes:
                if rng.random() > 0.55:
                    continue
                side = 1 if rng.random() < 0.5 else -1
                tx, ty = nx + side * 70 * u * scale, ny - 36 * u * scale
                d.line((nx, ny, tx, ty), fill=tone, width=_width(u, 4 * scale))
                for _ in range(int(rng.integers(3, 6))):
                    angle = math.pi / 2 - side * rng.uniform(0.25, 1.5)
                    leaf(tx, ty, (110 + 90 * rng.random()) * u * scale, angle,
                         _mix(ctx.bg, ctx.c(layer), strength * rng.uniform(0.7, 1.15)))
    return _done(im)


def _hologram(ctx):
    im, d, w, h, u = ctx.canvas()
    horizon = h * 0.6
    cx = w * ctx.rng.uniform(0.62, 0.74)
    lw = _width(u, 3)
    # wireframe orb above the horizon
    r = h * 0.27
    cy = horizon - r * 0.95
    for k in range(-4, 5):
        q = r * math.cos(k * math.pi / 10)
        y = cy + r * math.sin(k * math.pi / 10)
        d.ellipse((cx - q, y - q * 0.16, cx + q, y + q * 0.16), outline=ctx.c(1) + (150,), width=lw)
    for k in range(6):
        q = r * abs(math.cos(k * math.pi / 6 + 0.26))
        d.ellipse((cx - q, cy - r, cx + q, cy + r), outline=ctx.c(2) + (130,), width=lw)
    d.ellipse((cx - r * 1.5, cy - r * 0.34, cx + r * 1.5, cy + r * 0.34), outline=ctx.c(0) + (200,), width=lw * 2)
    # perspective floor
    spacing = (330 - 180 * ctx.density) * u
    n = int(w * 2 / spacing) + 2
    for i in range(-n, n + 1):
        d.line((cx + i * spacing * 0.12, horizon, cx + i * spacing * 1.6, h), fill=ctx.c(0) + (200,), width=lw)
    for k in range(1, 15):
        y = horizon + (h - horizon) * (k / 14) ** 2.2
        d.line((0, y, w, y), fill=ctx.c(0) + (200,), width=lw)
    d.line((0, horizon, w, horizon), fill=ctx.c(1) + (255,), width=lw * 3)
    # floating data ticks
    for _ in range(int(220 * _area(w, h, u)) + 8):
        x, y, s = ctx.rng.random(3)
        x, y, length = x * w, y * horizon, (20 + 90 * s) * u
        d.line((x, y, x + length, y), fill=ctx.c(int(s * 97)) + (140,), width=lw)
        d.rectangle((x - 12 * u, y - 4 * u, x - 4 * u, y + 4 * u), fill=ctx.c(int(s * 89)) + (190,))
    img = _done(im)
    # iridescent sheen and scanlines
    yy, xx = np.mgrid[0:ctx.h, 0:ctx.w].astype(np.float32)
    phase = (xx * 0.8 + yy) / (ctx.h * 1.1) * TAU
    for i in range(min(3, len(ctx.colors))):
        band = np.clip(np.sin(phase * 1.3 + i * TAU / 3), 0, 1)
        _paint(img, band * 0.17, ctx.c(i))
    period = max(3, int(round(6 * ctx.unit)))
    img[::period] += (np.asarray(ctx.bg, np.float32) - img[::period]) * 0.45
    return img


def _cover(source, size, bg):
    rgba = source.convert("RGBA")
    flat = Image.new("RGBA", rgba.size, bg + (255,))
    flat.alpha_composite(rgba)
    return ImageOps.fit(flat.convert("RGB"), size, Image.LANCZOS)


def _image_tile(ctx):
    source = ctx.source
    if source is None:  # no picture: make motifs out of the theme colours
        source = Image.new("RGB", (400, 400), ctx.bg)
        d = ImageDraw.Draw(source, "RGBA")
        for i in range(28):
            x, y, r = ctx.rng.uniform(0, 400), ctx.rng.uniform(0, 400), ctx.rng.uniform(20, 110)
            _disc(d, x, y, r, outline=ctx.c(i) + (255,), width=int(4 + r / 9))
    half = max(4, int(round((250 - 120 * ctx.density) * ctx.unit)))
    sw, sh = source.size
    side = max(1, int(min(sw, sh) * ctx.rng.uniform(0.45, 0.8)))
    x = int(ctx.rng.uniform(0, sw - side + 1))
    y = int(ctx.rng.uniform(0, sh - side + 1))
    crop = _cover(source.crop((x, y, x + side, y + side)), (half, half), ctx.bg)
    q = np.asarray(crop.filter(ImageFilter.UnsharpMask(1.5, 80)), np.float32)
    ii, jj = np.mgrid[0:half, 0:half]
    q = np.where((ii > jj)[..., None], q, q.transpose(1, 0, 2))  # diagonal mirror
    tile = np.concatenate([q, q[:, ::-1]], axis=1)
    tile = np.concatenate([tile, tile[::-1]], axis=0)
    reps = (ctx.h // tile.shape[0] + 1, ctx.w // tile.shape[1] + 1, 1)
    return np.tile(tile, reps)[:ctx.h, :ctx.w].copy()


def _strand(rng, x, y, length, angle, n=20):
    """Gently curling polyline: a heading that bends and wobbles along the way."""
    t = np.linspace(0, 1, n)
    bend, wobble, phase = rng.normal(0, 0.9), rng.normal(0, 0.35), rng.uniform(0, TAU)
    a = angle + bend * t + wobble * np.sin(t * TAU * 1.3 + phase)
    step = length / (n - 1)
    return list(zip((x + np.cumsum(np.cos(a)) * step).tolist(), (y + np.cumsum(np.sin(a)) * step).tolist()))


def _hanji(ctx):
    w, h, u, rng = ctx.w, ctx.h, ctx.unit, ctx.rng
    bg = ctx.bg
    area = _area(w, h, u)
    dark_sheet = sum(bg) < 384
    pale = _mix(bg, _mix(ctx.c(0), (255, 255, 255), 0.45), 0.75) if dark_sheet else _mix(bg, (255, 255, 255), 0.95)
    deep = _mix(bg, (0, 0, 0), 0.6) if dark_sheet else _mix(ctx.c(0), (0, 0, 0), 0.1)

    # the sheet: cloudy where the pulp settled unevenly, then grain
    tone = np.zeros((h, w), np.float32)
    for cell, amp in ((520, 5.5), (170, 4.6), (55, 3.2), (16, 2.0)):
        tone += amp * _noise2(rng, w, h, max(2.0, cell * u))
    tone += 1.6 * _noise2(rng, w, h, max(1.5, 3 * u)) + rng.standard_normal((h, w), np.float32)
    # laid lines (fine, horizontal) and chain lines (wide, upright): wavy and patchy, never a crisp grid
    fade = np.clip(0.6 + _noise2(rng, w, h, max(4.0, 260 * u)), 0, 1)
    period = 7 * u
    if period >= 3:
        wave = np.arange(h, dtype=np.float32)[:, None] + 3 * u * _noise2(rng, w, h, max(4.0, 190 * u))
        tone += 1.6 * fade * np.sin(wave * (TAU / period))
    x = rng.uniform(0, 90) * u
    xs, sway = np.arange(w, dtype=np.float32), _fbm(rng, h, 4, 3)
    while x < w:
        dist = xs[None, :] - (x + 5 * u * sway[:, None]).astype(np.float32)
        lo, hi = max(0, int(x - 12 * u)), min(w, int(x + 12 * u) + 1)
        tone[:, lo:hi] += 2.2 * fade[:, lo:hi] * np.exp(-(dist[:, lo:hi] / max(1.0, 2 * u)) ** 2)
        x += rng.uniform(80, 120) * u
    img = np.asarray(bg, np.float32) + tone[..., None]

    def mask():
        im = Image.new("L", (w * SS, h * SS))
        return im, ImageDraw.Draw(im)

    def lay(im, colour, blur=0.0, mottle=None):
        im = im.reduce(SS)
        if blur >= 0.3:
            im = im.filter(ImageFilter.GaussianBlur(blur))
        alpha = np.asarray(im, np.float32) / 255
        _paint(img, alpha if mottle is None else np.clip(alpha * mottle, 0, 1), colour)

    su = u * SS

    def strands(layers, pale_share=0.56):
        """Draw (number, lengths, widths, alphas) layers into a pale and a deep mask."""
        (light, lightd), (shade, shaded) = mask(), mask()
        for number, lengths, widths, alphas in layers:
            for _ in range(int(number * area) + 4):
                x, y, a, s, t, o, pick = rng.random(7)
                pts = _strand(rng, x * w * SS, y * h * SS, (lengths[0] + (lengths[1] - lengths[0]) * s * s) * su, a * TAU)
                d = lightd if pick < pale_share else shaded
                thick = (widths[0] + (widths[1] - widths[0]) * t * t) * su
                alpha = alphas[0] + (alphas[1] - alphas[0]) * o
                # thinner and fainter toward both ends
                d.line(pts, fill=int(alpha * 0.55), width=max(1, round(thick * 0.55)), joint="curve")
                d.line(pts[4:-4], fill=int(alpha), width=max(1, round(thick)), joint="curve")
                if lengths[1] > 150:  # long fibres fray: a few fine filaments split off
                    for k in (5, 10, 14):
                        fx, fy = pts[k]
                        heading = math.atan2(pts[k + 1][1] - fy, pts[k + 1][0] - fx)
                        d.line(_strand(rng, fx, fy, rng.uniform(12, 40) * su, heading + rng.uniform(-0.8, 0.8), 8),
                               fill=int(alpha * 0.5), width=max(1, round(su * 0.6)))
        return light, shade

    # broad, faint, blurred wisps of pulp: the body of the sheet, under everything else
    light, shade = strands([(550 + 350 * ctx.density, (60, 260), (4, 14), (12, 42))])
    lay(light, pale, 2.2 * u)
    lay(shade, deep, 2.2 * u)
    # pressed petals and leaves, under the fibres so they sit inside the sheet
    count = int(round(max(0.0, ctx.density - 0.3) * 75 * area))
    if count:
        (petals, pd), (leaves, ld) = mask(), mask()
        shape = _petal_shape()
        cols = max(1, int(math.ceil(math.sqrt(count * w / h))))
        rows = (count + cols - 1) // cols
        # one per randomly chosen cell: scattered, without clumps
        for i, cell in enumerate(rng.permutation(cols * rows)[:count]):
            px = (cell % cols + rng.uniform(0, 1)) * w * SS / cols
            py = (cell // cols + rng.uniform(0, 1)) * h * SS / rows
            a = rng.uniform(0, TAU)
            if i % 3 == 2:  # leaf with a midrib and side veins
                length = rng.uniform(70, 130) * su
                ux, uy = math.cos(a), math.sin(a)
                t = np.linspace(0, 1, 24)
                half = length * 0.2 * np.sin(math.pi * t ** 0.8)
                side = np.concatenate([half, -half[::-1]])
                along = np.concatenate([t, t[::-1]]) * length
                ld.polygon(list(zip((px + along * ux - side * uy).tolist(),
                                    (py + along * uy + side * ux).tolist())), fill=int(rng.uniform(65, 135)))
                lw = _width(su, 1.6)
                ld.line((px - 14 * su * ux, py - 14 * su * uy, px + length * ux, py + length * uy), fill=175, width=lw)
                for k in (0.22, 0.4, 0.58, 0.74):
                    for s in (-0.75, 0.75):
                        ox, oy = px + length * k * ux, py + length * k * uy
                        ld.line((ox, oy, ox + length * 0.17 * math.cos(a + s), oy + length * 0.17 * math.sin(a + s)),
                                fill=145, width=max(1, lw // 2))
            else:  # a blossom of five petals, or one loose petal
                size = rng.uniform(17, 29) * su
                whole = i % 6 == 0
                for k in range(5 if whole else 1):
                    b = a + k * TAU / 5
                    qx, qy = shape[:, 0] * size * 0.9, (shape[:, 1] - 1) * size
                    pd.polygon(list(zip((px + qx * math.cos(b) - qy * math.sin(b)).tolist(),
                                        (py + qx * math.sin(b) + qy * math.cos(b)).tolist())),
                               fill=int(rng.uniform(70, 170)))
                if whole:
                    _disc(pd, px, py, size * 0.34, fill=205)
        mottle = 1 + 0.45 * _noise2(rng, w, h, max(2.0, 9 * u))  # thin and thick patches in the dried tissue
        lay(leaves, ctx.c(2), 1.1 * u, mottle)
        lay(petals, ctx.c(1), 1.1 * u, mottle)

    # mulberry fibres: a haze of hair-fine short ones, then fewer long ones that catch the eye
    light, shade = strands((
        (7000 + 5000 * ctx.density, (10, 60), (0.6, 1.3), (25, 90)),
        (450 + 500 * ctx.density, (60, 210), (0.9, 2.6), (55, 160)),
        (55 + 60 * ctx.density, (170, 420), (1.6, 4.0), (75, 180))))
    lay(light, pale, 0.5 * u)
    lay(shade, deep, 0.5 * u)

    # bark flecks: small ragged specks (tan on dark sheets so they show), a few drawn out into slivers
    bark, bd = mask()
    for _ in range(int((230 + 250 * ctx.density) * area) + 3):
        x, y, s, a = rng.random(4)
        r, stretch = (1.2 + 5.5 * s ** 3) * su, rng.uniform(1.2, 3.5)
        q = np.arange(8) * TAU / 8
        rad = r * rng.uniform(0.4, 1.3, 8)
        ex, ey = rad * np.cos(q) * stretch, rad * np.sin(q) * 0.7
        ca, sa = math.cos(a * TAU), math.sin(a * TAU)
        bd.polygon(list(zip((x * w * SS + ex * ca - ey * sa).tolist(), (y * h * SS + ex * sa + ey * ca).tolist())),
                   fill=int(rng.uniform(80, 190)))
    lay(bark, _mix(bg, ctx.c(0), 0.5) if dark_sheet else _mix(deep, (60, 35, 15), 0.35), 0.4 * u)
    return np.clip(img, 0, 255)


_DRAWERS = {
    "seigaiha": _seigaiha, "waves": _waves, "clouds": _clouds, "giwa": _giwa,
    "dancheong": _dancheong, "petals": _petals, "mountains": _mountains, "changsal": _changsal,
    "triangles": _triangles, "stars": _stars, "contours": _contours, "bamboo": _bamboo,
    "hologram": _hologram, "hanji": _hanji, "image_tile": _image_tile,
}
LABELS = {
    "seigaiha": "청해파", "waves": "물결", "clouds": "구름", "giwa": "기와",
    "dancheong": "단청", "petals": "꽃잎", "mountains": "수묵 산", "changsal": "창살",
    "triangles": "삼각", "stars": "별자리", "contours": "등고선", "bamboo": "대나무",
    "hologram": "홀로그램", "hanji": "한지", "image_tile": "그림 무늬",
}
KINDS = tuple(_DRAWERS)


# --- compositing -------------------------------------------------------------

_LINEAR = np.array([c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                    for c in (v / 255 for v in range(256))], np.float32)


def _luminance(arr):
    return (0.2126 * _LINEAR[arr[..., 0]] + 0.7152 * _LINEAR[arr[..., 1]]
            + 0.0722 * _LINEAR[arr[..., 2]])


def readable_fraction(rgb, foreground):
    """Share of pixels of a uint8 RGB array on which `foreground` has >= 4.5:1."""
    fg = float(_luminance(np.array(_rgb(foreground), np.uint8)))
    lum = _luminance(rgb)
    ratio = (np.maximum(lum, fg) + 0.05) / (np.minimum(lum, fg) + 0.05)
    return float(np.mean(ratio >= 4.5))


def render(pattern, scheme, size=(2560, 1440), source=None, background="pattern"):
    ctx = _Ctx(pattern, scheme, size, source)
    bg = np.asarray(ctx.bg, np.float32)
    if background in ("image", "both") and source is None:
        background = "pattern"  # nothing to lay underneath

    diff = np.zeros((ctx.h, ctx.w, 3), np.float32)
    if background in ("image", "both"):
        diff += _array(_cover(source, (ctx.w, ctx.h), ctx.bg)) - bg
    if background in ("pattern", "both"):
        kind = pattern.get("kind")
        if kind not in _DRAWERS:
            raise ValueError("unknown pattern kind: %r" % (kind,))
        diff += (_DRAWERS[kind](ctx) - bg) * (0.75 if background == "both" else 1.0)

    alpha = min(1.0, max(0.0, float(pattern.get("strength", 0.5))))
    if background == "none":
        alpha = 0.0
    while True:
        if alpha < 0.02:
            alpha = 0.0
        out = np.clip(diff * alpha + bg + 0.5, 0, 255).astype(np.uint8)
        if alpha == 0.0 or readable_fraction(out, scheme["foreground"]) >= 0.99:
            return Image.fromarray(out)
        alpha *= 0.8
