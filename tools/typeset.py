"""Set text with HarfBuzz (kerning, ligatures) and draw it as SVG glyph outlines.

Each glyph outline is written once per page in <defs> and placed with <use>,
so a page stays small however much text it carries. No fonts load in the
browser: GitHub shows README images without web fonts.
"""
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

FONTS = Path(__file__).resolve().parent / "fonts"
FILES = {
    "canon": "IMFeFCrm28P.ttf",         # Fell French Canon, for display sizes
    "canon-italic": "IMFeFCit28P.ttf",
    "canon-sc": "IMFeFCsc28P.ttf",
    "text": "IMFeENrm28P.ttf",          # Fell English, for text sizes
    "italic": "IMFeENit28P.ttf",
    "sc": "IMFeENsc28P.ttf",
}
_faces = {}


def _int(v):
    return str(round(v))


class Face:
    def __init__(self, role):
        path = FONTS / FILES[role]
        self.role = role
        self.hb = hb.Font(hb.Face(path.read_bytes()))
        tt = TTFont(path)
        self.glyphs = tt.getGlyphSet()
        self.order = tt.getGlyphOrder()
        self.upm = tt["head"].unitsPerEm

    def shape(self, text, features=None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.hb, buf, features or {"kern": True, "liga": True})
        return [(self.order[i.codepoint], p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def outline(self, name):
        pen = SVGPathPen(self.glyphs, ntos=_int)
        self.glyphs[name].draw(pen)
        return pen.getCommands()


def face(role):
    if role not in _faces:
        _faces[role] = Face(role)
    return _faces[role]


def width(role, text, size, tracking=0.0):
    """Advance width in px. tracking is in em."""
    f = face(role)
    run = f.shape(text)
    return sum(a for _, a, _, _ in run) * size / f.upm + tracking * size * max(0, len(run) - 1)


class Glyphs:
    """Per-page glyph library: outlines in font units, referenced by id."""

    def __init__(self):
        self.ids = {}
        self.defs = []

    def ref(self, role, name):
        key = (role, name)
        if key not in self.ids:
            gid = f"g{len(self.ids)}"
            self.ids[key] = gid
            d = face(role).outline(name)
            self.defs.append(f'<path id="{gid}" d="{d}"/>' if d else f'<path id="{gid}"/>')
        return self.ids[key]

    def svg_defs(self):
        return "".join(self.defs)


def setline(lib, role, text, x, y, size, tracking=0.0, anchor="start"):
    """Return (svg, end_x) for one line of text with its baseline at y."""
    f = face(role)
    run = f.shape(text)
    sc = size / f.upm
    w = sum(a for _, a, _, _ in run) * sc + tracking * size * max(0, len(run) - 1)
    if anchor == "middle":
        x -= w / 2
    elif anchor == "end":
        x -= w
    k = f"{sc:.5f}".rstrip("0")
    out = []
    cx = x
    for name, adv, dx, dy in run:
        if face(role).glyphs[name] is not None and name not in ("space", "nbspace", "uni00A0"):
            gid = lib.ref(role, name)
            gx, gy = cx + dx * sc, y - dy * sc
            out.append(f'<use href="#{gid}" transform="translate({gx:.1f} {gy:.1f}) scale({k} -{k})"/>')
        cx += adv * sc + tracking * size
    return "".join(out), x + w


def wrap(role, text, size, measure):
    """Greedy line breaking to a measure in px."""
    words, lines, line = text.split(), [], ""
    for word in words:
        trial = f"{line} {word}".strip()
        if line and width(role, trial, size) > measure:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines
