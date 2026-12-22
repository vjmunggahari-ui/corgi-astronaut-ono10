#!/usr/bin/env python3
"""Corgi Astronaut Slurping Ramen in Zero Gravity.

Deterministically renders one 1024x1024 PNG with the standard library
only: a cheerful corgi in a tiny spacesuit floats beside a round cabin
window over Earth, wrestling chopsticks while ramen noodles, broth
droplets and green onions drift away in zero gravity.

The scene is drawn as flat vector-style shapes on a 2x supersampled
raster (span fills, scanline ellipses/polygons, sampled beziers), then
box-downsampled for clean anti-aliased edges and written as a PNG via
zlib/struct. Fixed seed: every run is byte-identical.

Output: $MAKEFUN_OUTPUT_DIR/entry.png if set, else /output/entry.png.
"""

import math
import os
import random
import struct
import sys
import zlib

W = H = 1024
SS = 2                      # supersampling factor
SW = W * SS
SH = H * SS


def C(hexstr):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.px = bytearray(SW * SH * 3)
        self.clip = None    # (cx, cy, r) in supersampled coords
        self._tables = {}

    # -- low level -----------------------------------------------------
    def span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= SH:
            return
        if x0 > x1:
            x0, x1 = x1, x0
        x0 = max(0, int(math.ceil(x0)))
        x1 = min(SW - 1, int(math.floor(x1)))
        if self.clip is not None:
            cx, cy, r = self.clip
            dy = y - cy
            if abs(dy) > r:
                return
            half = math.sqrt(r * r - dy * dy)
            x0 = max(x0, int(math.ceil(cx - half)))
            x1 = min(x1, int(math.floor(cx + half)))
        if x1 < x0:
            return
        base = (y * SW + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.px[base:base + n * 3] = bytes(color) * n
        else:
            # per-channel translation tables: C-speed alpha blending
            key = (alpha, color)
            tables = self._tables.get(key)
            if tables is None:
                a = alpha / 255.0
                ia = 1.0 - a
                tables = tuple(
                    bytes(int(v * ia + c * a) for v in range(256))
                    for c in color)
                self._tables[key] = tables
            seg = self.px[base:base + n * 3]
            out = bytearray(n * 3)
            out[0::3] = seg[0::3].translate(tables[0])
            out[1::3] = seg[1::3].translate(tables[1])
            out[2::3] = seg[2::3].translate(tables[2])
            self.px[base:base + n * 3] = out

    def set_clip(self, cx, cy, r):
        self.clip = (cx * SS, cy * SS, r * SS) if r else None

    # -- shapes (coordinates in final-image pixels) --------------------
    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self.span(y, x0 * SS, x1 * SS, color, alpha)

    def vgrad(self, x0, y0, x1, y1, top, bottom):
        rows = int((y1 - y0) * SS)
        for i in range(rows):
            col = mix(top, bottom, i / max(1, rows - 1))
            self.span(int(y0 * SS) + i, x0 * SS, x1 * SS, col)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, 0.0, color, alpha)

    def ellipse(self, cx, cy, rx, ry, rot_deg, color, alpha=255):
        th = math.radians(rot_deg)
        ct, st = math.cos(th), math.sin(th)
        # scanline solution of the rotated ellipse quadratic
        ex = math.sqrt((rx * ct) ** 2 + (ry * st) ** 2)
        ey = math.sqrt((rx * st) ** 2 + (ry * ct) ** 2)
        a = (ct / rx) ** 2 + (st / ry) ** 2
        bq = 2.0 * ct * st * (1.0 / rx ** 2 - 1.0 / ry ** 2)
        cq = (st / rx) ** 2 + (ct / ry) ** 2
        y_lo = int((cy - ey) * SS)
        y_hi = int((cy + ey) * SS)
        for yy in range(y_lo, y_hi + 1):
            dy = yy / SS - cy
            disc = (bq * dy) ** 2 - 4.0 * a * (cq * dy * dy - 1.0)
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            xa = cx + (-bq * dy - sq) / (2.0 * a)
            xb = cx + (-bq * dy + sq) / (2.0 * a)
            self.span(yy, xa * SS, xb * SS, color, alpha)

    def polygon(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        y_lo, y_hi = int(min(ys) * SS), int(max(ys) * SS)
        n = len(pts)
        for yy in range(y_lo, y_hi + 1):
            y = yy / SS
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(yy, xs[i] * SS, xs[i + 1] * SS, color, alpha)

    def thick_line(self, pts, width, color, alpha=255):
        """Polyline with round joins: stamp circles along each segment."""
        r = width / 2.0
        step = max(1.5, r * 0.85)
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            dist = math.hypot(x2 - x1, y2 - y1)
            steps = max(1, int(dist / step))
            for s in range(steps + 1):
                t = s / steps
                self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t,
                            r, color, alpha)

    def bezier(self, p0, p1, p2, p3, width, color, alpha=255):
        pts = []
        for i in range(49):
            t = i / 48.0
            mt = 1.0 - t
            x = (mt ** 3 * p0[0] + 3 * mt * mt * t * p1[0]
                 + 3 * mt * t * t * p2[0] + t ** 3 * p3[0])
            y = (mt ** 3 * p0[1] + 3 * mt * mt * t * p1[1]
                 + 3 * mt * t * t * p2[1] + t ** 3 * p3[1])
            pts.append((x, y))
        self.thick_line(pts, width, color, alpha)
        return pts

    def arc(self, cx, cy, r, a0, a1, width, color, alpha=255):
        pts = []
        steps = max(8, int(math.radians(abs(a1 - a0)) * r / max(2.0, width * 0.45)))
        for i in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * i / steps)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.thick_line(pts, width, color, alpha)

    def ring(self, cx, cy, r, width, color, alpha=255):
        self.arc(cx, cy, r, 0, 360, width, color, alpha)

    def sparkle(self, cx, cy, r, color, alpha=255):
        pts = []
        for i in range(8):
            a = math.pi / 4 * i - math.pi / 2
            rad = r if i % 2 == 0 else r * 0.32
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        self.polygon(pts, color, alpha)

    # -- finish --------------------------------------------------------
    def downsample(self):
        """2x2 box average -> final RGB bytes."""
        px = self.px
        rowlen = SW * 3
        out = bytearray(W * H * 3)
        for y in range(H):
            r0 = (2 * y) * rowlen
            r1 = r0 + rowlen
            top = px[r0:r0 + rowlen]
            bot = px[r1:r1 + rowlen]
            # horizontal pair sums, then combine the two rows
            hs_top = [a + b for a, b in zip(top[0::2], top[1::2])]
            # top[0::2] mixes channels; do it per channel instead below
            del hs_top
            o = y * W * 3
            for ch in range(3):
                t = top[ch::3]
                b = bot[ch::3]
                vals = [(t[i] + t[i + 1] + b[i] + b[i + 1] + 2) >> 2
                        for i in range(0, SW, 2)]
                out[o + ch:o + W * 3:3] = bytes(vals)
        return bytes(out)


