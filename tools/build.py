"""Diary Life: build the profile README and its three frames.

    python tools/build.py      rebuild everything (reads public GitHub activity)

The README is cut like a short film from two illustrations and a diary.
Each illustration is split by depth into a background and a subject plane
(see tools/plates.py), so the camera can move through it with real parallax:
the opening shot fades up from black, pulls focus from the garden to the
two of them and dollies in, and only then is the title written by hand.
The daily log becomes the dailies, printed each morning. The closing shot
pulls back. Everything plays once.

The dailies come from the public events API, so they change only when
something happens; the output is deterministic and the daily workflow commits
only when a frame really changed.
"""
import base64
import datetime as dt
import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path

import pen
import typeset as T

USER = "NuRichter"
TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
PLATES = TOOLS / "plates"
RAW = f"https://raw.githubusercontent.com/{USER}/{USER}/main"

# A 16:9 screen holding a 2.39:1 anamorphic picture between two black bars.
W, H = 880, 495
PIC_Y, PIC_H = 63, 369

# Repositories that never appear in the entries, matched against the name.
HIDE_NAME = re.compile(r"backdoor|breach|exploit|osint|marauder|arsenal|sniff|cysec|binexp|aegis|"
                       r"lyussfyuring|ropedoped|psp|eidolon|indonesia|upnvjt|thesis|kuisioner|"
                       r"pasport|prompts|plap", re.I)
# ...and against the description, for repositories of my own.
HIDE_DESC = re.compile(r"red team|offensive|exploit|backdoor|osint|o-sint|injection|reverse engineering", re.I)

C = dict(screen="#0b0b0c", ink="#efe6d4", dim="#a39a8b", faint="#736b60", amber="#d98a55")

STYLE = (".up{animation:up 1.4s ease-out both}@keyframes up{from{opacity:0}to{opacity:1}}"
         ".cam{transform-box:fill-box;transform-origin:50% 50%}"
         ".fade{animation:fade 1.8s ease-out both}@keyframes fade{from{opacity:0}to{opacity:1}}"
         + pen.PEN_CSS +
         "@media (prefers-reduced-motion:reduce){.up,.cam,.fade{animation:none!important}}")

NAME_ON, NAME_OFF = "\x01", "\x02"   # marks a repository name inside an entry
WORDS = "zero one two three four five six seven eight nine".split()
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def delay(t):
    return f' style="animation-delay:{t:.2f}s"'


def b64(file):
    return base64.b64encode((PLATES / file).read_bytes()).decode()


def focus(fid, values, at, dur, region='x="-3%" y="-3%" width="106%" height="106%"'):
    """A blur that changes once, like a focus pull. The resting value is the last one,
    so a viewer that ignores SMIL still sees the frame in its final focus."""
    v = [f"{x:g}" for x in values]
    if len(set(v)) == 1:
        anim = ""
    else:
        total = at + dur
        anim = (f'<animate attributeName="stdDeviation" values="{v[0]};{v[0]};{v[-1]}" '
                f'keyTimes="0;{at / total:.3f};1" calcMode="spline" keySplines="0 0 1 1;.45 0 .2 1" '
                f'dur="{total:.2f}s" fill="freeze"/>')
    return (f'<filter id="{fid}" {region}>'
            f'<feGaussianBlur stdDeviation="{v[-1]}" edgeMode="duplicate">{anim}</feGaussianBlur></filter>')


