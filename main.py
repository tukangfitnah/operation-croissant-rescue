#!/usr/bin/env python3
"""The wordless rescue: one tiny hamster, one enormous croissant.

No words anywhere -- the story is all posture and props. A hamster in a
red rescue bandana leans its whole weight into a rope harness, feet
skidding on the counter, cheeks puffed, sweat flying, hauling a
croissant many times its size toward the warm lit doorway of its
little house at the left edge. Behind the croissant: the tipped plate
it was stolen from and a trail of crumbs. On the back wall, the huge
shadow of a cat's head and reaching paw explains the hurry. Steam
curls off the pastry in a small heart -- it is still warm, and worth it.

Standard library only; writes a deterministic 1024x1024 PNG to
/output/entry.png (or $MAKEFUN_OUTPUT_DIR/entry.png).
"""

import math
import os
import random
import struct
import zlib

W = H = 1024
INK = (46, 28, 18)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


class Canvas:
    def __init__(self):
        self.px = [bytearray(W * 3) for _ in range(H)]

    def span(self, y, x0, x1, color, alpha=255):
        if y < 0 or y >= H:
            return
        x0 = max(0, int(math.ceil(x0)))
        x1 = min(W - 1, int(math.floor(x1)))
        if x1 < x0:
            return
        row = self.px[y]
        if alpha >= 255:
            row[x0 * 3:(x1 + 1) * 3] = bytes(color) * (x1 - x0 + 1)
        else:
            a = alpha / 255.0
            ia = 1.0 - a
            r, g, b = color
            for x in range(x0, x1 + 1):
                i = x * 3
                row[i] = int(row[i] * ia + r * a)
                row[i + 1] = int(row[i + 1] * ia + g * a)
                row[i + 2] = int(row[i + 2] * ia + b * a)

    def rect(self, x0, y0, x1, y1, color, alpha=255):
        for y in range(max(0, int(y0)), min(H, int(y1) + 1)):
            self.span(y, x0, x1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=255, rot=0.0):
        if rot == 0.0:
            for y in range(max(0, int(cy - ry)), min(H, int(cy + ry) + 1)):
                t = (y - cy) / ry
                if abs(t) > 1:
                    continue
                dx = rx * math.sqrt(1 - t * t)
                self.span(y, cx - dx, cx + dx, color, alpha)
            return
        cr, sr = math.cos(rot), math.sin(rot)
        ext = math.sqrt((rx * cr) ** 2 + (ry * sr) ** 2)
        eyt = math.sqrt((rx * sr) ** 2 + (ry * cr) ** 2)
        for y in range(max(0, int(cy - eyt)), min(H, int(cy + eyt) + 1)):
            dy = y - cy
            # solve quadratic for x extent of rotated ellipse on this row
            # ((dx*cr+dy*sr)/rx)^2 + ((-dx*sr+dy*cr)/ry)^2 = 1
            A = (cr / rx) ** 2 + (sr / ry) ** 2
            B = 2 * dy * (cr * sr / rx ** 2 - sr * cr / ry ** 2)
            C = (dy * sr / rx) ** 2 + (dy * cr / ry) ** 2 - 1
            disc = B * B - 4 * A * C
            if disc < 0:
                continue
            sq = math.sqrt(disc)
            self.span(y, cx + (-B - sq) / (2 * A), cx + (-B + sq) / (2 * A),
                      color, alpha)

    def polygon(self, pts, color, alpha=255):
        ys = [p[1] for p in pts]
        for y in range(max(0, int(min(ys))), min(H, int(max(ys)) + 1)):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self.span(y, xs[i], xs[i + 1], color, alpha)

    def capsule(self, x0, y0, x1, y1, r, color, alpha=255):
        steps = max(2, int(math.hypot(x1 - x0, y1 - y0) / max(1.0, r * 0.5)))
        for i in range(steps + 1):
            t = i / steps
            self.ellipse(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, r, r,
                          color, alpha)

    def bezier(self, p0, p1, p2, r0, r1, color, alpha=255):
        steps = 60
        prev = None
        for i in range(steps + 1):
            t = i / steps
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
            r = r0 + (r1 - r0) * t
            if prev is not None:
                self.capsule(prev[0], prev[1], x, y, r, color, alpha)
            prev = (x, y)

    def arc(self, cx, cy, rx, ry, a0, a1, r, color, alpha=255):
        steps = 48
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            x, y = cx + rx * math.cos(a), cy + ry * math.sin(a)
            if prev is not None:
                self.capsule(prev[0], prev[1], x, y, r, color, alpha)
            prev = (x, y)

    def glow(self, cx, cy, rad, color, strength):
        for y in range(max(0, int(cy - rad)), min(H, int(cy + rad) + 1)):
            dy = (y - cy) / rad
            if abs(dy) > 1:
                continue
            dx = rad * math.sqrt(1 - dy * dy)
            # horizontal falloff in chunks
            n = 24
            for i in range(n):
                t0 = -1 + 2 * i / n
                t1 = -1 + 2 * (i + 1) / n
                d = math.sqrt(((t0 + t1) / 2) ** 2 + dy * dy)
                a = int(strength * max(0.0, 1 - d) ** 2)
                if a > 0:
                    self.span(y, cx + t0 * dx, cx + t1 * dx, color, a)

    def speckle(self, rng, x0, y0, x1, y1, count, colors, rmax=3, alpha=90):
        for _ in range(count):
            x = rng.uniform(x0, x1)
            y = rng.uniform(y0, y1)
            r = rng.uniform(0.8, rmax)
            self.ellipse(x, y, r, r * 0.7, rng.choice(colors), alpha)