# ----------------------------------------------------------------------
# tiny 5x7 bitmap font for the cup label / patches
FONT = {
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "-": ["00000", "00000", "00000", "01110", "00000", "00000", "00000"],
    " ": ["00000"] * 7,
}


def draw_text(cv, text, cx, cy, scale, color, alpha=255):
    w = len(text) * 6 * scale - scale
    x = cx - w / 2.0
    y = cy - 3.5 * scale
    for ch in text:
        glyph = FONT.get(ch, FONT[" "])
        for row in range(7):
            for col in range(5):
                if glyph[row][col] == "1":
                    cv.rect(x + col * scale, y + row * scale,
                            x + (col + 1) * scale, y + (row + 1) * scale,
                            color, alpha)
        x += 6 * scale


# palette
INK = C("#22304a")
WALL_TOP, WALL_BOT = C("#2b4a67"), C("#16283e")
SPACE_TOP, SPACE_BOT = C("#0b1d3a"), C("#274b7a")
EARTH, EARTH_D = C("#2f7fd0"), C("#1d5da8")
LAND, LAND2 = C("#57b06a"), C("#8fce6e")
CLOUD = C("#ffffff")
SUIT, SUIT_SH = C("#f4f6f8"), C("#c9d4de")
ORANGE, ORANGE_D = C("#e8913a"), C("#c96f22")
CREAM = C("#fff3df")
PINK = C("#f6a8b8")
RED, RED_D = C("#d93a3a"), C("#a8232a")
BROTH = C("#f2b64f")
NOODLE, NOODLE_D = C("#ffd873"), C("#e8a83e")
TEAL = C("#2bb3a3")