class Frame:
    def __init__(self, label, height=H):
        self.label, self.h = label, height
        self.lib = T.Glyphs()
        self.defs, self.parts, self.css = [], [], []

    def text(self, role, s, x, y, size, color, tracking=0.0, anchor="start", cls=None, at=0.0):
        svg, end = T.setline(self.lib, role, s, x, y, size, tracking, anchor)
        anim = f' class="{cls}"{delay(at)}' if cls else ""
        self.parts.append(f'<g fill="{C[color]}"{anim}>{svg}</g>')
        return end

    def focus_in(self, start, at, dur=1.2, amount=5):
        """Wrap everything drawn since parts[start] so it fades up and comes into focus."""
        fid = f"fi{len(self.defs)}"
        self.defs.append(focus(fid, (amount, 0), at, dur, 'x="-10%" y="-60%" width="120%" height="220%"'))
        group = "".join(self.parts[start:])
        del self.parts[start:]
        self.parts.append(f'<g class="fade" filter="url(#{fid})"{delay(at)}>{group}</g>')

    def pool(self, cx, cy, rx, ry, opacity):
        """A soft dark pool behind a title, so hairlines stay legible on a bright picture."""
        self.defs.append('<radialGradient id="pool"><stop offset="0" stop-color="#000" '
                         f'stop-opacity="{opacity}"/><stop offset="1" stop-color="#000" stop-opacity="0"/>'
                         '</radialGradient>')
        self.parts.append(f'<ellipse class="up" cx="{cx}" cy="{cy}" rx="{rx}" ry="{ry}" fill="url(#pool)"/>')

    def shot(self, name, move, dur, bg_focus, subject_focus, rack_at=0.0, rack_dur=0.0):
        """Two depth planes of one plate under a moving camera.
        move: {"bg": (from, to), "subject": (from, to)} as scale factors."""
        y, h = PIC_Y, PIC_H

        def image(data):
            return (f'<image href="data:image/jpeg;base64,{data}" y="{y}" width="{W}" height="{h}" '
                    f'preserveAspectRatio="xMidYMid slice"/>')

        self.defs.append(
            f'<clipPath id="pic"><rect y="{y}" width="{W}" height="{h}"/></clipPath>'
            f'<mask id="matte" maskUnits="userSpaceOnUse" x="0" y="{y}" width="{W}" height="{h}">'
            f'{image(b64(name + "-mask.jpg"))}</mask>'
            + focus("fbg", bg_focus, rack_at, rack_dur) + focus("fsub", subject_focus, rack_at, rack_dur) +
            '<linearGradient id="scrim" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#000" stop-opacity=".22"/>'
            '<stop offset=".3" stop-color="#000" stop-opacity="0"/>'
            '<stop offset=".5" stop-color="#000" stop-opacity="0"/>'
            '<stop offset="1" stop-color="#000" stop-opacity=".86"/></linearGradient>'
            '<radialGradient id="vig" cx="50%" cy="50%" r="72%">'
            '<stop offset=".55" stop-color="#000" stop-opacity="0"/>'
            '<stop offset="1" stop-color="#000" stop-opacity=".5"/></radialGradient>')
        for plane, (a, b) in move.items():
            self.css.append(f".{plane}{{animation:{plane} {dur}s cubic-bezier(.25,.55,.3,1) both}}"
                            f"@keyframes {plane}{{from{{transform:scale({a})}}to{{transform:scale({b})}}}}")
        self.parts.append(
            f'<g clip-path="url(#pic)"><g class="up">'
            f'<g filter="url(#fbg)"><g class="cam bg">{image(b64(name + "-bg.jpg"))}</g></g>'
            f'<g filter="url(#fsub)"><g class="cam subject"><g mask="url(#matte)">'
            f'{image(b64(name + ".jpg"))}</g></g></g></g>'
            f'<rect y="{y}" width="{W}" height="{h}" fill="url(#scrim)"/>'
            f'<rect y="{y}" width="{W}" height="{h}" fill="url(#vig)"/></g>')

    def render(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {self.h}" width="{W}" '
                f'height="{self.h}" role="img" aria-label="{esc(self.label)}"><title>{esc(self.label)}</title>'
                f'<style>{STYLE}{"".join(self.css)}</style>'
                f'<defs>{self.lib.svg_defs()}{"".join(self.defs)}</defs>'
                f'<rect width="{W}" height="{self.h}" fill="{C["screen"]}"/>{"".join(self.parts)}</svg>')


# ── frames ───────────────────────────────────────────────────────────────────

