# SPDX-License-Identifier: GPL-2.0-or-later
"""
Ready-made animations for the OLED (the "My picture or GIF" block). Each is a scene as big as the whole
screen, drawn pixel by pixel by the code below: no stored pictures, and nobody else's art is used.

To add one: write a function that returns a Canvas for time t (0 to 1, where 1 leads back into 0), and
list it in GALLERY.
"""
import math
import random

from editor.oled_picture import SourcePicture

WIDTH, HEIGHT = 32, 128
BAYER = [[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]


class Canvas:

    def __init__(self, height):
        self.height = height
        self.buf = bytearray(WIDTH * height)

    def px(self, x, y, on=True):
        x, y = int(x), int(y)
        if 0 <= x < WIDTH and 0 <= y < self.height:
            self.buf[y * WIDTH + x] = 255 if on else 0

    def line(self, x0, y0, x1, y1, on=True):
        n = max(1, math.ceil(max(abs(x1 - x0), abs(y1 - y0))))
        for i in range(n + 1):
            self.px(round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n), on)

    def rect(self, x0, y0, x1, y1, on=True):
        """ x1, y1 not included """
        for y in range(int(y0), int(y1)):
            for x in range(int(x0), int(x1)):
                self.px(x, y, on)

    def ellipse(self, cx, cy, rx, ry, on=True):
        if rx <= 0 or ry <= 0:
            return
        for y in range(math.floor(cy - ry), math.ceil(cy + ry) + 1):
            for x in range(math.floor(cx - rx), math.ceil(cx + rx) + 1):
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1:
                    self.px(x, y, on)

    def polygon(self, points, on=True, pattern=None):
        """ Filled convex polygon; pattern(x, y) says which of its pixels to draw """
        for y in range(math.floor(min(p[1] for p in points)), math.ceil(max(p[1] for p in points)) + 1):
            xs = []
            for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
                if y0 != y1 and min(y0, y1) <= y <= max(y0, y1):
                    xs.append(x0 + (x1 - x0) * (y - y0) / (y1 - y0))
            if xs:
                for x in range(round(min(xs)), round(max(xs)) + 1):
                    if pattern is None or pattern(x, y):
                        self.px(x, y, on)


def shade(c, x, y, v):
    c.px(x, y, v * 16 > BAYER[y & 3][x & 3] + 0.5)


def peak(c, px, py, spread, bottom, snow):
    """ Mountain: white on the lit left side, dark with a hatch on the right """
    r = random.Random(px * 31 + py)
    jag = 0
    for y in range(py, bottom):
        d = y - py
        jag = max(-2, min(2, jag + r.choice((-1, 0, 1))))
        l, rr = round(px - d * spread), round(px + d * spread)
        c.rect(l - 1, y, rr + 2, y + 1, False)
        ridge_x = px + round(jag * min(1, d / 8))
        for x in range(l, rr + 1):
            if x <= ridge_x:
                c.px(x, y, d < snow or (x + y) % 2 == 0)
            else:
                c.px(x, y, (x - y) % 4 == 0 and d > 4)
        c.px(l, y); c.px(rr, y)


def pine(c, x, base, h):
    for i in range(h):
        w = (i % 4) * 0.7 + i * 0.16
        c.rect(round(x - w) - 2, base - h + i - 1, round(x + w) + 3, base - h + i + 1, False)
    for i in range(h):
        w = (i % 4) * 0.7 + i * 0.16
        c.rect(round(x - w), base - h + i, round(x + w) + 1, base - h + i + 1)
    c.rect(x, base, x + 1, base + 2)


def cloud(c, cx, cy, s):
    for dx, dy, r in ((-6, 0, 3), (-1, -2, 4.4), (5, 0, 3.2)):
        c.ellipse(cx + dx * s, cy + dy * s, r * s * 1.2, r * s)
    c.rect(cx - 16 * s, cy + 2, cx + 16 * s, cy + 8 * s, False)


def balloon(t):
    """ A hot air balloon over mountains """
    c = Canvas(HEIGHT)
    r = random.Random(4)
    for _ in range(16):
        c.px(r.randrange(WIDTH), r.randrange(60))
    drift = (t * 64) % 64 - 16
    cloud(c, drift, 20, .8); cloud(c, (drift + 34) % 64 - 16, 66, .6)
    cx, cy = 15.5 + round(1.4 * math.sin(t * 2 * math.pi)), 38 + round(2.4 * math.sin(t * 4 * math.pi))
    c.ellipse(cx, cy, 11.5, 12.5, False); c.polygon([(cx - 10, cy + 6), (cx + 10, cy + 6), (cx + 4, cy + 18), (cx - 4, cy + 18)], False)
    c.ellipse(cx, cy, 10, 11)
    c.polygon([(cx - 8.6, cy + 5), (cx + 8.6, cy + 5), (cx + 2.5, cy + 15), (cx - 2.5, cy + 15)])
    for y in range(cy - 11, cy + 16):      # gores of the envelope
        w = 10 * math.sqrt(max(0, 1 - ((y - cy) / 11) ** 2)) if y < cy + 5 else 8.6 - (y - cy - 5) * .61
        for k in (-.62, -.2, .2, .62):
            c.px(round(cx + w * k), y, False)
        for x in range(math.ceil(cx + w * .2), math.ceil(cx + w * .62)):
            if (x + y) % 2: c.px(x, y, False)
        for x in range(math.ceil(cx - w), math.ceil(cx - w * .62)):
            if (x + y) % 2: c.px(x, y, False)
    c.line(cx - 2, cy + 16, cx - 2, cy + 18); c.line(cx + 2, cy + 16, cx + 2, cy + 18)
    c.rect(cx - 3, cy + 19, cx + 4, cy + 23); c.rect(cx - 2, cy + 20, cx + 3, cy + 21, False)
    peak(c, 24, 80, .62, HEIGHT, 9); peak(c, 8, 90, .6, HEIGHT, 7)
    for x, b, h in ((2, 126, 13), (9, 128, 11), (16, 126, 15), (23, 128, 11), (30, 126, 14)):
        pine(c, x, b, h)
    return c


