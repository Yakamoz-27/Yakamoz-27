#!/usr/bin/env python3
"""Generate the animated header of a GitHub profile README (light theme).

The output is ONE self-contained SVG (CSS + SMIL animation, no JavaScript,
no external fonts or images), so GitHub renders it fine through <img>.

    1. edit the CONFIG block below
    2. python3 scripts/gen_header.py
    3. commit assets/header.svg
"""
from __future__ import annotations

import math
import random
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

# ══════════════════════════════════ CONFIG ══════════════════════════════════
NAME = "YAKAMOZ"                                   # big title
LABEL = "in the age of AI, stay healthy ^^"        # small label, top left
HANDLE = "yakamoz@linux"                           # terminal title bar
CWD = "~/ros2_ws"
STATUS = "SIMULATION"                              # terminal title bar, right
DESCRIPTION = "Robotics · simulation · embodied AI · Linux"   # screen readers
# Terminal script. "cmd" is typed after a prompt, "ok" prints a [ OK ] line,
# "out" prints plain output. A final empty "cmd" leaves a blinking prompt.
TERMINAL = (
    ("cmd", "ros2 launch rover bringup.launch.py"),
    ("ok", "lidar     /scan           10 Hz"),
    ("ok", "imu       /imu/data      200 Hz"),
    ("ok", "policy    sim2real.onnx   ready"),
    ("cmd", "echo $FOCUS"),
    ("out", "robotics · simulation · embodied ai"),
    ("cmd", ""),
)
# (latitude, longitude) of the red dots on the globe
HOTSPOTS = ((30, 12), (30, 20), (36, 16), (-12, 140), (-6, 148),
            (48, 250), (12, 300), (18, 308))
SEED = 7                                           # dot jitter
OUTPUT = Path(__file__).resolve().parent.parent / "assets" / "header.svg"
# ════════════════════════════════════════════════════════════════════════════

W, H = 1200, 470
PAPER, RULE = "#ffffff", "#d0d7de"
INK, GRAY, LIGHT = "#1f2328", "#59636e", "#8c959f"
TERM_BG, ACCENT, GREEN = "#f6f8fa", "#e5484d", "#1a7f37"
MONO = ("ui-monospace,SFMono-Regular,'JetBrains Mono','Cascadia Code',"
        "Menlo,Consolas,'Liberation Mono',monospace")
SANS = ("Inter,'SF Pro Display',-apple-system,'Segoe UI','Helvetica Neue',"
        "Arial,sans-serif")
LABEL_CW = 7.2                                     # 12px mono glyph advance
MARGIN, SPLIT = 56, 680                            # left margin, column divider


@dataclass(frozen=True)
class Timing:
    start: float = 0.6        # delay before the first prompt
    per_char: float = 0.06    # typing speed
    after_cmd: float = 0.5    # "execution" pause after Enter
    per_line: float = 0.22    # gap between printed output lines
    hold: float = 4.5         # pause on the final screen before looping


@dataclass(frozen=True)
class TermBox:
    x: float = MARGIN
    y: float = 224
    w: float = 584
    h: float = 198
    font: float = 14
    line_h: float = 19
    pad: float = 18
    header: float = 32

    @property
    def cw(self) -> float:
        return self.font * 0.6

    def baseline(self, row: int) -> float:
        return self.y + self.header + 26 + row * self.line_h


@dataclass(frozen=True)
class Globe:
    cx: float = 912
    cy: float = 222
    radius: float = 118
    elevation: float = 20     # camera elevation, degrees
    band_step: int = 6        # latitude spacing, degrees
    dot_gap: float = 11.0     # px between neighbouring dots on a band
    meridian_step: int = 30   # darker meridian every N degrees
    period: float = 28        # seconds per revolution


@dataclass(frozen=True)
class Orbit:
    radius: float = 176
    roll: float = -12         # screen-space tilt, degrees
    squash: float = 0.28      # minor / major axis
    period: float = 14
    dots: int = 120


# ─────────────────────────────── primitives ────────────────────────────────
def fmt(v: float) -> str:
    """Compact number for SVG attributes."""
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def discrete_anim(attr: str, frames: list[tuple[float, object]], total: float) -> str:
    """SMIL step animation: each (time, value) holds until the next frame."""
    if not frames or frames[0][0] != 0:
        raise ValueError("first frame must start at t=0")
    if any(b[0] < a[0] for a, b in zip(frames, frames[1:])) or frames[-1][0] > total:
        raise ValueError("frame times must be ascending and within the cycle")
    times = ";".join(f"{t / total:.4f}" for t, _ in frames)
    values = ";".join(str(v) for _, v in frames)
    return (f'<animate attributeName="{attr}" values="{values}" keyTimes="{times}" '
            f'dur="{total:.2f}s" calcMode="discrete" repeatCount="indefinite"/>')


def spinning(period: float, content: str) -> str:
    """Rotate `content` about the local origin, forever.

    CSS animation on purpose: Chrome sizes non-scaling strokes without the
    SMIL animateTransform, which smears the round dots into slanted dashes.
    """
    return f'<g class="spin" style="animation-duration:{fmt(period)}s">{content}</g>'


def unit(angle: float) -> tuple[float, float]:
    return math.cos(angle), math.sin(angle)


def is_wide(ch: str) -> bool:
    """CJK and other full-width characters take two monospace cells."""
    return unicodedata.east_asian_width(ch) in "WF"


def cells(text: str) -> int:
    return sum(2 if is_wide(c) else 1 for c in text)


def dots_path(points: list[tuple[float, float]], cls: str) -> str:
    """Round dots that stay round under any transform (non-scaling stroke)."""
    d = "".join(f"M{fmt(x)} {fmt(y)}h.001" for x, y in points)
    return f'<path class="dot {cls}" d="{d}" vector-effect="non-scaling-stroke"/>'


def mono(x: float, y: float, text: str, fill: str = GRAY, size: float = 12,
         anchor: str = "start", extra: str = "") -> str:
    return (f'<text class="mono pre" x="{fmt(x)}" y="{fmt(y)}" font-size="{fmt(size)}" '
            f'fill="{fill}" text-anchor="{anchor}" xml:space="preserve"{extra}>{escape(text)}</text>')


def cross(x: float, y: float) -> str:
    return f'<path d="M{x - 5} {y}h10M{x} {y - 5}v10" stroke="{LIGHT}"/>'


# ──────────────────────────────── layout ───────────────────────────────────
def style() -> str:
    return f"""<style>
.mono{{font-family:{MONO}}} .sans{{font-family:{SANS}}} .pre{{white-space:pre}}
.name{{font-weight:800;letter-spacing:-.035em}}
.dot{{fill:none;stroke-linecap:round}}
.d0{{stroke:{INK};stroke-width:2.2px}} .d1{{stroke:{INK};stroke-width:3px}}
.d2{{stroke:{ACCENT};stroke-width:4.4px}}
.o0{{stroke:{ACCENT};stroke-width:2px}} .moon{{stroke:{ACCENT};stroke-width:8px}}
.spin{{animation:spin 20s linear infinite;transform-origin:0 0}}
.blink{{animation:blink 1.1s steps(1,end) infinite}}
@keyframes spin{{to{{transform:rotate(360deg)}}}}
@keyframes blink{{50%{{opacity:0}}}}
@media (prefers-reduced-motion:reduce){{*{{animation:none!important}}}}
</style>"""


def shared_defs() -> str:
    return f"""<defs>
<linearGradient id="depthFill" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#1c1c1c"/><stop offset=".42" stop-color="#2e2e2e"/>
  <stop offset=".6" stop-color="#bdbdbd"/><stop offset="1" stop-color="#fff"/></linearGradient>
<mask id="depth" maskUnits="userSpaceOnUse" x="-1.4" y="-1.4" width="2.8" height="2.8">
  <rect x="-1.4" y="-1.4" width="2.8" height="2.8" fill="url(#depthFill)"/></mask>
<radialGradient id="shadow"><stop offset="0" stop-color="#000" stop-opacity=".09"/>
  <stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>
<clipPath id="orbitBack"><rect x="-2" y="-2" width="4" height="2"/></clipPath>
<clipPath id="orbitFront"><rect x="-2" y="0" width="4" height="2"/></clipPath>
</defs>"""


