"""Write text with a simulated pen, stroke by stroke.

The letters come from a single-line (engraving) SVG font, so every glyph is a
list of pen strokes in the order they are drawn. Each stroke is smoothed,
then inked like a pointed pen: swelling on the downstrokes, hairline on the
upstrokes, tapered where the pen lands and lifts. The page reveals each stroke
behind its own animated mask, at a steady writing speed, with short pauses
where the pen leaves the paper.
"""
import math
import random
import re
import xml.etree.ElementTree as ET
from pathlib import Path

FONTS = Path(__file__).resolve().parent / "fonts"
_fonts = {}


class LineFont:
    def __init__(self, file):
        root = ET.parse(FONTS / file).getroot()
        ns = {"s": "http://www.w3.org/2000/svg"}
        font = root.find(".//s:font", ns)
        face = font.find("s:font-face", ns)
        self.upm = float(face.get("units-per-em", 1000))
        self.default_adv = float(font.get("horiz-adv-x", 500))
        self.glyphs = {}
        for g in font.findall("s:glyph", ns):
            u = g.get("unicode")
            if u is None or len(u) != 1:
                continue
            strokes = []
            for sub in re.split(r"(?=M)", g.get("d", "")):
                nums = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", sub)]
                pts = list(zip(nums[0::2], nums[1::2]))
                if len(pts) >= 2:
                    strokes.append(pts)
            self.glyphs[u] = (float(g.get("horiz-adv-x", self.default_adv)), strokes)


def font(file):
    if file not in _fonts:
        _fonts[file] = LineFont(file)
    return _fonts[file]


def layout(file, text, size, tracking=0.0):
    """Strokes in px with the baseline at y=0, plus the advance width."""
    f = font(file)
    k = size / f.upm
    x, words, word = 0.0, [], []
    for ch in text:
        adv, strokes = f.glyphs.get(ch, (f.default_adv, []))
        if ch == " ":
            if word:
                words.append(word)
            word = []
        for s in strokes:
            word.append([(x + px * k, -py * k) for px, py in s])
        x += adv * k + tracking * size
    if word:
        words.append(word)
    return words, x - tracking * size


def chaikin(pts, rounds=3):
    for _ in range(rounds):
        out = [pts[0]]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            out += [(x0 * .75 + x1 * .25, y0 * .75 + y1 * .25), (x0 * .25 + x1 * .75, y0 * .25 + y1 * .75)]
        out.append(pts[-1])
        pts = out
    return pts


def resample(pts, step):
    out, carry = [pts[0]], 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        d = step - carry
        while d <= seg:
            t = d / seg
            out.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
            d += step
        carry = seg - (d - step)
    if math.dist(out[-1], pts[-1]) > step * .3:
        out.append(pts[-1])
    return out


def length(pts):
    return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))


def smooth(vals, r):
    n = len(vals)
    return [sum(vals[max(0, i - r):i + r + 1]) / (min(n, i + r + 1) - max(0, i - r)) for i in range(n)]


def ink(pts, hair, shade, slant, rng):
    """Outline of one pen stroke as a closed path."""
    n = len(pts)
    if n < 2:
        return ""
    sa, ca = math.sin(math.radians(slant)), math.cos(math.radians(slant))
    dirs = []
    for i in range(n):
        (x0, y0), (x1, y1) = pts[max(0, i - 1)], pts[min(n - 1, i + 1)]
        d = math.hypot(x1 - x0, y1 - y0) or 1
        dirs.append(((x1 - x0) / d, (y1 - y0) / d))
    # pressure: downstrokes along the slant swell, everything else stays a hairline
    press = [max(0.0, -dx * sa + dy * ca) ** 1.6 for dx, dy in dirs]
    press = smooth(press, 4)
    wobble = smooth([rng.uniform(-1, 1) for _ in range(n)], 6)
    total = length(pts)
    w, run = [], 0.0
    for i in range(n):
        if i:
            run += math.dist(pts[i - 1], pts[i])
        land = min(1.0, run / 7.0, (total - run) / 9.0 + .25)
        w.append((hair + (shade - hair) * press[i]) * (1 + .12 * wobble[i]) * (.45 + .55 * max(0.0, land)))
    left, right = [], []
    for (x, y), (dx, dy), wi in zip(pts, dirs, w):
        nx, ny = -dy * wi / 2, dx * wi / 2
        left.append((x + nx, y + ny))
        right.append((x - nx, y - ny))

    def cap(p, d, wi, start):
        # half-round end, so the stroke starts and stops like a nib on paper
        a0 = math.atan2(d[1], d[0]) + (math.pi / 2 if start else -math.pi / 2)
        return [(p[0] + math.cos(a0 + s * math.pi / 6) * wi / 2, p[1] + math.sin(a0 + s * math.pi / 6) * wi / 2)
                for s in range(1, 6)]

    ring = left + cap(pts[-1], dirs[-1], w[-1], False) + right[::-1] + cap(pts[0], dirs[0], w[0], True)
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in ring) + "Z"


def centerline(pts):
    return "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pts)


def write(file, text, x, y, size, color, *, start=0.0, duration=3.0, hair=0.9, shade=5.0,
          slant=12, tracking=0.0, anchor="start", seed=7, prefix="w"):
    """Return (defs, body, end_time). Each stroke is inked, masked and timed."""
    words, width = layout(file, text, size, tracking)
    if anchor == "middle":
        x -= width / 2
    elif anchor == "end":
        x -= width
    rng = random.Random(seed)
    strokes = []
    for wi, word in enumerate(words):
        for si, s in enumerate(word):
            pts = resample(chaikin([(x + px, y + py) for px, py in s]), 1.4)
            if len(pts) >= 2:
                strokes.append((wi, pts))
    lift, space = .07, .22
    pauses = sum(lift for _ in strokes) + space * max(0, len(words) - 1)
    speed = sum(length(p) for _, p in strokes) / max(.1, duration - pauses)
    defs, body, t, prev_word = [], [], start, 0
    for i, (wi, pts) in enumerate(strokes):
        if wi != prev_word:
            t += space
            prev_word = wi
        dur = max(.08, length(pts) / speed)
        mid = f"{prefix}{i}"
        defs.append(f'<mask id="{mid}" maskUnits="userSpaceOnUse" x="0" y="0" width="100%" height="100%">'
                    f'<path class="pen" d="{centerline(pts)}" pathLength="1" fill="none" stroke="#fff" '
                    f'stroke-width="{shade + 6:.0f}" stroke-linecap="round" stroke-linejoin="round" '
                    f'style="animation-duration:{dur:.2f}s;animation-delay:{t:.2f}s"/></mask>')
        body.append(f'<path d="{ink(pts, hair, shade, slant, rng)}" fill="{color}" mask="url(#{mid})"/>')
        t += dur + lift
    return "".join(defs), "".join(body), t


PEN_CSS = (".pen{stroke-dasharray:1 1;stroke-dashoffset:1;animation-name:pen;"
           "animation-timing-function:cubic-bezier(.45,.05,.55,.95);animation-fill-mode:both}"
           "@keyframes pen{to{stroke-dashoffset:0}}"
           "@media (prefers-reduced-motion:reduce){.pen{animation:none;stroke-dashoffset:0}}")
