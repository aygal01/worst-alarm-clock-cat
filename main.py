#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat.

A single caption-free cartoon rendered with nothing but the Python
standard library: a frantic twin-bell alarm clock throws a megaphone,
cymbals, a tiny trumpet and a confetti cannon at an orange cat who is
sleeping through all of it in an eye mask and earplugs.

The picture is drawn at twice its final size with simple flat-colour
shapes, then box-downsampled, which gives clean anti-aliased edges.
Output is deterministic: /output/entry.png, 1024x1024.
"""

import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor


def C(hexstr):
    return tuple(int(hexstr[i:i + 2], 16) for i in (1, 3, 5))


# palette -----------------------------------------------------------------
INK = C("#33272e")        # warm near-black outline
WALL_TOP = C("#cdeee2")
WALL_BOT = C("#8fd0c2")
FLOOR = C("#c98a5a")
FLOOR_D = C("#a96f43")
RUG = C("#6c4ab0")
RUG_D = C("#573a94")
RUG_L = C("#8a68c9")
CREAM = C("#fff3d6")
RED = C("#e63946")
RED_D = C("#b81f30")
GOLD = C("#f6bd2f")
GOLD_D = C("#d99a12")
NAVY = C("#274156")
CAT = C("#f28c28")
CAT_D = C("#d96f12")
CAT_L = C("#ffb25e")
BELLY = C("#ffe3c2")
PINK = C("#ff8fab")
TEAL = C("#12808a")
TEAL_D = C("#0b5e66")
PURPLE = C("#7b4bb7")
SKY_TOP = C("#ffd9a0")
SKY_BOT = C("#ff9e7d")
SUN = C("#fff3b0")
WHITE = C("#ffffff")
SWEAT = C("#7fd4f7")
SHADOW = C("#3a2b4d")


class Canvas:
    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.px = bytearray(self.w * self.h * 3)

    # low level -----------------------------------------------------------
    def _span(self, y, x0, x1, color, alpha=255):
        """Fill horizontal span [x0, x1) on row y (supersampled coords)."""
        if y < 0 or y >= self.h:
            return
        x0 = max(0, x0)
        x1 = min(self.w, x1)
        if x1 <= x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0
        if alpha >= 255:
            self.px[i:i + n * 3] = bytes(color) * n
        else:
            a = alpha / 255.0
            b = 1.0 - a
            r, g, bl = color
            px = self.px
            for j in range(i, i + n * 3, 3):
                px[j] = int(px[j] * b + r * a)
                px[j + 1] = int(px[j + 1] * b + g * a)
                px[j + 2] = int(px[j + 2] * b + bl * a)

    # shapes (all coordinates in final 1024 space) ------------------------
    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(int(y0 * SS), int(y1 * SS)):
            self._span(y, int(x0 * SS), int(x1 * SS), color, alpha)

    def vgrad(self, x0, y0, x1, y1, top, bot):
        rows = int((y1 - y0) * SS)
        for k in range(rows):
            t = k / max(1, rows - 1)
            col = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self._span(int(y0 * SS) + k, int(x0 * SS), int(x1 * SS), col)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        if rot == 0.0:
            y_lo, y_hi = int((cy - ry) * SS), int((cy + ry) * SS)
            for y in range(y_lo, y_hi):
                dy = (y / SS - cy) / ry
                if abs(dy) >= 1.0:
                    continue
                dx = rx * math.sqrt(1.0 - dy * dy)
                self._span(y, int((cx - dx) * SS), int((cx + dx) * SS),
                           color, alpha)
        else:
            a = math.radians(rot)
            ca, sa = math.cos(a), math.sin(a)
            ext = math.hypot(rx, ry)
            x_lo, x_hi = int((cx - ext) * SS), int((cx + ext) * SS)
            y_lo, y_hi = int((cy - ext) * SS), int((cy + ext) * SS)
            for y in range(y_lo, y_hi):
                yy = y / SS - cy
                run = None
                for x in range(x_lo, x_hi):
                    xx = x / SS - cx
                    u = (xx * ca + yy * sa) / rx
                    v = (-xx * sa + yy * ca) / ry
                    inside = u * u + v * v <= 1.0
                    if inside and run is None:
                        run = x
                    elif not inside and run is not None:
                        self._span(y, run, x, color, alpha)
                        run = None
                if run is not None:
                    self._span(y, run, x_hi, color, alpha)

    def circle(self, cx, cy, r, color, alpha=255):
        self.ellipse(cx, cy, r, r, color, alpha)

    def ocircle(self, cx, cy, r, color, ow=6, alpha=255):
        self.circle(cx, cy, r + ow / 2, INK, alpha)
        self.circle(cx, cy, r - ow / 2, color, alpha)

    def oellipse(self, cx, cy, rx, ry, color, ow=6, alpha=255, rot=0.0):
        self.ellipse(cx, cy, rx + ow / 2, ry + ow / 2, INK, alpha, rot)
        self.ellipse(cx, cy, rx - ow / 2, ry - ow / 2, color, alpha, rot)

    def poly(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        y_lo, y_hi = int(min(ys) * SS), int(max(ys) * SS)
        n = len(pts)
        for y in range(y_lo, y_hi):
            yy = y / SS
            xs = []
            for i in range(n):
                x0, yy0 = pts[i]
                x1, yy1 = pts[(i + 1) % n]
                if (yy0 <= yy < yy1) or (yy1 <= yy < yy0):
                    xs.append(x0 + (yy - yy0) / (yy1 - yy0) * (x1 - x0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(y, int(xs[i] * SS), int(xs[i + 1] * SS),
                           color, alpha)

    def opoly(self, pts, color, ow=6, alpha=255):
        self.poly(pts, color, alpha)
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            self.line(x0, y0, x1, y1, ow, INK, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=255):
        dist = math.hypot(x1 - x0, y1 - y0)
        steps = max(1, int(dist / max(1.0, width / 3)))
        for k in range(steps + 1):
            t = k / steps
            self.circle(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t,
                        width / 2, color, alpha)

    def polyline(self, pts, width, color, alpha=255):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1],
                      width, color, alpha)

    def arc(self, cx, cy, r, width, a0, a1, color, alpha=255):
        """Arc in degrees; 0 = east, positive angles sweep clockwise."""
        sweep = abs(a1 - a0)
        steps = max(2, int(math.radians(sweep) * r / max(1.0, width / 3)))
        for k in range(steps + 1):
            a = math.radians(a0 + (a1 - a0) * k / steps)
            self.circle(cx + r * math.cos(a), cy + r * math.sin(a),
                        width / 2, color, alpha)

    def rrect(self, cx, cy, hw, hh, rad, color, alpha=255, rot=0.0):
        if rot == 0.0:
            self.rect(cx - hw, cy - hh + rad, cx + hw, cy + hh - rad,
                      color, alpha)
            self.rect(cx - hw + rad, cy - hh, cx + hw - rad, cy + hh,
                      color, alpha)
            for sx in (-1, 1):
                for sy in (-1, 1):
                    self.circle(cx + sx * (hw - rad), cy + sy * (hh - rad),
                                rad, color, alpha)
        else:
            a = math.radians(rot)
            ca, sa = math.cos(a), math.sin(a)
            ext = math.hypot(hw, hh)
            for y in range(int((cy - ext) * SS), int((cy + ext) * SS)):
                yy = y / SS - cy
                run = None
                for x in range(int((cx - ext) * SS), int((cx + ext) * SS)):
                    xx = x / SS - cx
                    u = abs(xx * ca + yy * sa)
                    v = abs(-xx * sa + yy * ca)
                    du = max(u - (hw - rad), 0.0)
                    dv = max(v - (hh - rad), 0.0)
                    inside = du * du + dv * dv <= rad * rad
                    if inside and run is None:
                        run = x
                    elif not inside and run is not None:
                        self._span(y, run, x, color, alpha)
                        run = None
                if run is not None:
                    self._span(y, run, int((cx + ext) * SS), color, alpha)

    def orrect(self, cx, cy, hw, hh, rad, color, ow=6, rot=0.0):
        self.rrect(cx, cy, hw + ow / 2, hh + ow / 2, rad + ow / 2, INK,
                   rot=rot)
        self.rrect(cx, cy, hw - ow / 2, hh - ow / 2, max(1, rad - ow / 2),
                   color, rot=rot)

    def star(self, cx, cy, r, color, points=4, rot=-90.0, alpha=255):
        pts = []
        for i in range(points * 2):
            rad = r if i % 2 == 0 else r * 0.42
            a = math.radians(rot + i * 180.0 / points)
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        self.poly(pts, color, alpha)

    def crescent(self, cx, cy, r, color, cut_color, dx=0.45, dy=-0.25):
        self.circle(cx, cy, r, color)
        self.circle(cx + r * dx, cy + r * dy, r * 0.82, cut_color)

    def drop(self, cx, cy, r, color, rot=0.0):
        """Teardrop: circle with a triangle tip, rotated by rot degrees."""
        a = math.radians(rot)
        tip = (cx + 2.1 * r * math.sin(a), cy - 2.1 * r * math.cos(a))
        left = (cx - r * math.cos(a), cy - r * math.sin(a))
        right = (cx + r * math.cos(a), cy + r * math.sin(a))
        self.poly([tip, left, right], color)
        self.circle(cx, cy, r, color)

    # output --------------------------------------------------------------
    def save_png(self, path):
        out = bytearray()
        px, w = self.px, self.w
        for y in range(H):
            out.append(0)  # filter: none
            row0 = (2 * y) * w * 3
            row1 = (2 * y + 1) * w * 3
            for x in range(W):
                i = row0 + 6 * x
                j = row1 + 6 * x
                out.append((px[i] + px[i + 3] + px[j] + px[j + 3]) >> 2)
                out.append((px[i + 1] + px[i + 4] + px[j + 1] + px[j + 4]) >> 2)
                out.append((px[i + 2] + px[i + 5] + px[j + 2] + px[j + 5]) >> 2)

        def chunk(tag, data):
            return (struct.pack(">I", len(data)) + tag + data +
                    struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

        png = (b"\x89PNG\r\n\x1a\n" +
               chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress(bytes(out), 9)) +
               chunk(b"IEND", b""))
        with open(path, "wb") as f:
            f.write(png)


# scene pieces ------------------------------------------------------------

def room(cv):
    """Wall, dawn window, floor and rug."""
    cv.vgrad(0, 0, W, 724, WALL_TOP, WALL_BOT)
    # faint wall dots
    for gy in range(70, 700, 92):
        for gx in range(46 + (gy // 92 % 2) * 46, W, 92):
            cv.circle(gx, gy, 5, WHITE, alpha=46)
    # floor
    cv.rect(0, 724, W, H, FLOOR)
    for k, fy in enumerate(range(724, H, 62)):
        cv.rect(0, fy, W, fy + 5, FLOOR_D)
        for jx in range((k % 3) * 210 + 90, W, 330):
            cv.rect(jx, fy, jx + 5, fy + 62, FLOOR_D)
    cv.rect(0, 706, W, 728, CREAM)          # skirting board
    cv.rect(0, 706, W, 712, INK)

    # arched dawn window, upper right
    wx0, wx1, wy0, wy1 = 648, 968, 58, 392
    cv.rrect((wx0 + wx1) / 2, (wy0 + wy1) / 2, (wx1 - wx0) / 2 + 14,
             (wy1 - wy0) / 2 + 14, 90, INK)
    cv.rrect((wx0 + wx1) / 2, (wy0 + wy1) / 2, (wx1 - wx0) / 2,
             (wy1 - wy0) / 2, 80, SKY_BOT)
    cv.vgrad(wx0 + 6, wy0 + 6, wx1 - 6, wy1 - 6, SKY_TOP, SKY_BOT)
    # sun low on the horizon, hills clipped to the window, a few birds
    cv.circle(756, 306, 54, SUN)
    cv.circle(756, 306, 70, SUN, alpha=70)
    for hill_cx, hill_cy, hill_rx, hill_ry, hill_col in (
            (712, 428, 200, 96, C("#7fb069")), (952, 438, 210, 104,
                                                C("#5d9153"))):
        pts = []
        for k in range(33):
            hx = wx0 + 8 + (wx1 - wx0 - 16) * k / 32
            t = (hx - hill_cx) / hill_rx
            hy = hill_cy - hill_ry * math.sqrt(max(0.0, 1 - t * t))
            pts.append((hx, min(hy, wy1 - 8)))
        pts += [(wx1 - 8, wy1 - 8), (wx0 + 8, wy1 - 8)]
        cv.poly(pts, hill_col)
    for bx, by, s in ((724, 128, 16), (788, 96, 12), (902, 148, 13)):
        wing = [(bx + s * t / 4, by + 6 - 11 * math.sin(math.pi * abs(t) / 4)
                 + (4 if t == 0 else 0)) for t in range(-4, 5)]
        cv.polyline(wing, 5, NAVY)
    # window frame cross + sill
    cv.rect((wx0 + wx1) / 2 - 7, wy0, (wx0 + wx1) / 2 + 7, wy1, CREAM)
    cv.rect(wx0, 218, wx1, 232, CREAM)
    cv.rrect((wx0 + wx1) / 2, wy1 + 16, (wx1 - wx0) / 2 + 30, 13, 12, CREAM)
    cv.line(wx0 - 30, wy1 + 16, wx1 + 30, wy1 + 16, 6, INK)
    # curtains
    for side, cx in ((-1, wx0 + 8), (1, wx1 - 8)):
        for k in range(4):
            cv.ellipse(cx + side * k * 4, 205, 30 - k * 3, 168,
                       PURPLE if k % 2 == 0 else RUG_D)
        cv.circle(cx, 44, 17, GOLD)
        cv.ocircle(cx, 44, 17, GOLD, ow=5)
    cv.line(wx0 - 26, 44, wx1 + 26, 44, 10, GOLD_D)

    # little framed crescent picture, centre top
    cv.orrect(492, 138, 66, 82, 10, NAVY, ow=7)
    cv.crescent(478, 128, 34, GOLD, NAVY)
    cv.star(526, 96, 13, CREAM)
    cv.star(512, 178, 9, CREAM)
    cv.star(452, 184, 8, CREAM)

    # sunbeam patch spilling onto the rug
    cv.poly([(660, 392), (950, 392), (1010, 880), (560, 880)],
            SUN, alpha=52)

    # rug: layered ovals with a dotted ring
    cv.oellipse(548, 866, 478, 138, RUG, ow=7)
    cv.ellipse(548, 866, 420, 112, RUG_L)
    cv.ellipse(548, 866, 356, 90, RUG)
    for k in range(28):
        a = k * math.tau / 28
        cv.circle(548 + 388 * math.cos(a), 866 + 101 * math.sin(a), 8, GOLD)


def sleep_bubble(cv, cx, cy, r):
    cv.circle(cx, cy, r, C("#d8f2ff"), alpha=165)
    cv.arc(cx, cy, r, 5, 0, 360, TEAL_D, alpha=210)
    cv.circle(cx - r * 0.38, cy - r * 0.42, r * 0.2, WHITE, alpha=220)
    if r >= 32:
        cv.crescent(cx + 2, cy + 2, r * 0.42, TEAL, C("#d8f2ff"))
        cv.star(cx + r * 0.42, cy - r * 0.38, r * 0.2, TEAL)


def cat(cv):
    """The impossibly sleepy orange cat, sprawled on the rug."""
    # soft shadow
    cv.ellipse(720, 888, 360, 62, SHADOW, alpha=90)

    # tail curling round the front, striped, cream tip
    tail = [(952, 742), (992, 822), (946, 892), (838, 916), (748, 904)]
    cv.polyline(tail, 66, INK)
    cv.polyline(tail, 52, CAT)
    for tx, ty, ang in ((978, 800, 70), (920, 878, 25), (828, 906, 5)):
        a = math.radians(ang)
        cv.line(tx - 24 * math.sin(a), ty - 24 * math.cos(a),
                tx + 24 * math.sin(a), ty + 24 * math.cos(a), 15, CAT_D)
    cv.circle(748, 904, 26, CAT_L)

    # one hind leg kicked up in the air, toe beans on show
    cv.oellipse(902, 612, 56, 108, CAT, ow=7, rot=24)
    cv.oellipse(938, 508, 54, 44, CAT, ow=7, rot=24)
    cv.ellipse(938, 516, 24, 17, PINK, rot=24)
    for tx, ty in ((902, 486), (932, 474), (962, 484)):
        cv.ellipse(tx, ty, 10, 13, PINK)
    # stripes on the raised leg
    cv.line(872, 580, 922, 556, 14, CAT_D)
    cv.line(884, 640, 934, 616, 14, CAT_D)

    # body and cream belly
    cv.oellipse(735, 738, 288, 152, CAT, ow=8, rot=-6)
    cv.ellipse(718, 770, 198, 94, BELLY, rot=-6)
    # back stripes
    for sx, sy in ((640, 612), (725, 596), (812, 606), (892, 640)):
        cv.line(sx, sy, sx + 14, sy + 52, 17, CAT_D)
    # far hind paw stretched out at the front
    cv.oellipse(872, 862, 88, 42, CAT, ow=7, rot=-10)
    for tx in (918, 942):
        cv.line(tx, 838, tx + 6, 862, 6, INK)

    # fish plush hugged against the belly
    cv.opoly([(838, 792), (902, 752), (902, 838)], TEAL, ow=6)
    cv.oellipse(782, 796, 82, 46, TEAL, ow=6, rot=-8)
    cv.arc(736, 796, 30, 6, -70, 70, TEAL_D)
    cv.ocircle(724, 784, 8, WHITE, ow=4)
    cv.circle(724, 784, 3.5, INK)
    cv.ellipse(792, 822, 26, 13, TEAL_D, rot=-30)
    cv.line(812, 762, 818, 828, 9, GOLD)
    cv.line(842, 768, 848, 824, 9, GOLD)

    # front paw draped over the fish, another tucked under the head
    cv.oellipse(700, 786, 96, 38, CAT, ow=7, rot=26)
    cv.ocircle(622, 830, 41, CAT, ow=7)
    for tx in (600, 624, 646):
        cv.line(tx, 806, tx + 2, 830, 6, INK)
    cv.oellipse(508, 782, 98, 41, CAT, ow=7, rot=-8)
    for tx in (440, 464):
        cv.line(tx, 760, tx - 4, 786, 6, INK)

    # ears with pink inners
    cv.opoly([(482, 572), (452, 438), (566, 502)], CAT, ow=7)
    cv.opoly([(492, 540), (478, 472), (536, 508)], PINK, ow=4)
    cv.opoly([(636, 504), (712, 414), (732, 552)], CAT, ow=7)
    cv.opoly([(656, 506), (700, 452), (708, 532)], PINK, ow=4)

    # head
    cv.ocircle(578, 648, 140, CAT, ow=8)
    # forehead stripes peeking over the mask
    for sx in (528, 578, 628):
        cv.line(sx, 522, sx + (sx - 578) // 6, 566, 15, CAT_D)
    # cream muzzle
    cv.ellipse(578, 726, 72, 46, BELLY)
    cv.ellipse(492, 692, 30, 18, PINK, alpha=150)
    cv.ellipse(664, 692, 30, 18, PINK, alpha=150)

    # eye mask with a crescent moon, strap running to the ears
    cv.line(462, 612, 486, 560, 13, TEAL_D)
    cv.line(694, 600, 686, 546, 13, TEAL_D)
    cv.orrect(578, 624, 122, 45, 42, TEAL, ow=7, rot=-4)
    cv.crescent(548, 622, 24, GOLD, TEAL)
    cv.star(612, 608, 13, GOLD)
    cv.star(644, 638, 9, CREAM)
    cv.star(502, 642, 8, CREAM)

    # earplugs with dangling strings: the whole orchestra, cancelled
    for px, py, sway in ((502, 548, -1), (682, 534, 1)):
        cv.polyline([(px, py + 16), (px + sway * 22, py + 78),
                     (px + sway * 10, py + 138)], 7, PINK)
        cv.ocircle(px + sway * 10, py + 148, 12, GOLD, ow=4)
        cv.ocircle(px, py, 22, PINK, ow=6)
        cv.circle(px, py, 10, C("#e56b8c"))

    # nose, blissful little mouth, whiskers, a bead of drool
    cv.oellipse(578, 700, 21, 14, PINK, ow=5)
    cv.arc(559, 712, 18, 6, 15, 165, INK)
    cv.arc(597, 712, 18, 6, 15, 165, INK)
    for wy, tilt in ((688, -14), (708, 2), (728, 18)):
        cv.polyline([(512, wy), (448, wy + tilt), (402, wy + tilt * 2)],
                    5, CREAM)
        cv.polyline([(644, wy), (708, wy + tilt), (754, wy + tilt * 2)],
                    5, CREAM)
    cv.drop(622, 748, 9, SWEAT, rot=18)

    # sleep bubbles drifting up, growing as they go
    sleep_bubble(cv, 742, 462, 23)
    sleep_bubble(cv, 812, 392, 33)
    sleep_bubble(cv, 896, 298, 46)


def bell(cv, cx, cy, rx, ry, rot):
    """One gold alarm bell: a tilted dome with a rim and a highlight."""
    a = math.radians(rot)
    pts = []
    for k in range(25):
        t = math.pi * k / 24
        u, v = rx * math.cos(t), -ry * math.sin(t)
        pts.append((cx + u * math.cos(a) - v * math.sin(a),
                    cy + u * math.sin(a) + v * math.cos(a)))
    cv.opoly(pts, GOLD, ow=7)
    cv.ellipse(cx, cy, rx, ry * 0.22, GOLD_D, rot=rot)
    cv.ellipse(cx - rx * 0.38, cy - ry * 0.52, rx * 0.3, ry * 0.2,
               C("#ffe08a"), rot=rot - 18)


def glove(cv, cx, cy, r=25):
    cv.ocircle(cx, cy, r, WHITE, ow=6)
    cv.arc(cx, cy, r * 0.55, 5, -60, 120, C("#cfd8dc"))


def clock(cv):
    """The world's worst alarm clock, throwing everything it has."""
    cx, cy, r = 255, 472, 158
    cv.ellipse(258, 892, 205, 38, SHADOW, alpha=90)

    # legs mid-stomp, big red shoes, one lace undone
    cv.polyline([(192, 592), (152, 702), (126, 792)], 34, INK)
    cv.polyline([(192, 592), (152, 702), (126, 792)], 20, NAVY)
    cv.polyline([(322, 600), (392, 686), (356, 786)], 34, INK)
    cv.polyline([(322, 600), (392, 686), (356, 786)], 20, NAVY)
    cv.ocircle(128, 800, 17, CREAM, ow=5)
    cv.ocircle(356, 794, 17, CREAM, ow=5)
    cv.oellipse(108, 830, 62, 31, RED, ow=7, rot=-10)
    cv.oellipse(372, 822, 62, 31, RED, ow=7, rot=8)
    cv.ellipse(78, 822, 26, 15, CREAM, rot=-10)
    cv.ellipse(402, 814, 26, 15, CREAM, rot=8)
    cv.polyline([(150, 812), (196, 838), (232, 830)], 7, CREAM)
    cv.polyline([(232, 830), (258, 852)], 7, CREAM)

    # four skinny arms: cymbals on the left, megaphone and trumpet right
    arms = [
        [(162, 388), (96, 302), (84, 234)],      # upper cymbal
        [(148, 502), (72, 458), (62, 410)],      # lower cymbal
        # megaphone and trumpet arms are drawn in front of the cat,
        # in instruments_front(), so the gag is never hidden by her head
    ]
    for arm in arms:
        cv.polyline(arm, 32, INK)
        cv.polyline(arm, 19, RED_D)

    # cymbals about to clash, with a starburst between them
    cv.oellipse(80, 192, 82, 27, GOLD, ow=6, rot=-30)
    cv.ellipse(80, 192, 46, 14, GOLD_D, rot=-30)
    cv.oellipse(64, 374, 78, 26, GOLD, ow=6, rot=28)
    cv.ellipse(64, 374, 44, 13, GOLD_D, rot=28)
    glove(cv, 84, 228)
    glove(cv, 62, 406)
    cv.star(66, 284, 36, GOLD)
    cv.star(66, 284, 20, C("#fff3b0"))
    for mx, my, ma in ((8, 238, 200), (128, 250, -30), (10, 332, 160)):
        cv.arc(mx + 40, my, 34, 7, ma, ma + 70, NAVY, alpha=200)

    # handle, bells and the hammer rattling between them
    cv.arc(cx, cy - 128, 104, 13, 195, 345, INK)
    cv.line(178, 356, 152, 312, 15, INK)
    cv.line(336, 352, 362, 306, 15, INK)
    bell(cv, 148, 306, 80, 60, -28)
    bell(cv, 368, 290, 80, 60, 26)
    # a crack in the right bell: this is not its first rodeo
    cv.polyline([(398, 244), (386, 268), (402, 282), (390, 306)], 5, INK)
    cv.line(cx, 338, cx + 6, 276, 13, INK)
    cv.ocircle(cx + 8, 264, 21, RED, ow=6)
    for bx, by in ((120, 222), (398, 206)):
        cv.arc(bx, by, 40, 7, 150, 300, NAVY, alpha=190)
        cv.arc(bx, by, 60, 7, 165, 285, NAVY, alpha=120)

    # body and cream face
    cv.ocircle(cx, cy, r, RED, ow=9)
    cv.arc(cx, cy, r - 14, 10, 130, 235, C("#ff8a94"), alpha=200)
    cv.ocircle(cx, cy, 133, CREAM, ow=6)
    # tick marks only -- no numbers, no text anywhere
    for k in range(12):
        a = math.radians(k * 30)
        big = k % 3 == 0
        cv.line(cx + 104 * math.sin(a), cy - 104 * math.cos(a),
                cx + 122 * math.sin(a), cy - 122 * math.cos(a),
                11 if big else 7, NAVY)
    # a sticking plaster on the rim
    cv.orrect(146, 590, 34, 15, 13, C("#f2c99a"), ow=5, rot=38)
    cv.circle(146, 590, 6, C("#e0aa72"))

    # exhausted, desperate face: heavy lids, bags, angled brows
    for ex in (202, 298):
        cv.oellipse(ex, 424, 31, 38, WHITE, ow=6)
        cv.circle(ex + 13, 434, 12, INK)          # pupils fixed on the cat
        cv.circle(ex + 17, 429, 4, WHITE)
        cv.ellipse(ex, 398, 32, 17, CREAM)        # drooping lid
        cv.arc(ex, 412, 30, 6, 195, 345, INK)
        cv.arc(ex, 458, 24, 5, 25, 155, C("#d8b98a"))   # eye bag
    cv.line(158, 366, 224, 390, 14, INK)
    cv.line(342, 366, 276, 390, 14, INK)
    cv.ellipse(168, 512, 26, 15, PINK, alpha=140)
    cv.ellipse(342, 512, 26, 15, PINK, alpha=140)
    # the clock hands droop like a tired moustache
    cv.line(cx, 494, 176, 552, 18, NAVY)
    cv.line(cx, 494, 340, 544, 15, NAVY)
    cv.ocircle(cx, 494, 15, GOLD, ow=5)
    # mouth wide open, shouting into the void
    cv.oellipse(cx, 582, 44, 36, C("#7a1f2b"), ow=6)
    cv.rrect(cx, 560, 34, 11, 9, WHITE)
    cv.ellipse(cx, 602, 24, 13, PINK)
    # sweat flying off
    cv.drop(446, 262, 13, SWEAT, rot=42)
    cv.drop(472, 336, 11, SWEAT, rot=64)
    cv.drop(96, 486, 11, SWEAT, rot=-58)
    cv.drop(408, 196, 10, SWEAT, rot=24)