def blob(cv, cx, cy, rx, ry, rot, color, rng, alpha=255):
    """Organic blob: a few overlapping ellipses."""
    cv.ellipse(cx, cy, rx, ry, rot, color, alpha)
    for _ in range(4):
        a = rng.uniform(0, math.tau)
        d = rng.uniform(0.35, 0.75)
        cv.ellipse(cx + math.cos(a) * rx * d, cy + math.sin(a) * ry * d,
                   rx * rng.uniform(0.35, 0.6), ry * rng.uniform(0.35, 0.6),
                   rot + rng.uniform(-30, 30), color, alpha)


def draw_window(cv, rng):
    cx, cy, r = 590, 405, 352
    # rim shadow + metal rim
    cv.circle(cx + 10, cy + 16, r + 34, C("#0d1b2c"), 160)
    cv.circle(cx, cy, r + 34, C("#8fa6b8"))
    cv.circle(cx, cy, r + 22, C("#c7d5df"))
    cv.circle(cx, cy, r + 8, C("#5d768c"))
    # space inside
    cv.set_clip(cx, cy, r)
    rows = int(2 * r * SS)
    for i in range(rows):
        t = i / rows
        col = mix(SPACE_TOP, SPACE_BOT, t ** 1.4)
        cv.span(int((cy - r) * SS) + i, (cx - r) * SS, (cx + r) * SS, col)
    # stars
    for _ in range(240):
        a = rng.uniform(0, math.tau)
        d = r * math.sqrt(rng.uniform(0, 1))
        x, y = cx + d * math.cos(a), cy + d * math.sin(a)
        s = rng.choice([1.2, 1.6, 2.2, 3.0])
        col = rng.choice([C("#ffffff"), C("#cfe6ff"), C("#ffe9b8")])
        cv.circle(x, y, s, col, rng.randint(140, 255))
    for _ in range(10):
        a = rng.uniform(0, math.tau)
        d = r * math.sqrt(rng.uniform(0, 0.8))
        cv.sparkle(cx + d * math.cos(a), cy + d * math.sin(a),
                   rng.uniform(7, 13), C("#ffffff"), 200)
    # moon
    cv.circle(828, 168, 32, C("#e8edf2"))
    cv.circle(817, 158, 7, C("#c9d2dc"))
    cv.circle(839, 180, 5, C("#c9d2dc"))
    cv.circle(831, 150, 4, C("#d5dde6"))
    # Earth: huge sphere whose limb arcs across the lower window
    ex, ey, er = 640, 905, 545
    cv.circle(ex, ey, er + 14, C("#7fd4ff"), 90)     # atmosphere glow
    cv.circle(ex, ey, er + 6, C("#a8e4ff"), 130)
    cv.circle(ex, ey, er, EARTH)
    # ocean shading toward the limb
    cv.arc(ex, ey, er - 26, 195, 345, 52, EARTH_D, 90)
    # continents
    blob(cv, 470, 560, 120, 62, -18, LAND, rng)
    blob(cv, 700, 520, 95, 55, 12, LAND2, rng)
    blob(cv, 860, 600, 105, 66, 25, LAND, rng)
    blob(cv, 585, 655, 80, 44, -8, LAND2, rng)
    blob(cv, 380, 660, 66, 40, 20, LAND2, rng)
    # tan highlands + clouds
    blob(cv, 520, 545, 52, 26, -14, C("#d9c27a"), rng, alpha=200)
    blob(cv, 735, 505, 44, 22, 10, C("#d9c27a"), rng, alpha=190)
    blob(cv, 845, 625, 48, 26, 22, C("#cbb26a"), rng, alpha=180)
    for (x, y, rx, ry, rot) in [(430, 610, 95, 20, -14), (660, 590, 120, 22, 8),
                                (820, 520, 80, 17, 18), (540, 710, 105, 20, -6),
                                (760, 690, 90, 18, 12), (350, 540, 60, 14, -20)]:
        blob(cv, x, y, rx * 0.8, ry, rot, CLOUD, rng, alpha=150)
    # sunlit limb highlight
    cv.arc(ex, ey, er - 4, 205, 335, 7, C("#d9f4ff"), 220)
    # tiny satellite drifting by
    cv.rect(268, 196, 300, 214, C("#d7e1ea"))
    cv.rect(222, 200, 264, 210, C("#3a6ea8"))
    cv.rect(304, 200, 346, 210, C("#3a6ea8"))
    cv.circle(284, 205, 5, RED)
    # glass reflection
    cv.polygon([(330, 120), (470, 90), (300, 560), (210, 520)],
               C("#ffffff"), 26)
    cv.polygon([(520, 80), (575, 78), (420, 480), (385, 470)],
               C("#ffffff"), 20)
    cv.set_clip(0, 0, 0)
    # rim bolts + inner shadow
    for i in range(12):
        a = math.tau * i / 12 + 0.13
        x, y = cx + (r + 20) * math.cos(a), cy + (r + 20) * math.sin(a)
        cv.circle(x, y, 9, C("#7d95a9"))
        cv.circle(x - 2, y - 2, 3.5, C("#e6eef5"))
    cv.arc(cx, cy, r - 3, 0, 360, 5, C("#0a1626"), 110)