def rocket(t):
    """ A rocket between a ringed planet and a moon """
    c = Canvas(HEIGHT)
    r = random.Random(9)
    for _ in range(26):
        x, y, v = r.randrange(WIDTH), r.randrange(HEIGHT), r.choice((1, 2))
        c.px(x, (y + t * HEIGHT * v) % HEIGHT)
    # ringed planet and a cratered moon
    def ring(front):
        for i in range(90):
            a = i / 90 * 2 * math.pi
            if (math.sin(a) >= 0) == front:
                x, y = 21 + 10.5 * math.cos(a), 18 + 2.6 * math.sin(a) - 3.6 * math.cos(a)
                if front:
                    c.px(x, y + 1, False)
                    c.px(x, y - 1, False)
                c.px(x, y)
    ring(False)
    c.ellipse(21, 18, 7.5, 7.5, False)
    c.ellipse(21, 18, 6.5, 6.5)
    for y in range(11, 26):
        for x in range(14, 29):
            if x + y > 43 and (x + y) % 2 and math.hypot(x - 21, y - 18) < 6.5:
                c.px(x, y, False)
    ring(True)
    c.ellipse(3, 112, 13, 13, False); c.ellipse(3, 112, 12, 12)
    for x, y, q in ((5, 105, 2.4), (9, 114, 1.8), (1, 117, 3)):
        c.ellipse(x, y, q, q, False); c.px(x - 1, y - 1)
    x, y = 17, 46 + round(1.5 * math.sin(t * 2 * math.pi))
    c.rect(x - 8, y - 14, x + 9, y + 30, False)
    for i in range(30):                                  # body
        w = 5 * math.sin(min(1, (i + 1) / 15) * math.pi / 2)
        if i > 21: w -= (i - 21) * .18
        c.rect(round(x - w), y - 12 + i, round(x + w) + 1, y - 11 + i)
        for q in range(round(x + w * .25), round(x + w) + 1):
            if (q + i) % 2: c.px(q, y - 12 + i, False)
        c.px(round(x + w), y - 12 + i)
    c.rect(x - 4, y - 4, x + 5, y - 3, False)
    c.ellipse(x, y + 2, 2.6, 2.6, False); c.ellipse(x, y + 2, 1.3, 1.3)
    for s in (-1, 1):
        c.polygon([(x + s * 5, y + 8), (x + s * 9, y + 17), (x + s * 9, y + 21), (x + s * 4, y + 17)])
    f = random.Random(int(t * 24))
    for k in range(-3, 4):
        c.line(x + k, y + 20, x + k * .5, y + 25 + (4 - abs(k)) * 2.5 + f.random() * 6)
    return c


def sunset(t):
    """ The sun going down behind a sail boat """
    c = Canvas(HEIGHT)
    horizon = 78
    for y in range(6, horizon, 1):
        for x in range(WIDTH):
            shade(c, x, y, max(0, (y - 22) / 130))
    c.ellipse(15.5, 62, 14.5, 14.5, False); c.ellipse(15.5, 62, 13, 13)
    for k, y in enumerate((56, 61, 66, 71, 75)):
        c.rect(0, y, WIDTH, y + 1 + k // 2, False)
        if k < 5:
            for yy in range(y, y + 1 + k // 2):
                for x in range(WIDTH):
                    if abs(x - 15.5) > 14: shade(c, x, yy, (yy - 22) / 130)
    for bx, by, p in ((7, 30, 0), (14, 24, .3), (23, 33, .6)):
        up = 1 if math.sin((t * 4 + p) * 2 * math.pi) > 0 else -1
        c.rect(bx - 4, by - 3, bx + 5, by + 3, False)
        for s in (-1, 1):
            c.line(bx, by, bx + 2 * s, by - 2 * up); c.line(bx + 2 * s, by - 2 * up, bx + 4 * s, by - up)
    c.rect(0, horizon, WIDTH, HEIGHT, False); c.line(0, horizon, 31, horizon)
    y, k = horizon + 3, 0
    while y < HEIGHT:
        r = random.Random(k)
        spread = max(3, 13 - abs(y - horizon) * .16)
        sway = 1.6 * math.sin(t * 2 * math.pi + k * 1.3)
        c.line(15.5 - spread + sway + r.random() * 4, y, 15.5 + spread + sway - r.random() * 4, y)
        for _ in range(2):
            x = r.randrange(WIDTH) + round(2 * math.sin(t * 2 * math.pi + k))
            c.line(x, y + 1, x + 2 + r.randrange(3), y + 1)
        y += 3 + k // 5; k += 1
    # little sail boat
    bx, by = 24, 92 + round(math.sin(t * 4 * math.pi) * .8)
    c.rect(bx - 8, by - 15, bx + 8, by + 5, False)
    c.polygon([(bx, by - 14), (bx, by - 2), (bx - 6, by - 2)]); c.polygon([(bx + 2, by - 11), (bx + 2, by - 2), (bx + 6, by - 2)], pattern=lambda x, y: (x + y) % 2 == 0)
    c.line(bx + 2, by - 11, bx + 6, by - 2)
    c.polygon([(bx - 7, by), (bx + 7, by), (bx + 4, by + 3), (bx - 4, by + 3)])
    return c


def night(t):
    """ Mountain lake under the moon """
    c = Canvas(HEIGHT)
    r = random.Random(2)
    for i in range(24):
        x, y = r.randrange(WIDTH), r.randrange(44)
        if (t * 3 + i * .37) % 1 > .25: c.px(x, y)
        if i % 8 == 0 and (t * 3 + i * .37) % 1 > .5:
            for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)): c.px(x + a, y + b)
    c.ellipse(22, 16, 9, 9, False); c.ellipse(22, 16, 7.5, 7.5); c.ellipse(26, 13.5, 6.6, 6.6, False)
    if t < .22:
        p = t / .22; c.line(2 + p * 22, 30 + p * 10, 2 + max(0, p - .25) * 22, 30 + max(0, p - .25) * 10)
    shore = 92
    peak(c, 27, 48, .55, shore, 12); peak(c, 9, 40, .48, shore, 16)
    for x, h in ((1, 17), (7, 13), (13, 10), (19, 12), (25, 16), (31, 19)):
        pine(c, x, shore - 1, h)
    c.rect(0, shore, WIDTH, HEIGHT, False); c.line(0, shore, 31, shore)
    # reflection, broken up by ripples
    for y in range(shore + 2, HEIGHT):
        src = shore - round((y - shore) * 1.45)
        dx = round(1.3 * math.sin(y * .9 + t * 2 * math.pi)) if y > shore + 4 else 0
        for x in range(WIDTH):
            if 0 <= x + dx < WIDTH and c.buf[src * WIDTH + x + dx] and (y % 3 != 0) and (x + y) % 2 == 0: c.px(x, y)
    return c


