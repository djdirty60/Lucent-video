# -*- coding: utf-8 -*-
"""Draws the menu cards that do not exist yet in plugin.video.lucent/resources/media/menu, in the style of the others:
a dark filmic background with the colour of its family glowing top left, thin diagonal stripes, a white line icon.
Three sizes per card: <name>.jpg (640x360, small icon top right, accent line), <name>_sq.jpg (360x360, big icon)
and <name>_poster.jpg (400x600). Existing cards are never redrawn.

    python3 tools/menu_cards.py            draws the missing cards
    python3 tools/menu_cards.py --sheet    also writes /tmp/menu_cards_sheet.png to look at them"""
import math
import os
import sys

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "plugin.video.lucent", "resources", "lib"))
import menudata  # noqa: E402

OUT = os.path.join(HERE, "..", "plugin.video.lucent", "resources", "media", "menu")
WHITE = (242, 242, 242)
ACCENT = (196, 178, 252)
SS = 4                                          # drawn 4x larger, then scaled down: smooth edges


def _hex(colour):
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def background(w, h, tint):
    tint = _hex(menudata.TINTS[tint])
    img = Image.new("RGB", (w, h))
    px = img.load()
    gx, gy, radius = 0.27 * w, 0.12 * h, 0.62 * max(w, h)
    for y in range(h):
        for x in range(w):
            t = (x / w * 0.55 + y / h * 0.45)                   # top left to bottom right
            base = [34 - 26 * t, 28 - 16 * t, 34 - 10 * t]
            d = math.hypot(x - gx, (y - gy) * 1.1) / radius
            glow = max(0.0, 1 - d) ** 1.6
            colour = [b + (c - b) * glow for b, c in zip(base, tint)]
            fade = min(1.0, max(0.0, (y / h - 0.55) / 0.45))     # darker towards the bottom
            colour = [c * (1 - 0.45 * fade) for c in colour]
            if ((x + (h - y) * 0.55) / 36.0) % 1 < 0.5:          # the diagonal stripes
                colour = [c * 1.07 + 2 for c in colour]
            px[x, y] = tuple(int(min(255, c)) for c in colour)
    return img


# icons: drawn in a box of size s at (ox, oy); line width lw
def _line(d, pts, lw):
    d.line(pts, fill=WHITE, width=lw, joint="curve")
    r = lw / 2.0
    for x, y in (pts[0], pts[-1]):
        d.ellipse((x - r, y - r, x + r, y + r), fill=WHITE)


def _rrect(d, box, radius, lw):
    d.rounded_rectangle(box, radius=radius, outline=WHITE, width=lw)


def icon_popcorn(d, ox, oy, s, lw):
    # a striped bucket with three puffs on top
    top, bottom = oy + s * 0.42, oy + s * 0.96
    l1, r1, l2, r2 = ox + s * 0.16, ox + s * 0.84, ox + s * 0.27, ox + s * 0.73
    _line(d, [(l1, top), (l2, bottom), (r2, bottom), (r1, top), (l1, top)], lw)
    for f in (0.42, 0.58):
        _line(d, [(ox + s * (0.16 + 0.68 * f), top), (ox + s * (0.27 + 0.46 * f), bottom)], lw)
    for cx, cy, r in ((0.32, 0.30, 0.15), (0.5, 0.20, 0.17), (0.68, 0.30, 0.15)):
        cx, cy, r = ox + s * cx, oy + s * cy, s * r
        d.arc((cx - r, cy - r, cx + r, cy + r), 160, 380, fill=WHITE, width=lw)


def icon_stack(d, ox, oy, s, lw):
    # film frames behind each other: a film series
    for n in (2, 1):
        o = s * 0.1 * n
        _line(d, [(ox + s * 0.08 + o, oy + s * 0.32 - o), (ox + s * 0.08 + o, oy + s * 0.30 - o - s * 0.02),
                  (ox + s * 0.74 + o, oy + s * 0.28 - o), (ox + s * 0.74 + o, oy + s * 0.82 - o)], lw)
    box = (ox + s * 0.08, oy + s * 0.38, ox + s * 0.74, oy + s * 0.92)
    _rrect(d, box, s * 0.06, lw)
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    d.polygon([(cx - s * 0.08, cy - s * 0.11), (cx - s * 0.08, cy + s * 0.11), (cx + s * 0.11, cy)], fill=WHITE)


def icon_layers(d, ox, oy, s, lw):
    # two stacked diamonds: the extra (enhancement) layer of Dolby Vision FEL
    def diamond(dy):
        return [(ox + s * 0.5, oy + s * (0.14 + dy)), (ox + s * 0.94, oy + s * (0.38 + dy)),
                (ox + s * 0.5, oy + s * (0.62 + dy)), (ox + s * 0.06, oy + s * (0.38 + dy)), (ox + s * 0.5, oy + s * (0.14 + dy))]
    _line(d, diamond(0.0), lw)
    _line(d, [(ox + s * 0.16, oy + s * 0.60), (ox + s * 0.5, oy + s * 0.79), (ox + s * 0.84, oy + s * 0.60)], lw)
    _line(d, [(ox + s * 0.16, oy + s * 0.76), (ox + s * 0.5, oy + s * 0.95), (ox + s * 0.84, oy + s * 0.76)], lw)


