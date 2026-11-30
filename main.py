#!/usr/bin/env python3
"""Kitten in a Sunlit Cardboard Box -- cutest cat picture, drawn from scratch.

Pure Python standard library only (no PIL / numpy / network). A small
software rasterizer draws flat-vector shapes into an RGB bytearray and
encodes a PNG with zlib + struct. Deterministic: fixed constants, no
randomness, no time -- two runs produce byte-identical output.

Writes /output/entry.png (1024x1024, < 1 MiB).
"""
import math
import os
import struct
import zlib

W = H = 1024

# ---------------------------------------------------------------- palette
CREAM_BG_TOP = (253, 235, 215)
CREAM_BG_BOT = (246, 200, 159)
SUNBEAM = (255, 248, 225)
FUR = (251, 227, 194)          # kitten cream
FUR_SHADE = (244, 205, 158)    # soft shading on fur
ORANGE = (240, 178, 110)       # light orange patches / ear tips
ORANGE_DARK = (226, 150, 84)
PINK = (244, 164, 170)         # inner ear / blush
PINK_DEEP = (232, 120, 130)
NOSE = (228, 120, 130)
EYE = (74, 50, 38)
WHITE = (255, 255, 255)
BOX = (176, 122, 69)           # cardboard front
BOX_LIGHT = (201, 143, 86)     # flaps / top rim
BOX_DARK = (146, 96, 52)       # box inside / shadow
BOX_EDGE = (120, 76, 40)
YARN = (217, 79, 61)
YARN_DARK = (178, 52, 40)
HEART = (240, 130, 145)

buf = bytearray(W * H * 3)


def _set(x, y, color):
    i = (y * W + x) * 3
    buf[i] = color[0]
    buf[i + 1] = color[1]
    buf[i + 2] = color[2]


def _blend(x, y, color, a):
    """Alpha-over blend one pixel (a in 0..1)."""
    if a <= 0.0:
        return
    if a >= 1.0:
        _set(x, y, color)
        return
    i = (y * W + x) * 3
    buf[i] = int(buf[i] + (color[0] - buf[i]) * a)
    buf[i + 1] = int(buf[i + 1] + (color[1] - buf[i + 1]) * a)
    buf[i + 2] = int(buf[i + 2] + (color[2] - buf[i + 2]) * a)


def fill_span(y, x0, x1, color, a=1.0):
    """Fill [x0, x1) on row y. x0/x1 may be floats (edge AA at 0.5)."""
    if y < 0 or y >= H:
        return
    lo = int(math.floor(x0))
    hi = int(math.ceil(x1))
    if hi <= 0 or lo >= W:
        return
    if a < 1.0:
        for x in range(max(lo, 0), min(hi, W)):
            _blend(x, y, color, a)
        return
    # solid: edge pixels get a half blend, interior is a fast slice fill
    c0, c1, c2 = color
    lo_c = max(lo, 0)
    hi_c = min(hi, W)
    if lo_c < hi_c:
        i0 = (y * W + lo_c) * 3
        n = hi_c - lo_c
        buf[i0:i0 + 3 * n] = bytes((c0, c1, c2)) * n
    if lo != x0 and 0 <= lo < W:  # left fractional edge
        _blend(lo, y, color, 0.5)
    if hi != x1 and 0 <= hi - 1 < W and hi - 1 != lo:  # right edge
        _blend(hi - 1, y, color, 0.5)


def ellipse(cx, cy, rx, ry, color, a=1.0):
    """Filled ellipse, scanline by scanline."""
    y0 = max(0, int(math.floor(cy - ry)))
    y1 = min(H - 1, int(math.ceil(cy + ry)))
    for y in range(y0, y1 + 1):
        t = (y + 0.5 - cy) / ry
        if abs(t) >= 1.0:
            continue
        dx = rx * math.sqrt(1.0 - t * t)
        fill_span(y, cx - dx, cx + dx, color, a)


def circle(cx, cy, r, color, a=1.0):
    ellipse(cx, cy, r, r, color, a)


def polygon(points, color, a=1.0):
    """Filled polygon via scanline edge intersections."""
    ys = [p[1] for p in points]
    y0 = max(0, int(math.floor(min(ys))))
    y1 = min(H - 1, int(math.ceil(max(ys))))
    n = len(points)
    for y in range(y0, y1 + 1):
        yc = y + 0.5
        xs = []
        for i in range(n):
            x1, y1p = points[i]
            x2, y2p = points[(i + 1) % n]
            if (y1p <= yc < y2p) or (y2p <= yc < y1p):
                t = (yc - y1p) / (y2p - y1p)
                xs.append(x1 + t * (x2 - x1))
        xs.sort()
        for k in range(0, len(xs) - 1, 2):
            fill_span(y, xs[k], xs[k + 1], color, a)


