#!/usr/bin/env python3
"""Render the contribution calendar as a tiny rover doing a lidar scan.

A little rover drives "brrr" under the contribution grid. Its lidar beam
sweeps each week column as it passes; days with contributions light up red
and stay lit, so the map builds up, then the loop starts again.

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

W, H = 900, 216
PITCH, CELL = 15, 11                 # grid step and cell size, px
GRID_TOP, GROUND = 38, 202           # grid top edge, rover ground line
DRIVE_S, HOLD_S = 14.0, 4.0          # rover crossing time, finished map hold
START_X, END_X = -60.0, W + 60.0     # rover enters and leaves off-canvas
WHEEL_R = 5.5
ROVER_SCALE = 1.3                    # rover drawn at 1.3x its local units
MONO = ("ui-monospace,SFMono-Regular,'JetBrains Mono',Menlo,Consolas,"
        "'Liberation Mono',monospace")


@dataclass(frozen=True)
class Palette:
    name: str
    gray: tuple[str, ...]            # cell colors before the scan, level 0-4
    red: tuple[str, ...]             # cell colors once detected, level 0-4
    ink: str                         # rover body
    visor: str                       # rover face
    text: str
    rule: str
    accent: str = "#e5484d"


LIGHT = Palette("light",
                gray=("#ebedf0", "#d0d7de", "#afb8c1", "#8c959f", "#6e7781"),
                red=("#ebedf0", "#ffc1c0", "#f4878a", "#e5484d", "#b42328"),
                ink="#1f2328", visor="#ffffff", text="#59636e", rule="#d0d7de")
DARK = Palette("dark",
               gray=("#161b22", "#2d333b", "#444c56", "#636e7b", "#768390"),
               red=("#161b22", "#5c1f22", "#a1343a", "#e5484d", "#ff8589"),
               ink="#e6edf3", visor="#0d1117", text="#8d96a0", rule="#30363d")


@dataclass(frozen=True)
class Day:
    col: int
    row: int
    level: int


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
            row, level = d["weekday"], LEVELS.get(d["contributionLevel"])
            if not (isinstance(row, int) and 0 <= row <= 6) or level is None:
                raise ValueError(f"bad day entry: {d!r}")
            days.append(Day(col, row, level))
    return Calendar(int(cal["totalContributions"]), len(weeks), tuple(days))


# ─────────────────────────────── geometry ──────────────────────────────────
def grid_left(cols: int) -> float:
    return (W - (cols * PITCH - (PITCH - CELL))) / 2


def scan_time(cx: float) -> float:
    """Seconds into the loop when the rover is under x = cx."""
    return DRIVE_S * (cx - START_X) / (END_X - START_X)


def fmt(v: float) -> str:
    return f"{v:.2f}".rstrip("0").rstrip(".")


def pct(t: float, period: float) -> str:
    return fmt(100 * t / period) + "%"


# ──────────────────────────────── layers ───────────────────────────────────
def style(cal: Calendar, p: Palette, period: float) -> str:
    x0, cols_hit = grid_left(cal.cols), sorted({d.col for d in cal.days if d.level})
    lit = "".join(
        f"@keyframes c{c}{{0%,{pct(t, period)}{{opacity:0}}"
        f"{pct(t + .15, period)},{pct(period - .7, period)}{{opacity:1}}100%{{opacity:0}}}}"
        f".c{c}{{animation:c{c} {fmt(period)}s linear infinite}}"
        for c in cols_hit
        for t in [scan_time(x0 + c * PITCH + CELL / 2)])
    return (
        "<style>"
        f"text{{font-family:{MONO};font-size:12px;fill:{p.text}}}"
        f".rover{{animation:drive {fmt(period)}s linear infinite}}"
        f"@keyframes drive{{0%{{transform:translate({fmt(START_X)}px,{GROUND}px)}}"
        f"{pct(DRIVE_S, period)},100%{{transform:translate({fmt(END_X)}px,{GROUND}px)}}}}"
        ".bob{animation:bob .28s ease-in-out infinite}"
        "@keyframes bob{50%{transform:translateY(-1.3px)}}"
        ".wheel{animation:spin .55s linear infinite}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        ".beam{animation:sweep 1.4s ease-in-out infinite alternate}"
        "@keyframes sweep{from{transform:rotate(-7deg)}to{transform:rotate(7deg)}}"
        ".puff{opacity:0;animation:puff .9s ease-out infinite}"
        "@keyframes puff{0%{transform:translate(0,0) scale(.4);opacity:.7}"
        "100%{transform:translate(-16px,-7px) scale(1.5);opacity:0}}"
        ".brr{opacity:0;font-size:10px;animation:brr 2.2s steps(1) infinite}"
        "@keyframes brr{0%,55%{opacity:0}60%,95%{opacity:1}}"
        ".blink{animation:blink 1.1s steps(1) infinite}"
        "@keyframes blink{50%{opacity:.25}}"
        ".glow,.ping{opacity:0;animation-duration:" + fmt(period) + "s;"
        "animation-iteration-count:infinite;animation-timing-function:ease-out}"
        ".glow{animation-name:glow}"
        "@keyframes glow{0%{opacity:.22}" + pct(1.6, period) + ",100%{opacity:0}}"
        ".ping{animation-name:ping}"
        "@keyframes ping{0%{transform:scale(1);opacity:.9}"
        + pct(0.9, period) + ",100%{transform:scale(2.6);opacity:0}}"
        + lit +
        "@media (prefers-reduced-motion:reduce){*{animation:none!important}"
        ".lit{opacity:1}.rover{display:none}}"
        "</style>")


def cell_rect(x: float, y: float, fill: str) -> str:
    return (f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{CELL}" height="{CELL}" '
            f'rx="2" fill="{fill}"/>')


def grid(cal: Calendar, p: Palette) -> str:
    x0 = grid_left(cal.cols)
    base = "".join(cell_rect(x0 + d.col * PITCH, GRID_TOP + d.row * PITCH, p.gray[d.level])
                   for d in cal.days)
    glow = "".join(
        f'<rect class="glow" style="animation-delay:{fmt(scan_time(x0 + c * PITCH + CELL / 2))}s" '
        f'x="{fmt(x0 + c * PITCH - 2)}" y="{GRID_TOP - 2}" width="{PITCH}" '
        f'height="{7 * PITCH}" rx="3" fill="{p.accent}"/>'
        for c in range(cal.cols))
    hits = [d for d in cal.days if d.level]
    lit = "".join(f'<g class="lit c{d.col}">'
                  + cell_rect(x0 + d.col * PITCH, GRID_TOP + d.row * PITCH, p.red[d.level])
                  + "</g>" for d in hits)
    pings = "".join(
        f'<g transform="translate({fmt(x0 + d.col * PITCH + CELL / 2)},'
        f'{fmt(GRID_TOP + d.row * PITCH + CELL / 2)})">'
        f'<rect class="ping" style="animation-delay:{fmt(scan_time(x0 + d.col * PITCH + CELL / 2))}s" '
        f'x="{-CELL / 2}" y="{-CELL / 2}" width="{CELL}" height="{CELL}" rx="2" '
        f'fill="none" stroke="{p.accent}" stroke-width=".8"/></g>' for d in hits)
    return f"<g>{glow}{base}{lit}{pings}</g>"


def wheel(x: float, p: Palette) -> str:
    spokes = "".join(f'<path d="M0 0L{fmt(4 * c)} {fmt(4 * s)}" stroke="{p.visor}" stroke-width="1.2"/>'
                     for c, s in ((1, 0), (-.5, .866), (-.5, -.866)))
    return (f'<g transform="translate({x},{-WHEEL_R})"><g class="wheel">'
            f'<circle r="{WHEEL_R}" fill="{p.ink}"/>{spokes}</g></g>')


def beam(p: Palette) -> str:
    """Lidar beam from the dome (local 2,-30) to just above the grid, in px."""
    ax, ay = 2 * ROVER_SCALE, -30 * ROVER_SCALE
    reach = fmt(GROUND + ay - GRID_TOP + 4)
    return (f'<g transform="translate({fmt(ax)},{fmt(ay)})"><g class="beam">'
            f'<path d="M0 0L-10 -{reach}H10Z" fill="url(#beam-{p.name})"/>'
            f'<path d="M0 0V-{reach}" stroke="{p.accent}" stroke-width=".8" opacity=".55"/>'
            "</g></g>")


def rover(p: Palette) -> str:
    puffs = "".join(f'<g transform="translate(-19,-11)"><circle class="puff" '
                    f'style="animation-delay:{d}s" r="3" fill="{p.text}"/></g>'
                    for d in (0, .3, .6))
    body = (f'<rect x="-15" y="-25" width="32" height="16" rx="6" fill="{p.ink}"/>'
            f'<rect x="3" y="-22" width="11" height="8" rx="3" fill="{p.visor}"/>'
            f'<circle cx="6.5" cy="-18" r="1.3" fill="{p.ink}"/>'
            f'<circle cx="10.5" cy="-18" r="1.3" fill="{p.ink}"/>'
            f'<rect x="-4" y="-31" width="12" height="6" rx="2" fill="{p.ink}"/>'
            f'<circle cx="2" cy="-28" r="1.4" fill="{p.accent}" class="blink"/>'
            f'<path d="M-11 -25L-14 -36" stroke="{p.ink}" stroke-width="1.2"/>'
            f'<circle cx="-14" cy="-37" r="2" fill="{p.accent}"/>')
    brr = '<text class="brr" x="-60" y="-24">brrr~</text>'
    return (f'<g class="rover">{beam(p)}<g transform="scale({ROVER_SCALE})">{puffs}{brr}'
            f'<g class="bob">{body}</g>{wheel(-8, p)}{wheel(10, p)}</g></g>')


def render(cal: Calendar, p: Palette) -> str:
    period = DRIVE_S + HOLD_S
    days = sum(1 for d in cal.days if d.level)
    title = f"{cal.total} contributions in the last year, scanned by a tiny rover"
    return "".join((
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" '
        f'height="{H}" role="img" aria-labelledby="t"><title id="t">{escape(title)}</title>',
        style(cal, p, period),
        f'<defs><linearGradient id="beam-{p.name}" x1="0" y1="1" x2="0" y2="0">'
        f'<stop offset="0" stop-color="{p.accent}" stop-opacity=".35"/>'
        f'<stop offset="1" stop-color="{p.accent}" stop-opacity="0"/></linearGradient></defs>',
        f'<text x="{fmt(grid_left(cal.cols))}" y="22">fig. 02 · lidar scan of my commits</text>',
        f'<text x="{fmt(W - grid_left(cal.cols))}" y="22" text-anchor="end">'
        f'{cal.total} contributions · {days} days · last 12 months</text>',
        grid(cal, p),
        f'<path d="M0 {GROUND + .5}H{W}" stroke="{p.rule}" stroke-dasharray="2 5"/>',
        rover(p),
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
