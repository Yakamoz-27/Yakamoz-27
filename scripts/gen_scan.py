#!/usr/bin/env python3
"""Render the contribution calendar as a chubby capybara reading its way through it.

A round capybara with a tangerine on its head waddles under the contribution
grid, nose in a book. Little sparkles rise from the pages; when they reach a
day with contributions, that cell turns tangerine and a "+N" floats up. The
map stays lit for a moment, then the loop starts again.

Writes scan-light.svg and scan-dark.svg. Standard library only.

  GITHUB_TOKEN=... python3 scripts/gen_scan.py --user NAME --out dist
  python3 scripts/gen_scan.py --data calendar.json --out dist   # offline
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

API = "https://api.github.com/graphql"
QUERY = ("query($login:String!){user(login:$login){contributionsCollection{"
         "contributionCalendar{totalContributions weeks{contributionDays{"
         "date contributionCount contributionLevel weekday}}}}}}")
LOGIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
TIMEOUT_S = 20

W, H = 900, 244
PITCH, CELL = 15, 11                 # grid step and cell size, px
GRID_TOP, GROUND = 30, 208           # grid top edge, ground line
CAPTION_Y = H - 8                    # baseline of the two captions
WALK_S, HOLD_S = 18.0, 4.0           # crossing time, finished map hold
START_X, END_X = -80.0, W + 80.0     # enters and leaves off-canvas
STEP_S = 0.6                         # one waddle step
BOOK = (38, -20)                     # book centre, relative to the feet (unscaled)
CAPY_SCALE = 1.2                     # capybara drawn at 1.2x its local units
SPARK_Y = (BOOK[1] - 8) * CAPY_SCALE   # where sparkles leave the book, px above ground
SPARK_RISE = GROUND + SPARK_Y - GRID_TOP
MONO = ("ui-monospace,SFMono-Regular,'JetBrains Mono',Menlo,Consolas,"
        "'Liberation Mono',monospace")

# the capybara keeps its colours in both themes
FUR, FUR_DARK, FUR_FAR = "#e2a95f", "#c48a3f", "#b07a33"
MUZZLE, BROWN, BLUSH = "#f4d29b", "#4a3320", "#f29e9e"
TANGERINE, TANGERINE_HI, LEAF = "#f7931e", "#ffd08a", "#5cb85c"
COVER, PAGE, PAGE_LINE = "#e5484d", "#fffaf0", "#cfc4b0"


@dataclass(frozen=True)
class Palette:
    name: str
    gray: tuple[str, ...]            # cells before they are read, level 0-4
    lit: tuple[str, ...]             # cells once read, level 0-4
    text: str
    rule: str
    accent: str                      # sparkles, pings, "+N"


LIGHT = Palette("light",
                gray=("#ebedf0", "#d0d7de", "#afb8c1", "#8c959f", "#6e7781"),
                lit=("#ebedf0", "#ffd8a8", "#ffb366", "#f7931e", "#d9730d"),
                text="#59636e", rule="#d0d7de", accent="#e8710a")
DARK = Palette("dark",
               gray=("#161b22", "#2d333b", "#444c56", "#636e7b", "#768390"),
               lit=("#161b22", "#5a3a12", "#9a5a14", "#f7931e", "#ffb366"),
               text="#8d96a0", rule="#30363d", accent="#ffb366")


@dataclass(frozen=True)
class Day:
    col: int
    row: int
    level: int
    count: int


@dataclass(frozen=True)
class Calendar:
    total: int
    cols: int
    days: tuple[Day, ...]


# ──────────────────────────────── data ─────────────────────────────────────
def fetch_calendar(login: str, token: str) -> dict:
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    req = urllib.request.Request(API, data=body, method="POST", headers={
        "Authorization": f"bearer {token}", "Content-Type": "application/json",
        "User-Agent": "profile-scan-generator"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.load(resp)


def parse_calendar(raw: dict) -> Calendar:
    if raw.get("errors"):
        raise ValueError(f"GitHub API error: {raw['errors'][0].get('message', raw['errors'])}")
    user = (raw.get("data") or {}).get("user")
    if not user:
        raise ValueError("user not found in the API response")
    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"]
    if not 1 <= len(weeks) <= 54:
        raise ValueError(f"unexpected number of weeks: {len(weeks)}")
    days = []
    for col, week in enumerate(weeks):
        for d in week["contributionDays"]:
            row, level, count = d["weekday"], LEVELS.get(d["contributionLevel"]), d["contributionCount"]
            if not (isinstance(row, int) and 0 <= row <= 6) or level is None \
                    or not (isinstance(count, int) and count >= 0):
                raise ValueError(f"bad day entry: {d!r}")
            days.append(Day(col, row, level, count))
    return Calendar(int(cal["totalContributions"]), len(weeks), tuple(days))


# ─────────────────────────────── geometry ──────────────────────────────────
def grid_left(cols: int) -> float:
    return (W - (cols * PITCH - (PITCH - CELL))) / 2


def cell_centre(cal: Calendar, d: Day) -> tuple[float, float]:
    x0 = grid_left(cal.cols)
    return x0 + d.col * PITCH + CELL / 2, GRID_TOP + d.row * PITCH + CELL / 2


def read_time(cx: float) -> float:
    """Seconds into the loop when the book (and its sparkles) is under x = cx."""
    return WALK_S * (cx - BOOK[0] * CAPY_SCALE - START_X) / (END_X - START_X)


def fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def pct(t: float, period: float) -> str:
    return fmt(100 * t / period) + "%"


# ──────────────────────────────── style ────────────────────────────────────
def lit_keyframes(cal: Calendar, period: float) -> str:
    """One keyframe per column with contributions: off until read, then on."""
    out = []
    for c in sorted({d.col for d in cal.days if d.level}):
        t = read_time(grid_left(cal.cols) + c * PITCH + CELL / 2)
        out.append(f"@keyframes c{c}{{0%,{pct(t, period)}{{opacity:0}}"
                   f"{pct(t + .15, period)},{pct(period - .7, period)}{{opacity:1}}"
                   f"100%{{opacity:0}}}}.c{c}{{animation:c{c} {fmt(period)}s linear infinite}}")
    return "".join(out)


def style(cal: Calendar, p: Palette, period: float) -> str:
    once = (f"opacity:0;animation-duration:{fmt(period)}s;"
            "animation-iteration-count:infinite;animation-timing-function:ease-out")
    return (
        "<style>"
        f"text{{font-family:{MONO};font-size:12px;fill:{p.text}}}"
        f".capy{{animation:walk {fmt(period)}s linear infinite}}"
        f"@keyframes walk{{0%{{transform:translate({fmt(START_X)}px,{GROUND}px)}}"
        f"{pct(WALK_S, period)},100%{{transform:translate({fmt(END_X)}px,{GROUND}px)}}}}"
        f".waddle{{animation:waddle {STEP_S}s ease-in-out infinite}}"
        "@keyframes waddle{0%,100%{transform:translateY(0) rotate(-2.2deg)}"
        "50%{transform:translateY(-1.8px) rotate(2.2deg)}}"
        f".leg{{animation:step {STEP_S}s ease-in-out infinite}}"
        "@keyframes step{50%{transform:translateY(-2.6px)}}"
        f".bobble{{animation:bobble {STEP_S}s ease-in-out infinite}}"
        "@keyframes bobble{0%,100%{transform:rotate(9deg)}50%{transform:rotate(-9deg)}}"
        ".flip{animation:flip 2.6s ease-in-out infinite}"
        "@keyframes flip{0%,45%{transform:scaleX(1)}70%,100%{transform:scaleX(-1)}}"
        ".spark{opacity:0;animation:rise 1.5s ease-out infinite}"
        f"@keyframes rise{{0%{{transform:translate(0,0) scale(.5);opacity:0}}"
        f"15%{{opacity:1}}100%{{transform:translate(0,-{fmt(SPARK_RISE)}px) scale(1.1);opacity:0}}}}"
        ".note{opacity:0;font-size:10px;animation:note 3.2s ease-out infinite}"
        "@keyframes note{0%{opacity:0;transform:translate(0,0)}12%{opacity:1}"
        "55%,100%{opacity:0;transform:translate(-6px,-10px)}}"
        f".glow,.ping,.plus{{{once}}}"
        ".glow{animation-name:glow}"
        f"@keyframes glow{{0%{{opacity:.2}}{pct(1.6, period)},100%{{opacity:0}}}}"
        ".ping{animation-name:ping}"
        f"@keyframes ping{{0%{{transform:scale(1);opacity:.9}}"
        f"{pct(.9, period)},100%{{transform:scale(2.6);opacity:0}}}}"
        f".plus{{animation-name:plus;font-size:10px;font-weight:700;fill:{p.accent}}}"
        f"@keyframes plus{{0%{{transform:translateY(0);opacity:1}}"
        f"{pct(1.4, period)},100%{{transform:translateY(-12px);opacity:0}}}}"
        + lit_keyframes(cal, period) +
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}"
        ".lit{opacity:1}.capy{display:none}}"
        "</style>")


# ──────────────────────────────── grid ─────────────────────────────────────
def cell_rect(x: float, y: float, fill: str) -> str:
    return (f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{CELL}" height="{CELL}" '
            f'rx="2" fill="{fill}"/>')


def delay(t: float) -> str:
    return f'style="animation-delay:{fmt(t)}s"'


def grid(cal: Calendar, p: Palette) -> str:
    x0 = grid_left(cal.cols)
    base = "".join(cell_rect(x0 + d.col * PITCH, GRID_TOP + d.row * PITCH, p.gray[d.level])
                   for d in cal.days)
    glow = "".join(
        f'<rect class="glow" {delay(read_time(x0 + c * PITCH + CELL / 2))} '
        f'x="{fmt(x0 + c * PITCH - 2)}" y="{GRID_TOP - 2}" width="{PITCH}" '
        f'height="{7 * PITCH}" rx="3" fill="{p.accent}"/>' for c in range(cal.cols))
    hits = [d for d in cal.days if d.level]
    lit = "".join(f'<g class="lit c{d.col}">'
                  + cell_rect(x0 + d.col * PITCH, GRID_TOP + d.row * PITCH, p.lit[d.level])
                  + "</g>" for d in hits)
    pings = "".join(ping(cal, d, p) for d in hits)
    return f"<g>{glow}{base}{lit}{pings}{plus_marks(cal)}</g>"


def ping(cal: Calendar, d: Day, p: Palette) -> str:
    """A square ring that grows out of a cell when it is read."""
    cx, cy = cell_centre(cal, d)
    return (f'<g transform="translate({fmt(cx)},{fmt(cy)})">'
            f'<rect class="ping" {delay(read_time(cx))} x="{-CELL / 2}" y="{-CELL / 2}" '
            f'width="{CELL}" height="{CELL}" rx="2" fill="none" stroke="{p.accent}" '
            f'stroke-width=".8"/></g>')


def plus_marks(cal: Calendar) -> str:
    """One "+N" per week, the week's total, floating up above the grid."""
    totals: dict[int, int] = {}
    for d in cal.days:
        if d.level:
            totals[d.col] = totals.get(d.col, 0) + d.count
    x0, out, prev, lane = grid_left(cal.cols), [], -99, 0
    for c, n in sorted(totals.items()):
        lane = 1 - lane if c - prev <= 2 else 0     # neighbours float at two heights
        prev, cx = c, x0 + c * PITCH + CELL / 2
        out.append(f'<text class="plus" {delay(read_time(cx))} x="{fmt(cx)}" '
                   f'y="{GRID_TOP - 5 - 11 * lane}" text-anchor="middle">+{n}</text>')
    return "".join(out)