def sprite(c, x, y, rows, mirror=False):
    """ '#' lit, '.' black, ' ' left alone """
    for dy, row in enumerate(rows):
        for dx, ch in enumerate(row[::-1] if mirror else row):
            if ch != ' ':
                c.px(round(x) + dx, round(y) + dy, ch == '#')


def twinkle(c, t, seed, count, bottom):
    r = random.Random(seed)
    for i in range(count):
        x, y, p = r.randrange(WIDTH), r.randrange(bottom), r.random()
        if (t * 2 + p) % 1 > 0.25:
            c.px(x, y)


def city(t):
    """ Skyscrapers at night """
    c = Canvas(HEIGHT)
    twinkle(c, t, 12, 18, 50)
    c.ellipse(8, 14, 6.5, 6.5)
    for x, y, q in ((6, 12, 1.6), (10, 16, 1.2), (9, 10, .9)):
        c.ellipse(x, y, q, q, False)
    # a plane with a blinking light
    px = t * 46 - 8
    sprite(c, px, 30 - t * 6, (" #     ", " ##  # ", "#######", "  ##   "))
    if int(t * 12) % 2:
        c.px(px + 8, 31 - t * 6)
    # far buildings
    for x, top, w in ((-1, 66, 7), (5, 52, 6), (12, 62, 7), (20, 46, 6), (26, 60, 7)):
        for y in range(top, HEIGHT):
            for xx in range(x, x + w):
                shade(c, xx, y, 0.34)
        c.line(x, top, x + w - 1, top)
    c.line(22, 38, 22, 46)
    c.px(22, 37, int(t * 4) % 2 == 0)
    # near buildings
    r = random.Random(6)
    for x, top, w in ((-2, 84, 10), (21, 78, 12), (9, 70, 11)):
        c.rect(x - 1, top - 1, x + w + 1, HEIGHT, False)
        c.line(x, top, x + w - 1, top)
        c.line(x, top, x, HEIGHT)
        c.line(x + w - 1, top, x + w - 1, HEIGHT)
        for y in range(top + 3, 116, 5):
            for wx in range(x + 2, x + w - 2, 3):
                lit, odd = r.random() < 0.62, r.random()
                if odd < 0.16:
                    lit = (t + odd * 6) % 1 < 0.5
                if lit:
                    c.rect(wx, y, wx + 2, y + 3)
    c.line(14, 62, 14, 70)
    c.px(14, 61, int(t * 4 + 0.5) % 2 == 0)
    c.rect(12, 67, 17, 70)
    # street
    c.rect(0, 117, WIDTH, HEIGHT, False)
    c.line(0, 117, 31, 117)
    for x in range(-8, WIDTH + 8, 8):
        c.line(x, 125, x + 3, 125)
    sprite(c, 40 - t * 52, 118, ("   ####  ", "  #..#.# ", "#########", "#########", " ##...## "))
    return c