def icon_globe(d, ox, oy, s, lw):
    cx, cy, r = ox + s * 0.5, oy + s * 0.5, s * 0.44
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=WHITE, width=lw)
    d.ellipse((cx - r * 0.45, cy - r, cx + r * 0.45, cy + r), outline=WHITE, width=lw)
    _line(d, [(cx - r, cy), (cx + r, cy)], lw)
    for f in (-0.5, 0.5):
        half = r * math.sqrt(1 - f * f)
        _line(d, [(cx - half * 0.93, cy + f * r), (cx + half * 0.93, cy + f * r)], lw)


def icon_database(d, ox, oy, s, lw):
    # a stack of discs: a film database (TMDB)
    l, r, h = ox + s * 0.14, ox + s * 0.86, s * 0.22
    d.ellipse((l, oy + s * 0.08, r, oy + s * 0.08 + h), outline=WHITE, width=lw)
    for top in (0.38, 0.68):
        d.arc((l, oy + s * top, r, oy + s * top + h), 0, 180, fill=WHITE, width=lw)
    _line(d, [(l, oy + s * 0.19), (l, oy + s * 0.79)], lw)
    _line(d, [(r, oy + s * 0.19), (r, oy + s * 0.79)], lw)


ICONS = {"popcorn": icon_popcorn, "stack": icon_stack, "layers": icon_layers, "globe": icon_globe, "database": icon_database}

# (canvas size, icon box size, icon box centre, accent line box or None)
SIZES = {"": ((640, 360), 80, (554, 84), (29, 313, 72, 316)),
         "_sq": ((360, 360), 236, (180, 180), None),
         "_poster": ((400, 600), 120, (200, 284), (175, 548, 224, 551))}


def draw(name, icon, tint):
    paths = []
    for end, ((w, h), size, (cx, cy), accent) in SIZES.items():
        path = os.path.join(OUT, name + end + ".jpg")
        img = background(w, h, tint).resize((w * SS, h * SS), Image.BILINEAR)
        d = ImageDraw.Draw(img)
        s = size * SS
        ICONS[icon](d, cx * SS - s / 2, cy * SS - s / 2, s, max(2, int(s * 0.085)))
        if accent:
            d.rounded_rectangle([v * SS for v in accent], radius=2 * SS, fill=ACCENT)
        img.resize((w, h), Image.LANCZOS).save(path, quality=90)
        paths.append(path)
    return paths


def recolour(name):
    """A card in another colour: the white icon of an existing card of the same icon, on a new background."""
    tint, icon = name.split("_", 1)
    have = sorted(f for f in os.listdir(OUT) if f.endswith("_%s_sq.jpg" % icon) and f.split("_", 1)[1] == icon + "_sq.jpg")
    if not have:
        sys.exit("no card with icon %s to take it from" % icon)
    source = have[0][:-len("_sq.jpg")]
    for end, ((w, h), _size, _centre, accent) in SIZES.items():
        src = Image.open(os.path.join(OUT, source + end + ".jpg")).convert("RGB")
        mask = src.convert("L").point(lambda v: 0)
        mp, sp = mask.load(), src.load()
        for y in range(h):
            for x in range(w):
                low = min(sp[x, y])
                mp[x, y] = int(max(0, min(255, (low - 70) * 255 / (242 - 70))))
        img = background(w, h, tint)
        img.paste(Image.new("RGB", (w, h), WHITE), (0, 0), mask)
        if accent:
            big = img.resize((w * SS, h * SS), Image.BILINEAR)
            d = ImageDraw.Draw(big)
            x0, y0, x1, y1 = accent
            d.rounded_rectangle([(x0 - 2) * SS, (y0 - 2) * SS, (x1 + 2) * SS, (y1 + 2) * SS], radius=2 * SS,
                                fill=tuple(int(c) for c in background(1, 1, tint).getpixel((0, 0))))
            img = big.resize((w, h), Image.LANCZOS)
            img.paste(background(w, h, tint).crop((x0 - 3, y0 - 3, x1 + 4, y1 + 4)), (x0 - 3, y0 - 3))
            d = ImageDraw.Draw(img)
            d.rounded_rectangle(accent, radius=2, fill=ACCENT)
        img.save(os.path.join(OUT, name + end + ".jpg"), quality=90)
    print("recoloured", name, "from", source)


def missing():
    have = {f[:-4] for f in os.listdir(OUT) if f.endswith(".jpg")}
    return {name: it for name, it in menudata.cards().items() if name not in have}


def main():
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    for name in names:                          # cards a folder needs in its own colour
        if not os.path.exists(os.path.join(OUT, name + "_sq.jpg")):
            icon = name.split("_", 1)[1]
            if icon in ICONS:
                draw(name, icon, name.split("_", 1)[0])
            else:
                recolour(name)
    todo = missing()
    unknown = [n for n, (icon, _t) in todo.items() if icon not in ICONS]
    if unknown:
        sys.exit("no drawing for: %s" % ", ".join(unknown))
    made = []
    for name, (icon, tint) in sorted(todo.items()):
        made += draw(name, icon, tint)
        print("drawn", name)
    if "--sheet" in sys.argv and made:
        shown = [Image.open(p) for p in made if p.endswith("_sq.jpg")]
        shown += [Image.open(os.path.join(OUT, n + "_sq.jpg")) for n in ("film_star", "discover_list", "search_search")]
        sheet = Image.new("RGB", (370 * len(shown), 360), "white")
        for n, im in enumerate(shown):
            sheet.paste(im, (370 * n, 0))
        sheet.save("/tmp/menu_cards_sheet.png")


if __name__ == "__main__":
    main()