def frame() -> str:
    return (f'<rect x=".5" y=".5" width="{W - 1}" height="{H - 1}" rx="14" fill="{PAPER}" stroke="{RULE}"/>'
            f'<path d="M{SPLIT} 44V{H - 44}" stroke="{RULE}"/>'
            f'<path d="M{MARGIN} {H - 22}H{W - MARGIN}" stroke="{RULE}"/>')


def char_em(c: str) -> float:
    """Rough advance of one bold sans glyph, in em, before letter-spacing."""
    if is_wide(c):
        return 1.0
    if c.isupper() or c.isdigit():
        return 0.74
    return 0.4 if c in "-_. " else 0.6


def name_font_size(name: str, max_width: float = 580, max_size: float = 128) -> float:
    em = sum(char_em(c) - 0.035 for c in name)
    return min(max_size, max_width / max(em, 1))


def hero() -> str:
    size, base = name_font_size(NAME), 176
    # keep descenders (g, j, p, q, y) clear of the rule under the name
    rule_y = base + (0.24 * size if any(c in "gjpqy" for c in NAME) else 26)
    return (f'<rect x="{MARGIN}" y="45" width="10" height="10" fill="{ACCENT}"/>'
            + mono(MARGIN + 20, 55, LABEL, GRAY, 14)
            + f'<text class="sans name" x="{MARGIN - 4}" y="{base}" font-size="{fmt(size)}" '
              f'fill="{INK}">{escape(NAME)}</text>'
            + f'<path d="M{MARGIN} {fmt(rule_y)}H{SPLIT - 40}" stroke="{RULE}"/>')


# ─────────────────────────────── terminal ──────────────────────────────────
def schedule(lines, timing: Timing) -> tuple[list[float], float]:
    """Return when each terminal line appears, and the length of one loop."""
    t, times = timing.start, []
    for kind, text in lines:
        times.append(t)
        t += len(text) * timing.per_char + timing.after_cmd if kind == "cmd" else timing.per_line
    return times, t + timing.hold


LINE_PREFIX = {"cmd": 2, "ok": 7, "out": 0}       # cells used by "$ " / "[ OK ] "


