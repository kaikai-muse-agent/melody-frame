#!/usr/bin/env python3
"""melody-frame: render a "Your Melody" display card as a 1024x1024 PNG.

Pure Python 3 standard library only (zlib + struct). No third-party
libraries, no network, no randomness, no timestamps: two runs produce
byte-identical output.

The card shows a self-composed eight-note melody (C5 E5 G5 A5 G5 E5 D5 C5)
on a treble staff, with a deterministically derived Melody No.
"""

import math
import os
import struct
import zlib

# ---------------------------------------------------------------------------
# Melody and Melody No.
# ---------------------------------------------------------------------------
# MIDI numbers: C5=72, D5=74, E5=76, G5=79, A5=81.
MELODY_MIDI = [72, 76, 79, 81, 79, 76, 74, 72]
MELODY_NAMES = ["C5", "E5", "G5", "A5", "G5", "E5", "D5", "C5"]

# Deterministic derivation: weighted sum of the MIDI values, weights 1..8,
# folded into the range 1000..9999 so the number is always four digits.
# sum = 72*1 + 76*2 + 79*3 + 81*4 + 79*5 + 76*6 + 74*7 + 72*8 = 2730
# Melody No. = 1000 + (2730 % 9000) = 3730.
MELODY_NO = 1000 + (sum(m * (i + 1) for i, m in enumerate(MELODY_MIDI)) % 9000)

# ---------------------------------------------------------------------------
# Canvas
# ---------------------------------------------------------------------------
W = 1024
H = 1024

PAPER = (248, 244, 235)   # warm ivory
INK = (38, 34, 28)        # near-black warm ink
GOLD = (176, 141, 60)     # muted gold
GOLD_SOFT = (201, 170, 97)
MUTED = (107, 96, 74)     # warm grey for small captions