def instruments_front(cv):
    """Megaphone and trumpet, drawn over the cat so they always read."""
    # megaphone arm reaching over her head, aimed at the far earplug
    cv.polyline([(365, 395), (415, 318), (400, 340)], 32, INK)
    cv.polyline([(365, 395), (415, 318), (400, 340)], 19, RED_D)
    cv.opoly([(392, 314), (491, 346), (559, 464), (408, 366)], CREAM, ow=7)
    cv.poly([(466, 338), (491, 346), (559, 464), (528, 462)], RED)
    cv.line(466, 338, 528, 462, 6, INK)
    cv.oellipse(525, 405, 28, 68, GOLD, ow=7, rot=30)
    cv.ellipse(525, 405, 17, 54, C("#7a1f2b"), rot=30)
    cv.line(424, 372, 450, 408, 13, INK)          # handle
    glove(cv, 400, 340)
    # sound waves rolling toward the earplug, and dying there
    for sr, salpha in ((36, 255), (66, 200), (96, 140)):
        cv.arc(565, 432, sr, 9, -25, 75, RED, alpha=salpha)

    # tiny trumpet pressed into service at chin level
    cv.polyline([(382, 552), (432, 638), (432, 698)], 32, INK)
    cv.polyline([(382, 552), (432, 638), (432, 698)], 19, RED_D)
    cv.line(432, 698, 518, 752, 17, GOLD_D)
    cv.line(432, 698, 518, 752, 9, GOLD)
    cv.opoly([(502, 728), (548, 716), (556, 792), (512, 782)], GOLD, ow=6)
    cv.oellipse(540, 754, 16, 39, GOLD, ow=6, rot=22)
    cv.ellipse(540, 754, 8, 28, GOLD_D, rot=22)
    for vx, vy in ((458, 698), (480, 712), (502, 726)):
        cv.line(vx, vy, vx - 8, vy - 26, 9, GOLD_D)
        cv.ocircle(vx - 9, vy - 32, 10, GOLD, ow=4)
    glove(cv, 432, 698)
    for sr in (26, 48):
        cv.arc(572, 762, sr, 7, -35, 55, NAVY, alpha=190)


