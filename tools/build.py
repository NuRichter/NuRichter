"""Diary Life: build the profile README and its three pages.

    python tools/build.py                   rebuild everything (reads public GitHub activity)
    python tools/build.py plates A.png B.png crop the two illustrations into tools/plates

The recent entries come from the public events API, so they change only when
something happens; the output is deterministic and the daily workflow commits
only when a page really changed.
"""
import base64
import datetime as dt
import hashlib
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

import typeset as T

USER = "NuRichter"
TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
PLATES = TOOLS / "plates"
RAW = f"https://raw.githubusercontent.com/{USER}/{USER}/main"
W = 880
SINCE = 2020

# Repositories that never appear in the entries, matched against the name.
HIDE_NAME = re.compile(r"backdoor|breach|exploit|osint|marauder|arsenal|sniff|cysec|binexp|aegis|"
                       r"lyussfyuring|ropedoped|psp|eidolon|indonesia|upnvjt|thesis|kuisioner|"
                       r"pasport|prompts|plap", re.I)
# ...and against the description, for repositories of my own.
HIDE_DESC = re.compile(r"red team|offensive|exploit|backdoor|osint|o-sint|injection|reverse engineering", re.I)

THEMES = {
    "light": dict(ink="#1f1b16", rubric="#a3311d", muted="#746c62", rule="#d3ccc0", veil="#f7f4ee"),
    "dark": dict(ink="#e6dfd1", rubric="#de7a5e", muted="#978e81", rule="#3b3833", veil="#11151b"),
}

STYLE = ("<style>"
         ".tissue{animation:lift 1.6s cubic-bezier(.3,.1,.2,1) .35s both}"
         "@keyframes lift{from{opacity:.95;transform:translateY(0)}to{opacity:0;transform:translateY(-20px)}}"
         ".e{animation:ink .8s ease-out both}"
         "@keyframes ink{from{opacity:0}to{opacity:1}}"
         "@media (prefers-reduced-motion:reduce){.tissue{display:none}.e{animation:none}}"
         "</style>")

HEDERA = "\ue047"    # the Fell types' own ivy-leaf ornament
NAME_ON, NAME_OFF = "\x01", "\x02"   # marks a repository name inside an entry
WORDS = "zero one two three four five six seven eight nine".split()
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def roman(n):
    out = ""
    for v, s in ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                 (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= v:
            out, n = out + s, n - v
    return out


class Page:
    def __init__(self, theme, label):
        self.theme, self.c, self.label = theme, THEMES[theme], label
        self.lib = T.Glyphs()
        self.parts = []
        self.h = 0

    def text(self, role, s, x, y, size, color, tracking=0.0, anchor="start"):
        svg, end = T.setline(self.lib, role, s, x, y, size, tracking, anchor)
        self.parts.append(f'<g fill="{self.c[color]}">{svg}</g>')
        return end

    def plate(self, file, x, y, w, h, tissue=False):
        """An illustration with a plate mark around it, as tipped into a book."""
        b64 = base64.b64encode((PLATES / file).read_bytes()).decode()
        m = 12
        self.parts.append(
            f'<rect x="{x - m}" y="{y - m}" width="{w + 2 * m}" height="{h + 2 * m}" fill="none" '
            f'stroke="{self.c["rule"]}" stroke-width="1"/>'
            f'<image href="data:image/jpeg;base64,{b64}" x="{x}" y="{y}" width="{w}" height="{h}" '
            f'preserveAspectRatio="xMidYMid slice"/>')
        if tissue:
            self.parts.append(f'<rect class="tissue" x="{x - m}" y="{y - m}" width="{w + 2 * m}" '
                              f'height="{h + 2 * m}" fill="{self.c["veil"]}"/>')

    def render(self):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {self.h}" width="{W}" '
                f'height="{self.h}" role="img" aria-label="{esc(self.label)}"><title>{esc(self.label)}</title>'
                f'{STYLE}<defs>{self.lib.svg_defs()}</defs>{"".join(self.parts)}</svg>')


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# ── pages ────────────────────────────────────────────────────────────────────

def title_page(theme, year):
    p = Page(theme, "Diary Life. An ordinary person, never stop learning. NuRichter.")
    p.plate("frontispiece.jpg", 52, 40, 776, 332, tissue=True)
    p.text("canon", "DIARY LIFE", W / 2, 488, 74, "ink", tracking=0.07, anchor="middle")
    p.text("italic", "an ordinary person, never stop learning", W / 2, 538, 29, "muted", anchor="middle")
    p.text("canon", HEDERA, W / 2, 594, 34, "rubric", anchor="middle")
    p.text("canon-sc", USER, W / 2, 642, 30, "rubric", tracking=0.08, anchor="middle")
    p.text("sc", f"{roman(SINCE)} \u2013 {roman(year)}".lower(), W / 2, 680, 17, "muted",
           tracking=0.14, anchor="middle")
    p.h = 712
    return p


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