class Canvas:
    def __init__(self, w, h, bg):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)
        self.fill_rect(0, 0, w, h, bg)

    def _idx(self, x, y):
        return (y * self.w + x) * 3

    def set_px(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = self._idx(x, y)
            self.px[i], self.px[i + 1], self.px[i + 2] = color

    def fill_rect(self, x, y, w, h, color):
        x0 = max(0, x)
        y0 = max(0, y)
        x1 = min(self.w, x + w)
        y1 = min(self.h, y + h)
        r, g, b = color
        for yy in range(y0, y1):
            base = (yy * self.w + x0) * 3
            for xx in range(x0, x1):
                i = base + (xx - x0) * 3
                self.px[i], self.px[i + 1], self.px[i + 2] = r, g, b

    def rect_outline(self, x, y, w, h, color, t=1):
        self.fill_rect(x, y, w, t, color)
        self.fill_rect(x, y + h - t, w, t, color)
        self.fill_rect(x, y, t, h, color)
        self.fill_rect(x + w - t, y, t, h, color)

    def draw_line(self, x0, y0, x1, y1, color, t=1):
        """Bresenham line with square thickness t."""
        dx = abs(x1 - x0)
        dy = -abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx + dy
        half = t // 2
        while True:
            self.fill_rect(x0 - half, y0 - half, t, t, color)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def polyline(self, pts, color, t=1):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            self.draw_line(x0, y0, x1, y1, color, t)

    def fill_ellipse(self, cx, cy, rx, ry, color):
        for yy in range(cy - ry, cy + ry + 1):
            dy = (yy - cy) / ry
            if abs(dy) > 1:
                continue
            dx = rx * math.sqrt(max(0.0, 1.0 - dy * dy))
            x0 = int(math.ceil(cx - dx))
            x1 = int(math.floor(cx + dx))
            self.fill_rect(x0, yy, x1 - x0 + 1, 1, color)

    def ellipse_outline(self, cx, cy, rx, ry, color, t=1):
        steps = max(48, int(2 * math.pi * max(rx, ry)))
        pts = []
        for k in range(steps + 1):
            a = 2 * math.pi * k / steps
            pts.append((int(round(cx + rx * math.cos(a))),
                        int(round(cy + ry * math.sin(a)))))
        self.polyline(pts, color, t)

    def fill_polygon(self, pts, color):
        """Scanline fill, even-odd rule."""
        if not pts:
            return
        ys = [p[1] for p in pts]
        for y in range(min(ys), max(ys) + 1):
            xs = []
            n = len(pts)
            for i in range(n):
                x0, y0 = pts[i]
                x1, y1 = pts[(i + 1) % n]
                if (y0 <= y < y1) or (y1 <= y < y0):
                    x = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                    xs.append(x)
            xs.sort()
            for k in range(0, len(xs) - 1, 2):
                x0 = int(math.ceil(xs[k]))
                x1 = int(math.floor(xs[k + 1]))
                if x1 >= x0:
                    self.fill_rect(x0, y, x1 - x0 + 1, 1, color)


# ---------------------------------------------------------------------------
# 5x7 bitmap font, hand-written in this session.
# Each glyph is 7 rows of 5 characters; '#' is on, '.' is off.
# ---------------------------------------------------------------------------
FONT = {
    "A": (".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "B": ("####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."),
    "C": (".####", "#....", "#....", "#....", "#....", "#....", ".####"),
    "D": ("####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."),
    "E": ("#####", "#....", "#....", "####.", "#....", "#....", "#####"),
    "F": ("#####", "#....", "#....", "####.", "#....", "#....", "#...."),
    "G": (".####", "#....", "#....", "#.###", "#...#", "#...#", ".###."),
    "H": ("#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"),
    "I": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "#####"),
    "J": ("..###", "...#.", "...#.", "...#.", "...#.", "#..#.", ".##.."),
    "K": ("#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"),
    "L": ("#....", "#....", "#....", "#....", "#....", "#....", "#####"),
    "M": ("#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"),
    "N": ("#...#", "##..#", "##..#", "#.#.#", "#..##", "#..##", "#...#"),
    "O": (".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "P": ("####.", "#...#", "#...#", "####.", "#....", "#....", "#...."),
    "Q": (".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"),
    "R": ("####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"),
    "S": (".####", "#....", "#....", ".###.", "....#", "....#", "####."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."),
    "V": ("#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"),
    "X": ("#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "Z": ("#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"),
    "0": (".###.", "#...#", "#..##", "#.#.#", "##..#", "#...#", ".###."),
    "1": ("..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "2": (".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"),
    "3": ("####.", "....#", "....#", ".###.", "....#", "....#", "####."),
    "4": ("...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."),
    "5": ("#####", "#....", "####.", "....#", "....#", "#...#", ".###."),
    "6": (".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."),
    "7": ("#####", "....#", "...#.", "...#.", "..#..", "..#..", "..#.."),
    "8": (".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."),
    "9": (".###.", "#...#", "#...#", ".####", "....#", "....#", ".###."),
    "a": (".....", ".....", ".###.", "....#", ".####", "#...#", ".####"),
    "b": ("#....", "#....", "####.", "#...#", "#...#", "#...#", "####."),
    "c": (".....", ".....", ".####", "#....", "#....", "#....", ".####"),
    "d": ("....#", "....#", ".####", "#...#", "#...#", "#...#", ".####"),
    "e": (".....", ".....", ".###.", "#...#", "#####", "#....", ".###."),
    "f": ("..##.", ".#..#", ".#...", "####.", ".#...", ".#...", ".#..."),
    "g": (".....", ".....", ".####", "#...#", "#...#", ".####", "....#"),
    "h": ("#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#"),
    "i": ("..#..", ".....", ".##..", "..#..", "..#..", "..#..", ".###."),
    "j": ("...#.", ".....", "..##.", "...#.", "...#.", "...#.", ".##.."),
    "k": ("#....", "#....", "#..#.", "#.#..", "##...", "#.#..", "#..#."),
    "l": (".##..", "..#..", "..#..", "..#..", "..#..", "..#..", ".###."),
    "m": (".....", ".....", "##.#.", "#.#.#", "#.#.#", "#.#.#", "#.#.#"),
    "n": (".....", ".....", "####.", "#...#", "#...#", "#...#", "#...#"),
    "o": (".....", ".....", ".###.", "#...#", "#...#", "#...#", ".###."),
    "p": (".....", ".....", "####.", "#...#", "#...#", "####.", "#...."),
    "q": (".....", ".....", ".####", "#...#", "#...#", ".####", "....#"),
    "r": (".....", ".....", "#.##.", "##..#", "#....", "#....", "#...."),
    "s": (".....", ".....", ".####", "#....", ".###.", "....#", "####."),
    "t": (".#...", ".#...", "####.", ".#...", ".#...", ".#...", "..##."),
    "u": (".....", ".....", "#...#", "#...#", "#...#", "#...#", ".###."),
    "v": (".....", ".....", "#...#", "#...#", "#...#", ".#.#.", "..#.."),
    "w": (".....", ".....", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."),
    "x": (".....", ".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#"),
    "y": (".....", ".....", "#...#", "#...#", "#...#", ".####", "....#"),
    "z": (".....", ".....", "#####", "...#.", "..#..", ".#...", "#####"),
    " ": (".....", ".....", ".....", ".....", ".....", ".....", "....."),
    ".": (".....", ".....", ".....", ".....", ".....", ".##..", ".##.."),
    ",": (".....", ".....", ".....", ".....", ".....", ".##..", ".##.."),
    ":": (".....", ".##..", ".##..", ".....", ".##..", ".##..", "....."),
    "'": ("..#..", "..#..", "..#..", ".....", ".....", ".....", "....."),
    "/": ("....#", "...#.", "...#.", "..#..", "..#..", ".#...", "#...."),
    "-": (".....", ".....", ".....", "#####", ".....", ".....", "....."),
    "\u00b7": (".....", ".....", ".##..", ".##..", ".....", ".....", "....."),
    "\u2014": (".....", ".....", ".....", "#####", ".....", ".....", "....."),
}


def text_width(text, scale):
    return len(text) * 6 * scale - scale


def draw_text(cv, text, x, y, scale, color):
    """Draw text with its top-left corner at (x, y)."""
    cx = x
    for ch in text:
        glyph = FONT.get(ch)
        if glyph is None:
            cx += 6 * scale
            continue
        for row in range(7):
            for col in range(5):
                if glyph[row][col] == "#":
                    cv.fill_rect(cx + col * scale, y + row * scale,
                                 scale, scale, color)
        cx += 6 * scale


def draw_text_centered(cv, text, cx, y, scale, color):
    draw_text(cv, text, cx - text_width(text, scale) // 2, y, scale, color)


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------
STAFF_LEFT = 96
STAFF_RIGHT = 928
STAFF_TOP = 470          # F5 top line
LINE_GAP = 20            # staff line spacing; one diatonic step = 10 px
NOTE_X0 = 218
NOTE_DX = 90

# MIDI -> staff y. F5 (MIDI 77) sits on the top line; each diatonic step is
# 9 px. Diatonic index: C=0, D=1, E=2, F=3, G=4, A=5, B=6.
DIATONIC = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}


def midi_to_y(midi):
    octave = midi // 12 - 1
    pc = midi % 12
    letter = {0: "C", 2: "D", 4: "E", 5: "F", 7: "G", 9: "A", 11: "B"}[pc]
    # diatonic steps above F5 (octave 5, letter F)
    steps = (octave - 5) * 7 + (DIATONIC[letter] - DIATONIC["F"])
    return STAFF_TOP - steps * (LINE_GAP // 2)


def draw_treble_scroll(cv):
    """Minimal decorative treble-style scroll in the clef zone.

    A slender S-sweep with a small loop at the top and a spiral at the
    bottom -- an ornament, not a fake engraved clef.
    """
    cx = 130
    # top loop
    cv.ellipse_outline(cx, 478, 10, 15, INK, 3)
    # main sweep: from the loop down through the staff and curling below
    sweep = [(cx, 464), (cx - 7, 486), (cx - 9, 508), (cx - 3, 530),
             (cx + 4, 546), (cx + 9, 558), (cx + 5, 570), (cx - 2, 574)]
    cv.polyline(sweep, INK, 3)
    # bottom spiral
    cv.ellipse_outline(cx - 2, 562, 16, 11, INK, 3)
    cv.ellipse_outline(cx - 2, 562, 8, 5, INK, 2)


def draw_note(cv, x, y, stem_down=True):
    # filled, slightly tilted note head
    cv.fill_ellipse(x, y, 13, 9, INK)
    if stem_down:
        # stem drops from the left side of the head
        cv.fill_rect(x - 13, y, 3, 56, INK)
    else:
        cv.fill_rect(x + 10, y - 56, 3, 56, INK)


def render():
    cv = Canvas(W, H, PAPER)

    # --- double frame: dark outer, gold inner -------------------------------
    cv.rect_outline(30, 30, W - 60, H - 60, INK, 3)
    cv.rect_outline(42, 42, W - 84, H - 84, GOLD, 2)

    # --- eyebrow -------------------------------------------------------------
    draw_text_centered(cv, "SYMPHONY \u00b7 PRELUDE \u2014 RHAPSODY No. 1",
                       W // 2, 104, 2, MUTED)
    # small gold rules flanking the eyebrow
    eyew = text_width("SYMPHONY \u00b7 PRELUDE \u2014 RHAPSODY No. 1", 2)
    gap = 26
    rule_y = 104 + 7
    cv.fill_rect(W // 2 - eyew // 2 - gap - 64, rule_y, 64, 2, GOLD_SOFT)
    cv.fill_rect(W // 2 + eyew // 2 + gap, rule_y, 64, 2, GOLD_SOFT)

    # --- main title ----------------------------------------------------------
    draw_text_centered(cv, "YOUR MELODY", W // 2, 150, 7, INK)
    # gold rule under the title
    cv.fill_rect(W // 2 - 150, 224, 300, 2, GOLD)

    # --- Melody No. plaque ---------------------------------------------------
    px0, py0, px1, py1 = 322, 252, 702, 356
    cv.rect_outline(px0, py0, px1 - px0, py1 - py0, GOLD, 2)
    cv.rect_outline(px0 + 6, py0 + 6, px1 - px0 - 12, py1 - py0 - 12,
                    GOLD_SOFT, 1)
    draw_text_centered(cv, "MELODY No.", W // 2, 268, 2, MUTED)
    draw_text_centered(cv, str(MELODY_NO), W // 2, 294, 6, INK)

    # --- staff ---------------------------------------------------------------
    for i in range(5):
        y = STAFF_TOP + i * LINE_GAP
        cv.fill_rect(STAFF_LEFT, y, STAFF_RIGHT - STAFF_LEFT, 2, INK)
    # opening barline
    cv.fill_rect(STAFF_LEFT, STAFF_TOP, 3, 4 * LINE_GAP + 2, INK)

    # time signature 4/4
    draw_text(cv, "4", 182, STAFF_TOP + 2, 3, INK)
    draw_text(cv, "4", 182, STAFF_TOP + LINE_GAP * 2 + 4, 3, INK)

    # treble scroll ornament
    draw_treble_scroll(cv)

    # middle barline between note 4 and note 5 (4/4, two bars of four)
    mid_x = NOTE_X0 + 3 * NOTE_DX + NOTE_DX // 2
    cv.fill_rect(mid_x, STAFF_TOP, 2, 4 * LINE_GAP + 2, INK)

    # notes
    for i, (midi, name) in enumerate(zip(MELODY_MIDI, MELODY_NAMES)):
        x = NOTE_X0 + i * NOTE_DX
        y = midi_to_y(midi)
        # ledger line for A5 (sits on a ledger line above the staff)
        if midi == 81:
            cv.fill_rect(x - 18, y - 1, 36, 2, INK)
        draw_note(cv, x, y, stem_down=True)
        draw_text_centered(cv, name, x, STAFF_TOP + 4 * LINE_GAP + 34, 2, INK)

    # closing double bar: thin + thick
    cv.fill_rect(STAFF_RIGHT - 14, STAFF_TOP, 2, 4 * LINE_GAP + 2, INK)
    cv.fill_rect(STAFF_RIGHT - 8, STAFF_TOP, 6, 4 * LINE_GAP + 2, INK)

    # --- footer --------------------------------------------------------------
    draw_text_centered(
        cv,
        "Eight notes \u00b7 Key of C major \u00b7 4/4 \u00b7 "
        "Composed for SYMPHONY Prelude",
        W // 2, 760, 2, MUTED)
    draw_text_centered(cv, "Program-drawn display card \u00b7 melody-frame",
                       W // 2, 830, 2, GOLD_SOFT)

    return cv


# ---------------------------------------------------------------------------
# PNG encoding (filter 0, zlib level 9)
# ---------------------------------------------------------------------------
def png_bytes(cv):
    raw = bytearray()
    for y in range(cv.h):
        raw.append(0)
        raw.extend(cv.px[y * cv.w * 3:(y + 1) * cv.w * 3])
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        out = struct.pack(">I", len(data)) + tag + data
        out += struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", cv.w, cv.h, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", comp)
            + chunk(b"IEND", b""))


def main():
    cv = render()
    data = png_bytes(cv)
    out = None
    try:
        os.makedirs("/output", exist_ok=True)
        path = "/output/entry.png"
        with open(path, "wb") as f:
            f.write(data)
        out = path
    except OSError:
        os.makedirs("output", exist_ok=True)
        path = os.path.join("output", "entry.png")
        with open(path, "wb") as f:
            f.write(data)
        out = path
    print("wrote %s (%d bytes), Melody No. %d" % (out, len(data), MELODY_NO))


if __name__ == "__main__":
    main()