def title_frame():
    f = Frame("Diary Life, by NuRichter. An ordinary person, never stop learning.")
    # focus rests on the garden, then pulls to the two of them while the camera dollies in
    f.shot("frontispiece", {"bg": (1, 1.03), "subject": (1, 1.075)}, 18,
           bg_focus=(0, 3.2), subject_focus=(6, 0), rack_at=1.8, rack_dur=1.4)
    f.pool(W / 2, 338, 360, 120, .55)
    f.text("sc", USER, W / 2, 39, 17, "dim", tracking=0.32, anchor="middle", cls="fade", at=0.6)
    defs, body, end = pen.write("EMSBird.svg", "Diary Life", W / 2, 372, 128, C["ink"], start=3.2,
                                duration=2.9, hair=1.1, shade=5.6, slant=14, anchor="middle", prefix="t")
    f.defs.append(defs)
    f.parts.append(body)
    f.text("italic", "an ordinary person, never stop learning", W / 2, 470, 21, "ink", anchor="middle",
           cls="fade", at=end + .3)
    return f


def plain(s):
    return s.replace(NAME_ON, "").replace(NAME_OFF, "")


def words(s):
    """Split a sentence into words; each word is a list of (role, chunk).
    Repository names are set in roman inside the italic sentence."""
    out, roman_on = [], False
    for word in s.split(" "):
        chunks, buf = [], ""
        for ch in word:
            if ch in (NAME_ON, NAME_OFF):
                if buf:
                    chunks.append(("text" if roman_on else "italic", buf))
                buf, roman_on = "", ch == NAME_ON
            else:
                buf += ch
        if buf:
            chunks.append(("text" if roman_on else "italic", buf))
        out.append(chunks)
    return out


def paragraph(f, s, x, y, size, leading, measure, color):
    """Set a sentence ragged-right; returns the number of lines used."""
    space = T.width("italic", " ", size)
    lines, line, used = [], [], 0.0
    for word in words(s):
        w = sum(T.width(role, chunk, size) for role, chunk in word)
        if line and used + space + w > measure:
            lines.append(line)
            line, used = [], 0.0
        used += (space if line else 0) + w
        line.append(word)
    if line:
        lines.append(line)
    for n, line in enumerate(lines):
        cx = x
        for word in line:
            for role, chunk in word:
                cx = f.text(role, chunk, cx, y + n * leading, size, color)
            cx += space
    return len(lines)


def entries_frame(days):
    """The dailies: each day's work, printed overnight and screened the next morning.
    Laid out like a credit roll around a centre gutter; each day comes into focus in turn."""
    f = Frame("Dailies. " + " ".join(f"{d}: {plain(s)}" for d, s in days))
    f.text("sc", "Dailies", W / 2, 62, 17, "dim", tracking=0.32, anchor="middle", cls="fade", at=.2)
    gutter, size, leading = 420, 24, 33
    y = 128
    if not days:
        start = len(f.parts)
        f.text("italic", "Nothing new lately.", W / 2, y, size, "dim", anchor="middle")
        f.focus_in(start, .5)
        y += 46
    for i, (date, sentence) in enumerate(days):
        start = len(f.parts)
        f.text("sc", date, gutter - 16, y, 19, "amber", tracking=0.06, anchor="end")
        n = paragraph(f, sentence, gutter + 12, y, size, leading, 400, "ink")
        f.focus_in(start, .5 + i * .35)
        y += (n - 1) * leading + 46
    f.text("italic", "Printed each morning from the day\u2019s public activity on GitHub.", W / 2, y + 22, 15,
           "faint", anchor="middle", cls="fade", at=.9 + len(days) * .35)
    f.h = y + 58
    return f


def end_frame():
    f = Frame("There's no limit to imagine. Thank you for visiting.")
    # the closing shot pulls back; the sky stays a little soft behind them
    f.shot("endpiece", {"bg": (1.05, 1), "subject": (1.11, 1)}, 16, bg_focus=(1.8, 1.8), subject_focus=(0, 0))
    start = len(f.parts)
    f.text("canon-italic", "There\u2019s no limit to imagine.", W / 2, 378, 40, "ink", anchor="middle")
    f.focus_in(start, 1.6, dur=1.6, amount=7)
    f.text("italic", "Thank you for visiting.", W / 2, 460, 19, "dim", anchor="middle", cls="fade", at=3.0)
    f.text("text", "Set in the Fell types; the title is written with EMS Bird. Both plates belong to their artists.",
           W / 2, 482, 12.5, "faint", anchor="middle", cls="fade", at=3.6)
    return f


# ── recent entries ───────────────────────────────────────────────────────────

