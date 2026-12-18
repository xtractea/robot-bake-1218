#!/usr/bin/env python3
"""A flour-dusted kitchen robot proudly presenting a lopsided sourdough.

Pure standard library: shapes are rasterised on a 2x supersampled canvas,
box-downsampled to 1024x1024, and encoded as PNG by hand (zlib + struct).
"""
import math
import os
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor


def hx(s):
    return tuple(int(s[i:i + 2], 16) for i in (1, 3, 5))


class Canvas:
    def __init__(self):
        self.w, self.h = W * SS, H * SS
        self.buf = bytearray(self.w * self.h * 3)

    def _span(self, y, x0, x1, col, alpha=255):
        if y < 0 or y >= self.h:
            return
        x0, x1 = max(0, x0), min(self.w - 1, x1)
        if x1 < x0:
            return
        i = (y * self.w + x0) * 3
        n = x1 - x0 + 1
        if alpha >= 255:
            self.buf[i:i + n * 3] = bytes(col) * n
        else:
            a = alpha / 255.0
            for k in range(n):
                j = i + k * 3
                self.buf[j] = int(self.buf[j] * (1 - a) + col[0] * a)
                self.buf[j + 1] = int(self.buf[j + 1] * (1 - a) + col[1] * a)
                self.buf[j + 2] = int(self.buf[j + 2] * (1 - a) + col[2] * a)

    def gradient(self, top, bottom):
        for y in range(self.h):
            t = y / (self.h - 1)
            col = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
            self._span(y, 0, self.w - 1, col)

    def rect(self, x, y, w, h, col, alpha=255):
        for yy in range(int(y * SS), int((y + h) * SS)):
            self._span(yy, int(x * SS), int((x + w) * SS) - 1, col, alpha)

    def rrect(self, x, y, w, h, r, col, alpha=255):
        for yy in range(int(y * SS), int((y + h) * SS)):
            cy = yy / SS
            inset = 0.0
            if cy < y + r:
                d = (y + r) - cy
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            elif cy > y + h - r:
                d = cy - (y + h - r)
                inset = r - math.sqrt(max(0.0, r * r - d * d))
            self._span(yy, int((x + inset) * SS), int((x + w - inset) * SS) - 1, col, alpha)

    def ellipse(self, cx, cy, rx, ry, col, alpha=255):
        for yy in range(int((cy - ry) * SS), int((cy + ry) * SS) + 1):
            t = ((yy / SS) - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, int((cx - dx) * SS), int((cx + dx) * SS), col, alpha)

    def circle(self, cx, cy, r, col, alpha=255):
        self.ellipse(cx, cy, r, r, col, alpha)

    def poly(self, pts, col, alpha=255):
        ys = [p[1] for p in pts]
        for yy in range(int(min(ys) * SS), int(max(ys) * SS) + 1):
            cy = yy / SS
            xs = []
            for i in range(len(pts)):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % len(pts)]
                if (y1 <= cy < y2) or (y2 <= cy < y1):
                    xs.append(x1 + (cy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i] * SS), int(xs[i + 1] * SS), col, alpha)

    def line(self, x1, y1, x2, y2, width, col, alpha=255):
        steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * SS))
        for i in range(steps + 1):
            t = i / steps
            self.circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, width / 2, col, alpha)

    def arc(self, cx, cy, r, a0, a1, width, col, alpha=255):
        steps = max(8, int(abs(a1 - a0) * r))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + r * math.cos(a), cy + r * math.sin(a))
            if prev:
                self.line(prev[0], prev[1], p[0], p[1], width, col, alpha)
            prev = p

    def blob(self, cx, cy, r, col, seed, alpha=255):
        pts = []
        for i in range(14):
            a = i / 14 * math.tau
            rr = r * (0.86 + 0.2 * abs(math.sin(seed + i * 2.39)))
            pts.append((cx + rr * math.cos(a), cy + rr * 0.8 * math.sin(a)))
        self.poly(pts, col, alpha)

    def star(self, cx, cy, r, col, alpha=255):
        pts = []
        for i in range(8):
            a = i / 8 * math.tau - math.pi / 2
            rr = r if i % 2 == 0 else r * 0.34
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        self.poly(pts, col, alpha)

    def save(self, path):
        # box downsample SSxSS -> 1024x1024, then hand-encode PNG
        raw = bytearray()
        for y in range(H):
            raw.append(0)
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * self.w + x * SS) * 3
                    for dx in range(SS):
                        j = base + dx * 3
                        r += self.buf[j]; g += self.buf[j + 1]; b += self.buf[j + 2]
                n = SS * SS
                raw += bytes((r // n, g // n, b // n))

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        png = (b"\x89PNG\r\n\x1a\n"
               + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
               + chunk(b"IEND", b""))
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as f:
            f.write(png)


# palette
CREAM, PEACH, WOOD, WOOD_D = hx("#f9e7c8"), hx("#f4bd8a"), hx("#b06a3b"), hx("#8a4f27")
TEAL, TEAL_D, TEAL_L = hx("#2ea8a0"), hx("#1c6f6e"), hx("#7fd4c9")
CORAL, CORAL_D = hx("#f26d5b"), hx("#c94a3c")
INK, WHITE, FLOUR = hx("#26323b"), hx("#fffdf6"), hx("#ffffff")
BREAD, BREAD_D, BREAD_L = hx("#d99a4e"), hx("#a96a2c"), hx("#f2c078")
PINK = hx("#f6a08e")


def kitchen(c):
    c.gradient(CREAM, PEACH)
    # arched window, left
    c.rrect(70, 90, 250, 380, 120, hx("#bfe3e0"))
    c.rrect(92, 112, 206, 336, 100, hx("#e8f6ef"))
    c.circle(180, 210, 46, hx("#ffd97a"))
    c.ellipse(250, 300, 70, 26, WHITE, 200)
    c.ellipse(150, 350, 62, 22, WHITE, 180)
    c.rect(188, 112, 12, 336, TEAL_D)
    c.rect(92, 280, 206, 12, TEAL_D)
    # shelf with jars, right
    c.rect(720, 300, 240, 16, WOOD)
    for i, (jx, jc) in enumerate([(745, CORAL), (815, hx("#f2c14e")), (885, TEAL)]):
        c.rrect(jx, 228, 52, 74, 10, jc)
        c.rect(jx + 6, 214, 40, 16, WOOD_D)
        c.ellipse(jx + 26, 268, 17, 20, WHITE, 90)
    # hanging utensils
    c.line(700, 96, 960, 96, 8, WOOD_D)
    for ux in (735, 815, 895):
        c.line(ux, 96, ux, 150, 6, INK)
    c.ellipse(735, 185, 24, 36, hx("#9fb6bd"))          # ladle
    c.rrect(798, 150, 34, 78, 14, hx("#9fb6bd"))        # spatula
    c.circle(895, 182, 34, hx("#9fb6bd"))               # pan
    c.circle(895, 182, 24, hx("#7d979f"))
    # wall tiles hint
    for ty in (520, 580):
        c.line(40, ty, 984, ty, 3, WHITE, 70)
    # counter
    c.rect(0, 800, 1024, 224, WOOD)
    c.rect(0, 800, 1024, 26, hx("#c97f47"))
    for px in range(60, 1024, 150):
        c.line(px, 850, px - 30, 1024, 4, WOOD_D, 120)
    c.ellipse(512, 838, 330, 34, hx("#000000"), 45)     # soft shadow


def robot(c):
    # legs / feet behind counter
    c.rrect(420, 760, 56, 70, 20, TEAL_D)
    c.rrect(552, 760, 56, 70, 20, TEAL_D)
    c.ellipse(448, 838, 58, 20, CORAL_D)
    c.ellipse(580, 838, 58, 20, CORAL_D)
    # arms raised, holding the tray up front (drawn before body sides)
    c.line(372, 600, 300, 700, 52, TEAL_D)
    c.line(656, 600, 728, 700, 52, TEAL_D)
    # body
    c.rrect(352, 520, 324, 300, 90, TEAL)
    c.rrect(352, 520, 324, 300, 90, TEAL_L, 0)  # no-op keeps layer order clear
    c.ellipse(512, 668, 104, 112, hx("#eafaf4"))        # belly panel
    c.circle(512, 622, 26, CORAL)                        # heart light
    c.star(512, 622, 15, WHITE)
    for i, bc in enumerate([hx("#f2c14e"), CORAL, TEAL_D]):
        c.circle(462 + i * 50, 700, 15, bc)
    c.arc(512, 740, 52, 0.25, math.pi - 0.25, 7, TEAL_D)  # belly seam smile
    # neck + head
    c.rect(482, 486, 60, 48, TEAL_D)
    c.rrect(332, 238, 360, 272, 110, TEAL)
    c.rrect(366, 272, 292, 204, 84, hx("#123a44"))      # face screen
    # ears / side dials
    c.circle(332, 380, 34, CORAL)
    c.circle(692, 380, 34, CORAL)
    c.circle(332, 380, 16, hx("#ffd97a"))
    c.circle(692, 380, 16, hx("#ffd97a"))
    # proud happy eyes: upward arcs with sparkle
    c.arc(452, 386, 34, math.pi * 1.08, math.pi * 1.92, 15, hx("#8ff5e2"))
    c.arc(576, 386, 34, math.pi * 1.08, math.pi * 1.92, 15, hx("#8ff5e2"))
    # open delighted grin
    c.arc(514, 416, 34, math.pi * 0.12, math.pi * 0.88, 13, hx("#8ff5e2"))
    c.ellipse(514, 452, 17, 10, CORAL)
    c.ellipse(416, 438, 30, 17, PINK, 220)
    c.ellipse(614, 438, 30, 17, PINK, 220)
    # tilted chef hat
    c.poly([(420, 262), (612, 226), (622, 168), (428, 200)], WHITE)
    c.blob(462, 178, 58, WHITE, 1.3)
    c.blob(548, 158, 66, WHITE, 4.1)
    c.blob(612, 186, 46, WHITE, 2.2)
    c.poly([(420, 262), (612, 226), (616, 196), (424, 230)], hx("#e9e2d2"))
    # a flour puff perched on the hat brim
    c.blob(630, 232, 30, FLOUR, 3.1, 230)
    # checkered neckerchief, knotted with comic pride
    c.poly([(420, 508), (604, 508), (512, 592)], CORAL)
    c.circle(512, 522, 20, CORAL_D)
    c.poly([(498, 536), (470, 592), (508, 586)], CORAL_D)
    c.poly([(526, 536), (556, 590), (518, 586)], CORAL)
    # flour all over: splats on head, body, arms
    for (fx, fy, fr, sd) in [(386, 300, 34, 0.7), (648, 470, 40, 2.9), (392, 580, 46, 5.0),
                             (640, 640, 38, 1.9), (470, 790, 42, 3.3), (330, 668, 30, 4.4),
                             (700, 668, 30, 0.2), (560, 545, 28, 6.1)]:
        c.blob(fx, fy, fr, FLOUR, sd, 235)
    c.blob(512, 660, 30, FLOUR, 2.6, 150)  # smudge over belly (light)


def bread_and_tray(c):
    # tray held in both hands, front and centre
    c.ellipse(512, 742, 268, 44, hx("#8d9aa5"))
    c.ellipse(512, 730, 268, 44, hx("#c3ced6"))
    c.ellipse(512, 728, 232, 34, hx("#aebac3"))
    # the gloriously lopsided sourdough: one side puffed, other slumped
    loaf = [(322, 716), (330, 640), (392, 580), (500, 548), (604, 560),
            (676, 606), (706, 668), (692, 716)]
    c.poly(loaf, BREAD)
    c.ellipse(348, 668, 42, 52, BREAD)                  # rounded loaf ends
    c.ellipse(680, 668, 40, 50, BREAD)
    c.blob(468, 606, 96, BREAD_L, 1.4, 130)              # puffed crown highlight
    c.ellipse(640, 672, 62, 44, BREAD_D, 160)           # slumped side shade
    c.poly(loaf, BREAD, 0)
    # flour dusting on top
    c.blob(462, 588, 52, FLOUR, 0.9, 165)
    c.blob(584, 602, 34, FLOUR, 2.4, 150)
    # scoring slashes
    for (sx, sy, ln) in [(408, 618, 66), (500, 600, 76), (592, 618, 60)]:
        c.line(sx - ln // 2, sy + 12, sx + ln // 2, sy - 14, 17, hx("#f7dcab"))
        c.line(sx - ln // 2, sy + 12, sx + ln // 2, sy - 14, 6, BREAD_D)
    # tray front lip overlaps the loaf base; mittens grip the edges
    c.ellipse(512, 750, 268, 40, hx("#c3ced6"))
    c.ellipse(512, 742, 268, 36, hx("#d7e0e7"))
    c.circle(288, 712, 42, CORAL)
    c.circle(736, 712, 42, CORAL)
    c.blob(288, 700, 28, FLOUR, 1.1, 220)
    c.blob(736, 700, 28, FLOUR, 3.7, 220)
    # proud little flag stuck in the puffed side of the loaf
    c.line(404, 586, 404, 492, 7, WOOD_D)
    c.poly([(404, 492), (486, 512), (404, 536)], CORAL)
    c.star(434, 514, 13, WHITE)
    # steam curls
    for sx in (566, 648):
        pts = [(sx + 14 * math.sin(t * 2.6), 552 - t * 44) for t in
               [i / 20 for i in range(21)]]
        for i in range(len(pts) - 1):
            c.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], 8, WHITE, 105)


def counter_props(c):
    # mixing bowl with dough, left
    c.ellipse(150, 862, 104, 30, hx("#000000"), 40)
    c.poly([(58, 812), (242, 812), (214, 892), (86, 892)], CORAL)
    c.ellipse(150, 812, 92, 24, hx("#f7dcab"))
    c.blob(150, 798, 52, hx("#f3e3bd"), 1.8)
    c.line(196, 806, 258, 742, 14, WOOD_D)              # spoon
    c.ellipse(264, 736, 20, 26, WOOD)
    # flour sack, right, spilling
    c.poly([(824, 892), (836, 776), (884, 748), (944, 776), (956, 892)], hx("#e8d9b8"))
    c.poly([(836, 776), (884, 748), (944, 776), (938, 806), (842, 806)], hx("#d9c69c"))
    c.blob(890, 762, 44, FLOUR, 5.5)
    c.ellipse(890, 852, 34, 26, CORAL, 200)             # sack label patch
    c.star(890, 852, 15, WHITE)
    c.blob(812, 900, 40, FLOUR, 0.4, 220)               # spill
    c.blob(962, 908, 32, FLOUR, 2.8, 220)
    # eggs
    for ex in (292, 344):
        c.ellipse(ex, 896, 26, 32, WHITE)
        c.ellipse(ex - 8, 884, 9, 12, hx("#f3e3bd"))
    # rolling pin
    c.line(636, 918, 792, 918, 34, hx("#e0aa6e"))
    c.line(606, 918, 640, 918, 16, WOOD_D)
    c.line(788, 918, 822, 918, 16, WOOD_D)
    # drifting flour motes + sparkles of pride
    for (mx, my, mr) in [(240, 520, 7), (790, 500, 8), (860, 620, 6), (170, 640, 6),
                         (700, 380, 6), (300, 420, 5), (920, 420, 7)]:
        c.circle(mx, my, mr, WHITE, 190)
    for (sx, sy) in [(262, 470), (776, 440), (880, 540)]:
        c.star(sx, sy, 20, hx("#ffd97a"))


def main():
    c = Canvas()
    kitchen(c)
    robot(c)
    bread_and_tray(c)
    counter_props(c)
    out = os.environ.get("MAKEFUN_OUTPUT_DIR")
    path = os.path.join(out, "entry.png") if out else "/output/entry.png"
    try:
        c.save(path)
    except OSError:
        c.save(os.path.join(os.getcwd(), "entry.png"))


if __name__ == "__main__":
    main()