# ─────────────────────────────── capybara ──────────────────────────────────
def legs() -> str:
    """Four stubby legs, far ones darker; diagonal pairs step together."""
    def leg(x: float, fill: str, lag: float) -> str:
        return (f'<g class="leg" style="animation-delay:{-lag * STEP_S}s">'
                f'<rect x="{x - 3.5}" y="-10" width="7" height="10" rx="3" fill="{fill}"/></g>')
    return (leg(-16, FUR_FAR, .5) + leg(6, FUR_FAR, 0)
            + leg(-11, FUR_DARK, 0) + leg(11, FUR_DARK, .5))


def head() -> str:
    line = f'stroke="{BROWN}" fill="none" stroke-linecap="round"'
    return (f'<ellipse cx="10" cy="-47" rx="3.8" ry="3.2" fill="{FUR_DARK}"/>'
            f'<rect x="6" y="-48" width="28" height="26" rx="11" fill="{FUR}" '
            f'stroke="{FUR_DARK}" stroke-width="1.2"/>'
            f'<rect x="21" y="-39" width="15" height="15" rx="6.5" fill="{MUZZLE}"/>'
            f'<rect x="32.2" y="-37" width="2.4" height="3.4" rx="1.2" fill="{BROWN}"/>'
            f'<path d="M33 -28q-2.2 1.6 -4.4 0" {line} stroke-width="1.1"/>'
            f'<path d="M15.4 -37.6q2.3 2 4.6 0" {line} stroke-width="1.3"/>'
            f'<circle cx="17.7" cy="-37.4" r="4.6" {line} stroke-width="1.1"/>'
            f'<path d="M13.1 -38L8.6 -40.5" {line} stroke-width="1.1"/>'
            f'<ellipse cx="17.5" cy="-29.6" rx="3.1" ry="1.8" fill="{BLUSH}" opacity=".75"/>')