def draw_cabin(cv, rng):
    cv.vgrad(0, 0, W, H, WALL_TOP, WALL_BOT)
    # wall panels
    for x in (0, 170, 855):
        cv.rect(x, 0, x + 4, H, C("#101f31"), 90)
    cv.rect(0, 905, W, 909, C("#101f31"), 90)
    # rivets
    for x in range(40, W, 86):
        cv.circle(x, 34, 5, C("#54708c"))
        cv.circle(x, 968, 5, C("#54708c"))
    for y in range(110, H, 110):
        cv.circle(34, y, 5, C("#54708c"))
        cv.circle(990, y, 5, C("#54708c"))
    # warm cabin lights
    for (x, y) in [(105, 120), (925, 105), (90, 850)]:
        cv.circle(x, y, 46, C("#ffd98a"), 42)
        cv.circle(x, y, 15, C("#ffe6b0"))
        cv.circle(x, y, 8, C("#fff6dc"))
    # control strip, bottom left
    cv.polygon([(48, 880), (300, 880), (282, 972), (48, 972)], C("#1d344d"))
    for i, col in enumerate([RED, C("#ffc94d"), TEAL, C("#5ab0ff")]):
        cv.circle(92 + i * 52, 922, 13, col)
        cv.circle(88 + i * 52, 918, 4, C("#ffffff"), 200)
    # floating sticky note with a paw doodle
    cv.polygon([(878, 812), (962, 796), (974, 878), (890, 894)], C("#ffe28a"))
    cv.ellipse(930, 852, 15, 12, -15, ORANGE_D)
    for (dx, dy) in [(-20, -16), (-7, -22), (7, -22), (20, -15)]:
        cv.circle(930 + dx, 852 + dy, 6, ORANGE_D)


def paw(cv, cx, cy, r, rot, glove, pad):
    cv.ellipse(cx, cy, r, r * 0.88, rot, glove)
    for i, a in enumerate((-52, -18, 18, 52)):
        th = math.radians(rot + a)
        cv.circle(cx + r * 0.82 * math.sin(th) * 1.0,
                  cy - r * 0.78 * math.cos(th), r * 0.34, glove)
    cv.ellipse(cx, cy + r * 0.18, r * 0.42, r * 0.34, rot, pad)