def paragraph(p, s, x, y, size, leading, measure, color):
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
                cx = p.text(role, chunk, cx, y + n * leading, size, color)
            cx += space
    return len(lines)


def entries_page(theme, days):
    p = Page(theme, "Recent entries. " + " ".join(f"{d}: {plain(s)}" for d, s in days))
    p.text("sc", "Recent entries", W / 2, 54, 26, "ink", tracking=0.1, anchor="middle")
    y = 118
    date_x, text_x, measure, size, leading = 196, 226, 520, 27, 37
    if not days:
        p.text("italic", "Nothing new lately.", W / 2, y, size, "muted", anchor="middle")
        y += 50
    for i, (date, sentence) in enumerate(days):
        start = len(p.parts)
        p.text("sc", date, date_x, y, 22, "rubric", tracking=0.04, anchor="end")
        n = paragraph(p, sentence, text_x, y, size, leading, measure, "ink")
        group = "".join(p.parts[start:])
        del p.parts[start:]
        p.parts.append(f'<g class="e" style="animation-delay:{.15 + i * .12:.2f}s">{group}</g>')
        y += (n - 1) * leading + 52
    p.text("italic", "Written each morning from public activity on GitHub.", W / 2, y + 16, 18, "muted",
           anchor="middle")
    p.h = y + 48
    return p


def end_page(theme):
    p = Page(theme, "There's no limit to imagine. Thank you for visiting.")
    p.plate("endpiece.jpg", 52, 40, 776, 360)
    p.text("canon-italic", "There\u2019s no limit to imagine.", W / 2, 492, 42, "ink", anchor="middle")
    p.text("italic", "Thank you for visiting.", W / 2, 536, 25, "muted", anchor="middle")
    p.text("canon", HEDERA, W / 2, 590, 30, "rubric", anchor="middle")
    p.text("sc", "Colophon", W / 2, 636, 17, "ink", tracking=0.12, anchor="middle")
    p.text("text", "Set in the Fell types, bought for Oxford by John Fell in the 1670s", W / 2, 668, 18,
           "muted", anchor="middle")
    p.text("text", "and revived by Igino Marini. The two plates belong to their artists.", W / 2, 694, 18,
           "muted", anchor="middle")
    p.h = 724
    return p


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
            parts.append(f"Released a new version of {listing(b['released'])}.")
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

def pic(name, alt, version):
    return (f'<picture><source media="(prefers-color-scheme: light)" '
            f'srcset="{RAW}/assets/light/{name}.svg?v={version}">'
            f'<img src="{RAW}/assets/dark/{name}.svg?v={version}" alt="{esc(alt)}" width="100%"></picture>')


def build():
    year = dt.date.today().year
    days = recent()
    makers = {"title": lambda t: title_page(t, year),
              "entries": lambda t: entries_page(t, days),
              "end": end_page}
    tags = []
    for name, make in makers.items():
        digest = hashlib.sha256()
        for theme in THEMES:
            page = make(theme)
            data = page.render().encode("utf-8")
            digest.update(data)
            out = REPO / "assets" / theme / f"{name}.svg"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(data)
        tags.append(pic(name, page.label, digest.hexdigest()[:8]))
    readme = ("<!-- Diary Life. Pages are drawn by tools/build.py; the recent entries are\n"
              "     rewritten each morning by .github/workflows/diary.yml. -->\n\n"
              '<div align="center">\n\n' + "\n\n".join(tags) + "\n\n</div>\n")
    (REPO / "README.md").write_bytes(readme.encode("utf-8"))
    for d, s in days:
        print(f"{d:>7}  {plain(s)}")


def plates(first, second):
    from PIL import Image

    def crop(src, dst, w, h):
        im = Image.open(src).convert("RGB")
        r = max(w / im.width, h / im.height)
        im = im.resize((round(im.width * r), round(im.height * r)), Image.LANCZOS)
        left, top = (im.width - w) // 2, (im.height - h) // 2
        im.crop((left, top, left + w, top + h)).save(PLATES / dst, "JPEG", quality=84, optimize=True,
                                                    progressive=True)

    PLATES.mkdir(exist_ok=True)
    crop(first, "frontispiece.jpg", 1552, 664)
    crop(second, "endpiece.jpg", 1552, 720)


if __name__ == "__main__":
    if sys.argv[1:2] == ["plates"]:
        plates(*sys.argv[2:4])
    else:
        build()