def rounded_rect(x0, y0, x1, y1, r, color, a=1.0):
    polygon([(x0 + r, y0), (x1 - r, y0), (x1, y0 + r), (x1, y1 - r),
             (x1 - r, y1), (x0 + r, y1), (x0, y1 - r), (x0, y0 + r)],
            color, a)
    for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                   (x0 + r, y1 - r), (x1 - r, y1 - r)):
        circle(cx, cy, r, color, a)


def thick_line(x0, y0, x1, y1, w, color, a=1.0):
    """A line as a thin rotated rectangle (plus round caps)."""
    dx, dy = x1 - x0, y1 - y0
    L = math.hypot(dx, dy)
    if L == 0:
        return
    nx, ny = -dy / L * w / 2.0, dx / L * w / 2.0
    polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
             (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color, a)
    circle(x0, y0, w / 2.0, color, a)
    circle(x1, y1, w / 2.0, color, a)


def arc(cx, cy, r, a0, a1, w, color, a=1.0):
    """Thin arc drawn as a chain of small dots (flat, cute)."""
    steps = max(8, int(abs(a1 - a0) * r / 4))
    for i in range(steps + 1):
        t = a0 + (a1 - a0) * i / steps
        circle(cx + r * math.cos(t), cy + r * math.sin(t), w / 2.0, color, a)


def heart(cx, cy, s, color, a=1.0):
    """Small heart: two circles + a triangle."""
    circle(cx - 0.45 * s, cy - 0.25 * s, 0.5 * s, color, a)
    circle(cx + 0.45 * s, cy - 0.25 * s, 0.5 * s, color, a)
    polygon([(cx - 0.92 * s, cy - 0.15 * s), (cx + 0.92 * s, cy - 0.15 * s),
             (cx, cy + 0.95 * s)], color, a)


# ------------------------------------------------------------------ scene
def background():
    # vertical warm gradient, cream -> apricot
    for y in range(H):
        t = y / (H - 1)
        c = tuple(int(CREAM_BG_TOP[i] + (CREAM_BG_BOT[i] - CREAM_BG_TOP[i]) * t)
                  for i in range(3))
        i0 = y * W * 3
        buf[i0:i0 + W * 3] = bytes(c) * W
    # soft diagonal sunbeam from the top-left
    polygon([(60, -20), (560, -20), (240, H + 20), (-20, H + 20)],
            SUNBEAM, a=0.20)
    polygon([(300, -20), (700, -20), (420, H + 20), (120, H + 20)],
            SUNBEAM, a=0.12)


def box():
    # open flaps sticking out sideways behind the kitten
    polygon([(252, 668), (168, 560), (300, 528), (336, 664)], BOX_LIGHT)
    polygon([(772, 668), (856, 560), (724, 528), (688, 664)], BOX_LIGHT)
    polygon([(252, 668), (168, 560), (300, 528), (336, 664)], BOX_DARK, a=0.15)
    # box front face
    rounded_rect(250, 640, 774, 950, 18, BOX)
    # top opening (dark inside) as a shallow ellipse peeking above the rim
    ellipse(512, 648, 262, 34, BOX_DARK)
    # rim highlight + bottom shade
    fill_span(644, 252, 772, BOX_LIGHT, a=0.85)
    polygon([(250, 900), (774, 900), (774, 950), (250, 950)], BOX_DARK, a=0.25)
    # tape strip down the middle of the front
    polygon([(492, 660), (532, 660), (532, 950), (492, 950)], BOX_LIGHT, a=0.45)
    # little "fragile" heart stamp on the box (left of the yarn ball)
    heart(336, 852, 26, PINK_DEEP, a=0.85)


def yarn_ball():
    cx, cy, r = 812, 858, 92
    circle(cx, cy, r, YARN)
    # wrap lines: arcs clipped by the ball (draw, then re-cover outside)
    for k, (rr, a0, a1) in enumerate(((70, 0.3, 2.6), (52, 2.8, 5.4),
                                     (84, 3.6, 5.9), (36, 0.9, 3.4))):
        arc(cx, cy, rr, a0, a1, 7, YARN_DARK, a=0.8)
    # shading crescent
    ellipse(cx + 34, cy + 30, 58, 44, YARN_DARK, a=0.25)
    # highlight
    ellipse(cx - 34, cy - 36, 34, 22, WHITE, a=0.35)
    # loose thread: a smooth S-curve from the ball up to the kitten's paw
    _bezier_thread([(742, 812), (690, 756), (648, 742), (604, 722)], 6,
                   YARN_DARK)