def draw_corgi(cv, rng):
    # ---- backpack (behind body, left) ----
    cv.ellipse(196, 640, 92, 150, 14, C("#b9c9d6"))
    cv.ellipse(188, 632, 78, 136, 14, SUIT_SH)
    cv.rect(150, 540, 224, 566, TEAL)
    cv.circle(187, 612, 17, RED)
    cv.circle(187, 612, 8, C("#ffd9d9"))
    cv.rect(158, 700, 216, 724, C("#ffc94d"))
    # antenna with blinking tip
    cv.thick_line([(205, 525), (128, 438)], 7, C("#8fa6b8"))
    cv.circle(124, 432, 13, RED)
    cv.circle(120, 428, 4.5, C("#ffffff"))

    # ---- far leg + boot (kicking, lower left) ----
    cv.thick_line([(330, 790), (262, 862)], 74, SUIT_SH)
    cv.ellipse(238, 884, 62, 40, -32, SUIT)
    cv.ellipse(214, 902, 46, 30, -32, ORANGE)
    cv.ellipse(200, 912, 30, 19, -32, ORANGE_D)

    # ---- body: chubby suit, tilted as it floats ----
    cv.ellipse(392, 700, 196, 168, -16, SUIT_SH)          # shade edge
    cv.ellipse(386, 690, 192, 164, -16, SUIT)
    cv.ellipse(340, 760, 130, 96, -16, C("#ffffff"))      # belly light
    # suit stripes + belt
    cv.arc(386, 690, 168, 118, 196, 20, ORANGE)
    cv.arc(386, 690, 140, 122, 190, 13, TEAL)
    # chest control panel
    cv.polygon([(452, 636), (548, 612), (566, 700), (470, 726)], C("#33506e"))
    cv.polygon([(462, 646), (540, 626), (554, 692), (476, 714)], C("#223c57"))
    for i, col in enumerate([RED, C("#ffc94d"), TEAL]):
        cv.circle(488 + i * 30, 656 - i * 7, 10, col)
        cv.circle(485 + i * 30, 653 - i * 7, 3.5, C("#ffffff"), 210)
    cv.rect(478, 682, 540, 690, C("#7fd4ff"))
    # mission patch: ramen bowl
    cv.circle(322, 688, 34, C("#274b7a"))
    cv.ring(322, 688, 34, 5, C("#ffc94d"))
    cv.polygon([(300, 688), (344, 688), (336, 708), (308, 708)], RED)
    cv.ellipse(322, 688, 22, 6, 0, NOODLE)
    cv.bezier((312, 682), (308, 670), (318, 668), (316, 658), 4, CLOUD)
    cv.bezier((330, 682), (326, 670), (336, 668), (334, 658), 4, CLOUD)

    # ---- near leg + boot (lower right, toes wiggling) ----
    cv.thick_line([(478, 806), (548, 862)], 78, SUIT)
    cv.ellipse(580, 882, 66, 42, 18, SUIT)
    cv.ellipse(606, 896, 48, 31, 18, ORANGE)
    cv.ellipse(622, 904, 30, 19, 18, ORANGE_D)
    # zero-g motion arcs by the boots
    cv.arc(238, 884, 86, 130, 215, 6, C("#9fd8ff"), 150)
    cv.arc(580, 882, 92, -30, 45, 6, C("#9fd8ff"), 150)

    # ---- far arm waving (upper left) ----
    cv.thick_line([(300, 612), (188, 528), (128, 436)], 62, SUIT_SH)
    cv.thick_line([(300, 606), (192, 524), (134, 436)], 56, SUIT)
    cv.arc(196, 516, 32, 0, 360, 11, ORANGE)
    paw(cv, 122, 412, 46, -18, SUIT, PINK)

    # ---- head inside the helmet ----
    hx, hy = 372, 408
    # ears (big corgi triangles, tips flopping in zero-g)
    cv.polygon([(268, 330), (238, 168), (356, 262)], ORANGE_D)
    cv.polygon([(282, 316), (262, 202), (338, 264)], ORANGE)
    cv.polygon([(288, 300), (276, 224), (326, 266)], PINK)
    cv.polygon([(470, 318), (520, 164), (396, 254)], ORANGE_D)
    cv.polygon([(458, 304), (498, 198), (406, 258)], ORANGE)
    cv.polygon([(450, 288), (482, 218), (420, 260)], PINK)
    # face
    cv.ellipse(hx, hy, 152, 138, -4, ORANGE)
    cv.ellipse(hx - 6, hy + 58, 104, 86, -4, CREAM)       # white blaze/muzzle
    cv.ellipse(hx - 88, hy + 30, 52, 62, 18, C("#f7b25e"))   # cheek light
    cv.ellipse(hx + 92, hy + 26, 48, 58, -16, C("#f7b25e"))
    # forehead tuft
    cv.polygon([(hx - 34, hy - 128), (hx - 6, hy - 168), (hx + 8, hy - 130)],
               ORANGE)
    cv.polygon([(hx + 2, hy - 130), (hx + 38, hy - 162), (hx + 42, hy - 124)],
               ORANGE)
    # blush + freckles
    cv.ellipse(hx - 104, hy + 62, 30, 17, -8, PINK, 190)
    cv.ellipse(hx + 108, hy + 56, 28, 16, 8, PINK, 190)
    for (dx, dy) in [(-72, 44), (-58, 54), (66, 40), (80, 50)]:
        cv.circle(hx + dx, hy + dy, 3.2, ORANGE_D, 170)
    # eyes: big, shiny, glancing right toward the noodles
    for ex in (hx - 62, hx + 58):
        cv.ellipse(ex, hy - 22, 27, 34, 0, C("#ffffff"))
        cv.ellipse(ex + 9, hy - 14, 19, 25, 0, C("#4a2c17"))
        cv.ellipse(ex + 10, hy - 13, 13, 18, 0, C("#20140c"))
        cv.circle(ex + 16, hy - 26, 7, C("#ffffff"))
        cv.circle(ex + 3, hy - 2, 3.6, C("#ffffff"), 220)
    # happy raised brows
    cv.arc(hx - 62, hy - 58, 30, 205, 320, 8, ORANGE_D)
    cv.arc(hx + 58, hy - 60, 30, 215, 330, 8, ORANGE_D)
    # nose + open slurping mouth with tongue
    cv.ellipse(hx + 6, hy + 44, 30, 21, 0, C("#33302e"))
    cv.ellipse(hx - 4, hy + 36, 11, 6, -18, C("#7a7470"))
    cv.ellipse(hx + 14, hy + 96, 44, 34, 6, C("#7c2d35"))     # mouth
    cv.ellipse(hx + 16, hy + 112, 30, 20, 6, C("#e56b7f"))    # tongue
    cv.ellipse(hx + 8, hy + 104, 13, 8, -14, C("#f49bab"))
    cv.polygon([(hx - 18, hy + 74), (hx + 2, hy + 72), (hx - 8, hy + 92)],
               C("#ffffff"))                                   # fang
    cv.arc(hx + 6, hy + 62, 52, 18, 96, 7, C("#8a4d1d"))       # smile line

    # ---- helmet glass + collar ----
    cv.circle(hx, hy - 6, 212, C("#bfe6ff"), 34)
    cv.ring(hx, hy - 6, 212, 13, C("#e8f2f8"))
    cv.ring(hx, hy - 6, 212, 6, TEAL, 70)
    cv.arc(hx, hy - 6, 196, 128, 196, 15, C("#ffffff"), 205)  # main glint
    cv.arc(hx, hy - 6, 178, 140, 178, 8, C("#ffffff"), 150)
    cv.arc(hx, hy - 6, 196, -38, 8, 10, C("#ffffff"), 110)
    cv.sparkle(hx - 150, hy - 138, 17, C("#ffffff"), 235)
    # collar ring at helmet base
    cv.ellipse(hx + 8, hy + 200, 104, 26, -4, C("#7d95a9"))
    cv.ellipse(hx + 8, hy + 193, 104, 24, -4, C("#b9c9d6"))
    cv.ellipse(hx + 8, hy + 191, 84, 17, -4, C("#d7e1ea"))
    # air hose from collar to backpack
    cv.bezier((268, 588), (196, 640), (210, 724), (292, 748), 17,
              C("#9db4c6"))
    cv.bezier((268, 588), (196, 640), (210, 724), (292, 748), 8,
              C("#c7d5df"))

    # ---- near arm reaching to the chopsticks ----
    cv.thick_line([(520, 700), (612, 664), (668, 606)], 64, SUIT_SH)
    cv.thick_line([(522, 692), (614, 656), (668, 602)], 57, SUIT)
    cv.arc(630, 640, 27, 0, 360, 10, ORANGE)
    paw(cv, 682, 592, 42, 24, SUIT, PINK)
    return (hx + 20, hy + 96)   # mouth point for the noodle strands