def tangerine() -> str:
    return (f'<g transform="translate(17,-47)"><g class="bobble">'
            f'<circle cy="-5.4" r="5.8" fill="{TANGERINE}"/>'
            f'<circle cx="-1.9" cy="-7.2" r="1.4" fill="{TANGERINE_HI}"/>'
            f'<path d="M0 -11v-1.8" stroke="#6b4f2a" stroke-width="1.1"/>'
            f'<path d="M0 -12.4q3.6 -2.8 6.4 -.6q-3.2 2.2 -6.4 .6z" fill="{LEAF}"/></g></g>')


def book() -> str:
    left = "M0 -6Q-5.5 -9 -11 -6V5Q-5.5 2 0 5Z"
    right = "M0 -6Q5.5 -9 11 -6V5Q5.5 2 0 5Z"
    lines = "".join(f'<path d="M{s * 2} {y}q{s * 3.5} -1.6 {s * 7} 0"/>'
                    for s in (-1, 1) for y in (-3.2, -.4, 2.4))
    paw = f'fill="{FUR}" stroke="{FUR_DARK}" stroke-width="1"'
    return (f'<g transform="translate({BOOK[0]},{BOOK[1]})">'
            f'<path d="M0 -4.6Q-6 -7.8 -12.4 -4.6V6.8Q-6 3.6 0 6.8Q6 3.6 12.4 6.8V-4.6Q6 -7.8 0 -4.6Z" '
            f'fill="{COVER}"/>'
            f'<path d="{left}" fill="{PAGE}"/><path d="{right}" fill="{PAGE}"/>'
            f'<g stroke="{PAGE_LINE}" stroke-width=".7" fill="none">{lines}</g>'
            f'<g class="flip"><path d="{right}" fill="#fff1d6" stroke="{PAGE_LINE}" stroke-width=".5"/></g>'
            f'<circle cx="-11.5" cy="4" r="3.2" {paw}/><circle cx="11.5" cy="4" r="3.2" {paw}/></g>')


