"""Original terminal robot. One indexed pixel source for the Qt and ESP32 renderers."""

from functools import lru_cache

SIZE, FRAMES, FRAME_MS = 48, 16, 125
# The order is part of wire protocol v1. Append new entries only.
LABELS = {
    "idle": "Ready",
    "think": "Thinking",
    "read": "Reading",
    "search": "Searching",
    "shell": "Terminal",
    "patch": "Patching",
    "test": "Testing",
    "web": "Browsing",
    "agent": "Subagent",
    "compact": "Compacting",
    "ask": "Needs input",
    "write": "Writing",
    "done": "Complete",
    "stopped": "Stopped",
    "error": "Error",
    "limit": "Limit reached",
    "sleep": "Sleeping",
}
STATES = tuple(LABELS)
COLORS = (
    "090f19",
    "101e32",
    "1c3450",
    "385376",
    "7895bb",
    "b3ceec",
    "e3f2ff",
    "ffffff",
    "116f68",
    "20c9a0",
    "66ffcf",
    "ffbc64",
    "ff6b70",
    "9e94ff",
    "60c8ff",
    "376cda",
)
BG, INK, SLATE, BLUE, STEEL, ICE, SNOW, WHITE, PINE, TEAL, MINT, HONEY, RED, LILAC, SKY, COBALT = range(
    16
)


class Canvas:
    def __init__(self):
        self.raw = bytearray(SIZE * SIZE)

    def box(self, x, y, w=1, h=1, c=WHITE):
        x1, x2 = max(x, 0), min(x + w, SIZE)
        if x1 >= x2:
            return
        for row in range(max(y, 0), min(y + h, SIZE)):
            self.raw[row * SIZE + x1 : row * SIZE + x2] = bytes([c]) * (x2 - x1)

    def rect(self, x, y, w, h, c, r=1):
        self.box(x + r, y, w - 2 * r, h, c)
        self.box(x, y + r, w, h - 2 * r, c)
        for n in range(1, r):
            self.box(x + n, y + r - n, w - 2 * n, h - 2 * (r - n), c)

    def stamp(self, x, y, pattern, c):
        for j, line in enumerate(pattern.split("/")):
            for i, bit in enumerate(line):
                if bit != ".":
                    self.box(x + i, y + j, c=c)

    def star(self, x, y, c):
        self.box(x - 1, y, 3, 1, c)
        self.box(x, y - 1, 1, 3, c)