def _bezier_thread(points, w, color, a=0.9):
    """Sample a cubic Bezier as a chain of dots (a loose yarn thread)."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points
    steps = 60
    for i in range(steps + 1):
        t = i / steps
        mt = 1 - t
        x = (mt ** 3 * x0 + 3 * mt * mt * t * x1
             + 3 * mt * t * t * x2 + t ** 3 * x3)
        y = (mt ** 3 * y0 + 3 * mt * mt * t * y1
             + 3 * mt * t * t * y2 + t ** 3 * y3)
        circle(x, y, w / 2.0, color, a)


def kitten():
    # ---- ears: tall, clearly visible above the big round head
    # left ear
    polygon([(316, 348), (372, 148), (486, 306)], ORANGE)
    polygon([(344, 322), (382, 196), (456, 292)], PINK)
    # right ear
    polygon([(708, 348), (652, 148), (538, 306)], ORANGE)
    polygon([(680, 322), (642, 196), (568, 292)], PINK)
    # ---- head: big round cream face
    circle(512, 478, 254, FUR)
    # soft shading at the bottom of the face
    ellipse(512, 648, 190, 82, FUR_SHADE, a=0.22)
    # small orange patch straddling the head's upper-left outline (calico spot)
    ellipse(332, 300, 56, 42, ORANGE, a=0.95)
    # forehead stripes (soft, kitten-like)
    for dx in (-46, 0, 46):
        thick_line(512 + dx - 8, 252, 512 + dx + 8, 302, 12, ORANGE, a=0.55)
    # ---- blush cheeks
    ellipse(336, 592, 52, 30, PINK, a=0.55)
    ellipse(688, 592, 52, 30, PINK, a=0.55)
    # ---- eyes: big, round, sparkling
    for ex in (408, 616):
        circle(ex, 486, 58, EYE)
        circle(ex - 19, 465, 21, WHITE)          # main sparkle
        circle(ex + 17, 503, 9, WHITE, a=0.9)    # secondary sparkle
    # ---- nose + mouth
    polygon([(494, 556), (530, 556), (512, 578)], NOSE)
    arc(512, 566, 26, 0.15 * math.pi, 0.85 * math.pi, 6, (150, 90, 80), a=0.9)
    # ---- whiskers (thin, soft)
    for (x0, y0, x1, y1) in ((330, 540, 224, 512), (330, 566, 226, 566),
                             (330, 592, 230, 622), (694, 540, 800, 512),
                             (694, 566, 798, 566), (694, 592, 794, 622)):
        thick_line(x0, y0, x1, y1, 4, (190, 150, 120), a=0.65)
    # ---- paws gripping the box rim, below the chin so they read on the brown
    for px in (420, 604):
        ellipse(px, 734, 60, 30, FUR_SHADE, a=0.5)   # soft shadow under paw
        ellipse(px, 728, 58, 28, FUR)
        thick_line(px - 18, 748, px - 18, 736, 4, FUR_SHADE, a=0.7)
        thick_line(px + 18, 748, px + 18, 736, 4, FUR_SHADE, a=0.7)


def floating_bits():
    # little hearts drifting in the light
    heart(168, 268, 24, HEART, a=0.9)
    heart(872, 220, 20, HEART, a=0.85)
    heart(906, 420, 16, PINK, a=0.8)
    heart(150, 470, 15, PINK, a=0.75)
    # light dust motes
    for (x, y, r, a) in ((240, 180, 7, 0.5), (760, 130, 6, 0.45),
                         (880, 560, 7, 0.4), (120, 620, 6, 0.4),
                         (660, 90, 5, 0.5), (300, 90, 5, 0.4)):
        circle(x, y, r, WHITE, a=a)


def vignette():
    # gentle darkening toward the corners (precomputed per-row factors)
    cx, cy = W / 2.0, H / 2.0
    maxd = math.hypot(cx, cy)
    for y in range(H):
        dy = (y - cy) / maxd
        row = y * W * 3
        for x in range(W):
            dx = (x - cx) / maxd
            d = math.sqrt(dx * dx + dy * dy)
            if d > 0.62:
                f = 1.0 - 0.10 * ((d - 0.62) / 0.38) ** 2
                i = row + x * 3
                buf[i] = int(buf[i] * f)
                buf[i + 1] = int(buf[i + 1] * f)
                buf[i + 2] = int(buf[i + 2] * f)


def encode_png(rgb, w, h):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = bytearray()
    stride = w * 3
    for y in range(h):
        raw.append(0)  # filter: none
        raw += rgb[y * stride:(y + 1) * stride]
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
            + chunk(b"IEND", b""))


def main():
    background()
    box()
    yarn_ball()
    kitten()
    floating_bits()
    vignette()
    os.makedirs("/output", exist_ok=True)
    png = encode_png(buf, W, H)
    with open("/output/entry.png", "wb") as f:
        f.write(png)
    print(f"wrote /output/entry.png ({len(png)} bytes)")


if __name__ == "__main__":
    main()