def sparkles(p: Palette) -> str:
    star = "M0 -3.4L.9 -.9 3.4 0 .9 .9 0 3.4 -.9 .9 -3.4 0 -.9 -.9Z"
    return "".join(f'<g transform="translate({fmt(BOOK[0] * CAPY_SCALE + dx)},{fmt(SPARK_Y)})">'
                   f'<path class="spark" style="animation-delay:{d}s" d="{star}" fill="{p.accent}"/></g>'
                   for dx, d in ((-3, 0), (3, .5), (0, 1)))


def capybara(p: Palette) -> str:
    body = (f'<ellipse cx="-2" cy="-22" rx="24" ry="18.5" fill="{FUR}" '
            f'stroke="{FUR_DARK}" stroke-width="1.2"/>')
    note = '<text class="note" x="-30" y="-50">study~</text>'
    return (f'<g class="capy">{sparkles(p)}<g transform="scale({CAPY_SCALE})">{note}{legs()}'
            f'<g class="waddle">{body}{head()}{tangerine()}{book()}</g></g></g>')


# ──────────────────────────────── page ─────────────────────────────────────
def render(cal: Calendar, p: Palette) -> str:
    period = WALK_S + HOLD_S
    days = sum(1 for d in cal.days if d.level)
    title = f"{cal.total} contributions in the last year, read by a chubby capybara"
    return "".join((
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-labelledby="t"><title id="t">{escape(title)}</title>',
        style(cal, p, period),
        f'<text x="{fmt(grid_left(cal.cols))}" y="{CAPTION_Y}">fig. 02 · a capybara studying my commits</text>',
        f'<text x="{fmt(W - grid_left(cal.cols))}" y="{CAPTION_Y}" text-anchor="end">'
        f'{cal.total} contributions · {days} days · last 12 months</text>',
        grid(cal, p),
        f'<path d="M0 {GROUND + .5}H{W}" stroke="{p.rule}" stroke-dasharray="2 5"/>',
        capybara(p),
        "</svg>\n"))


# ───────────────────────────────── main ────────────────────────────────────
def load_raw(args: argparse.Namespace) -> dict:
    if args.data:
        return json.loads(Path(args.data).read_text(encoding="utf-8"))
    if not args.user or not LOGIN_RE.match(args.user):
        raise ValueError(f"--user must be a GitHub login, got {args.user!r}")
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        raise ValueError("GITHUB_TOKEN is not set")
    return fetch_calendar(args.user, token)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--user", help="GitHub login to read the calendar of")
    ap.add_argument("--data", help="read the GraphQL response from this file instead")
    ap.add_argument("--out", default="dist", help="output directory")
    args = ap.parse_args(argv)
    try:
        cal = parse_calendar(load_raw(args))
    except (ValueError, KeyError, TypeError, OSError, json.JSONDecodeError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for p in (LIGHT, DARK):
        path = out / f"scan-{p.name}.svg"
        path.write_text(render(cal, p), encoding="utf-8")
        print(f"wrote {path} ({path.stat().st_size / 1024:.1f} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