def api(path):
    req = urllib.request.Request(f"https://api.github.com/{path}",
                                 headers={"Accept": "application/vnd.github+json", "User-Agent": "diary-life"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {os.environ['GITHUB_TOKEN']}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def listing(names):
    names = [f"{NAME_ON}{n}{NAME_OFF}" for n in names]
    if len(names) > 3:
        rest = len(names) - 2
        names = names[:2] + [f"{WORDS[rest] if rest < 10 else rest} more"]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def recent(limit=6):
    repos = {r["name"]: r for r in api(f"users/{USER}/repos?per_page=100&type=owner")
             if not r["fork"] and not HIDE_NAME.search(r["name"])
             and not HIDE_DESC.search(r.get("description") or "")}
    events = []
    for page in (1, 2, 3):
        batch = api(f"users/{USER}/events/public?per_page=100&page={page}")
        events += batch
        if len(batch) < 100:
            break
    kinds = ("started", "public", "released", "pr", "issue", "worked")
    days = {}
    for ev in sorted(events, key=lambda e: e["created_at"], reverse=True):
        owner, name = ev["repo"]["name"].split("/", 1)
        if owner == USER:
            if name == USER or name not in repos:
                continue
            label = name
        else:
            if HIDE_NAME.search(name):
                continue
            label = ev["repo"]["name"]
        day = ev["created_at"][:10]
        b = days.setdefault(day, {k: [] for k in kinds})
        t, pl = ev["type"], ev.get("payload") or {}
        kind = {"PushEvent": "worked", "PublicEvent": "public"}.get(t)
        if t == "ReleaseEvent" and pl.get("action") == "published":
            kind = "released"
        elif t == "PullRequestEvent" and pl.get("action") == "opened":
            kind = "pr"
        elif t == "IssuesEvent" and pl.get("action") == "opened":
            kind = "issue"
        elif t == "CreateEvent" and pl.get("ref_type") == "repository":
            kind = "started"
        if kind and label not in b[kind]:
            b[kind].append(label)
        if owner == USER and repos[name]["created_at"][:10] == day and label not in b["started"]:
            b["started"].append(label)
    out = []
    for day in sorted(days, reverse=True):
        b = days[day]
        named = set(b["started"]) | set(b["public"]) | set(b["released"])
        b["worked"] = [n for n in b["worked"] if n not in named]
        b["public"] = [n for n in b["public"] if n not in b["started"]]
        parts = []
        if b["started"]:
            parts.append(f"Started {listing(b['started'])}.")
        if b["public"]:
            parts.append(f"Made {listing(b['public'])} public.")
        if b["released"]:
            parts.append(f"Released {listing(b['released'])}.")
        if b["pr"]:
            parts.append(f"Sent a pull request to {listing(b['pr'])}.")
        if b["issue"]:
            parts.append(f"Opened an issue on {listing(b['issue'])}.")
        if b["worked"]:
            parts.append(f"{'Also worked' if parts else 'Worked'} on {listing(b['worked'])}.")
        if not parts:
            continue
        date = dt.date.fromisoformat(day)
        out.append((f"{MONTHS[date.month - 1]} {date.day}", " ".join(parts)))
        if len(out) == limit:
            break
    return out


# ── output ───────────────────────────────────────────────────────────────────

def build():
    days = recent()
    frames = {"title": title_frame(), "entries": entries_frame(days), "end": end_frame()}
    tags = []
    for name, frame in frames.items():
        data = frame.render().encode("utf-8")
        (REPO / "assets").mkdir(exist_ok=True)
        (REPO / "assets" / f"{name}.svg").write_bytes(data)
        v = hashlib.sha256(data).hexdigest()[:8]
        tags.append(f'<img src="{RAW}/assets/{name}.svg?v={v}" alt="{esc(frame.label)}" width="100%">')
    readme = ("<!-- Diary Life. Frames are drawn by tools/build.py; the dailies are\n"
              "     rewritten each morning by .github/workflows/diary.yml. -->\n\n"
              '<div align="center">\n\n' + "\n\n".join(tags) + "\n\n</div>\n")
    (REPO / "README.md").write_bytes(readme.encode("utf-8"))
    for d, s in days:
        print(f"{d:>7}  {plain(s)}")


if __name__ == "__main__":
    build()