@lru_cache(maxsize=512)
def frame(state, t):
    """48x48 palette indices. Zero is transparent when drawn as an overlay."""
    canvas = Canvas()
    b, r, s = canvas.box, canvas.rect, canvas.stamp
    wave = (0, 0, -1, -1, -1, -1, -1, 0, 0, 0, 1, 1, 1, 1, 1, 0)[t]
    typing = state in ("write", "shell", "test", "patch")
    low = state in ("sleep", "limit", "stopped")
    jump = (0, 1, 3, 5, 6, 6, 5, 3, 1, 0, 0, 0, 0, 0, 0, 0)[t] if state == "done" else 0
    x = 24 + (wave if state in ("search", "read", "web") else 0)
    if state == "error" and t < 6:
        x += 1 if t % 2 else -1
    y = 12 + (3 if low else wave) - jump + (t % 2 if typing else 0)
    accent = {
        "ask": HONEY,
        "limit": HONEY,
        "error": RED,
        "stopped": STEEL,
        "agent": LILAC,
        "web": SKY,
        "sleep": STEEL,
        "compact": LILAC,
    }.get(state, MINT)

    # Feet and pressure shadow.
    r(10 + jump, 42, 28 - jump * 2, 3, SLATE)
    for dx in (-9, 2):
        r(x + dx, 37 - jump, 7, 5, STEEL)
        b(x + dx + 1, 37 - jump, 5, 3, SNOW)
    r(x - 9, y + 15, 18, 11 if not low else 8, STEEL, 2)
    r(x - 8, y + 16, 16, 8, ICE, 2)
    r(x - 5, y + 18, 10, 6, INK)
    s(x - 4, y + 19, "#.../.#../..#./.#../#...", accent)
    b(x, y + 22, 3, 1, accent)
    # Radio, shell, two shaded ear pods and a glass terminal face.
    b(x - 1, y - 4, 2, 5, STEEL)
    r(x - 2, y - 6, 4, 4, accent if t % 8 < 6 else TEAL)
    b(x - 1, y - 5)
    for dx in (-17, 13):
        r(x + dx, y + 5, 4, 9, COBALT)
        b(x + dx + 1, y + 6, 2, 5, SKY)
    r(x - 14, y, 28, 18, STEEL, 4)
    r(x - 14, y, 28, 16, ICE, 4)
    r(x - 13, y, 25, 14, SNOW, 3)
    b(x - 9, y, 15, 2)
    r(x - 12, y + 3, 24, 12, BLUE, 3)
    r(x - 11, y + 4, 22, 11, INK, 2)
    b(x - 8, y + 4, 7, 1, SLATE)
    b(x - 10, y + 6, 1, 2, BLUE)
    b(x - 10, y + 12, 3, 1, PINE)
    b(x + 7, y + 12, 3, 1, PINE)
    eye = y + 7 + (1 if typing or state == "read" else 0)
    if state == "shell":
        s(x - 6, eye - 1, "##.../.##../..##./.##../##...", MINT)
        if t % 8 < 6:
            b(x, eye + 3, 6, 1, MINT)
    else:
        for dx in (-6, 3):
            ex = x + dx + (wave if state in ("read", "search", "think") else 0)
            if state == "error":
                s(ex - 1, eye, "#..#/.##./.##./#..#", RED)
            elif state == "done":
                s(ex - 1, eye, ".##./#..#/#..#", MINT)
            elif low or t == 12:
                b(ex, eye + 2, 4, 1, accent)
            else:
                r(ex, eye - (1 if state == "ask" else 0), 3, 5, accent)
                b(ex + 1, eye)
    for side in (-1, 1):
        hx = x + (10 if side == 1 else -15)
        hy = y + 18 + (t % 4 // 2 if side == 1 else (t + 2) % 4 // 2)
        if state == "done" or (state == "ask" and side == 1):
            hx += side * 4
            hy -= 6 + wave * 2
        r(hx, hy, 5, 6, STEEL)
        r(hx, hy, 5, 4, SNOW)

    if typing:
        r(9, 30, 30, 11, BLUE, 2)
        r(10, 30, 28, 10, INK)
        b(8, 41, 32, 1, ICE)
        b(11, 42, 26, 1, STEEL)
        if state == "patch":
            b(12, 33, 3, 1, RED)
            b(17, 33, 12, 1, RED)
            canvas.star(13, 37, MINT)
            b(17, 37, 2 + (t % 8) * 2, 1, MINT)
        elif state == "test":
            for i in range(4):
                c = MINT if i <= t // 4 else BLUE
                s(12 + 6 * i, 33, "....#/...#./#.#../.#...", c)
        else:
            s(12, 33, "#../.#./..#/.#./#..", MINT)
            n = t % 8
            for i in range(n):
                b(17 + 2 * i, 34, 1, 3, (STEEL, SKY, LILAC)[i % 3])
            b(17 + 2 * n, 37, 3, 1, MINT)
        if t % 4 < 2:
            canvas.star(5 if t % 8 < 4 else 42, 29, accent)
    elif state == "think":
        for i in range(3):
            r(31 + i * 5, 5 - (2 if t // 3 % 4 == i else 0), 3, 3, (STEEL, SKY, MINT)[i])
    elif state == "read":
        for i in (0, 1):
            xx = 10 + 14 * i
            r(xx, 29, 14, 12, COBALT)
            r(xx + 1, 28, 12, 11, SNOW)
            for k in range(4):
                b(xx + 3, 30 + k * 2, 8 - (k % 2) * 2, 1, TEAL if i * 4 + k == t // 2 else STEEL)
        b(23, 30, 2, 11, SKY)
    elif state == "search":
        xx = 26 + wave * 5
        yy = 26 + (t // 4 % 2) * 2
        for q in range(7):
            b(xx + 8 + q, yy + 8 + q, 3, 3, HONEY)
        r(xx, yy, 12, 12, SKY, 3)
        r(xx + 2, yy + 2, 8, 8, SLATE, 2)
        s(xx + 3, yy + 3, ".##/#../#..", WHITE)
    elif state == "web":
        r(17, 28, 15, 15, SKY, 4)
        r(18, 29, 13, 13, SLATE, 4)
        for j in range(2):
            r(18 + (t // 2 + j * 6) % 10, 29, 5, 13, SKY, 2)
            b(19 + (t // 2 + j * 6) % 10, 31, 3, 9, SLATE)
        for yy in (32, 35, 38):
            b(18, yy, 13, 1, SKY)
    elif state == "agent":
        yy = 26 - wave * 2
        r(31, yy, 15, 11, LILAC, 2)
        r(33, yy + 2, 11, 7, INK, 2)
        for xx in (35, 40):
            b(xx, yy + 4, 2, 3, LILAC)
        b(38, yy - 2, 1, 2, LILAC)
        canvas.star(38, yy - 3, MINT)
    elif state == "compact":
        for j in range(3):
            r(13 + 2 * j, 39 - j * (2 + (t // 2 % 4)), 22 - 4 * j, 3, (SKY, LILAC, MINT)[j])
        s(3 + wave, 32, "#../.#./..#/.#./#..", LILAC)
        s(42 - wave, 32, "..#/.#./#../.#./..#", LILAC)
    elif state == "ask":
        r(34, 2 + wave, 12, 12, HONEY, 2)
        b(36, 13 + wave, 2, 3, HONEY)
        s(37, 4 + wave, ".###./##.##/...##/..##./..#../...../..#..", INK)
    elif state == "done":
        for i in range(6):
            canvas.star(
                (3, 8, 15, 32, 39, 44)[i], 4 + (t * 2 + i * 11) % 23, (MINT, HONEY, LILAC)[i % 3]
            )
        s(20, y + 18, ".......#/......#./#....#../.#..#.../..##....", MINT)
    elif state in ("error", "limit", "stopped"):
        r(16, 31 + wave, 16, 11, accent, 2)
        if state == "error":
            b(23, 32 + wave, 2, 5, INK)
            b(23, 38 + wave, 2, 2, INK)
        elif state == "limit":
            s(21, 33 + wave, "######/.#..#./..##../..##../.#..#./######", INK)
        else:
            b(21, 33 + wave, 6, 6, INK)
    elif state == "sleep":
        for i in range(2):
            s(31 + 6 * i, 12 - 6 * i - t // 4, "####/...#/..#./.#../####", SKY if i else ICE)
    elif t < 5:
        canvas.star(42, 11 + wave, MINT)
    return bytes(canvas.raw)