def props(cv):
    """Failed tools scattered on the floor, plus the confetti cannon."""
    # broken drum, bottom left: skin split, one stick snapped
    cv.ellipse(152, 990, 92, 20, SHADOW, alpha=80)
    cv.opoly([(82, 928), (224, 928), (216, 986), (90, 986)], RED, ow=6)
    for zx in range(96, 212, 29):
        cv.polyline([(zx, 934), (zx + 14, 958), (zx + 28, 934)], 6, CREAM)
    cv.oellipse(153, 928, 72, 24, CREAM, ow=6)
    cv.polyline([(112, 918), (140, 930), (128, 942), (158, 944)], 5, INK)
    cv.line(66, 884, 138, 934, 11, C("#e0aa72"))
    cv.ocircle(62, 880, 13, CREAM, ow=5)
    cv.line(246, 892, 196, 932, 11, C("#e0aa72"))
    cv.line(196, 932, 178, 956, 11, C("#e0aa72"))
    cv.ocircle(250, 888, 13, CREAM, ow=5)

    # empty coffee cup on its side, last drop escaping
    cv.ellipse(622, 978, 86, 16, SHADOW, alpha=80)
    cv.ellipse(668, 968, 62, 14, C("#6f4e37"), alpha=190)
    cv.opoly([(566, 930), (636, 918), (642, 966), (574, 978)], TEAL, ow=6)
    cv.oellipse(640, 942, 15, 25, C("#4a3226"), ow=5, rot=10)
    cv.arc(562, 952, 20, 8, 90, 280, TEAL_D)
    cv.line(590, 926, 596, 972, 9, GOLD)
    cv.drop(676, 946, 8, C("#6f4e37"), rot=70)

    # the tickle feather, abandoned on the rug between the clock's shoes
    cv.ellipse(302, 918, 58, 20, C("#a8dadc"), rot=-24)
    cv.polyline([(252, 942), (302, 918), (352, 894)], 6, TEAL_D)
    for fx, fy in ((276, 932), (302, 918), (328, 904)):
        cv.line(fx, fy, fx + 6, fy - 22, 4, TEAL)
        cv.line(fx, fy, fx + 22, fy + 4, 4, TEAL)

    # confetti cannon on little wheels, still smoking
    cv.ellipse(430, 972, 104, 18, SHADOW, alpha=80)
    cv.opoly([(392, 952), (462, 952), (438, 902), (412, 902)], NAVY, ow=6)
    cv.orrect(428, 892, 74, 31, 15, PURPLE, ow=7, rot=-42)
    for off in (-38, -6, 26):
        a = math.radians(-42)
        px = 428 + off * math.cos(a)
        py = 892 + off * math.sin(a)
        cv.line(px + 30 * math.sin(a), py - 30 * math.cos(a),
                px - 30 * math.sin(a), py + 30 * math.cos(a), 10, GOLD)
    cv.oellipse(483, 842, 17, 33, GOLD, ow=6, rot=-42)
    cv.ellipse(483, 842, 9, 22, INK, rot=-42)
    cv.ocircle(396, 956, 25, RED, ow=6)
    cv.ocircle(466, 956, 25, RED, ow=6)
    cv.circle(396, 956, 8, GOLD)
    cv.circle(466, 956, 8, GOLD)
    cv.star(512, 812, 20, GOLD)
    cv.star(540, 780, 13, C("#fff3b0"))