def check_terminal(box: TermBox, lines) -> None:
    """Fail loudly instead of drawing text outside the terminal box."""
    rows = int((box.h - box.header - 26 - 12) // box.line_h) + 1
    if len(lines) > rows:
        raise ValueError(f"TERMINAL has {len(lines)} lines, the box fits {rows}")
    max_cells = int((box.w - 2 * box.pad) // box.cw)
    for kind, text in lines:
        if kind not in LINE_PREFIX:
            raise ValueError(f"unknown TERMINAL kind {kind!r}, use one of {sorted(LINE_PREFIX)}")
        if kind == "cmd" and cells(text) != len(text):
            raise ValueError(f"typed commands must be single-width (ASCII) text: {text!r}")
        if LINE_PREFIX[kind] + cells(text) > max_cells:
            raise ValueError(f"terminal line too long (max {max_cells - LINE_PREFIX[kind]} cells): {text!r}")


def check_hotspots(g: Globe) -> None:
    limit = 90 - g.band_step
    for lat, lon in HOTSPOTS:
        if abs(round(lat / g.band_step) * g.band_step) > limit:
            raise ValueError(f"HOTSPOTS latitude {lat} is too close to a pole (|lat| <= {limit})")


def terminal_chrome(box: TermBox) -> str:
    x, y, w = box.x, box.y, box.w
    status_w = cells(STATUS) * LABEL_CW
    lights = "".join(f'<circle cx="{x + 18 + i * 14}" cy="{y + 16}" r="4.5" fill="{RULE}"/>' for i in range(3))
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{box.h}" rx="10" fill="{TERM_BG}" stroke="{RULE}"/>'
            f'<path d="M{x} {y + box.header}H{x + w}" stroke="{RULE}"/>' + lights
            + mono(x + 66, y + 21, f"{HANDLE}  {CWD}", GRAY)
            + f'<circle class="blink" cx="{fmt(x + w - 16 - status_w - 11)}" cy="{y + 17}" r="3.5" fill="{ACCENT}"/>'
            + mono(x + w - 16 - status_w, y + 21, STATUS, GRAY, 12, "start", f' textLength="{fmt(status_w)}"'))


def typed_line(box: TermBox, row: int, text: str, t0: float, total: float, per_char: float):
    """A prompt plus a command revealed one character at a time."""
    y, px = box.baseline(row), box.x + box.pad
    tx = px + 2 * box.cw
    prompt = (f'<text class="mono" x="{fmt(px)}" y="{fmt(y)}" font-size="{box.font}" fill="{ACCENT}">'
              f'{discrete_anim("opacity", [(0, 0), (t0, 1)], total)}$</text>')
    cursor = [(t0, tx, y)] + [(t0 + k * per_char, tx + k * box.cw, y) for k in range(1, len(text) + 1)]
    if not text:
        return "", prompt, cursor
    widths = [(0.0, 0)] + [(t, fmt(x - tx + 1)) for t, x, _ in cursor[1:]]
    clip = (f'<clipPath id="ty{row}"><rect x="{fmt(tx - 1)}" y="{fmt(y - box.font)}" '
            f'width="{fmt(len(text) * box.cw + 1)}" height="{fmt(box.line_h)}">'
            f'{discrete_anim("width", widths, total)}</rect></clipPath>')
    # textLength pins every glyph to the monospace grid, whatever font is used,
    # so the clip edge always lands between two characters.
    command = (f'<text class="mono pre" x="{fmt(tx)}" y="{fmt(y)}" font-size="{box.font}" fill="{INK}" '
               f'textLength="{fmt(len(text) * box.cw)}" lengthAdjust="spacing" '
               f'clip-path="url(#ty{row})" xml:space="preserve">{escape(text)}</text>')
    return clip, prompt + command, cursor


def printed_line(box: TermBox, row: int, kind: str, text: str, t0: float, total: float) -> str:
    if kind == "ok":
        body = f'<tspan fill="{GREEN}">[ OK ]</tspan><tspan fill="{GRAY}"> {escape(text)}</tspan>'
    else:
        body = f'<tspan fill="{INK}">{escape(text)}</tspan>'
    return (f'<text class="mono pre" x="{fmt(box.x + box.pad)}" y="{fmt(box.baseline(row))}" '
            f'font-size="{box.font}" xml:space="preserve">'
            f'{discrete_anim("opacity", [(0, 0), (t0, 1)], total)}{body}</text>')


def caret(box: TermBox, cursor: list[tuple[float, float, float]], total: float) -> str:
    xs = [(t, fmt(x)) for t, x, _ in cursor]
    ys = [(t, fmt(y - box.font + 2)) for t, _, y in cursor]
    return (f'<rect class="blink" x="{xs[-1][1]}" y="{ys[-1][1]}" width="{fmt(box.cw)}" '
            f'height="{fmt(box.font + 2)}" fill="{ACCENT}">'
            f'{discrete_anim("x", xs, total)}{discrete_anim("y", ys, total)}</rect>')


def terminal(box: TermBox, lines, timing: Timing) -> str:
    check_terminal(box, lines)
    times, total = schedule(lines, timing)
    clips, body = [], []
    cursor = [(0.0, box.x + box.pad + 2 * box.cw, box.baseline(0))]
    for row, ((kind, text), t0) in enumerate(zip(lines, times)):
        if kind == "cmd":
            clip, element, frames = typed_line(box, row, text, t0, total, timing.per_char)
            clips.append(clip)
            body.append(element)
            cursor.extend(frames)
        else:
            body.append(printed_line(box, row, kind, text, t0, total))
    # with no prompt anywhere there is nowhere sensible to park a caret
    has_prompt = any(kind == "cmd" for kind, _ in lines)
    tail = caret(box, cursor, total) if has_prompt else ""
    return terminal_chrome(box) + f"<defs>{''.join(clips)}</defs>" + "".join(body) + tail


# ─────────────────────────────── dotted globe ──────────────────────────────
def globe_band(g: Globe, lat: int, rng: random.Random) -> tuple[str, int]:
    """One latitude ring: an ellipse-scaled group whose dots spin together.

    Spinning a circle inside a group squashed to an ellipse is exactly the
    orthographic view of a ring rotating about the vertical axis, so a whole
    rigid 3-D rotation costs one SMIL animation per ring.
    """
    phi, el = math.radians(lat), math.radians(g.elevation)
    r = g.radius * math.cos(phi)
    ring_cy = g.cy - g.radius * math.sin(phi) * math.cos(el)
    n = max(4, round(2 * math.pi * r / g.dot_gap))
    step = 2 * math.pi / n
    base = [unit(i * step + rng.uniform(-.35, .35) * step) for i in range(n)]
    meridians = [unit(math.radians(lon)) for lon in range(0, 360, g.meridian_step)]
    hot = [unit(math.radians(lon)) for la, lon in HOTSPOTS
           if round(la / g.band_step) * g.band_step == lat]
    paths = dots_path(base, "d1" if lat == 0 else "d0") + dots_path(meridians, "d1")
    if hot:
        paths += dots_path(hot, "d2")
    element = (f'<g transform="translate({fmt(g.cx)} {fmt(ring_cy)}) '
               f'scale({fmt(r)} {fmt(r * math.sin(el))})" mask="url(#depth)">'
               f'{spinning(g.period, paths)}</g>')
    return element, n + len(meridians) + len(hot)


def orbit_layer(g: Globe, o: Orbit, clip: str, opacity: float) -> str:
    """Dotted ring, drawn twice: back half behind the globe, front half on top."""
    ring = [unit(math.radians(i * 360 / o.dots)) for i in range(o.dots)]
    tf = f"translate({g.cx} {g.cy}) rotate({o.roll}) scale({o.radius} {fmt(o.radius * o.squash)})"
    dots = dots_path(ring, "o0") + dots_path([unit(0)], "moon")
    return (f'<g transform="{tf}" clip-path="url(#{clip})" opacity="{opacity}">'
            f'{spinning(o.period, dots)}</g>')


def figure(g: Globe, o: Orbit, rng: random.Random) -> str:
    check_hotspots(g)
    limit = 90 - g.band_step
    bands = "".join(globe_band(g, lat, rng)[0] for lat in range(-limit, limit + 1, g.band_step))
    shadow = (f'<ellipse cx="{g.cx}" cy="{g.cy + g.radius + 46}" rx="{g.radius}" ry="16" '
              f'fill="url(#shadow)"/>')
    # semi-opaque paper disc: hides the far half of the orbit behind the globe
    disc = f'<circle cx="{g.cx}" cy="{g.cy}" r="{g.radius}" fill="{PAPER}" fill-opacity=".8"/>'
    return (shadow + orbit_layer(g, o, "orbitBack", .35) + disc + bands
            + orbit_layer(g, o, "orbitFront", 1)
            + cross(SPLIT + 30, 72) + cross(W - MARGIN - 20, H - 70)
            + mono(W - MARGIN, H - 34, "fig. 01", LIGHT, 12, "end"))


# ──────────────────────────────── assemble ─────────────────────────────────
def build() -> str:
    rng = random.Random(SEED)
    return "\n".join([
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
        f'role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(NAME)}</title>',
        f'<desc id="desc">{escape(DESCRIPTION)}</desc>',
        style(), shared_defs(), frame(), hero(),
        terminal(TermBox(), TERMINAL, Timing()), figure(Globe(), Orbit(), rng),
        "</svg>",
    ])


def main() -> None:
    svg = build()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(svg, encoding="utf-8")
    print(f"wrote {OUTPUT} ({len(svg.encode()) / 1024:.1f} KiB)")


if __name__ == "__main__":
    main()