def draw():
    c = Canvas()
    rng = random.Random(20261226)

    # ---- back wall: deep warm teal-brown, tiled, lamp glow
    for y in range(H):
        t = y / H
        c.span(y, 0, W - 1, mix((38, 52, 54), (74, 52, 38), t))
    for ty in range(0, 660, 92):
        c.rect(0, ty, W, ty + 3, (30, 40, 42), 120)
        off = 60 if (ty // 92) % 2 else 0
        for tx in range(off, W, 124):
            c.rect(tx, ty, tx + 3, ty + 92, (30, 40, 42), 90)
    c.glow(430, 300, 620, (255, 190, 110), 70)

    # hanging lamp, top left-of-centre
    c.capsule(430, 0, 430, 96, 5, INK)
    c.polygon([(352, 168), (508, 168), (462, 92), (398, 92)], (176, 62, 44))
    c.polygon([(352, 168), (508, 168), (492, 146), (368, 146)], (140, 44, 34))
    c.ellipse(430, 172, 66, 16, (255, 214, 140))
    c.ellipse(430, 176, 30, 20, (255, 236, 180))
    c.glow(430, 200, 380, (255, 205, 130), 80)

    # shelf with jars, top right (silhouettes, no labels)
    c.rect(700, 196, 1010, 212, (92, 58, 36))
    c.rect(700, 212, 1010, 220, (64, 38, 24))
    for jx, jw, jh, jc in [(724, 52, 86, (150, 96, 52)), (792, 44, 66, (116, 130, 96)),
                           (852, 58, 96, (168, 74, 58)), (928, 48, 74, (196, 150, 84))]:
        c.rect(jx, 196 - jh, jx + jw, 196, jc, 235)
        c.rect(jx - 3, 196 - jh - 12, jx + jw + 3, 196 - jh, (70, 44, 28))
        c.rect(jx + 6, 196 - jh + 10, jx + 14, 188, (255, 240, 210), 70)

    # ---- cat shadow on the wall: the reason for the hurry
    sh = (22, 28, 30)
    c.ellipse(884, 322, 122, 108, sh, 165)                 # head
    c.polygon([(792, 268), (806, 164), (870, 234)], sh, 165)   # ear L
    c.polygon([(910, 232), (972, 158), (982, 262)], sh, 165)   # ear R
    c.bezier((806, 424), (712, 478), (618, 458), 36, 27, sh, 140)  # reaching arm
    for i, fx in enumerate((600, 584, 576)):               # paw toes
        c.ellipse(fx, 442 + i * 27, 32, 16, sh, 140, rot=0.5)
    for ex in (842, 922):                                  # amber eye slits
        c.ellipse(ex, 322, 17, 20, (255, 176, 64), 235)
        c.ellipse(ex, 322, 5, 17, (30, 20, 12), 255)
        c.ellipse(ex - 5, 314, 4, 5, (255, 240, 200), 255)

    # ---- counter
    for y in range(648, H):
        t = (y - 648) / (H - 648)
        c.span(y, 0, W - 1, mix((146, 96, 58), (96, 58, 34), t))
    c.rect(0, 640, W, 656, (196, 140, 88))
    c.rect(0, 656, W, 664, (70, 42, 26))
    for i, py in enumerate(range(712, H, 74)):
        c.rect(0, py, W, py + 4, (78, 48, 28), 160)
    rng2 = random.Random(7)
    for _ in range(90):  # wood grain streaks
        gx, gy = rng2.uniform(0, W), rng2.uniform(670, H - 10)
        c.capsule(gx, gy, gx + rng2.uniform(40, 150), gy + rng2.uniform(-3, 3),
                  1.6, (80, 50, 30), 70)
    c.glow(560, 760, 560, (255, 200, 130), 46)

    # ---- hamster house doorway, far left: warm home
    c.polygon([(18, 792), (18, 560), (70, 492), (150, 492), (202, 560), (202, 792)],
              (104, 64, 40))
    c.polygon([(38, 792), (38, 572), (78, 516), (142, 516), (182, 572), (182, 792)],
              (255, 196, 110))
    c.glow(110, 660, 190, (255, 210, 140), 110)
    c.ellipse(110, 756, 58, 26, (214, 92, 76))            # little bed
    c.ellipse(110, 744, 58, 24, (240, 130, 104))
    c.ellipse(82, 736, 22, 13, (255, 240, 214))           # pillow
    c.polygon([(30, 792), (190, 792), (216, 830), (6, 830)], (150, 52, 48))  # mat
    c.polygon([(52, 800), (168, 800), (182, 820), (38, 820)], (196, 84, 70))

    # ---- tipped plate + jam jar behind croissant (the crime scene)
    c.ellipse(918, 716, 108, 30, (52, 34, 24), 120)       # shadow
    c.ellipse(918, 700, 112, 34, (238, 232, 218))
    c.ellipse(918, 694, 112, 34, (252, 248, 238))
    c.ellipse(918, 694, 78, 22, (226, 216, 196))
    c.arc(918, 694, 96, 28, math.pi * 0.05, math.pi * 0.95, 4, (176, 92, 70))
    c.ellipse(972, 640, 30, 44, (196, 44, 52), 240, rot=0.9)   # toppled jam
    c.ellipse(940, 668, 46, 14, (214, 56, 62), 220)            # spill
    c.ellipse(918, 676, 26, 8, (228, 84, 84), 200)

    # crumb trail: plate -> croissant -> hamster
    trail = [(852, 726), (806, 744), (760, 730), (716, 752), (664, 738),
             (612, 760), (560, 746), (512, 766), (466, 752), (428, 774)]
    for i, (x, y) in enumerate(trail):
        r = 13 - i * 0.7
        c.ellipse(x, y + 5, r, r * 0.45, (60, 38, 22), 110)
        c.ellipse(x, y, r, r * 0.72, (226, 168, 92))
        c.ellipse(x - r * 0.3, y - r * 0.3, r * 0.45, r * 0.3, (248, 206, 138))

    # ================= THE CROISSANT (the giant) =================
    # crescent of fat segments along a shallow arc, tips curling up
    segs = [  # cx, cy, rx, ry, rot
        (438, 618, 62, 46, 0.85),
        (512, 560, 92, 72, 0.62),
        (606, 516, 118, 98, 0.34),
        (716, 500, 132, 112, 0.05),
        (824, 524, 116, 96, -0.30),
        (908, 578, 88, 68, -0.62),
        (962, 648, 56, 42, -0.95),
    ]
    c.ellipse(706, 742, 330, 52, (52, 32, 20), 130)       # ground shadow
    for (cx, cy, rx, ry, rot) in segs:                    # dark outline pass
        c.ellipse(cx, cy + 7, rx + 9, ry + 9, (122, 62, 26), 255, rot=rot)
    for i, (cx, cy, rx, ry, rot) in enumerate(segs):
        base = mix((206, 128, 54), (232, 158, 72), i / (len(segs) - 1))
        c.ellipse(cx, cy, rx, ry, base, 255, rot=rot)
        # baked top sheen
        c.ellipse(cx - rx * 0.12, cy - ry * 0.38, rx * 0.72, ry * 0.5,
                  mix(base, (252, 206, 128), 0.75), 255, rot=rot)
        c.ellipse(cx - rx * 0.2, cy - ry * 0.52, rx * 0.4, ry * 0.26,
                  (255, 228, 168), 200, rot=rot)
        # flaky layer lines
        for k in (-0.45, -0.12, 0.22):
            c.arc(cx, cy + ry * k, rx * 0.82, ry * 0.62,
                  math.pi * 1.08, math.pi * 1.92, 4.5, (160, 88, 36), 170)
        # toasted underside
        c.arc(cx, cy, rx * 0.94, ry * 0.94, math.pi * 0.12, math.pi * 0.88,
              9, (150, 78, 32), 150)
    c.speckle(rng, 420, 400, 990, 700, 420,
              [(255, 226, 160), (176, 102, 44), (244, 188, 106)], 3.2, 80)
    # soft steam wisps curling off the warm pastry
    steam = (255, 240, 218)
    for (sx, sy) in [(668, 388), (748, 380), (826, 398)]:
        for i in range(7):  # dotted wisp, fading as it rises and curls
            t = i / 6
            c.ellipse(sx + 26 * math.sin(t * 4.2), sy - 84 * t,
                      7 - 3 * t, 10 - 4 * t, steam, int(96 * (1 - t) + 18))
    # buttery gloss pooling on the fat segments
    for (gx, gy, gr) in [(612, 472, 74), (720, 452, 88), (828, 482, 70)]:
        c.glow(gx, gy, gr, (255, 224, 150), 62)

    # ================= rope harness =================
    rope = (210, 170, 108)
    rope_d = (138, 100, 54)
    # two wraps cinched around the croissant's left tip segment
    c.arc(462, 600, 66, 56, math.pi * 0.55, math.pi * 1.72, 10, rope_d)
    c.arc(462, 600, 66, 56, math.pi * 0.55, math.pi * 1.72, 6, rope)
    c.arc(486, 588, 70, 60, math.pi * 0.6, math.pi * 1.66, 9, rope_d)
    c.arc(486, 588, 70, 60, math.pi * 0.6, math.pi * 1.66, 5, rope)
    # two taut strands running to the hamster's paws
    for (x0, y0, x1, y1) in [(414, 560, 322, 596), (420, 628, 330, 640)]:
        c.capsule(x0, y0, x1, y1, 8, rope_d)
        c.capsule(x0, y0, x1, y1, 4.5, rope)
        for t in [i / 8 for i in range(9)]:
            x = x0 + (x1 - x0) * t
            y = y0 + (y1 - y0) * t
            c.capsule(x - 4, y - 6, x + 4, y + 6, 2.2, rope_d, 200)
    c.ellipse(416, 592, 14, 12, rope_d)                   # knot
    c.ellipse(416, 592, 9, 8, rope)

    # ================= THE HAMSTER (the hero) =================
    # side profile, facing home (left), whole body leaning into the rope
    c.ellipse(282, 812, 132, 26, (52, 32, 20), 130)       # shadow
    fur = (234, 166, 98)
    fur_d = (198, 126, 68)
    cream = (255, 238, 210)
    pink = (246, 196, 150)
    for i, yy in enumerate((814, 834)):                   # skid marks
        c.capsule(310 + i * 30, yy, 448 + i * 34, yy - 7, 4, (70, 44, 26), 140)
    # hind leg braced east, toes dug in westward
    c.bezier((330, 736), (366, 770), (356, 798), 24, 18, fur_d)
    c.ellipse(338, 802, 42, 16, pink, 255, rot=0.12)
    for tx in (306, 320, 334):
        c.ellipse(tx, 808, 8, 6, pink)
    # front foot planted far west, sliding
    c.bezier((238, 744), (214, 776), (196, 796), 20, 15, fur_d)
    c.ellipse(182, 802, 38, 15, pink, 255, rot=-0.1)
    for tx in (152, 166, 180):
        c.ellipse(tx, 806, 7, 5, pink)
    # body: long diagonal, rump high east, shoulders low west
    c.ellipse(302, 688, 122, 88, fur_d, 255, rot=0.38)
    c.ellipse(296, 680, 118, 84, fur, 255, rot=0.38)
    c.ellipse(268, 720, 78, 52, cream, 255, rot=0.38)     # belly
    c.ellipse(404, 640, 24, 18, cream)                    # tail nub
    c.ellipse(404, 640, 24, 18, fur_d, 70)
    # head, low and west, cheek pouch stuffed round
    c.ellipse(206, 596, 86, 76, fur_d, 255, rot=0.25)
    c.ellipse(200, 588, 82, 72, fur, 255, rot=0.25)
    c.ellipse(168, 632, 54, 44, cream, 255, rot=0.2)      # stuffed cheek
    c.ellipse(140, 612, 34, 26, (255, 246, 226), 255, rot=0.2)  # muzzle
    c.ellipse(252, 524, 30, 24, fur_d, 255, rot=0.7)      # ear, flattened
    c.ellipse(252, 524, 17, 13, (244, 168, 150), 255, rot=0.7)
    # red rescue bandana, tails streaming east with the strain
    c.arc(204, 584, 80, 68, math.pi * 1.04, math.pi * 1.96, 17, (198, 48, 52))
    c.arc(204, 584, 80, 68, math.pi * 1.04, math.pi * 1.96, 8, (226, 76, 72))
    c.ellipse(282, 548, 15, 13, (198, 48, 52))
    c.bezier((290, 552), (342, 524), (382, 552), 11, 5, (214, 60, 60))
    c.bezier((288, 564), (334, 566), (362, 596), 9, 4, (190, 44, 50))
    # straining profile face: squeezed eye, grimace, pink nose west
    c.capsule(158, 576, 186, 590, 7, INK)
    c.capsule(186, 576, 158, 590, 7, INK)
    c.arc(172, 554, 26, 13, math.pi * 1.08, math.pi * 1.82, 7, fur_d)  # brow
    c.ellipse(116, 606, 13, 10, (232, 110, 116))          # nose
    c.ellipse(112, 602, 5, 4, (255, 190, 190))
    c.arc(146, 630, 26, 16, math.pi * 0.15, math.pi * 0.85, 5, INK)  # grimace
    c.ellipse(196, 626, 18, 12, (244, 150, 130), 150)     # blush
    for wy, tilt in ((600, -16), (614, -2), (628, 12)):   # whiskers swept east
        c.capsule(128, wy, 196, wy + tilt, 2.5, (255, 246, 230), 170)
    # arms reaching back east, paws clamped on both rope strands
    c.bezier((272, 652), (306, 628), (320, 600), 17, 13, fur_d)
    c.bezier((272, 652), (306, 628), (320, 600), 12, 9, fur)
    c.ellipse(322, 596, 19, 16, pink)
    for px in (310, 322, 334):
        c.capsule(px, 584, px, 598, 3, fur_d)
    c.bezier((262, 700), (304, 686), (328, 648), 15, 12, fur_d)
    c.bezier((262, 700), (304, 686), (328, 648), 10, 8, fur)
    c.ellipse(330, 642, 16, 14, pink)
    for px in (320, 331, 342):
        c.capsule(px, 631, px, 644, 3, fur_d)
    # sweat drops flying off
    for (sx, sy, sr, srot) in [(104, 512, 15, -0.6), (308, 478, 17, 0.6),
                               (366, 536, 12, 0.9), (84, 668, 11, -0.9)]:
        c.ellipse(sx, sy, sr * 0.72, sr, (168, 216, 244), 235, rot=srot)
        c.polygon([(sx - sr * 0.6, sy - sr * 0.4), (sx + sr * 0.6, sy - sr * 0.4),
                   (sx + math.sin(srot) * sr * 1.5, sy - sr * 1.7)],
                  (168, 216, 244), 235)
        c.ellipse(sx - 3, sy + 2, 3.5, 5, (240, 250, 255), 220)
    c.speckle(rng, 130, 500, 410, 800, 170,
              [(255, 220, 170), (206, 140, 78)], 2.6, 55)

    # foreground crumbs + flour pawprints toward home
    for (x, y, r) in [(120, 884, 16), (300, 918, 20), (560, 896, 15),
                      (790, 924, 22), (950, 884, 16), (452, 852, 12)]:
        c.ellipse(x, y + 6, r, r * 0.4, (56, 36, 22), 110)
        c.ellipse(x, y, r, r * 0.7, (230, 174, 98))
        c.ellipse(x - r * 0.3, y - r * 0.3, r * 0.45, r * 0.3, (250, 212, 146))
    for i in range(5):
        px, py = 150 + i * 52, 852 - (i % 2) * 16
        c.ellipse(px, py, 11, 8, (255, 244, 224), 120, rot=0.4)
        for dx in (-10, 0, 10):
            c.ellipse(px + dx, py - 13, 4.5, 5.5, (255, 244, 224), 120)

    # foreground rolling pin the rescue must still cross, flour-dusted
    c.ellipse(700, 972, 300, 30, (52, 32, 20), 110)
    c.capsule(470, 946, 920, 922, 34, (150, 104, 64))
    c.capsule(470, 938, 920, 914, 26, (196, 146, 96))
    c.capsule(478, 930, 912, 907, 10, (228, 184, 130), 200)
    c.capsule(392, 950, 470, 946, 15, (122, 78, 44))
    c.capsule(920, 922, 998, 918, 15, (122, 78, 44))
    c.ellipse(392, 950, 17, 17, (150, 104, 64))
    c.ellipse(998, 918, 17, 17, (150, 104, 64))
    c.speckle(rng, 470, 900, 930, 950, 130,
              [(255, 246, 230), (240, 228, 204)], 3.4, 110)
    c.speckle(rng, 90, 938, 390, 982, 90,
              [(255, 246, 230), (240, 228, 204)], 3.6, 90)  # flour drift

    # warm vignette
    c.glow(512, 540, 760, (255, 196, 120), 26)
    for i in range(26):
        a = int(90 * (1 - i / 26))
        c.rect(0, i * 3, W, i * 3 + 3, (20, 14, 10), a // 3)
        c.rect(0, H - i * 3 - 3, W, H - i * 3, (20, 14, 10), a // 2)
        c.rect(i * 3, 0, i * 3 + 3, H, (20, 14, 10), a // 3)
        c.rect(W - i * 3 - 3, 0, W - i * 3, H, (20, 14, 10), a // 3)
    return c


def write_png(c, path):
    raw = b"".join(b"\x00" + bytes(row) for row in c.px)

    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    write_png(draw(), os.path.join(out_dir, "entry.png"))


if __name__ == "__main__":
    main()