def confetti(cv):
    """A deterministic confetti arc from the cannon onto the cat."""
    colours = [RED, GOLD, TEAL, PURPLE, PINK, C("#7fb069")]
    # stream arcing from the muzzle to the cat's belly
    for k in range(38):
        t = k / 37
        x = 505 + 325 * t + 30 * math.sin(k * 2.7)
        y = 848 - 300 * t + 282 * t * t + 22 * math.cos(k * 3.9)
        col = colours[k % len(colours)]
        if k % 5 == 4:
            cv.star(x, y, 11, col, rot=k * 37 % 180)
        elif k % 3 == 2:
            cv.circle(x, y, 7, col)
        else:
            cv.rrect(x, y, 11, 5, 4, col, rot=(k * 53) % 180 - 90)
    # settled confetti: on the belly, the rug, even the eye mask.
    # The cat has not noticed any of it.
    spots = [(660, 742), (724, 706), (806, 748), (872, 700), (700, 812),
             (790, 828), (636, 800), (912, 788), (560, 612), (618, 646),
             (300, 940), (540, 902), (880, 918), (740, 934), (168, 862),
             (952, 668), (596, 862), (430, 780)]
    for k, (x, y) in enumerate(spots):
        col = colours[(k + 2) % len(colours)]
        if k % 4 == 3:
            cv.star(x, y, 10, col, rot=k * 41 % 180)
        else:
            cv.rrect(x, y, 11, 5, 4, col, rot=(k * 67) % 180 - 90)


def main():
    cv = Canvas()
    room(cv)
    clock(cv)
    cat(cv)
    instruments_front(cv)
    props(cv)
    confetti(cv)
    os.makedirs("/output", exist_ok=True)
    cv.save_png("/output/entry.png")


if __name__ == "__main__":
    main()