def draw_ramen(cv, rng, mouth):
    cx, cy = 742, 700           # cup centre (rim)
    # soft shadow blob behind cup (float cue)
    cv.ellipse(cx + 26, cy + 150, 128, 34, -6, C("#0d1b2c"), 90)
    # chopsticks first (behind paw tips, over cup): held at paw ~(682,592)
    cv.thick_line([(668, 572), (806, 700)], 11, C("#7a4a20"))
    cv.thick_line([(690, 588), (824, 686)], 11, C("#8a5a2b"))
    cv.thick_line([(668, 572), (806, 700)], 4, C("#c98d4b"))
    # noodle strands lifted by the sticks, looping to the mouth
    mx, my = mouth
    for i, (ox, oy, lift) in enumerate([(0, 0, 0), (-16, 10, 26),
                                        (14, 14, -18), (-6, 24, 48)]):
        col = NOODLE if i % 2 == 0 else NOODLE_D
        cv.bezier((812 + ox, 694 + oy), (688 + ox, 548 - lift),
                  (596, 586 + lift), (mx + 96 + ox, my + 34 + oy), 8.5 - i, col)
        cv.bezier((mx + 96 + ox, my + 34 + oy), (mx + 52, my - 16 + lift // 2),
                  (mx + 30, my + 26), (mx + ox * 0.4, my + oy * 0.5),
                  8.5 - i, col)
    # a runaway strand escaping upward with a droplet on its end
    cv.bezier((770, 672), (820, 540), (740, 452), (812, 372), 8, NOODLE)
    cv.bezier((812, 372), (852, 330), (830, 292), (866, 262), 7, NOODLE_D)
    cv.circle(872, 254, 13, BROTH)
    cv.circle(867, 249, 4.5, C("#ffffff"), 220)

    # ---- cup body ----
    cv.polygon([(cx - 118, cy), (cx + 118, cy), (cx + 88, cy + 168),
                (cx - 88, cy + 168)], RED_D)
    cv.polygon([(cx - 118, cy), (cx + 118, cy), (cx + 96, cy + 140),
                (cx - 100, cy + 140)], RED)
    cv.polygon([(cx - 118, cy), (cx - 52, cy), (cx - 62, cy + 150),
                (cx - 92, cy + 162)], C("#ef5b4d"))          # side light
    # label band + text + paw
    cv.polygon([(cx - 104, cy + 58), (cx + 104, cy + 58), (cx + 96, cy + 118),
                (cx - 96, cy + 118)], CREAM)
    draw_text(cv, "RAMEN", cx + 14, cy + 82, 4.6, RED_D)
    draw_text(cv, "ZERO-G", cx, cy + 140, 3.0, C("#ffe9b8"))
    cv.ellipse(cx - 82, cy + 90, 11, 9, -12, ORANGE)
    for (dx, dy) in [(-16, -13), (-5, -18), (6, -18), (16, -12)]:
        cv.circle(cx - 82 + dx * 0.8, cy + 90 + dy * 0.8, 4.2, ORANGE)
    # rim + broth surface
    cv.ellipse(cx, cy, 122, 40, 0, C("#f7e3c2"))
    cv.ellipse(cx, cy, 110, 34, 0, BROTH)
    cv.ellipse(cx - 30, cy - 4, 62, 20, -4, C("#f7c96e"))
    # noodle mound swirls on the surface
    for (x, y, r) in [(cx - 58, cy - 6, 30), (cx + 6, cy - 12, 36),
                      (cx + 62, cy - 2, 28), (cx - 16, cy + 8, 30)]:
        cv.ellipse(x, y, r, r * 0.42, 0, NOODLE)
        cv.arc(x, y, r * 0.62, 180, 360, 5, NOODLE_D)
        cv.arc(x, y, r * 0.34, 0, 200, 4.5, NOODLE_D)
    # halved egg
    cv.ellipse(cx + 66, cy - 16, 30, 21, -18, C("#ffffff"))
    cv.ellipse(cx + 66, cy - 16, 15, 11, -18, C("#ffb02e"))
    cv.ellipse(cx + 61, cy - 20, 6, 4, -18, C("#ffd873"))
    # narutomaki swirl
    cv.circle(cx - 78, cy - 14, 19, C("#ffffff"))
    cv.ring(cx - 78, cy - 14, 19, 4, PINK)
    cv.arc(cx - 78, cy - 14, 11, 0, 300, 5, C("#ef7d9b"))
    cv.arc(cx - 78, cy - 14, 5, 120, 420, 4, C("#ef7d9b"))
    # green onions on top
    for _ in range(16):
        x = cx + rng.uniform(-92, 92)
        y = cy + rng.uniform(-20, 16)
        cv.ring(x, y, rng.uniform(4, 6.5), 3, C("#4caf50"))
    # steam curls drifting sideways (zero-g!)
    cv.bezier((cx - 60, cy - 44), (cx - 96, cy - 92), (cx - 30, cy - 116),
              (cx - 66, cy - 160), 7, C("#ffffff"), 130)
    cv.bezier((cx + 34, cy - 48), (cx + 6, cy - 98), (cx + 70, cy - 118),
              (cx + 40, cy - 164), 7, C("#ffffff"), 110)


def draw_floaters(cv, rng):
    # broth droplets: glossy orbs escaping in every direction
    drops = [(560, 356, 17), (618, 452, 12), (512, 612, 14), (886, 520, 15),
             (926, 646, 11), (648, 300, 10), (452, 250, 12), (902, 392, 9),
             (586, 806, 12), (838, 842, 14)]
    for (x, y, r) in drops:
        cv.circle(x, y, r, BROTH)
        cv.circle(x - r * 0.35, y - r * 0.38, r * 0.34, C("#ffffff"), 225)
        cv.arc(x, y, r - 2, 25, 105, 3.5, C("#c9822e"), 160)
    # floating green-onion rings
    for (x, y, r) in [(600, 540, 10), (876, 448, 9), (500, 420, 8),
                      (700, 872, 10), (920, 756, 8)]:
        cv.ring(x, y, r, 5, C("#4caf50"))
        cv.ring(x, y, r, 2, C("#8fce6e"))
    # sparkles + tiny hearts of joy
    for (x, y, r) in [(150, 250, 15), (930, 210, 13), (540, 150, 12),
                      (118, 660, 12), (952, 560, 11)]:
        cv.sparkle(x, y, r, C("#ffe28a"), 230)
    for (x, y, s) in [(196, 330, 13), (884, 700, 11)]:
        cv.circle(x - s * 0.45, y - s * 0.3, s * 0.55, C("#f27d9b"))
        cv.circle(x + s * 0.45, y - s * 0.3, s * 0.55, C("#f27d9b"))
        cv.polygon([(x - s, y - s * 0.1), (x + s, y - s * 0.1),
                    (x, y + s * 1.15)], C("#f27d9b"))


def render():
    rng = random.Random(20261222)
    cv = Canvas()
    draw_cabin(cv, rng)
    draw_window(cv, rng)
    mouth = draw_corgi(cv, rng)
    draw_ramen(cv, rng, mouth)
    draw_floaters(cv, rng)
    # gentle vignette strips
    for i in range(26):
        a = int(90 * (1 - i / 26) ** 2)
        cv.rect(0, i * 2, W, i * 2 + 2, C("#060d18"), a)
        cv.rect(0, H - i * 2 - 2, W, H - i * 2, C("#060d18"), a)
        cv.rect(i * 2, 0, i * 2 + 2, H, C("#060d18"), a)
        cv.rect(W - i * 2 - 2, 0, W - i * 2, H, C("#060d18"), a)
    return cv.downsample()


def write_png(path, rgb):
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as fh:
        fh.write(png)
    return len(png)


def main():
    rgb = render()
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    try:
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "entry.png")
        size = write_png(path, rgb)
    except OSError:
        path = os.path.join(os.getcwd(), "entry.png")
        size = write_png(path, rgb)
    print(f"wrote {path} ({W}x{H}, {size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