def waterfall(t):
    """ A waterfall between cliffs, into a pool """
    c = Canvas(HEIGHT)
    twinkle(c, t, 21, 10, 24)
    c.ellipse(15.5, 14, 7, 7)
    for x, y, q in ((13, 12, 1.5), (18, 15, 2), (16, 10, .9)):
        c.ellipse(x, y, q, q, False)
    r = random.Random(3)
    left, right = [], []
    a, b = 10, 21
    for y in range(HEIGHT):
        if y % 4 == 0:
            a = max(7, min(11, a + r.choice((-1, 0, 1))))
            b = max(20, min(24, b + r.choice((-1, 0, 1))))
        left.append(a)
        right.append(b)
    top, pool = 44, 104
    for y in range(top, pool + 4):
        for x in range(WIDTH):
            if x < left[y] or x > right[y]:
                # rock: slanting cracks and ledges
                edge = x in (left[y] - 1, right[y] + 1)
                crack = (x * 3 + y * 2) % 13 == 0 or (y + (x // 4) * 5) % 17 == 0
                c.px(x, y, edge or crack or y == top)
    r = random.Random(8)
    for x in range(8, 24):
        off, length, speed = r.randrange(20), r.randrange(8, 15), r.choice((1, 2))
        for y in range(top + (abs(x - 15) > 5), pool):
            if left[y] + 1 <= x < right[y] and (y - off - t * 20 * speed) % 20 < length:
                c.px(x, y)
    for x, base, h in ((3, 44, 18), (9, 44, 12), (23, 44, 13), (29, 44, 20)):
        pine(c, x, base, h)
    # foam and pool
    c.rect(0, pool, WIDTH, HEIGHT, False)
    for i in range(22):
        p = (t * 2 + i * 0.618) % 1
        x = 15.5 + (i - 10.5) * 0.75 + (i - 10.5) * 0.25 * p
        y = pool - 8 * p * (1 - p) * 4 * (0.4 + i % 3 * 0.3)
        c.ellipse(x, y, 1.3, 1.1)
    for k in range(5):
        q = (t + k / 5) % 1
        rx, ry = 4 + q * 20, 1 + q * 18
        for i in range(60):
            a = i / 60 * math.pi
            if (i + k * 3) % 7 < 5 - q * 3:
                c.px(15.5 + rx * math.cos(a), pool + 3 + ry * math.sin(a))
    for x, y, q in ((2, 112, 4), (29, 115, 5), (7, 126, 4)):
        c.ellipse(x, y, q + 1, q * .7 + 1, False)
        c.ellipse(x, y, q, q * .7)
        c.polygon([(x, y), (x + q, y), (x + q, y + q)], False, lambda px, py: (px + py) % 2)
    return c


CAMEL = ("               #   ",
         "               ####",
         "               ####",
         "    ##    ##   ##  ",
         "   ####  ####  ##  ",
         "   ####  ####  ##  ",
         "  ############ ##  ",
         " ############# ##  ",
         " ################  ",
         "# ##############   ",
         "#  ###########     ")


def camel(c, x, ground, t):
    """ Walking to the right; ground(x): where the sand is. t: 0 to 1 for a pair of steps """
    x = round(x)
    body = round(ground(x + 8)) - 16
    ours = Canvas(c.height)   # 255 where the camel is
    sprite(ours, x, body, CAMEL)
    for hip, phase in ((4, 0), (6, .5), (11, .75), (13, .25)):
        foot = x + hip + round(1.6 * math.sin((t + phase) * 2 * math.pi))
        ours.line(x + hip, body + 10, foot, max(body + 14, round(ground(foot)) - 1))
    lit = [(i % WIDTH, i // WIDTH) for i, v in enumerate(ours.buf) if v]
    for px, py in lit:
        c.rect(px - 1, py - 1, px + 2, py + 2, False)   # a dark outline, clear of the sand
    for px, py in lit:
        c.px(px, py)


def desert(t):
    """ Pyramids under a hot sun """
    c = Canvas(HEIGHT)
    cx, cy = 21, 22
    for i in range(12):
        a = (i + t) * math.pi / 6
        far = 15.5 if i % 2 else 13
        c.line(cx + 10.5 * math.cos(a), cy + 10.5 * math.sin(a), cx + far * math.cos(a), cy + far * math.sin(a))
    c.ellipse(cx, cy, 8, 8)
    for bx, by, p in ((5, 36, 0), (21, 46, .4)):
        up = 1 if (t * 4 + p) % 1 < .5 else -1
        for s in (-1, 1):
            c.line(bx, by, bx + 2 * s, by - 2 * up)
            c.line(bx + 2 * s, by - 2 * up, bx + 4 * s, by - up)
    for px, py, h in ((25, 54, 34), (9, 48, 40)):
        for y in range(py, py + h):
            d = y - py
            l, rr, mid = round(px - d * .62), round(px + d * .62), round(px + d * .16)
            c.rect(l - 1, y, rr + 2, y + 1, False)
            for x in range(l, rr + 1):
                if x <= mid:
                    c.px(x, y, not (d % 5 == 4 and (x + d) % 9 != 0))
                else:
                    c.px(x, y, (x + y) % 4 == 0 and y % 2 == 0)
            c.px(rr, y)
    r = random.Random(4)
    for level, wave, phase, v in ((87, 1.5, 0.3, 0), (110, 1.4, 2.4, .1), (119, 2, 4.4, .12)):
        tops = [round(level + wave * math.sin(x * .2 + phase)) for x in range(WIDTH)]
        for x in range(WIDTH):
            for y in range(tops[x] - 1, HEIGHT):
                c.px(x, y, False)
        for x in range(WIDTH):
            for y in range(tops[x], HEIGHT):
                shade(c, x, y, v if y < tops[x] + 9 else v * .6)
            c.px(x, tops[x])
        if level == 110:
            for x in (t * 32 - 22, t * 32 + 10):   # one takes over from the other
                camel(c, x, lambda q: level + wave * math.sin(q * .2 + phase), t * 3)
    # cactus
    c.rect(1, 109, 13, 128, False)
    c.rect(5, 112, 9, 128)
    c.px(5, 112, False)
    c.px(8, 112, False)
    c.rect(1, 116, 3, 123)
    c.rect(1, 121, 6, 123)
    c.rect(10, 118, 12, 126)
    c.rect(8, 124, 12, 126)
    for y in range(105, 128, 3):
        c.px(6, y, False)
    return c


FISH = ("#    ####  ",
        "##  ###### ",
        "########.##",
        "##  ###### ",
        "#    ####  ")
SMALL_FISH = ("# ## ", "##.##", "# ## ")


def reef(t):
    """ Under the sea """
    c = Canvas(HEIGHT)
    for x in range(WIDTH):
        y = round(5 + 1.6 * math.sin(x * math.pi / 8 + t * 2 * math.pi))
        c.px(x, y)
        c.px(x, y + 1)
        for yy in range(y + 3, 46):
            # shafts of light
            if (x + yy // 3) % 13 < 4:
                shade(c, x, yy, (46 - yy) / 90)
    # jellyfish
    pulse = math.sin(t * 4 * math.pi)
    jx, jy = 22 + round(math.sin(t * 2 * math.pi)), 36 + round(2 * math.cos(t * 4 * math.pi))
    c.rect(jx - 9, jy - 8, jx + 10, jy + 20, False)
    c.ellipse(jx, jy, 6.5 + pulse * .8, 6.5 - pulse * .6)
    c.rect(jx - 9, jy + 2, jx + 10, jy + 8, False)
    for k in range(-2, 3):
        for q in range(14 - abs(k) * 2):
            c.px(jx + k * 2.4 + math.sin(q * .7 + t * 4 * math.pi + k) * 1.1, jy + 2 + q)
    for x, y in ((-2, -2), (2, -3), (0, 0)):
        c.px(jx + x, jy + y, False)
    for k, (y, way, art, start) in enumerate(((62, 1, FISH, .1), (80, -1, FISH, .55), (24, -1, SMALL_FISH, .0),
                                              (29, -1, SMALL_FISH, .12), (70, 1, SMALL_FISH, .75), (74, 1, SMALL_FISH, .88))):
        p = (start + t) % 1
        x = p * 48 - 12 if way > 0 else 36 - p * 48
        yy = y + round(1.4 * math.sin(p * 4 * math.pi))
        c.rect(x - 1, yy - 1, x + len(art[0]) + 1, yy + len(art) + 1, False)
        sprite(c, x, yy, art, way < 0)
    # bubbles
    for k in range(6):
        p = (t + k * .37) % 1
        x, y, q = 4 + k * 5 % 26 + math.sin(p * 9) * 1.2, 112 - p * 104, 1 + k % 2
        if q == 1:
            c.px(x, y)
        else:
            for a, b in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                c.px(x + a, y + b)
    # seaweed, sand
    for k, (x, h) in enumerate(((2, 30), (6, 20), (27, 34), (31, 22), (21, 14))):
        for q in range(h):
            xx = x + math.sin(q * .28 + t * 2 * math.pi + k * 1.3) * (1 + q / 16)
            c.rect(round(xx) - 1, 120 - q, round(xx) + 2, 121 - q, False)
            c.px(xx, 120 - q)
            if q % 4 < 2 and q < h - 2:
                c.px(xx + (1 if q % 8 < 4 else -1), 120 - q)
    for x in range(WIDTH):
        y0 = round(119 + 1.5 * math.sin(x * .3))
        for y in range(y0 - 1, HEIGHT):
            c.px(x, y, False)
        for y in range(y0, HEIGHT):
            shade(c, x, y, .45)
        c.px(x, y0)
    c.rect(10, 112, 19, 124, False)
    sprite(c, 10, 113, ("    #    ", "    #    ", "   ###   ", "#########", " ###.### ", "  #####  ", "  ## ## ", " ##   ## "))
    return c


def lighthouse(t):
    """ A lighthouse sweeping its beam over the sea """
    c = Canvas(HEIGHT)
    twinkle(c, t, 33, 20, 60)
    lx, ly = 18, 35
    # the beam: turning, so it is long to one side, short, then long to the other
    a = t * 2 * math.pi
    reach, wide = 46 * math.cos(a), 5 + 5 * abs(math.sin(a))
    front = math.sin(a) > 0
    points = [(lx, ly - 1), (lx + reach, ly - wide - 3), (lx + reach, ly + wide + 3), (lx, ly + 1)]

    def beam():
        c.polygon(points, pattern=lambda x, y: (x + y) % 2 == 0 and (abs(x - lx) < 14 or y % 2 == 0))
    if abs(reach) > 4 and not front:
        beam()
    # tower
    c.rect(lx - 6, ly - 10, lx + 7, ly + 8, False)
    for y in range(ly + 4, 104):
        w = 4 + (y - ly) * .045
        l, rr = round(lx - w), round(lx + w)
        c.rect(l - 1, y, rr + 2, y + 1, False)
        band = (y - ly - 4) // 10 % 2 == 0
        for x in range(l, rr + 1):
            dark = x > lx + w * .3
            c.px(x, y, (not dark or (x + y) % 2 == 0) if band else False)
        c.px(l, y)
        c.px(rr, y)
    for wy in (56, 76):
        c.rect(lx - 1, wy, lx + 2, wy + 5)
    c.rect(lx - 2, 98, lx + 3, 104)
    c.rect(lx - 1, 99, lx + 2, 104, False)
    c.rect(lx - 6, ly + 3, lx + 7, ly + 5)          # balcony
    c.line(lx - 4, ly - 3, lx - 4, ly + 3)
    c.line(lx + 4, ly - 3, lx + 4, ly + 3)
    c.polygon([(lx - 5, ly - 4), (lx + 5, ly - 4), (lx, ly - 9)])
    c.ellipse(lx, ly, 2.4, 2.4)
    if abs(reach) > 4 and front:
        beam()
    if abs(reach) <= 12 and front:
        for k in range(8):
            q = k * math.pi / 4
            c.line(lx + 5 * math.cos(q), ly + 5 * math.sin(q), lx + 9 * math.cos(q), ly + 9 * math.sin(q))
    # rock
    r = random.Random(5)
    for x in range(WIDTH):
        top = round(104 + max(0, abs(x - lx) - 8) * 1.2 + r.random() * 2)
        for y in range(top, HEIGHT):
            c.px(x, y, y == top or (x * 5 + y * 3) % 11 == 0 or (y - top < 4 and (x + y) % 3 == 0))
    # waves in front
    for k, level in enumerate((111, 117, 123)):
        shift = (1 if k % 2 else -1) * t * 32 + k * 5
        for x in range(WIDTH):
            u = ((x + shift) % 16) / 16
            y = round(level - 2.6 * abs(math.sin(u * math.pi)) ** .6)
            for yy in range(y, level + 6):
                c.px(x, yy, False)
            c.px(x, y)
            if u < .5:
                c.px(x, y + 1)
            if (x + k) % 5 == 0:
                c.px(x, level + 3)
    return c


def cabin(t):
    """ A cabin in the snow, with smoke from its chimney """
    c = Canvas(HEIGHT)
    c.ellipse(24, 16, 6, 6)
    c.ellipse(27, 14, 5, 5, False)
    peak(c, 5, 44, .5, 100, 11)
    for x, b, h in ((1, 94, 20), (7, 96, 14), (30, 92, 24), (13, 95, 17)):
        pine(c, x, b, h)
    c.rect(0, 93, WIDTH, HEIGHT, False)
    # ground
    for x in range(WIDTH):
        y0 = round(94 - 2 * math.sin(x * .2 + .6))
        for y in range(y0 - 1, HEIGHT):
            c.px(x, y, y >= y0 and not (y > y0 + 5 and (x * 7 + y * 11) % 23 == 0))
    # cabin
    c.rect(5, 80, 28, 112, False)
    c.polygon([(16, 73), (2, 90), (30, 90)], False)
    c.polygon([(16, 75), (4, 88), (28, 88)])
    c.polygon([(16, 79), (9, 87), (23, 87)], False)
    for y in range(89, 111):
        for x in range(7, 26):
            c.px(x, y, y % 5 == 4 or x in (7, 25))
    glow = (math.sin(t * 6 * math.pi) + math.sin(t * 10 * math.pi)) > -.9
    for x in (9, 20):
        c.rect(x - 2, 90, x + 6, 101, False)
        c.rect(x - 1, 91, x + 5, 100)
        c.rect(x + 1, 92, x + 3, 99, False)
        c.rect(x, 95, x + 4, 96)
        c.rect(x - 1, 92, x, 99, False)
        c.rect(x + 4, 92, x + 5, 99, False)
        if not glow:
            c.rect(x + 1, 92, x + 3, 95)
    c.rect(14, 97, 19, 111, False)
    c.rect(14, 98, 19, 111)
    c.rect(15, 99, 18, 111, False)
    c.px(16, 105)
    c.rect(22, 74, 26, 84, False)
    c.rect(22, 75, 25, 83)
    c.rect(14, 111, 19, 128, False)
    for y in range(112, 128):
        for x in range(14 - (y - 112) // 5, 19 + (y - 112) // 5):
            c.px(x, y, (x + y) % 2 == 0)
    # smoke
    for k in range(5):
        p = (t + k / 5) % 1
        x, y, q = 23.5 - p * 6 + math.sin(p * 8) * 1.5, 72 - p * 34, 1 + p * 2.6
        for yy in range(math.floor(y - q), math.ceil(y + q) + 1):
            for xx in range(math.floor(x - q), math.ceil(x + q) + 1):
                if math.hypot(xx - x, yy - y) <= q:
                    c.px(xx, yy, p < .35 or (xx + yy) % 2 == 0)
    # snow
    r = random.Random(14)
    for k in range(22):
        x, y, phase = r.randrange(WIDTH), r.randrange(HEIGHT), r.random() * 6.3
        yy = (y + t * 128) % HEIGHT
        xx = x + round(1.5 * math.sin(t * 4 * math.pi + phase))
        if yy < 92 and not (4 <= xx <= 28 and yy > 73):
            c.px(xx, yy)
    return c


def airship(t):
    """ An airship over a sea of clouds """
    c = Canvas(HEIGHT)
    twinkle(c, t, 41, 18, 80)
    c.ellipse(22, 20, 10, 10)
    for x, y, q in ((18, 17, 2), (25, 24, 2.5), (24, 14, 1.3)):
        c.ellipse(x, y, q, q, False)
    cx, cy = 15, 52 + round(2 * math.sin(t * 2 * math.pi))
    c.ellipse(cx, cy, 15.5, 8.5, False)
    # fins
    c.polygon([(cx - 9, cy - 3), (cx - 14, cy - 9), (cx - 10, cy - 9), (cx - 4, cy - 4)])
    c.polygon([(cx - 9, cy + 3), (cx - 14, cy + 9), (cx - 10, cy + 9), (cx - 4, cy + 4)])
    # hull, with its seams and the shade below
    for y in range(cy - 7, cy + 8):
        for x in range(cx - 14, cx + 16):
            u, v = (x - cx) / 14.5, (y - cy) / 7.2
            if u * u + v * v > 1:
                continue
            seam = v and abs(v) < .95 and any(abs(v - k * math.sqrt(max(0, 1 - u * u))) < .07 for k in (-.45, .1))
            c.px(x, y, not seam and (v < .4 or (x + y) % 2 == 0))
    # gondola, propeller
    c.rect(cx - 5, cy + 8, cx + 8, cy + 14, False)
    c.line(cx - 3, cy + 7, cx - 3, cy + 9)
    c.line(cx + 5, cy + 7, cx + 5, cy + 9)
    c.polygon([(cx - 4, cy + 9), (cx + 7, cy + 9), (cx + 5, cy + 13), (cx - 3, cy + 13)])
    for x in (-2, 1, 4):
        c.px(cx + x, cy + 11, False)
    blade = 3 if int(t * 24) % 2 else 1
    c.rect(cx - 8, cy + 10, cx - 4, cy + 11)
    c.line(cx - 8, cy + 11 - blade, cx - 8, cy + 10 + blade)
    # the clouds below: far ones slow, near ones fast
    for k, (base, size, laps, period) in enumerate(((88, 3.5, 1, 16), (99, 5, -1, 16), (112, 6, 1, 32))):
        tops = []
        for x in range(WIDTH):
            u = ((x + t * 32 * laps + k * 7) % period) / period
            tops.append(base - size * abs(math.sin(u * math.pi)) ** .7 - 1.5 * abs(math.sin(u * 2 * math.pi)))
        for x in range(WIDTH):
            for y in range(round(tops[x]) - 1, HEIGHT):
                c.px(x, y, False)
            for y in range(round(tops[x]), HEIGHT):
                d = y - tops[x]
                shade(c, x, y, 1 if d < 3 else .55 - d * .03 + k * .15)
    return c


def river(t):
    """ A river winding down through a valley """
    c = Canvas(HEIGHT)
    c.ellipse(10, 18, 7, 7)
    for bx, by, p in ((22, 14, 0), (27, 20, .5)):
        up = 1 if (t * 4 + p) % 1 < .5 else -1
        for s in (-1, 1):
            c.line(bx, by, bx + 2 * s, by - 2 * up)
            c.line(bx + 2 * s, by - 2 * up, bx + 4 * s, by - up)
    peak(c, 24, 34, .75, 62, 8)
    peak(c, 5, 40, .7, 62, 6)
    c.rect(0, 60, WIDTH, HEIGHT, False)
    c.line(0, 60, 31, 60)

    def course(y):
        q = (y - 60) / 68
        return 17 + (2 + 9 * q) * math.sin(q ** .75 * 11.5 + 2.4), 1 + 4.6 * q
    # meadows: hatched, denser towards the river
    for y in range(61, HEIGHT):
        mid, half = course(y)
        for x in range(WIDTH):
            d = abs(x - mid) - half
            if d < 0:
                # water: bright, with ripples running down
                wave = (y * 1.5 + 2 * math.sin(x * 1.1) - t * 24) % 12
                c.px(x, y, not wave < 2.4)
            elif d >= 1.4:
                shade(c, x, y, .10 if d > 5 else .22)
    for x, base, h in ((4, 70, 8), (28, 68, 8), (22, 72, 9), (2, 84, 12), (29, 88, 13), (12, 93, 12), (3, 108, 15),
                       (29, 113, 16), (21, 122, 15), (6, 127, 14)):
        mid, half = course(min(127, base))
        if abs(x - mid) > half + 2:
            pine(c, x, base, h)
    return c


def wave(t):
    """ A great wave about to break """
    c = Canvas(HEIGHT)
    c.ellipse(23, 17, 7.5, 7.5)
    for y in (14, 18, 21, 23):
        c.rect(14, y, WIDTH, y + 1, False)
    a = t * 2 * math.pi
    lift = round(1.5 * math.sin(a))
    ox, oy, ro = 13, 68 + lift, 26
    ix, iy, ri = 25, 74 + lift, 15.5
    # a far mountain inside the curl
    c.polygon([(26, 82), (18, 98), (34, 98)], True, lambda x, y: y < 87 or (x + y) % 3 == 0)
    for y in range(36, HEIGHT):
        for x in range(WIDTH):
            outer, inner = math.hypot(x - ox, y - oy), math.hypot(x - ix, y - iy)
            if (outer < ro or (y > oy and x < ox + 4)) and inner >= ri:
                # bands of water drawn up along the curl
                d = inner - ri
                angle = math.atan2(y - iy, x - ix)
                band = (d + .8 * math.sin(angle * 4 + a)) % 5
                c.px(x, y, d < 2 or band < (1.6 if y > oy else 2.6))
                if abs(outer - ro) < 1 and y <= oy:
                    c.px(x, y)
    # foam fingers along the crest
    r = random.Random(7)
    for k in range(13):
        g = math.radians(-140 + k * 9)
        wob = math.sin(a * (1 + k % 2) + k * 1.7)
        x, y = ox + (ro - 1) * math.cos(g), oy + (ro - 1) * math.sin(g)
        q = 2.2 + r.random() * 1.2 + .5 * wob
        c.ellipse(x, y, q + 1, q + 1, False)
        c.ellipse(x, y, q, q)
    # claws of foam over the hollow
    for k in range(6):
        x = 14 + k * 3.4
        y = iy - math.sqrt(max(0, ri * ri - (x - ix) ** 2)) - 1
        long = 5 + k % 2 * 3 + round(math.sin(a + k * 1.9))
        for i in range(long):
            half = 1.4 * (1 - i / long)
            c.rect(round(x + i * .35 - half), round(y + i), round(x + i * .35 + half) + 1, round(y + i) + 1)
    for k in range(14):
        p = (t + k * .618) % 1
        x, y = 1 + k * 2 + 5 * p, 37 + lift - 11 * p + 16 * p * p + abs(k - 5)
        c.px(x, y)
    # the sea in front
    for k, level in enumerate((100, 108, 116, 124)):
        shift = (1 if k % 2 else -1) * t * 32 + k * 6
        for x in range(WIDTH):
            u = ((x + shift) % 16) / 16
            y = round(level - 4.5 * abs(math.sin(u * math.pi)) ** .6)
            for yy in range(y - 1, HEIGHT):
                c.px(x, yy, False)
            c.px(x, y)
            c.px(x, y + 1, u < .6)
            for yy in range(y + 3, level + 8):
                if (x + yy * 2 + k) % 5 == 0:
                    c.px(x, yy)
    return c


def crystals(t):
    """ Glowing crystals in a cave """
    c = Canvas(HEIGHT)
    r = random.Random(19)
    # the cave: walls at the sides, stalactites above
    bumps = [r.random() for _ in range(40)]
    for y in range(HEIGHT):
        edge = 1 + abs(y - 64) / 24 + bumps[y // 6] * 2.4
        for x in range(WIDTH):
            d = edge - min(x, 31 - x)
            if d > 0:
                c.px(x, y, d <= 1)
    for x, w, h in ((3, 4.5, 30), (10, 3, 15), (20, 4.5, 24), (28, 4.5, 36)):
        for y in range(h):
            half = w * (1 - y / h)
            c.rect(round(x - half) - 1, y, round(x + half) + 2, y + 1, False)
            for xx in range(round(x - half), round(x + half) + 1):
                shade(c, xx, y, 1 if xx <= x - half * .3 else .25)
    # a drop falls from the long one
    p = t
    if p < .45:
        c.rect(20, 25 + 190 * p * p, 21, 27 + 190 * p * p)
    glow = .5 + .5 * math.sin(t * 2 * math.pi)
    # ground
    for x in range(WIDTH):
        top = round(112 + 2 * math.sin(x * .5) + abs(x - 16) * -.15)
        for y in range(top, HEIGHT):
            c.px(x, y, y == top or (x * 5 + y * 3) % 13 == 0)
    # crystals, back to front: foot, tip, half width, when they glow
    for k, (fx, fy, tx, ty, w) in enumerate(((10, 114, 4, 72, 4), (22, 114, 28, 66, 4), (16, 117, 16, 48, 5.5),
                                             (6, 121, 3, 98, 3), (25, 121, 29, 96, 3.5))):
        n = round(fy - ty)
        shoulder = 2.4 * w / n
        on = .5 + .5 * math.sin(t * 2 * math.pi + k * 2.1)
        for i in range(-1, n):
            y = ty + i
            q = i / n
            x = tx + (fx - tx) * q
            half = w * min(1, max(0, q) / shoulder)
            c.rect(round(x - half) - 1, y, round(x + half) + 2, y + 1, False)
            if i < 0:
                continue
            ridge = round(x + half * .25)
            for xx in range(round(x - half), round(x + half) + 1):
                if xx < ridge:
                    shade(c, xx, y, .55 + .45 * on)
                elif xx > ridge:
                    shade(c, xx, y, .08 + .2 * on)
            c.px(round(x - half), y)
            c.px(round(x + half), y)
    # glints
    for k, (x, y) in enumerate(((16, 46), (4, 71), (28, 65), (8, 92), (26, 104))):
        g = (t + k * .39) % 1
        if g < .25:
            s = 3 if .06 < g < .19 else 1
            c.rect(x - s - 1, y - 1, x + s + 2, y + 2, False)
            c.line(x - s, y, x + s, y)
            c.line(x, y - s, x, y + s)
    # sparks rising
    for k in range(9):
        p = (t + k * .271) % 1
        x, y = 6 + k * 5 % 21 + 1.5 * math.sin(p * 8 + k), 104 - p * 62
        if p < .85:
            c.px(x, y)
    return c


class Item:

    FRAMES = 24
    FRAME_MS = 100

    def __init__(self, title, draw, focus):
        self.title = title
        self.draw = draw
        self.focus = focus   # where the best part is when cropped, 0 (top) to 1 (bottom)

    def picture(self):
        frames = [bytes(self.draw(f / self.FRAMES).buf) for f in range(self.FRAMES)]
        return SourcePicture(self.title, WIDTH, HEIGHT, frames, self.FRAMES * self.FRAME_MS)


GALLERY = (
    Item("Hot air balloon", balloon, 0.17),
    Item("Rocket", rocket, 0.36),
    Item("Sunset at sea", sunset, 0.48),
    Item("Mountain lake at night", night, 0.4),
    Item("City at night", city, 0.5),
    Item("Waterfall", waterfall, 0.45),
    Item("Desert pyramids", desert, 0.42),
    Item("Under the sea", reef, 0.45),
    Item("Lighthouse", lighthouse, 0.12),
    Item("Cabin in the snow", cabin, 0.66),
    Item("Airship", airship, 0.3),
    Item("Winding river", river, 0.75),
    Item("Great wave", wave, 0.38),
    Item("Crystal cave", crystals, 0.6),
)
