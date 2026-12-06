#!/usr/bin/env python3
"""Writes the drawn (SVG) gauges that ship with the program into data/gauges.

Every gauge is a gauge.json and the drawings it names in images/. Drawings
use the theme's colors through @foreground, @background, @accent, @accent2
(and @<name>-opacity for their transparency), so they follow the theme the
user picks. Scale numbers, values and units are texts of the gauge, not part
of a drawing: they follow the channel and the units.

    python3 tools/vectorgauges/make.py [data folder]

Run it after changing a design here, look at the result, commit data/.
"""

import json
import math
import os
import shutil
import sys

FONT = "Barlow Semi Condensed"
ROOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "..", "data")
GAUGES = os.path.join(ROOT, "gauges")

ROUND_TYPES = ["speed", "cadence", "power", "heartRate", "engineRpm", "engineRpmX1000"]


# --- drawing helpers -------------------------------------------------------

def svg(width, height, body, defs=""):
    return ("<svg xmlns='http://www.w3.org/2000/svg' version='1.2' baseProfile='tiny' "
            f"viewBox='0 0 {width} {height}' width='{width}' height='{height}'>"
            + (f"<defs>{defs}</defs>" if defs else "") + body + "</svg>\n")


def fmt(v):
    return f"{v:.2f}".rstrip("0").rstrip(".")


def polar(cx, cy, r, angle):
    """Angle in degrees clockwise from 12 o'clock."""
    a = math.radians(angle)
    return cx + r * math.sin(a), cy - r * math.cos(a)


def theme(name, attr="fill"):
    """A theme color with its transparency."""
    return f"{attr}='@{name}' {attr}-opacity='@{name}-opacity'"


def ring_path(cx, cy, r_outer, r_inner, start, end):
    """A ring segment from `start` to `end` degrees (clockwise from 12 o'clock)."""
    large = 1 if (end - start) % 360 > 180 else 0
    x0, y0 = polar(cx, cy, r_outer, start)
    x1, y1 = polar(cx, cy, r_outer, end)
    x2, y2 = polar(cx, cy, r_inner, end)
    x3, y3 = polar(cx, cy, r_inner, start)
    return (f"M{fmt(x0)},{fmt(y0)} A{fmt(r_outer)},{fmt(r_outer)} 0 {large} 1 {fmt(x1)},{fmt(y1)} "
            f"L{fmt(x2)},{fmt(y2)} A{fmt(r_inner)},{fmt(r_inner)} 0 {large} 0 {fmt(x3)},{fmt(y3)} Z")


def ticks(cx, cy, start, end, count, r_outer, length, width, color="accent2", every=1, skip_every=0, opacity=None):
    """`count` ticks evenly from start to end; with skip_every, every n-th is left out.
    `opacity`: their own transparency instead of the theme color's."""
    lines = []
    for i in range(count):
        if skip_every and i % skip_every == 0:
            continue
        if i % every:
            continue
        angle = start + (end - start) * i / (count - 1)
        x0, y0 = polar(cx, cy, r_outer, angle)
        x1, y1 = polar(cx, cy, r_outer - length, angle)
        lines.append(f"M{fmt(x0)},{fmt(y0)} L{fmt(x1)},{fmt(y1)}")
    alpha = f"@{color}-opacity" if opacity is None else fmt(opacity)
    return (f"<path d='{' '.join(lines)}' fill='none' stroke='@{color}' stroke-opacity='{alpha}' "
            f"stroke-width='{fmt(width)}' stroke-linecap='butt'/>")


def metal_bezel(cx, cy, r_outer, r_inner, gid="metal"):
    """A brushed ring, lit from the top left. Neutral grays: metal is metal in every theme."""
    defs = (f"<linearGradient id='{gid}' x1='0' y1='0' x2='1' y2='1'>"
            "<stop offset='0' stop-color='#f2f2f2'/><stop offset='0.35' stop-color='#9a9a9a'/>"
            "<stop offset='0.6' stop-color='#4a4a4a'/><stop offset='1' stop-color='#c8c8c8'/></linearGradient>"
            f"<linearGradient id='{gid}In' x1='1' y1='1' x2='0' y2='0'>"
            "<stop offset='0' stop-color='#e0e0e0'/><stop offset='0.5' stop-color='#555555'/>"
            "<stop offset='1' stop-color='#2a2a2a'/></linearGradient>")
    mid = (r_outer + r_inner) / 2
    body = (f"<circle cx='{cx}' cy='{cy}' r='{fmt(mid)}' fill='none' stroke='url(#{gid})' "
            f"stroke-width='{fmt(r_outer - r_inner)}'/>"
            f"<circle cx='{cx}' cy='{cy}' r='{fmt(r_inner + 1.5)}' fill='none' stroke='url(#{gid}In)' stroke-width='3'/>")
    return defs, body


def thin_metal_bezel(cx, cy, r_outer, r_inner, gid="metal"):
    """A thin brushed rim on the inner third; outside it a shade, mostly see-through."""
    silver = r_inner + (r_outer - r_inner) / 3
    defs, body = metal_bezel(cx, cy, silver, r_inner, gid)
    mid = (silver + r_outer) / 2
    shade = (f"<circle cx='{cx}' cy='{cy}' r='{fmt(mid)}' fill='none' stroke='#000000' stroke-opacity='0.2' "
             f"stroke-width='{fmt(r_outer - silver)}'/>")
    return defs, shade + body


def plate(cx, cy, r, glow=True, gid="plate", opacity=None):
    """The dial's face in the theme's background, a little lighter in the middle.
    `opacity`: its own instead of the theme color's."""
    defs = (f"<radialGradient id='{gid}' cx='0.5' cy='0.42' r='0.6'>"
            "<stop offset='0' stop-color='#ffffff' stop-opacity='0.10'/>"
            "<stop offset='1' stop-color='#ffffff' stop-opacity='0'/></radialGradient>")
    fill = theme('background') if opacity is None else f"fill='@background' fill-opacity='{fmt(opacity)}'"
    body = f"<circle cx='{cx}' cy='{cy}' r='{fmt(r)}' {fill}/>"
    if glow:
        body += f"<circle cx='{cx}' cy='{cy}' r='{fmt(r)}' fill='url(#{gid})'/>"
    return defs, body


def gloss(cx, cy, r, gid="gloss"):
    """A glass reflection over the upper half."""
    defs = (f"<linearGradient id='{gid}' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#ffffff' stop-opacity='0.28'/>"
            "<stop offset='1' stop-color='#ffffff' stop-opacity='0'/></linearGradient>")
    rx, ry = r * 0.86, r * 0.55
    body = f"<ellipse cx='{cx}' cy='{fmt(cy - r * 0.42)}' rx='{fmt(rx)}' ry='{fmt(ry)}' fill='url(#{gid})'/>"
    return defs, body


def needle(cx, cy, length, tail, width, color="accent", cap=0.0, cap_color="background"):
    """Pointing to 12 o'clock, turning about (cx, cy)."""
    tip = cy - length
    body = (f"<path d='M{fmt(cx - width / 2)},{fmt(cy + tail)} L{fmt(cx - 1.2)},{fmt(tip)} "
            f"L{fmt(cx + 1.2)},{fmt(tip)} L{fmt(cx + width / 2)},{fmt(cy + tail)} Z' {theme(color)}/>")
    if cap:
        body += (f"<circle cx='{cx}' cy='{cy}' r='{fmt(cap)}' fill='#1c1c1c'/>"
                 f"<circle cx='{cx}' cy='{cy}' r='{fmt(cap)}' fill='none' stroke='#8a8a8a' stroke-width='2'/>"
                 f"<circle cx='{fmt(cx - cap * 0.25)}' cy='{fmt(cy - cap * 0.3)}' r='{fmt(cap * 0.35)}' "
                 "fill='#ffffff' fill-opacity='0.18'/>")
    return body


# --- gauge helpers ----------------------------------------------------------

def image(file, frame, color="original", manipulations=None):
    c = {"type": "image", "image": f"images/{file}", "frame": list(frame), "color": color}
    if manipulations:
        c["manipulations"] = manipulations
    return c


def text(auto, at, size, color="foreground", align="center", valign="center", bold=False, italic=False, **extra):
    font = {"family": FONT, "size": size}
    if bold:
        font["bold"] = True
    if italic:
        font["italic"] = True
    c = {"type": "text", "autoText": auto, "frame": list(at), "font": font, "color": color,
         "align": align, "valign": valign}
    c.update(extra)
    return c


def rotate(start, end, pivot, **extra):
    m = {"type": "rotate", "minAngle": start, "maxAngle": end, "pivot": list(pivot)}
    m.update(extra)
    return m


def radial_clip(start, end, pivot):
    return {"type": "radialClip", "minAngle": start, "maxAngle": end, "pivot": list(pivot)}


def markings(cx, cy, r, start, end, count, size, color="foreground", italic=False):
    """Scale numbers: the n-th gets the n-th value of the channel's range."""
    out = []
    for i in range(count):
        angle = start + (end - start) * i / (count - 1)
        x, y = polar(cx, cy, r, angle)
        out.append(text("intervalMarking", (round(x, 1), round(y, 1)), size, color, italic=italic, precision=0))
    return out


def write(name, size, components, drawings, types):
    folder = os.path.join(GAUGES, name)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, "images"))
    for file, content in drawings.items():
        with open(os.path.join(folder, "images", file), "w", encoding="utf-8") as f:
            f.write(content)
    gauge = {"format": "rtvgauge", "version": 1, "name": name, "size": list(size),
             "supportedTypes": types, "components": components}
    with open(os.path.join(folder, "gauge.json"), "w", encoding="utf-8") as f:
        json.dump(gauge, f, indent=4)
        f.write("\n")
    print(name)


# --- the gauges -------------------------------------------------------------

C = 200          # center of a 400 x 400 round gauge
SWEEP = (-135, 135)


def outer_needle(color="accent", tip=164, base=84, inverted=False):
    """Only the outer part of a needle, from about the edge of the inner disc to the scale.
    Inverted: thin at the root, widening outwards."""
    x0, x1 = (1.2, 5.0) if inverted else (4.5, 1.2)
    return (f"<path d='M{C - x0},{C - base} L{C - x1},{C - tip} L{C + x1},{C - tip} L{C + x0},{C - base} Z' "
            f"{theme(color)}/>")


def pointer(tip=168, base=75):
    """A white needle, thin at the root and widening to the rim, with an accent arrowhead riding on
    its inner part: only a sliver of white shows between the inner disc and the arrowhead."""
    white = outer_needle("accent2", tip=tip, base=base, inverted=True)
    root, head = 82, 116
    return white + f"<path d='M{C},{C - head} L{C - 15},{C - root} L{C + 15},{C - root} Z' {theme('accent')}/>"


def glow_needle(tail=38):
    """Wide at the middle, narrowing to the tip, light fading into the accent, with a straight strip
    for a tail past the middle; a soft glow for a hub and an accent glow round the needle, fading
    towards the tip."""
    def shape(grow):
        # the needle and its tail widened by `grow` on every side
        return (f"M{fmt(C - 7 - grow)},{fmt(C + tail + grow)} L{fmt(C - 7 - grow)},{C} "
                f"L{fmt(C - 1.2 - grow)},{fmt(C - 162 - grow)} L{fmt(C + 1.2 + grow)},{fmt(C - 162 - grow)} "
                f"L{fmt(C + 7 + grow)},{C} L{fmt(C + 7 + grow)},{fmt(C + tail + grow)} Z")
    # SVG Tiny has no blur: a few ever wider, ever fainter copies make the glow
    glow = "".join(f"<path d='{shape(g)}' fill='url(#needleGlow)' fill-opacity='{o}'/>"
                   for g, o in ((9, 0.35), (6, 0.5), (3.5, 0.7), (1.5, 1.0)))
    return ("<defs><linearGradient id='glowNeedle' x1='0' y1='1' x2='0' y2='0'>"
            "<stop offset='0' stop-color='#ffffff' stop-opacity='0.95'/>"
            "<stop offset='0.35' stop-color='#ffffff' stop-opacity='0.95'/>"
            "<stop offset='1' stop-color='@accent' stop-opacity='@accent-opacity'/></linearGradient>"
            "<linearGradient id='needleGlow' x1='0' y1='1' x2='0' y2='0'>"
            "<stop offset='0' stop-color='@accent' stop-opacity='0.3'/>"
            "<stop offset='1' stop-color='@accent' stop-opacity='0.04'/></linearGradient>"
            "<radialGradient id='hub' cx='0.5' cy='0.5' r='0.5'>"
            "<stop offset='0' stop-color='@accent' stop-opacity='0.55'/>"
            "<stop offset='1' stop-color='@accent' stop-opacity='0'/></radialGradient></defs>"
            f"<circle cx='{C}' cy='{C}' r='34' fill='url(#hub)'/>"
            + glow + f"<path d='{shape(0)}' fill='url(#glowNeedle)'/>")


def taper_needle(foot=12, tip=3):
    """A thick taper with a rounded foot at the middle, no pin."""
    return (f"<path d='M{C - foot},{C} L{C - tip},{C - 150} L{C + tip},{C - 150} L{C + foot},{C} "
            f"A{foot},{foot} 0 0 1 {C - foot},{C} Z' {theme('accent')}/>")


def half_gloss():
    """Glass over the upper half, its lower edge straight through the middle."""
    return ("<defs><linearGradient id='halfGloss' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#ffffff' stop-opacity='0.22'/>"
            "<stop offset='1' stop-color='#ffffff' stop-opacity='0.10'/></linearGradient></defs>"
            f"<path d='M{C - 166},{C} A166,166 0 0 1 {C + 166},{C} Z' fill='url(#halfGloss)'/>")


def round_dial(name, *, bezel="flat", sweep=None, face="plain", gloss_on=False, needle_style="slim",
               labels=7, label_radius=118, label_size=24, label_italic=True, majors=13, value_y=240, value_size=64,
               minor_ticks=True, inner_disc=True, tick_outer=162, major_length=22, minor_length=10,
               minor_width=1.6, minor_opacity=None, needle_base=84, needle_tip=None, needle_inverted=False, unit_caps=False, second_readout=False, unit_gap=0.62):
    defs, body = plate(C, C, 168)
    drawings = {}
    components = []

    if bezel == "metal":
        d, b = metal_bezel(C, C, 196, 170)
        defs += d
        body = f"<circle cx='{C}' cy='{C}' r='196' fill='#202020'/>" + body + b
    elif bezel == "shade":
        # a black ring round the face, and outside it a dark band, darker at the top
        defs += ("<linearGradient id='shade' x1='0' y1='0' x2='0' y2='1'>"
                 "<stop offset='0' stop-color='#000000' stop-opacity='0.5'/>"
                 "<stop offset='1' stop-color='#000000' stop-opacity='0.08'/></linearGradient>")
        body += (f"<circle cx='{C}' cy='{C}' r='172.5' fill='none' stroke='#000000' stroke-width='9'/>"
                 f"<path d='{ring_path(C, C, 186.5, 177, 0, 359.99)}' fill='url(#shade)'/>")
    elif bezel == "thin metal":
        d, b = thin_metal_bezel(C, C, 196, 168)
        defs += d
        body += b
    elif bezel == "flat":
        body += f"<circle cx='{C}' cy='{C}' r='168' fill='none' {theme('accent2', 'stroke')} stroke-width='3'/>"
    elif bezel == "rim":
        # a thin brushed silver ring just outside the face
        d, b = metal_bezel(C, C, 172.5, 168, gid="rim")
        defs += d
        # partly see-through under the face: with the theme's background about 80 % opaque in all
        body = f"<circle cx='{C}' cy='{C}' r='172.5' fill='#141414' fill-opacity='0.55'/>" + body + b
    elif bezel == "ring":
        body = (f"<circle cx='{C}' cy='{C}' r='182' fill='none' {theme('accent2', 'stroke')} stroke-width='2'/>"
                + body)

    if face == "sport":
        defs += ("<radialGradient id='sport' cx='0.5' cy='0.85' r='0.75'>"
                 "<stop offset='0' stop-color='@accent' stop-opacity='0.75'/>"
                 "<stop offset='0.55' stop-color='@accent' stop-opacity='0.25'/>"
                 "<stop offset='1' stop-color='@accent' stop-opacity='0'/></radialGradient>")
        body += f"<circle cx='{C}' cy='{C}' r='166' fill='url(#sport)'/>"

    if inner_disc:
        # an inner disc behind the readout
        body += (f"<circle cx='{C}' cy='{C}' r='80' fill='#000000' fill-opacity='0.3'/>"
                 f"<circle cx='{C}' cy='{C}' r='80' fill='none' stroke='#ffffff' stroke-opacity='0.08' stroke-width='2'/>")
    drawings["face.svg"] = svg(400, 400, body, defs)
    components.append(image("face.svg", (0, 0, 400, 400)))

    # what has been reached so far, swept from the start of the scale up to the needle
    if sweep in ("silver", "silver+accent"):
        band = ("<defs><linearGradient id='silver' x1='0' y1='0' x2='1' y2='1'>"
                "<stop offset='0' stop-color='#ffffff' stop-opacity='0.6'/>"
                "<stop offset='0.6' stop-color='#bdbdbd' stop-opacity='0.5'/>"
                "<stop offset='1' stop-color='#8c8c8c' stop-opacity='0.45'/></linearGradient></defs>"
                f"<path d='{ring_path(C, C, max(162, tick_outer - 1), 84, *SWEEP)}' fill='url(#silver)'/>")
        drawings["sweep.svg"] = svg(400, 400, band)
        components.append(image("sweep.svg", (0, 0, 400, 400), manipulations=[radial_clip(*SWEEP, (C, C))]))
    if sweep in ("accent", "silver+accent"):
        track = f"<path d='{ring_path(C, C, 140, 106, *SWEEP)}' fill='#ffffff' fill-opacity='0.06'/>"
        drawings["track.svg"] = svg(400, 400, track)
        components.append(image("track.svg", (0, 0, 400, 400)))
        drawings["band.svg"] = svg(400, 400, f"<path d='{ring_path(C, C, 140, 106, *SWEEP)}' {theme('accent')}/>")
        components.append(image("band.svg", (0, 0, 400, 400), manipulations=[radial_clip(*SWEEP, (C, C))]))

    minors = (majors - 1) * 5 + 1
    scale = ticks(C, C, *SWEEP, majors, tick_outer, major_length, 4)
    if minor_ticks:
        scale += ticks(C, C, *SWEEP, minors, tick_outer, minor_length, minor_width, skip_every=5,
                       opacity=minor_opacity)
    drawings["scale.svg"] = svg(400, 400, scale)
    components.append(image("scale.svg", (0, 0, 400, 400)))
    components += markings(C, C, label_radius, *SWEEP, labels, label_size, italic=label_italic)

    if gloss_on == "half":
        drawings["glass.svg"] = svg(400, 400, half_gloss())
    elif gloss_on:
        d, b = gloss(C, C, 166)
        drawings["glass.svg"] = svg(400, 400, b, d)

    if needle_style == "outer":
        drawn = outer_needle(tip=needle_tip or max(164, tick_outer - 2), base=needle_base, inverted=needle_inverted)
    elif needle_style == "pointer":
        drawn = pointer(tip=needle_tip or 168, base=needle_base)
    elif needle_style == "glow":
        drawn = glow_needle()
    elif needle_style == "taper":
        drawn = taper_needle()
    elif needle_style == "slim":
        drawn = needle(C, C, 160, 26, 7, cap=16)
    elif needle_style == "bold":
        drawn = needle(C, C, 150, 34, 14, cap=24)
    else:   # "light": a bright needle for a colored face
        drawn = needle(C, C, 160, 22, 6, color="accent2", cap=14)
    drawings["needle.svg"] = svg(400, 400, drawn)
    if unit_caps:
        components.append(text("value", (C, C), value_size, bold=True, italic=True, precision=0))
        components.append(text("unit", (C, 336), 26, bold=True, upperCase=True))
    else:
        components.append(text("value", (C, value_y), value_size, bold=True, italic=True, precision=0))
        components.append(text("unit", (C, value_y + value_size * unit_gap), 24, "accent2", italic=True))
    if second_readout:
        # the same value more precisely, small, under the unit
        components.append(text("valueAndUnit", (C, value_y + value_size * 1.05), 20, italic=True, precision=1))
    components.append(image("needle.svg", (0, 0, 400, 400), manipulations=[rotate(*SWEEP, (C, C))]))
    if gloss_on:
        components.append(image("glass.svg", (0, 0, 400, 400)))
    write(name, (400, 400), components, drawings, ROUND_TYPES)


def segmented_dial(name):
    """A 200 x 200 dial: a ring of light segments, four numbers round it, a short needle."""
    c = 100
    defs, body = plate(c, c, 98)
    # light and dark in about equal parts
    segments = []
    count = 20
    for i in range(count):
        start = i * 360 / count - 360 / count * 0.26
        segments.append(f"<path d='{ring_path(c, c, 98, 88, start, start + 360 / count * 0.52)}' "
                        "fill='#d8d8d8' fill-opacity='0.85'/>")
    body += (f"<circle cx='{c}' cy='{c}' r='93' fill='none' stroke='#000000' stroke-opacity='0.35' stroke-width='10'/>"
             + "".join(segments)
             + f"<circle cx='{c}' cy='{c}' r='52' fill='#ffffff' fill-opacity='0.03'/>")
    drawings = {"face.svg": svg(200, 200, body, defs)}
    # a taper with a rounded foot, reaching two thirds of the way out
    drawings["needle.svg"] = svg(200, 200, f"<path d='M{c - 5.5},{c} L{c - 1},{c - 66} L{c + 1},{c - 66} "
                                           f"L{c + 5.5},{c} A5.5,5.5 0 0 1 {c - 5.5},{c} Z' {theme('accent')}/>")
    components = [image("face.svg", (0, 0, 200, 200))]
    # bottom, left, top, right: the needle turns from the first to the last
    components += [text("intervalMarking", at, 12, align=align, precision=0)
                   for at, align in (((100, 182), "center"), ((16, 100), "left"), ((100, 18), "center"),
                                     ((184, 100), "right"))]
    components += [text("value", (c, 130), 45, italic=True, precision=0),
                   text("unit", (c, 160), 22, italic=True),
                   image("needle.svg", (0, 0, 200, 200), manipulations=[rotate(-180, 90, (c, c))])]
    write(name, (200, 200), components, drawings, ["cadence", "heartRate", "speed", "power"])


def knob(cx, cy, r):
    """A round knob lit from the top left, its edge in shadow."""
    return (f"<defs><radialGradient id='knob' cx='0.35' cy='0.3' r='0.75'>"
            "<stop offset='0' stop-color='#6a6a6a'/><stop offset='0.55' stop-color='#2a2a2a'/>"
            "<stop offset='1' stop-color='#111111'/></radialGradient></defs>"
            f"<circle cx='{cx}' cy='{cy}' r='{fmt(r + 2)}' fill='#000000' fill-opacity='0.35'/>"
            f"<circle cx='{cx}' cy='{cy}' r='{fmt(r)}' fill='url(#knob)'/>"
            f"<circle cx='{cx}' cy='{cy}' r='{fmt(r - 0.6)}' fill='none' stroke='#000000' stroke-width='1.2'/>")


def small_metal_dial(name):
    """A 200 x 200 dial: a thin silver rim with a shade outside it, a see-through face, a strip of a
    needle on a big knob, the unit above it and the value below."""
    c = 100
    defs, body = plate(c, c, 86, opacity=0.4)
    d, b = thin_metal_bezel(c, c, 98, 86)
    defs += d
    body += b
    drawings = {"face.svg": svg(200, 200, body, defs)}
    # thin ticks a little longer than the main ones, both up to the silver
    scale = (ticks(c, c, *SWEEP, 9, 85, 7, 2.6)
             + ticks(c, c, *SWEEP, 33, 85, 10, 1, skip_every=4, opacity=0.5))
    drawings["scale.svg"] = svg(200, 200, scale)
    strip = f"<path d='M{c - 2.2},{c + 10} L{c - 2.2},{c - 80} L{c + 2.2},{c - 80} L{c + 2.2},{c + 10} Z' {theme('accent')}/>"
    drawings["needle.svg"] = svg(200, 200, strip)
    # its own drawing, so the light on it stays where it is while the needle turns
    drawings["knob.svg"] = svg(200, 200, knob(c, c, 24))
    components = [image("face.svg", (0, 0, 200, 200)), image("scale.svg", (0, 0, 200, 200))]
    components += markings(c, c, 62, *SWEEP, 5, 13)
    components += [text("unit", (c, 56), 15, "accent2", italic=True),
                   text("value", (c, 150), 40, bold=True, italic=True, precision=0),
                   image("needle.svg", (0, 0, 200, 200), manipulations=[rotate(*SWEEP, (c, c))]),
                   image("knob.svg", (0, 0, 200, 200))]
    write(name, (200, 200), components, drawings, ROUND_TYPES)


def open_arc(name):
    """A thick three-quarter arc from 6 o'clock round to 3, the value in the open corner."""
    start, end = -180, 90
    # only the indicator, no track behind it
    bar = f"<path d='{ring_path(C, C, 176, 134, start, end)}' {theme('accent')}/>"
    drawings = {"fill.svg": svg(400, 400, bar)}
    components = [image("fill.svg", (0, 0, 400, 400), manipulations=[radial_clip(start, end, (C, C))]),
                  text("value", (300, 316), 84, bold=True, italic=True, precision=0),
                  text("unit", (300, 368), 28, "accent2", italic=True)]
    write(name, (400, 400), components, drawings, ROUND_TYPES)


def compass(name):
    """A rose that turns with the heading under a fixed mark at the top."""
    # mostly see-through: a compass sits over the picture for the whole video
    defs, body = plate(C, C, 190, gid="plate", opacity=0.3)
    body += f"<circle cx='{C}' cy='{C}' r='190' fill='none' {theme('accent2', 'stroke')} stroke-width='2'/>"
    drawings = {"face.svg": svg(400, 400, body, defs)}
    rose = ticks(C, C, 0, 360, 73, 184, 10, 1.6, "foreground") + ticks(C, C, 0, 360, 13, 184, 20, 3.5)
    letters = [("N", 0, "accent", 40), ("E", 90, "foreground", 34), ("S", 180, "foreground", 34),
               ("W", 270, "foreground", 34), ("NE", 45, "foreground", 22), ("SE", 135, "foreground", 22),
               ("SW", 225, "foreground", 22), ("NW", 315, "foreground", 22)]
    for label, angle, color, size in letters:
        x, y = polar(C, C, 138, angle)
        rose += (f"<text x='{fmt(x)}' y='{fmt(y + size * 0.36)}' font-family='{FONT}' font-size='{size}' "
                 f"font-weight='bold' text-anchor='middle' transform='rotate({angle} {fmt(x)} {fmt(y)})' "
                 f"{theme(color)}>{label}</text>")
    drawings["rose.svg"] = svg(400, 400, rose)
    mark = f"<path d='M{C},34 L{C - 12},8 L{C + 12},8 Z' {theme('accent')}/>"
    drawings["mark.svg"] = svg(400, 400, mark)
    components = [image("face.svg", (0, 0, 400, 400)),
                  image("rose.svg", (0, 0, 400, 400), manipulations=[
                      rotate(0, -360, (C, C), minValue=0, maxValue=360, wrap=True)]),
                  image("mark.svg", (0, 0, 400, 400)),
                  text("valueAndUnit", (C, C), 64, bold=True, precision=0)]
    write(name, (400, 400), components, drawings, ["heading"])


def wind(name):
    """Where the wind blows from as the rider meets it: an arrow on the rim blowing at the rider
    in the middle, who looks up the gauge. The speed of the wind underneath."""
    defs, body = plate(C, C, 190, gid="plate", opacity=0.3)
    body += f"<circle cx='{C}' cy='{C}' r='190' fill='none' {theme('accent2', 'stroke')} stroke-width='2'/>"
    body += ticks(C, C, 0, 360, 13, 184, 14, 2.5, "foreground")
    # the rider: a dart pointing the way of the ride
    body += f"<path d='M{C},{C - 62} L{C + 26},{C - 6} L{C},{C - 20} L{C - 26},{C - 6} Z' {theme('foreground')}/>"
    drawings = {"face.svg": svg(400, 400, body, defs)}
    # drawn at the top, blowing down at the middle
    arrow = (f"<path d='M{C},112 L{C - 30},60 L{C - 10},66 L{C - 10},22 L{C + 10},22 L{C + 10},66 L{C + 30},60 Z' "
             f"{theme('accent')}/>")
    drawings["arrow.svg"] = svg(400, 400, arrow)
    components = [image("face.svg", (0, 0, 400, 400)),
                  dict(image("arrow.svg", (0, 0, 400, 400), manipulations=[
                      rotate(0, 360, (C, C), minValue=0, maxValue=360, wrap=True)]), channel="windRelative"),
                  # what the number is, for whoever does not know the gauge
                  text("label", (C, C + 24), 22, "accent2"),
                  text("value", (C, C + 74), 64, bold=True, precision=0),
                  text("unit", (C, C + 122), 26)]
    write(name, (400, 400), components, drawings, ["windSpeed"])


HEART = ("M200,330 C150,290 70,235 70,160 C70,110 105,78 148,78 C172,78 190,92 200,110 "
         "C210,92 228,78 252,78 C295,78 330,110 330,160 C330,235 250,290 200,330 Z")


def heart(name):
    body = (f"<path d='{HEART}' {theme('background')}/>"
            f"<path d='{HEART}' fill='none' {theme('accent', 'stroke')} stroke-width='9' stroke-linejoin='round'/>")
    drawings = {"heart.svg": svg(400, 400, body)}
    components = [image("heart.svg", (0, 0, 400, 400)),
                  text("value", (200, 190), 84, bold=True, precision=0),
                  text("unit", (200, 250), 26, "accent2"),
                  text("label", (200, 372), 26, italic=True)]
    write(name, (400, 400), components, drawings, ["heartRate"])


TILE_ICON = (22, 23, 64, 64)       # where the icon sits on a tile
IX, IY = 54, 55                    # its middle


def stroke(color, width, opacity=None):
    """`opacity`: its own transparency instead of the theme color's."""
    alpha = f"@{color}-opacity" if opacity is None else fmt(opacity)
    return f"fill='none' stroke='@{color}' stroke-opacity='{alpha}' stroke-width='{fmt(width)}'"


def live_icon(kind):
    """The icon of a tile that shows the value itself: (drawings, components)."""
    full = (0, 0, 360, 110)
    if kind == "speed":
        # a small speedometer: an open dial and a needle that turns
        dial = (f"<path d='{ring_path(IX, IY, 30, 25, -135, 135)}' {theme('accent')}/>"
                + ticks(IX, IY, -135, 135, 7, 23, 5, 2.4, "accent"))
        needle_ = (f"<path d='M{IX - 2.4},{IY} L{IX - 0.8},{IY - 22} L{IX + 0.8},{IY - 22} L{IX + 2.4},{IY} Z' "
                   f"{theme('accent')}/><circle cx='{IX}' cy='{IY}' r='4.5' {theme('accent')}/>")
        return ({"icon.svg": svg(360, 110, dial), "needle.svg": svg(360, 110, needle_)},
                [image("icon.svg", full), image("needle.svg", full, manipulations=[rotate(-135, 135, (IX, IY))])])
    if kind == "elevation":
        # a mountain that fills up as the road climbs
        mountain = f"M{IX - 30},{IY + 26} L{IX - 8},{IY - 22} L{IX + 3},{IY - 4} L{IX + 12},{IY - 16} L{IX + 30},{IY + 26} Z"
        outline = f"<path d='{mountain}' {stroke('accent', 3)} stroke-linejoin='round'/>"
        fill = f"<path d='{mountain}' {theme('accent')}/>"
        clip = {"type": "heightClip", "minY": IY + 26, "maxY": IY - 22}
        return ({"icon.svg": svg(360, 110, outline), "fill.svg": svg(360, 110, fill)},
                [image("icon.svg", full), image("fill.svg", full, manipulations=[clip])])
    if kind == "heading":
        # one big arrowhead with a notch at its back, pointing the way
        ring = f"<circle cx='{IX}' cy='{IY}' r='29' {stroke('accent', 3)}/>"
        needle_ = (f"<path d='M{IX},{IY - 23} L{IX + 15},{IY + 17} L{IX},{IY + 8} L{IX - 15},{IY + 17} Z' "
                   f"{theme('accent')} stroke-linejoin='round'/>")
        turn = rotate(0, 360, (IX, IY), minValue=0, maxValue=360, wrap=True)
        return ({"icon.svg": svg(360, 110, ring), "needle.svg": svg(360, 110, needle_)},
                [image("icon.svg", full), image("needle.svg", full, manipulations=[turn])])
    if kind == "grade":
        # a slope that fills from the left as it gets steeper
        slope = f"M{IX - 30},{IY + 22} L{IX + 30},{IY + 22} L{IX + 30},{IY - 22} Z"
        outline = f"<path d='{slope}' {stroke('accent', 3)} stroke-linejoin='round'/>"
        fill = f"<path d='{slope}' {theme('accent')}/>"
        clip = {"type": "widthClip", "minX": IX - 30, "maxX": IX + 30}
        return ({"icon.svg": svg(360, 110, outline), "fill.svg": svg(360, 110, fill)},
                [image("icon.svg", full), image("fill.svg", full, manipulations=[clip])])
    if kind == "arc":
        # an arc that fills round: cadence, engine speed, power
        track = f"<path d='{ring_path(IX, IY, 30, 22, -135, 135)}' fill='@accent' fill-opacity='0.25'/>"
        fill = (f"<path d='{ring_path(IX, IY, 30, 22, -135, 135)}' {theme('accent')}/>")
        dot = f"<circle cx='{IX}' cy='{IY}' r='5' {theme('accent')}/>"
        return ({"icon.svg": svg(360, 110, track + dot), "fill.svg": svg(360, 110, fill)},
                [image("icon.svg", full), image("fill.svg", full, manipulations=[radial_clip(-135, 135, (IX, IY))])])
    raise ValueError(kind)


def tile(name, kind=None, types=None):
    """Icon, label and value on a plate with an accent edge. Without `kind` the icon is a picture of
    whatever channel the tile shows; with it, the icon moves with the value."""
    # mostly see-through, so a row of tiles hides little of the video
    body = (f"<rect x='0' y='0' width='360' height='110' rx='6' fill='@background' fill-opacity='0.35'/>"
            f"<rect x='0' y='0' width='5' height='110' {theme('accent')}/>")
    drawings = {"plate.svg": svg(360, 110, body)}
    components = [image("plate.svg", (0, 0, 360, 110))]
    if kind:
        icon_drawings, icon_components = live_icon(kind)
        drawings.update(icon_drawings)
        components += icon_components
    else:
        components.append({"type": "image", "channelIcon": True, "color": "accent", "frame": list(TILE_ICON)})
    components += [text("label", (104, 34), 22, "accent2", align="left", upperCase=True),
                   text("valueAndUnit", (104, 76), 42, align="left", bold=True, upperCase=True, precision=0)]
    write(name, (360, 110), components, drawings, types or
          ["speed", "heartRate", "elevation", "cadence", "power", "temperature", "distance", "heading", "grade"])


# --- batch 2: rides, graphs, maps ------------------------------------------

def group(components, manipulations=None):
    g = {"type": "group", "components": components}
    if manipulations:
        g["manipulations"] = manipulations
    return g


def translate(min_x=0, max_x=0, min_y=0, max_y=0, **extra):
    m = {"type": "translate", "minX": min_x, "maxX": max_x, "minY": min_y, "maxY": max_y}
    m.update(extra)
    return m


class Rider:
    """A road cyclist seen from the side, riding to the right, in parts that can move: the wheels
    turn and the legs pedal. (x, y) is where the back wheel touches the ground, k the size
    (1 = wheels 36 across). Drawn back to front: wheels, far leg, bike, near leg, body."""

    WHEEL = 18
    REAR, FRONT = (0, -18), (56, -18)
    BB = (24, -14)           # bottom bracket
    CRANK = 8
    SEAT = (16, -48)         # top of the seat tube
    HIP = (15, -55)
    THIGH, SHIN = 28, 27
    SHOULDER = (48, -70)
    HEAD_TOP, HEAD_BOTTOM = (52, -47), (54, -38)

    def __init__(self, x, y, k=1.0, color="foreground"):
        self.x, self.y, self.k, self.color = x, y, k, color

    def p(self, point):
        return f"{fmt(self.x + point[0] * self.k)},{fmt(self.y + point[1] * self.k)}"

    def at(self, point):
        return self.x + point[0] * self.k, self.y + point[1] * self.k

    def paint(self, width, opacity=None):
        return (stroke(self.color, width * self.k, opacity)
                + " stroke-linecap='round' stroke-linejoin='round'")

    def hub(self, front):
        return self.at(self.FRONT if front else self.REAR)

    def sectors(self, front, angle=0.0):
        """The inside of a wheel: four faint sectors that turn with it."""
        cx, cy = self.hub(front)
        r = (self.WHEEL - 2.5) * self.k
        out = f"<circle cx='{fmt(cx)}' cy='{fmt(cy)}' r='{fmt(r)}' fill='@{self.color}' fill-opacity='0.1'/>"
        for i in range(2):
            a = angle + i * 180
            out += f"<path d='{ring_path(cx, cy, r, 0.01, a, a + 90)}' fill='@{self.color}' fill-opacity='0.22'/>"
        return out + f"<circle cx='{fmt(cx)}' cy='{fmt(cy)}' r='{fmt(2.5 * self.k)}' {theme(self.color)}/>"

    def leg(self, angle, opacity=None):
        """A leg with its foot on the pedal at `angle` (clockwise from 12 o'clock); the knee forward."""
        bx, by = self.BB
        a = math.radians(angle)
        foot = (bx + self.CRANK * math.sin(a), by - self.CRANK * math.cos(a))
        hx, hy = self.HIP
        dx, dy = foot[0] - hx, foot[1] - hy
        d = min(math.hypot(dx, dy), self.THIGH + self.SHIN - 0.01)
        bend = math.acos((self.THIGH ** 2 + d ** 2 - self.SHIN ** 2) / (2 * self.THIGH * d))
        base = math.atan2(dy, dx)
        knees = [(hx + self.THIGH * math.cos(base + s * bend), hy + self.THIGH * math.sin(base + s * bend)) for s in (1, -1)]
        knee = max(knees, key=lambda q: q[0])
        toe = (foot[0] + 7, foot[1] + 1)
        crank = f"<path d='M{self.p(self.BB)} L{self.p(foot)}' {self.paint(2.5, opacity)}/>"
        # a strong thigh, a slimmer shin and the shoe
        return (crank + f"<path d='M{self.p(self.HIP)} L{self.p(knee)}' {self.paint(11, opacity)}/>"
                + f"<path d='M{self.p(knee)} L{self.p(foot)} L{self.p(toe)}' {self.paint(7, opacity)}/>")

    def bike(self):
        out = ""
        for front in (False, True):
            cx, cy = self.hub(front)
            out += f"<circle cx='{fmt(cx)}' cy='{fmt(cy)}' r='{fmt((self.WHEEL - 1.5) * self.k)}' {self.paint(4.5)}/>"
        # thin stays, a thick down tube and seat tube
        top = (17, -44)
        out += (f"<path d='M{self.p(self.REAR)} L{self.p(self.BB)} M{self.p(self.REAR)} L{self.p(top)}' {self.paint(2.2)}/>"
                f"<path d='M{self.p(self.BB)} L{self.p(self.SEAT)} M{self.p(self.BB)} L{self.p(self.HEAD_BOTTOM)}' {self.paint(4.5)}/>"
                f"<path d='M{self.p(top)} L{self.p(self.HEAD_TOP)} M{self.p(self.HEAD_TOP)} L{self.p(self.HEAD_BOTTOM)}' {self.paint(3.5)}/>"
                f"<path d='M{self.p(self.HEAD_BOTTOM)} L{self.p(self.FRONT)}' {self.paint(3)}/>"
                # a long stem and drop bars
                f"<path d='M{self.p(self.HEAD_TOP)} L{self.p((63, -50))} Q{self.p((71, -49))} {self.p((68, -40))} "
                f"L{self.p((63, -39))}' {self.paint(3)}/>"
                # the saddle and the chainring
                f"<path d='M{self.p((9, -50))} L{self.p((22, -50))}' {self.paint(4)}/>"
                f"<circle cx='{fmt(self.at(self.BB)[0])}' cy='{fmt(self.at(self.BB)[1])}' r='{fmt(6.5 * self.k)}' {theme(self.color)}/>")
        return out

    def body(self):
        """Back bent low and rounded over the bars, arms to the hoods, a head in a helmet."""
        hx, hy = self.at((57, -75))
        r = 7 * self.k
        # an aero helmet, its tail pointing back
        helmet = (f"M{self.p((42, -81))} Q{self.p((51, -92))} {self.p((62, -87))} Q{self.p((68, -83))} {self.p((65, -77))} "
                  f"L{self.p((52, -76))} Z")
        sx, sy = self.at(self.HIP)
        return (f"<circle cx='{fmt(sx)}' cy='{fmt(sy)}' r='{fmt(7 * self.k)}' {theme(self.color)}/>"
                f"<path d='M{self.p(self.HIP)} Q{self.p((28, -80))} {self.p(self.SHOULDER)}' {self.paint(13)}/>"
                f"<path d='M{self.p(self.SHOULDER)} L{self.p((54, -57))} L{self.p((63, -50))}' {self.paint(5.5)}/>"
                f"<circle cx='{fmt(hx)}' cy='{fmt(hy)}' r='{fmt(r)}' {theme(self.color)}/>"
                f"<path d='{helmet}' {theme(self.color)}/>")

    def still(self, angle=60):
        """All of it in one picture, the pedals at `angle`."""
        return (self.sectors(False) + self.sectors(True) + self.leg(angle + 180, 0.85) + self.bike()
                + self.leg(angle) + self.body())


class RiderWoman(Rider):
    """The same rider as a woman: a slimmer, slightly more upright back, the belly side drawn in
    to the waist and a gentle curve of the chest, slimmer arms, a rounded road helmet with a
    ponytail from under it. Legs and bike as the rider's, so the two pedal alike."""

    SHOULDER = (47, -71)

    CHEST = (0.55, 1.0, 2.6)    # along the torso from, to (0 hip, 1 shoulder), how far out
    WAIST = (0.08, 0.6, 1.8)    # where the belly side is drawn in, and how much

    def chest(self):
        """A long, gentle curve of the chest along the torso's underside: the torso's lower edge
        pushed out a little, most in the middle of the stretch, back to the edge at its ends."""
        start, end, out = self.CHEST
        (x0, y0), (cx, cy), (x1, y1) = self.HIP, (29, -78), self.SHOULDER
        half = 5.5        # half the torso's width (its stroke is 11)
        outer, inner = [], []
        steps = 14
        for i in range(steps + 1):
            t = start + (end - start) * i / steps
            px = (1 - t) ** 2 * x0 + 2 * t * (1 - t) * cx + t * t * x1
            py = (1 - t) ** 2 * y0 + 2 * t * (1 - t) * cy + t * t * y1
            dx = 2 * (1 - t) * (cx - x0) + 2 * t * (x1 - cx)
            dy = 2 * (1 - t) * (cy - y0) + 2 * t * (y1 - cy)
            length = math.hypot(dx, dy)
            # the normal towards the underside (down, away from the back)
            nx, ny = -dy / length, dx / length
            if ny < 0:
                nx, ny = -nx, -ny
            bulge = out * math.sin(math.pi * i / steps)
            outer.append((px + nx * (half + bulge), py + ny * (half + bulge)))
            inner.append((px + nx * (half - 2.0), py + ny * (half - 2.0)))
        points = outer + inner[::-1]
        d = "M" + " L".join(self.p(q) for q in points) + " Z"
        return f"<path d='{d}' {theme(self.color)}/>"

    def torso(self):
        """The torso from the hip to the shoulder: the back's line as the rider's, the belly side
        drawn in towards the waist, so the figure is gentler; rounded at the shoulder."""
        start, end, dip = self.WAIST
        (x0, y0), (cx, cy), (x1, y1) = self.HIP, (29, -78), self.SHOULDER
        half = 5.5
        back, belly = [], []
        steps = 24
        for i in range(steps + 1):
            t = i / steps
            px = (1 - t) ** 2 * x0 + 2 * t * (1 - t) * cx + t * t * x1
            py = (1 - t) ** 2 * y0 + 2 * t * (1 - t) * cy + t * t * y1
            dx = 2 * (1 - t) * (cx - x0) + 2 * t * (x1 - cx)
            dy = 2 * (1 - t) * (cy - y0) + 2 * t * (y1 - cy)
            length = math.hypot(dx, dy)
            nx, ny = -dy / length, dx / length
            if ny < 0:
                nx, ny = -nx, -ny
            inside = dip * math.sin(math.pi * (t - start) / (end - start)) if start <= t <= end else 0.0
            back.append((px - nx * half, py - ny * half))
            belly.append((px + nx * (half - inside), py + ny * (half - inside)))
        d = "M" + " L".join(self.p(q) for q in back + belly[::-1]) + " Z"
        sx, sy = self.at(self.SHOULDER)
        return (f"<path d='{d}' {theme(self.color)}/>"
                f"<circle cx='{fmt(sx)}' cy='{fmt(sy)}' r='{fmt(half * self.k)}' {theme(self.color)}/>")

    def body(self):
        hx, hy = self.at((56, -76))
        r = 6.5 * self.k
        # a rounded helmet over the head, vents suggested by its edge
        helmet = (f"M{self.p((47, -79))} Q{self.p((51, -89))} {self.p((60, -87))} Q{self.p((66, -84))} {self.p((64, -78))} "
                  f"L{self.p((50, -77))} Z")
        # the ponytail: out from under the helmet's back, full at the tie and tapering as it falls
        # over the nape; outlined in the background so it shows against the back
        ponytail = (f"M{self.p((50, -82))} Q{self.p((43, -85))} {self.p((38, -80))} Q{self.p((34, -76))} {self.p((34, -70))} "
                    f"Q{self.p((38, -74))} {self.p((42, -76))} Q{self.p((46, -77.5))} {self.p((50, -77))} Z")
        sx, sy = self.at(self.HIP)
        chest = self.chest()
        return (f"<circle cx='{fmt(sx)}' cy='{fmt(sy)}' r='{fmt(7 * self.k)}' {theme(self.color)}/>"
                + self.torso() + chest +
                f"<path d='M{self.p(self.SHOULDER)} L{self.p((54, -57))} L{self.p((63, -50))}' {self.paint(4.5)}/>"
                f"<path d='{ponytail}' {theme(self.color)} stroke='@background' stroke-width='{fmt(1.6 * self.k)}' "
                f"stroke-linejoin='round'/>"
                f"<circle cx='{fmt(hx)}' cy='{fmt(hy)}' r='{fmt(r)}' {theme(self.color)}/>"
                f"<path d='{helmet}' {theme(self.color)}/>")


def strip_of(box, steps, draw):
    """`steps` pictures of what `draw(i)` draws inside `box` (x, y, w, h), side by side: an
    animation strip, (svg, image frame, frame rect)."""
    x, y, w, h = box
    pictures = "".join(f"<g transform='translate({fmt(i * w - x)},{fmt(-y)})'>{draw(i)}</g>" for i in range(steps))
    return svg(w * steps, h, pictures), (x, y, w * steps, h), [x, y, w, h]


def strip_component(file, frame, frame_rect, steps, max_fps, top=None, channel=None):
    m = {"type": "animationStrip", "frames": steps, "minFps": 0, "maxFps": max_fps, "frameRect": frame_rect}
    if top is not None:
        m.update(minValue=0, maxValue=top)
    c = image(file, frame, manipulations=[m])
    if channel:
        c["channel"] = channel
    return c


WHEEL_STEPS = 12     # pictures of a wheel over a quarter turn, where its sectors repeat
LEG_STEPS = 24       # pictures of the legs over a whole turn of the cranks
TOP_CADENCE = 200


def moving_rider(rider, name, size=(400, 400)):
    """Drawings and components of a rider whose wheels turn with the speed and whose legs turn
    with the cadence (at the real rate), on a gauge of `size`."""
    drawings = {}
    components = []
    k = rider.k
    for front in (False, True):
        cx, cy = rider.hub(front)
        r = rider.WHEEL * k
        box = (math.floor(cx - r), math.floor(cy - r), math.ceil(2 * r) + 1, math.ceil(2 * r) + 1)
        file = f"{name}-wheel{'F' if front else 'R'}.svg"
        drawn, frame, rect = strip_of(box, WHEEL_STEPS, lambda i, f=front: rider.sectors(f, 90.0 * i / WHEEL_STEPS))
        drawings[file] = drawn
        # at the ride's top speed a turn and a half a second: clearly turning, never a blur
        components.append(strip_component(file, frame, rect, WHEEL_STEPS, 1.5 * 4 * WHEEL_STEPS, channel="speed"))
    # the legs: from above the hip down to the lowest pedal, toes included
    x0, y0 = rider.at((-4, -64))
    x1, y1 = rider.at((52, 0))
    box = (math.floor(x0), math.floor(y0), math.ceil(x1 - x0), math.ceil(y1 - y0))
    fps = TOP_CADENCE / 60 * LEG_STEPS
    for part, draw in (("far", lambda i: rider.leg(360.0 * i / LEG_STEPS + 180, 0.85)),
                       ("near", lambda i: rider.leg(360.0 * i / LEG_STEPS))):
        file = f"{name}-{part}.svg"
        drawn, frame, rect = strip_of(box, LEG_STEPS, draw)
        drawings[file] = drawn
        components.append(strip_component(file, frame, rect, LEG_STEPS, fps, TOP_CADENCE, "cadence"))
    w, h = size
    drawings[f"{name}-bike.svg"] = svg(w, h, rider.bike())
    drawings[f"{name}-body.svg"] = svg(w, h, rider.body())
    wheels, far, near = components[:2], components[2], components[3]
    return drawings, wheels + [far, image(f"{name}-bike.svg", (0, 0, w, h)), near,
                               image(f"{name}-body.svg", (0, 0, w, h))]


class Runner:
    """A runner seen from the side, running to the right. (x, y) is the ground under the hip,
    k the size (1 = about 100 tall). `stride(phase)` draws the whole figure at a moment of a
    stride of two steps, 0..1: the near leg in front at 0."""

    HIP = (0, -52)
    THIGH, SHIN = 25, 25
    SHOULDER = (7, -83)
    UPPER_ARM, FOREARM = 16, 14

    def __init__(self, x, y, k=1.0, color="foreground"):
        self.x, self.y, self.k, self.color = x, y, k, color

    def p(self, point, lift=0.0):
        return f"{fmt(self.x + point[0] * self.k)},{fmt(self.y + (point[1] - lift) * self.k)}"

    def paint(self, width, opacity=None):
        return (stroke(self.color, width * self.k, opacity)
                + " stroke-linecap='round' stroke-linejoin='round'")

    @staticmethod
    def limb(start, length, angle):
        """From `start`, `length` long, `angle` degrees from straight down, forwards positive."""
        a = math.radians(angle)
        return start[0] + length * math.sin(a), start[1] + length * math.cos(a)

    def leg(self, phase, lift, opacity=None):
        turn = 2 * math.pi * phase
        thigh = 32 * math.sin(turn)
        # the knee folds as the leg swings forward, and is near straight on the ground
        fold = 12 + 78 * max(0.0, math.cos(turn)) ** 1.5
        knee = self.limb(self.HIP, self.THIGH, thigh)
        foot = self.limb(knee, self.SHIN, thigh - fold)
        toe = (foot[0] + 7, foot[1] + 1)
        return (f"<path d='M{self.p(self.HIP, lift)} L{self.p(knee, lift)}' {self.paint(10, opacity)}/>"
                f"<path d='M{self.p(knee, lift)} L{self.p(foot, lift)} L{self.p(toe, lift)}' {self.paint(7, opacity)}/>")

    def arm(self, phase, lift, opacity=None):
        swing = -28 * math.sin(2 * math.pi * phase)
        elbow = self.limb(self.SHOULDER, self.UPPER_ARM, swing)
        hand = self.limb(elbow, self.FOREARM, swing + 95)
        return f"<path d='M{self.p(self.SHOULDER, lift)} L{self.p(elbow, lift)} L{self.p(hand, lift)}' {self.paint(5.5, opacity)}/>"

    def stride(self, phase):
        # up off the ground between the steps, twice a stride
        lift = 2.5 * abs(math.sin(2 * math.pi * phase))
        hx, hy = self.HIP
        head = (11, -95)
        return (self.leg(phase + 0.5, lift, 0.8) + self.arm(phase + 0.5, lift, 0.8)
                + f"<path d='M{self.p(self.HIP, lift)} L{self.p(self.SHOULDER, lift)}' {self.paint(13)}/>"
                + f"<circle cx='{fmt(self.x + head[0] * self.k)}' cy='{fmt(self.y + (head[1] - lift) * self.k)}' "
                  f"r='{fmt(8 * self.k)}' {theme(self.color)}/>"
                + self.leg(phase, lift) + self.arm(phase, lift))

    def box(self):
        """What a stride reaches, (x, y, w, h): the foot 35 behind and 29 ahead, the head 106 up,
        and half the width of the limbs round that."""
        x0, y0 = self.x - 44 * self.k, self.y - 110 * self.k
        return (math.floor(x0), math.floor(y0), math.ceil(88 * self.k), math.ceil(116 * self.k))


class RunnerWoman(Runner):
    """The same runner as a woman: a slimmer torso with a gentle curve of the chest and the waist
    drawn in, slimmer arms, a ponytail from the back of the head that swings with the steps.
    The legs as the runner's, so the two run alike."""

    def arm(self, phase, lift, opacity=None):
        swing = -28 * math.sin(2 * math.pi * phase)
        elbow = self.limb(self.SHOULDER, self.UPPER_ARM, swing)
        hand = self.limb(elbow, self.FOREARM, swing + 95)
        return f"<path d='M{self.p(self.SHOULDER, lift)} L{self.p(elbow, lift)} L{self.p(hand, lift)}' {self.paint(4.6, opacity)}/>"

    def torso(self, lift):
        """From the hip to the shoulder: the back straight, the front drawn in at the waist and
        out at the chest, both gently."""
        (x0, y0), (x1, y1) = self.HIP, self.SHOULDER
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy)
        # across the torso, towards the front (forwards is +x)
        nx, ny = -dy / length, dx / length
        if nx < 0:
            nx, ny = -nx, -ny
        half = 5.6
        back, front = [], []
        steps = 20
        for i in range(steps + 1):
            t = i / steps
            px, py = x0 + dx * t, y0 + dy * t
            waist = 1.4 * math.sin(math.pi * min(1.0, t / 0.55)) if t < 0.55 else 0.0
            chest = 2.2 * math.sin(math.pi * (t - 0.55) / 0.4) if 0.55 <= t <= 0.95 else 0.0
            back.append((px - nx * half, py - ny * half))
            front.append((px + nx * (half - waist + chest), py + ny * (half - waist + chest)))
        d = "M" + " L".join(self.p(q, lift) for q in back + front[::-1]) + " Z"
        caps = "".join(f"<circle cx='{fmt(self.x + q[0] * self.k)}' cy='{fmt(self.y + (q[1] - lift) * self.k)}' "
                       f"r='{fmt(half * self.k)}' {theme(self.color)}/>" for q in (self.HIP, self.SHOULDER))
        return f"<path d='{d}' {theme(self.color)}/>" + caps

    def ponytail(self, phase, lift):
        """From the back of the head, out and down; it swings up and down with the steps."""
        swing = 3.0 * math.sin(4 * math.pi * phase)
        tip = (-9.5, -88 + swing)
        d = (f"M{self.p((5, -101), lift)} Q{self.p((-4, -103), lift)} {self.p((-8, -96 + swing * 0.5), lift)} "
             f"Q{self.p((-11, -92 + swing), lift)} {self.p(tip, lift)} "
             f"Q{self.p((-5, -91 + swing * 0.5), lift)} {self.p((-2, -95), lift)} Q{self.p((1, -97), lift)} {self.p((5, -96), lift)} Z")
        return (f"<path d='{d}' {theme(self.color)} stroke='@background' stroke-width='{fmt(1.4 * self.k)}' "
                f"stroke-linejoin='round'/>")

    def stride(self, phase):
        lift = 2.5 * abs(math.sin(2 * math.pi * phase))
        head = (11, -95)
        return (self.leg(phase + 0.5, lift, 0.8) + self.arm(phase + 0.5, lift, 0.8)
                + self.torso(lift) + self.ponytail(phase, lift)
                + f"<circle cx='{fmt(self.x + head[0] * self.k)}' cy='{fmt(self.y + (head[1] - lift) * self.k)}' "
                  f"r='{fmt(7.6 * self.k)}' {theme(self.color)}/>"
                + self.leg(phase, lift) + self.arm(phase, lift))


RUN_STEPS = 16       # pictures of a stride, two steps
TOP_STEPS = 240      # steps a minute at the strip's fastest


def running_figure(runner, name):
    """The runner as an animation strip whose strides follow the cadence at the real rate."""
    drawn, frame, rect = strip_of(runner.box(), RUN_STEPS, lambda i: runner.stride(i / RUN_STEPS))
    # a stride is two steps
    fps = TOP_STEPS / 120 * RUN_STEPS
    return {f"{name}.svg": drawn}, [strip_component(f"{name}.svg", frame, rect, RUN_STEPS, fps, TOP_STEPS, "cadence")]


def shoe_icon(gx, gy):
    """A small running shoe."""
    return (f"<path d='M{fmt(gx - 13)},{fmt(gy + 6)} L{fmt(gx - 12)},{fmt(gy - 7)} L{fmt(gx - 4)},{fmt(gy - 7)} "
            f"Q{fmt(gx - 2)},{fmt(gy - 1)} {fmt(gx + 6)},{fmt(gy)} Q{fmt(gx + 14)},{fmt(gy + 1)} {fmt(gx + 14)},{fmt(gy + 6)} Z' "
            f"{theme('foreground')}/>"
            f"<path d='M{fmt(gx - 13)},{fmt(gy + 8)} L{fmt(gx + 14)},{fmt(gy + 8)}' {stroke('foreground', 2.5)}/>")


def run_cluster(name, runner_kind=Runner):
    """The ride cluster for a run: the heading on a strip of compass at the top, elevation and
    grade, a runner who leans with the slope and strides with the cadence, the pace large, the
    heart rate under it, cadence and elevation as arcs on the sides, the distance at the bottom."""
    defs = ("<radialGradient id='well' cx='0.5' cy='0.4' r='0.6'>"
            "<stop offset='0' stop-color='#000000' stop-opacity='0.45'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0.7'/></radialGradient>")
    body = (f"<circle cx='{C}' cy='{C}' r='196' fill='@background' fill-opacity='0.55'/>"
            f"<circle cx='{C}' cy='{C}' r='196' fill='none' stroke='#000000' stroke-opacity='0.4' stroke-width='3'/>"
            f"<path d='{ring_path(C, C, 176, 146, -50, 50)}' fill='#000000' fill-opacity='0.35'/>"
            f"<path d='{ring_path(C, C, 176, 150, 205, 305)}' fill='#ffffff' fill-opacity='0.07'/>"
            f"<path d='{ring_path(C, C, 176, 150, 55, 155)}' fill='#ffffff' fill-opacity='0.07'/>"
            f"<path d='{ring_path(C, C, 192, 136, 160, 200)}' fill='#ffffff' fill-opacity='0.05'/>"
            f"<circle cx='{C}' cy='{C}' r='136' fill='url(#well)'/>"
            f"<circle cx='{C}' cy='{C}' r='136' fill='none' stroke='#ffffff' stroke-opacity='0.1' stroke-width='2'/>")
    # a shoe by the cadence arc, a mountain by the elevation arc
    icons = shoe_icon(*polar(C, C, 163, 214))
    mx, my = polar(C, C, 163, 146)
    icons += (f"<path d='M{fmt(mx - 12)},{fmt(my + 8)} L{fmt(mx - 3)},{fmt(my - 8)} L{fmt(mx + 2)},{fmt(my)} "
              f"L{fmt(mx + 6)},{fmt(my - 5)} L{fmt(mx + 13)},{fmt(my + 8)} Z' fill='#ffffff' "
              "stroke='#000000' stroke-opacity='0.55' stroke-width='1.5' stroke-linejoin='round'/>")
    drawings = {"face.svg": svg(400, 400, body, defs), "icons.svg": svg(400, 400, icons)}

    strip = ticks(C, C, 0, 360, 73, 174, 7, 1.4, "foreground", opacity=0.5)
    for label, angle in (("N", 0), ("NE", 45), ("E", 90), ("SE", 135), ("S", 180), ("SW", 225), ("W", 270), ("NW", 315)):
        x, y = polar(C, C, 157, angle)
        strip += (f"<text x='{fmt(x)}' y='{fmt(y + 6)}' font-family='{FONT}' font-size='18' font-weight='bold' "
                  f"text-anchor='middle' transform='rotate({angle} {fmt(x)} {fmt(y)})' "
                  f"{theme('accent' if label == 'N' else 'foreground')}>{label}</text>")
    drawings["strip.svg"] = svg(400, 400, strip)
    drawings["mark.svg"] = svg(400, 400, f"<path d='M{C},{C - 142} L{C - 8},{C - 132} L{C + 8},{C - 132} Z' {theme('accent')}/>")
    drawings["cadence.svg"] = svg(400, 400, f"<path d='{ring_path(C, C, 176, 150, 205, 305)}' {theme('accent')}/>")
    drawings["climb.svg"] = svg(400, 400, f"<path d='{ring_path(C, C, 176, 150, 55, 155)}' {theme('accent2')}/>")

    # the runner and the road under him lean with the grade
    drawings["road.svg"] = svg(400, 400, f"<path d='M{C - 70},{C + 32} L{C + 70},{C + 32}' {stroke('foreground', 3, 0.6)}/>")
    runner_drawings, runner_parts = running_figure(runner_kind(C - 4, C + 31, 0.62), "runner")
    drawings.update(runner_drawings)

    components = [image("face.svg", (0, 0, 400, 400)),
                  dict(image("strip.svg", (0, 0, 400, 400), manipulations=[
                      {"type": "staticRadialClip", "minAngle": -52, "maxAngle": 52, "pivot": [C, C]},
                      rotate(0, -360, (C, C), minValue=0, maxValue=360, wrap=True)]), channel="heading"),
                  image("mark.svg", (0, 0, 400, 400)),
                  text("valueAndUnit", (C, 15), 20, bold=True, precision=0, channel="heading"),
                  dict(image("cadence.svg", (0, 0, 400, 400), manipulations=[radial_clip(205, 305, (C, C))]),
                       channel="cadence"),
                  dict(image("climb.svg", (0, 0, 400, 400), manipulations=[radial_clip(155, 55, (C, C))]),
                       channel="elevation"),
                  image("icons.svg", (0, 0, 400, 400)),
                  text("valueAndUnit", (C, 92), 30, bold=True, upperCase=True, precision=0, channel="elevation"),
                  text("labelValueUnit", (C, 120), 18, "accent2", upperCase=True, precision=0, channel="grade"),
                  dict(group([image("road.svg", (0, 0, 400, 400))] + runner_parts, [
                      rotate(12, -12, (C, C + 32), minValue=-15, maxValue=15)]), channel="grade"),
                  text("valueAndUnit", (C, 268), 42, "accent", bold=True, precision=0),
                  text("valueAndUnit", (C, 306), 20, upperCase=True, precision=0, channel="heartRate",
                       hideWhenUnknown=True),
                  text("valueAndUnit", (C, 362), 28, bold=True, upperCase=True, precision=2, channel="distance")]
    write(name, (400, 400), components, drawings, ["pace"])


def pace_readout(name, runner_kind=Runner):
    """The pace large, its name above it and a runner striding with the cadence beside it."""
    w, h = 420, 200
    body = (f"<rect x='4' y='4' width='{w - 8}' height='{h - 8}' rx='26' fill='@background' fill-opacity='0.6'/>"
            f"<rect x='4' y='4' width='{w - 8}' height='{h - 8}' rx='26' {stroke('accent2', 3, 0.6)}/>"
            f"<path d='M136,36 L136,{h - 36}' {stroke('foreground', 2, 0.25)}/>")
    drawings = {"face.svg": svg(w, h, body)}
    runner_drawings, runner_parts = running_figure(runner_kind(66, 166, 1.2), "runner")
    drawings.update(runner_drawings)
    components = [image("face.svg", (0, 0, w, h))] + runner_parts + [
        text("label", (156, 52), 26, "accent2", align="left", upperCase=True),
        text("value", (156, 124), 84, bold=True, align="left", precision=0),
        text("unit", (w - 24, 150), 28, align="right")]
    write(name, (w, h), components, drawings, ["pace"])


def ride_cluster(name, rider_kind=Rider):
    """A round cluster for a ride: the heading on a strip of compass at the top, elevation and grade,
    a rider who leans with the slope, the speed, cadence and elevation as arcs on the sides, power
    and distance at the bottom."""
    defs = ("<radialGradient id='well' cx='0.5' cy='0.4' r='0.6'>"
            "<stop offset='0' stop-color='#000000' stop-opacity='0.45'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0.7'/></radialGradient>")
    body = (f"<circle cx='{C}' cy='{C}' r='196' fill='@background' fill-opacity='0.55'/>"
            f"<circle cx='{C}' cy='{C}' r='196' fill='none' stroke='#000000' stroke-opacity='0.4' stroke-width='3'/>"
            # tracks of the strip and the two arcs
            f"<path d='{ring_path(C, C, 176, 146, -50, 50)}' fill='#000000' fill-opacity='0.35'/>"
            f"<path d='{ring_path(C, C, 176, 150, 205, 305)}' fill='#ffffff' fill-opacity='0.07'/>"
            f"<path d='{ring_path(C, C, 176, 150, 55, 155)}' fill='#ffffff' fill-opacity='0.07'/>"
            # the bottom, under power and distance
            f"<path d='{ring_path(C, C, 192, 136, 160, 200)}' fill='#ffffff' fill-opacity='0.05'/>"
            f"<circle cx='{C}' cy='{C}' r='136' fill='url(#well)'/>"
            f"<circle cx='{C}' cy='{C}' r='136' fill='none' stroke='#ffffff' stroke-opacity='0.1' stroke-width='2'/>")
    # a chainring by the cadence arc, a mountain by the elevation arc
    icons = chainring_icon(*polar(C, C, 163, 214))
    mx, my = polar(C, C, 163, 146)
    # white with a dark edge: it sits on the elevation arc, which is the light theme color
    icons += (f"<path d='M{fmt(mx - 12)},{fmt(my + 8)} L{fmt(mx - 3)},{fmt(my - 8)} L{fmt(mx + 2)},{fmt(my)} "
              f"L{fmt(mx + 6)},{fmt(my - 5)} L{fmt(mx + 13)},{fmt(my + 8)} Z' fill='#ffffff' "
              "stroke='#000000' stroke-opacity='0.55' stroke-width='1.5' stroke-linejoin='round'/>")
    drawings = {"face.svg": svg(400, 400, body, defs), "icons.svg": svg(400, 400, icons)}

    # the compass strip turns under a mark; only its top shows
    strip = ticks(C, C, 0, 360, 73, 174, 7, 1.4, "foreground", opacity=0.5)
    for label, angle in (("N", 0), ("NE", 45), ("E", 90), ("SE", 135), ("S", 180), ("SW", 225), ("W", 270), ("NW", 315)):
        x, y = polar(C, C, 157, angle)
        strip += (f"<text x='{fmt(x)}' y='{fmt(y + 6)}' font-family='{FONT}' font-size='18' font-weight='bold' "
                  f"text-anchor='middle' transform='rotate({angle} {fmt(x)} {fmt(y)})' "
                  f"{theme('accent' if label == 'N' else 'foreground')}>{label}</text>")
    drawings["strip.svg"] = svg(400, 400, strip)
    drawings["mark.svg"] = svg(400, 400, f"<path d='M{C},{C - 142} L{C - 8},{C - 132} L{C + 8},{C - 132} Z' {theme('accent')}/>")

    arc = ring_path(C, C, 176, 150, 205, 305)
    drawings["cadence.svg"] = svg(400, 400, f"<path d='{arc}' {theme('accent')}/>")
    drawings["climb.svg"] = svg(400, 400, f"<path d='{ring_path(C, C, 176, 150, 55, 155)}' {theme('accent2')}/>")

    # the rider and the road under him lean with the grade; wheels and legs turn
    drawings["road.svg"] = svg(400, 400, f"<path d='M{C - 78},{C + 32} L{C + 78},{C + 32}' {stroke('foreground', 3, 0.6)}/>")
    rider_drawings, rider_parts = moving_rider(rider_kind(C - 30, C + 31, 1.12), "rider")
    drawings.update(rider_drawings)

    components = [image("face.svg", (0, 0, 400, 400)),
                  dict(image("strip.svg", (0, 0, 400, 400), manipulations=[
                      {"type": "staticRadialClip", "minAngle": -52, "maxAngle": 52, "pivot": [C, C]},
                      rotate(0, -360, (C, C), minValue=0, maxValue=360, wrap=True)]), channel="heading"),
                  image("mark.svg", (0, 0, 400, 400)),
                  text("valueAndUnit", (C, 15), 20, bold=True, precision=0, channel="heading"),
                  dict(image("cadence.svg", (0, 0, 400, 400), manipulations=[radial_clip(205, 305, (C, C))]),
                       channel="cadence"),
                  dict(image("climb.svg", (0, 0, 400, 400), manipulations=[radial_clip(155, 55, (C, C))]),
                       channel="elevation"),
                  image("icons.svg", (0, 0, 400, 400)),
                  text("valueAndUnit", (C, 92), 30, bold=True, upperCase=True, precision=0, channel="elevation"),
                  text("labelValueUnit", (C, 120), 18, "accent2", upperCase=True, precision=0, channel="grade"),
                  dict(group([image("road.svg", (0, 0, 400, 400))] + rider_parts, [
                      rotate(12, -12, (C, C + 32), minValue=-15, maxValue=15)]), channel="grade"),
                  text("valueAndUnit", (C, 268), 42, "accent", bold=True, upperCase=True, precision=0),
                  text("valueAndUnit", (C, 306), 20, upperCase=True, precision=0, channel="power",
                       hideWhenUnknown=True),
                  text("valueAndUnit", (C, 362), 28, bold=True, upperCase=True, precision=1, channel="distance")]
    write(name, (400, 400), components, drawings, ["speed"])


def chainring_icon(gx, gy):
    """A small chainring with its crank and pedals."""
    teeth = ticks(gx, gy, 0, 337.5, 16, 9.5, 3, 2.6, "foreground")
    ax, ay = polar(gx, gy, 12, 135)
    bx, by = polar(gx, gy, 12, 315)
    pedals = "".join(f"<rect x='{fmt(px - 5)}' y='{fmt(py - 1.8)}' width='10' height='3.6' "
                     f"transform='rotate(-45 {fmt(px)} {fmt(py)})' {theme('foreground')}/>"
                     for px, py in ((ax, ay), (bx, by)))
    return (f"<circle cx='{fmt(gx)}' cy='{fmt(gy)}' r='6.5' {stroke('foreground', 2.6)}/>" + teeth
            + f"<path d='M{fmt(ax)},{fmt(ay)} L{fmt(bx)},{fmt(by)}' {stroke('foreground', 2.6)}/>" + pedals)


def pedal_body(cx, top, w, h):
    """A pedal seen from above, `w` across and `h` long, its top edge at `top`."""
    x0, x1, y1 = cx - w / 2, cx + w / 2, top + h
    r = w * 0.28
    return (f"M{fmt(x0 + w * 0.08)},{fmt(top + r)} Q{fmt(x0)},{fmt(top)} {fmt(x0 + r)},{fmt(top)} "
            f"L{fmt(x1 - r)},{fmt(top)} Q{fmt(x1)},{fmt(top)} {fmt(x1 - w * 0.08)},{fmt(top + r)} "
            f"L{fmt(x1)},{fmt(y1 - r)} Q{fmt(x1)},{fmt(y1)} {fmt(x1 - r)},{fmt(y1)} "
            f"L{fmt(x0 + r)},{fmt(y1)} Q{fmt(x0)},{fmt(y1)} {fmt(x0)},{fmt(y1 - r)} Z")


def ride_cluster_power(name):
    """The ride cluster for watching how the legs share the work: the heart rate across the top,
    elevation, both pedals from above with the platform center offsets, the handlebar between
    them; cadence and speed; cadence and power as arcs, each leg's power in dashes outside its
    side; each leg's power at the bottom, the whole power and the left leg's share between them."""
    defs = ("<radialGradient id='well' cx='0.5' cy='0.4' r='0.6'>"
            "<stop offset='0' stop-color='#000000' stop-opacity='0.45'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0.7'/></radialGradient>")
    pods = ((145, 163), (165, 195), (197, 215))   # right leg's, the balance, left leg's: seen from behind
    cad, pwr = (217, 305), (55, 143)
    body = (f"<circle cx='{C}' cy='{C}' r='196' fill='@background' fill-opacity='0.55'/>"
            f"<circle cx='{C}' cy='{C}' r='196' fill='none' stroke='#000000' stroke-opacity='0.4' stroke-width='3'/>"
            f"<path d='{ring_path(C, C, 176, 146, -50, 50)}' fill='#000000' fill-opacity='0.35'/>"
            f"<path d='{ring_path(C, C, 174, 148, -32, 32)}' fill='@accent' fill-opacity='0.45'/>"
            f"<path d='{ring_path(C, C, 176, 150, *cad)}' fill='#ffffff' fill-opacity='0.07'/>"
            f"<path d='{ring_path(C, C, 176, 150, *pwr)}' fill='#ffffff' fill-opacity='0.07'/>"
            + "".join(f"<path d='{ring_path(C, C, 192, 138, a, b)}' fill='#000000' fill-opacity='0.3'/>" for a, b in pods)
            + f"<circle cx='{C}' cy='{C}' r='136' fill='url(#well)'/>"
            f"<circle cx='{C}' cy='{C}' r='136' fill='none' stroke='#ffffff' stroke-opacity='0.1' stroke-width='2'/>")
    # the bars seen from in front: drops at both ends, the stem and fork down the middle
    bars = (f"<path d='M{C - 30},{C - 84} Q{C - 40},{C - 84} {C - 40},{C - 72} L{C - 40},{C - 64} "
            f"M{C - 30},{C - 84} L{C + 30},{C - 84} Q{C + 40},{C - 84} {C + 40},{C - 72} L{C + 40},{C - 64}' "
            f"{stroke('foreground', 4)} stroke-linecap='round'/>"
            f"<path d='M{C},{C - 84} L{C},{C + 22}' {stroke('foreground', 3, 0.7)}/>")
    pedals = ""
    for cx in (C - 54, C + 54):
        path = pedal_body(cx, C - 66, 44, 82)
        pedals += (f"<path d='{path}' fill='#1e1e1e' fill-opacity='0.9'/>"
                   f"<path d='{path}' fill='none' stroke='#9a9a9a' stroke-width='2'/>"
                   + "".join(f"<rect x='{cx - 1}' y='{y}' width='2' height='6' fill='#ffffff'/>"
                             for y in range(C - 62, C + 12, 11)))
    heart = (f"M0,7 C-3,4 -8,1 -8,-3 C-8,-6 -6,-8 -3.5,-8 C-2,-8 -0.6,-7 0,-6 C0.6,-7 2,-8 3.5,-8 "
             f"C6,-8 8,-6 8,-3 C8,1 3,4 0,7 Z")
    hx, hy = polar(C, C, 161, -21)
    icons = (chainring_icon(*polar(C, C, 163, cad[0] + 8))
             + f"<path d='{heart}' transform='translate({fmt(hx)},{fmt(hy)}) scale(1.3)' {theme('foreground')}/>")
    lx, ly = polar(C, C, 163, pwr[1] - 8)
    # a lightning bolt by the power arc, white with a dark edge as it sits on the light color
    icons += (f"<path d='M{fmt(lx + 3)},{fmt(ly - 11)} L{fmt(lx - 6)},{fmt(ly + 2)} L{fmt(lx)},{fmt(ly + 2)} "
              f"L{fmt(lx - 3)},{fmt(ly + 11)} L{fmt(lx + 6)},{fmt(ly - 2)} L{fmt(lx)},{fmt(ly - 2)} Z' fill='#ffffff' "
              "stroke='#000000' stroke-opacity='0.55' stroke-width='1.2' stroke-linejoin='round'/>")
    # each leg's power as dashes round the outside of its side, filling upwards
    def dashes(start, end, paint):
        step = 4.0 if end > start else -4.0
        count = int(abs(end - start) / 4.0)
        return "".join(f"<path d='{ring_path(C, C, 194, 180, min(start + k * step, start + k * step + step * 0.6), max(start + k * step, start + k * step + step * 0.6))}' {paint}/>"
                       for k in range(count))
    legs = {"left": cad, "right": (pwr[1], pwr[0])}
    track = "".join(dashes(a, b, "fill='#ffffff' fill-opacity='0.12'") for a, b in legs.values())
    drawings = {"face.svg": svg(400, 400, body + track + bars + pedals, defs), "icons.svg": svg(400, 400, icons),
                "cadence.svg": svg(400, 400, f"<path d='{ring_path(C, C, 176, 150, *cad)}' {theme('accent')}/>"),
                "power.svg": svg(400, 400, f"<path d='{ring_path(C, C, 176, 150, *pwr)}' {theme('accent2')}/>")}
    for side, (a, b) in legs.items():
        drawings[f"{side}-dashes.svg"] = svg(400, 400, dashes(a, b, theme("accent")))
    components = [image("face.svg", (0, 0, 400, 400)),
                  dict(image("cadence.svg", (0, 0, 400, 400), manipulations=[radial_clip(*cad, (C, C))]), channel="cadence"),
                  dict(image("power.svg", (0, 0, 400, 400), manipulations=[radial_clip(pwr[1], pwr[0], (C, C))]), channel="power"),
                  image("icons.svg", (0, 0, 400, 400)),
                  *[dict(image(f"{side}-dashes.svg", (0, 0, 400, 400), manipulations=[radial_clip(a, b, (C, C))]),
                         channel=f"{side}Power") for side, (a, b) in legs.items()],
                  dict(text("valueAndUnit", (C + 10, 40), 22, bold=True, upperCase=True, precision=0), channel="heartRate"),
                  dict(text("valueAndUnit", (C, 84), 22, "accent2", bold=True, upperCase=True, precision=0), channel="elevation")]
    for side, cx in (("left", C - 54), ("right", C + 54)):
        drawings[f"{side}-line.svg"] = svg(400, 400, f"<rect x='{cx - 2.5}' y='{C - 62}' width='5' height='72' {theme('accent')}/>")
        out = -1 if side == "left" else 1
        components += [dict(image(f"{side}-line.svg", (0, 0, 400, 400), manipulations=[
                           translate(-16 * out, 16 * out, minValue=-12, maxValue=12)]), channel=f"{side}PlatformCenterOffset"),
                       dict(text("valueAndUnit", (cx, C + 30), 15, precision=0, showPlus=True), channel=f"{side}PlatformCenterOffset")]
    rx, ry = polar(C, C, 165, sum(pods[0]) / 2)
    bx, by = polar(C, C, 165, sum(pods[1]) / 2)
    lx, ly = polar(C, C, 165, sum(pods[2]) / 2)
    components += [dict(text("valueAndUnit", (C, C + 56), 18, "accent", bold=True, upperCase=True, precision=0), channel="cadence"),
                   text("valueAndUnit", (C, C + 84), 32, bold=True, upperCase=True, precision=0),
                   dict(text("valueAndUnit", (C, C + 112), 18, upperCase=True, precision=0), channel="power"),
                   dict(text("valueAndUnit", (round(lx), round(ly)), 17, "accent", bold=True, precision=0), channel="leftPower"),
                   dict(text("valueAndUnit", (round(rx), round(ry)), 17, "accent", bold=True, precision=0), channel="rightPower"),
                   # "L 45 | 55 R"
                   text("fixed", (round(bx) - 32, round(by)), 15, "accent2", bold=True, text="L"),
                   dict(text("value", (round(bx) - 14, round(by)), 16, precision=0), channel="powerBalanceLeft"),
                   text("fixed", (round(bx), round(by)), 16, "accent2", text="|"),
                   dict(text("value", (round(bx) + 14, round(by)), 16, precision=0), channel="powerBalanceRight"),
                   text("fixed", (round(bx) + 32, round(by)), 15, "accent2", bold=True, text="R")]
    write(name, (400, 400), components, drawings, ["speed"])


def graph_plate(width, height, top):
    return (f"<rect x='0' y='0' width='{width}' height='{height}' fill='@background' fill-opacity='0.5'/>"
            f"<rect x='0' y='0' width='{width}' height='{top}' fill='#000000' fill-opacity='0.2'/>"
            f"<rect x='0' y='0' width='{width}' height='3' {theme('accent2')}/>")


def graph_knob(color="foreground", text_at=None, channel=None):
    knob = [image("dot.svg", (-8, -8, 16, 16))]
    if text_at:
        t = text("valueAndUnit", text_at, 20, color, align="left", italic=True, precision=1)
        if channel:
            t["channel"] = channel
        knob.append(t)
    return knob


def graph(name):
    """The channel over the whole ride as a filled line, a mark where the video is."""
    w, h, top = 520, 200, 44
    drawings = {"plate.svg": svg(w, h, graph_plate(w, h, top)),
                "line.svg": svg(2, 400, "<rect x='0' y='0' width='2' height='400' fill='@accent2' fill-opacity='0.5'/>"),
                "dot.svg": svg(16, 16, f"<circle cx='8' cy='8' r='6' {theme('foreground')}/>"
                                       f"<circle cx='8' cy='8' r='6' fill='none' stroke='#000000' stroke-opacity='0.5' stroke-width='1.5'/>")}
    g = {"type": "graph", "frame": [0, top + 10, w, h - top - 14], "color": "accent", "lineWidth": 3,
         "fillAlpha": 70, "padding": 0,
         "xMarker": [image("line.svg", (-1, 0, 2, h - top - 14))],
         "knob": graph_knob(text_at=(12, -16))}
    components = [image("plate.svg", (0, 0, w, h)),
                  text("label", (14, 23), 22, "accent2", align="left", italic=True, upperCase=True),
                  text("valueAndUnit", (w - 14, 23), 24, align="right", bold=True, precision=1),
                  g]
    write(name, (w, h), components, drawings,
          ["elevation", "speed", "heartRate", "power", "cadence", "grade", "temperature"])


def graph_pair(name):
    """Two channels over the ride, the one placed and heart rate, each with its value on top."""
    w, h, top = 520, 230, 46
    half = w / 2
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' fill='@background' fill-opacity='0.5'/>"
              f"<rect x='0' y='0' width='{fmt(half)}' height='{top}' fill='@accent' fill-opacity='0.55'/>"
              f"<rect x='{fmt(half)}' y='0' width='{fmt(half)}' height='{top}' fill='@accent2' fill-opacity='0.35'/>")
    drawings = {"plate.svg": svg(w, h, plate_),
                "line.svg": svg(2, 400, "<rect x='0' y='0' width='2' height='400' fill='@foreground' fill-opacity='0.5'/>"),
                "dot.svg": svg(16, 16, f"<circle cx='8' cy='8' r='6' {theme('foreground')}/>")}
    area = [0, top + 12, w, h - top - 16]
    first = {"type": "graph", "frame": area, "color": "accent", "lineWidth": 3, "fillAlpha": 60,
             "xMarker": [image("line.svg", (-1, 0, 2, area[3]))], "knob": graph_knob()}
    second = {"type": "graph", "frame": area, "color": "accent2", "lineWidth": 3, "channel": "heartRate",
              "knob": graph_knob()}
    hr_icon = {"type": "image", "channelIcon": True, "channel": "heartRate", "color": "foreground",
               "frame": [half + 12, 9, 28, 28]}
    components = [image("plate.svg", (0, 0, w, h)),
                  {"type": "image", "channelIcon": True, "color": "foreground", "frame": [12, 9, 28, 28]},
                  text("valueAndUnit", (52, 23), 24, align="left", italic=True, precision=1),
                  hr_icon,
                  dict(text("valueAndUnit", (half + 52, 23), 24, align="left", italic=True, precision=0), channel="heartRate"),
                  first, second]
    write(name, (w, h), components, drawings, ["elevation", "speed", "power", "cadence"])


def progress(name, rider_kind=Rider):
    """The ride from start to finish as a line, a rider moving along it with the distance."""
    w, h = 600, 130
    x0, x1, line_y = 34, 566, 74
    flag = "".join(f"<rect x='{x1 + 2 + 5 * (i % 3)}' y='{line_y - 26 + 5 * (i // 3)}' width='5' height='5' "
                   f"fill='{'#ffffff' if (i % 3 + i // 3) % 2 else '#111111'}'/>" for i in range(12))
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.45'/>"
              f"<path d='M{x0},{line_y} L{x1},{line_y}' {stroke('foreground', 5, 0.25)} stroke-linecap='round'/>"
              f"<path d='M{x1 + 1},{line_y + 3} L{x1 + 1},{line_y - 26}' {stroke('foreground', 2)}/>" + flag)
    drawings = {"plate.svg": svg(w, h, plate_),
                "done.svg": svg(w, h, f"<path d='M{x0},{line_y} L{x1},{line_y}' {stroke('accent', 5)} stroke-linecap='round'/>")}
    # the same rider as on the ride cluster, wheels and legs turning; the road line under the tires
    k = 0.72
    rider_drawings, rider_parts = moving_rider(rider_kind(x0 - 28 * k, line_y - 3, k), "rider", (w, h))
    drawings.update(rider_drawings)
    along = dict(range="recording")
    rider = group(rider_parts + [
                   text("valueAndUnit", (x0, line_y + 20), 20, italic=True, precision=1),
                   dict(text("valueAndUnit", (x0, line_y + 41), 17, "accent2", italic=True, precision=0), channel="speed")],
                  [translate(0, x1 - x0, **along)])
    components = [image("plate.svg", (0, 0, w, h)),
                  image("done.svg", (0, 0, w, h), manipulations=[{"type": "widthClip", "minX": x0 - 3, "maxX": x1, **along}]),
                  rider]
    write(name, (w, h), components, drawings, ["distance"])


def climb_wedge(name):
    """A slanted plate with a wedge that fills along the channel's scale, and the value large."""
    w, h = 480, 220
    slant = 26
    plate_ = (f"<path d='M{slant},0 L{w},0 L{w - slant},{h} L0,{h} Z' fill='@background' fill-opacity='0.5'/>"
              f"<rect x='{slant + 6}' y='0' width='{w - slant - 6}' height='5' {theme('accent2')}/>")
    wedge = f"M60,190 L420,190 L420,138 Z"
    drawings = {"plate.svg": svg(w, h, plate_),
                "wedge.svg": svg(w, h, f"<path d='{wedge}' fill='#ffffff' fill-opacity='0.3'/>"),
                "fill.svg": svg(w, h, f"<path d='{wedge}' {theme('accent')}/>"),
                "mark.svg": svg(w, h, f"<rect x='57' y='132' width='6' height='62' {theme('foreground')}/>")}
    along = {}   # the channel's scale, like a dial's
    components = [image("plate.svg", (0, 0, w, h)), image("wedge.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[{"type": "widthClip", "minX": 60, "maxX": 420, **along}]),
                  image("mark.svg", (0, 0, w, h), manipulations=[translate(0, 360, **along)]),
                  text("value", (360, 80), 84, align="right", bold=True, italic=True, precision=0),
                  text("unit", (370, 92), 38, "accent2", align="left", italic=True)]
    write(name, (w, h), components, drawings, ["elevation", "totalAscent", "distance"])


def rhombus(cy, half_w=100, half_h=40, cx=150):
    return f"M{cx - half_w},{cy} L{cx},{cy - half_h} L{cx + half_w},{cy} L{cx},{cy + half_h} Z"


def column(name):
    """A glass box seen from above at an angle; a level rises in it along the channel's scale,
    the part below it filled."""
    w, h = 300, 420
    top, bottom = 70, 290
    left_face = f"M50,{top} L150,{top + 40} L150,{bottom + 40} L50,{bottom} Z"
    right_face = f"M150,{top + 40} L250,{top} L250,{bottom} L150,{bottom + 40} Z"
    edges = stroke('accent2', 2.5) + " stroke-linejoin='round'"
    box = (f"<path d='{left_face}' fill='@background' fill-opacity='0.55'/>"
           f"<path d='{right_face}' fill='@background' fill-opacity='0.4'/>"
           f"<path d='{rhombus(top)}' fill='@background' fill-opacity='0.3'/>"
           f"<rect x='90' y='356' width='120' height='44' rx='4' fill='@background' fill-opacity='0.6'/>")
    def face(path, x):
        # drawn into a frame of its own, so the slanted clip turns about the face's middle
        return svg(100, h, f"<g transform='translate({-x},0)'><path d='{path}' fill='@accent' fill-opacity='0.35'/></g>")
    # a little inside the box, so the glass edges drawn over it hide its outer half
    level = (f"<path d='{rhombus(bottom, 90, 36)}' fill='#ffffff' fill-opacity='0.25'/>"
             f"<path d='{rhombus(bottom, 97.5, 39)}' {stroke('accent', 4)} stroke-linejoin='round'/>")
    glass = (f"<path d='{rhombus(top)}' {edges}/>"
             f"<path d='M50,{top} L50,{bottom} L150,{bottom + 40} L250,{bottom} L250,{top} M150,{top + 40} L150,{bottom + 40}' {edges}/>")
    drawings = {"box.svg": svg(w, h, box), "left.svg": face(left_face, 50), "right.svg": face(right_face, 150),
                "level.svg": svg(w, h, level), "edges.svg": svg(w, h, glass)}
    along = {}   # the channel's scale, like a dial's
    # the level's front edges meet the faces' middles 20 below its center
    angle = round(math.degrees(math.atan2(40, 100)), 2)
    rise = {"type": "heightClip", "minY": bottom + 20, "maxY": top + 20, **along}
    components = [image("box.svg", (0, 0, w, h)),
                  image("left.svg", (50, 0, 100, h), manipulations=[dict(rise, clipAngle=angle)]),
                  image("right.svg", (150, 0, 100, h), manipulations=[dict(rise, clipAngle=-angle)]),
                  image("level.svg", (0, 0, w, h), manipulations=[translate(0, 0, 0, top - bottom, **along)]),
                  image("edges.svg", (0, 0, w, h)),
                  text("valueAndUnit", (150, 378), 28, italic=True, precision=0)]
    write(name, (w, h), components, drawings, ["elevation", "power", "speed", "heartRate", "cadence"])


CRANK_STEPS = 36    # pictures of the crank over half a turn, 5 degrees apart


def crank(name):
    """Two pedals going round as fast as the rider pedals, the cadence in the middle."""
    s, c = 300, 150
    # a gray rim, lighter at the top left
    defs = ("<linearGradient id='rim' x1='0' y1='0' x2='1' y2='1'>"
            "<stop offset='0' stop-color='#c4c4c4'/><stop offset='0.5' stop-color='#7a7a7a'/>"
            "<stop offset='1' stop-color='#3c3c3c'/></linearGradient>")
    face = (f"<circle cx='{c}' cy='{c}' r='142' fill='@background' fill-opacity='0.55'/>"
            f"<circle cx='{c}' cy='{c}' r='142' fill='none' stroke='url(#rim)' stroke-width='3'/>"
            f"<circle cx='{c}' cy='{c}' r='112' fill='none' stroke='#ffffff' stroke-opacity='0.08' stroke-width='34'/>")
    hub = (f"<circle cx='{c}' cy='{c}' r='82' fill='#000000' fill-opacity='0.3'/>"
           f"<circle cx='{c}' cy='{c}' r='82' fill='none' stroke='#ffffff' stroke-opacity='0.1' stroke-width='2'/>")
    # the pedals repeat every half turn: one strip of pictures covers it
    pictures = []
    for i in range(CRANK_STEPS):
        angle = 180.0 * i / CRANK_STEPS
        x0, y0 = polar(c, c, 112, angle)
        x1, y1 = polar(c, c, 112, angle + 180)
        pictures.append(f"<g transform='translate({i * s},0)'>"
                        f"<circle cx='{fmt(x0)}' cy='{fmt(y0)}' r='19' {theme('accent')}/>"
                        f"<circle cx='{fmt(x1)}' cy='{fmt(y1)}' r='19' {theme('accent')}/></g>")
    drawings = {"face.svg": svg(s, s, face, defs), "hub.svg": svg(s, s, hub),
                "pedals.svg": svg(s * CRANK_STEPS, s, "".join(pictures))}
    # 1 rpm = 2 half turns a minute = CRANK_STEPS / 30 pictures a second
    top = 200
    strip = {"type": "animationStrip", "frames": CRANK_STEPS, "minFps": 0, "maxFps": top * CRANK_STEPS / 30,
             "frameRect": [0, 0, s, s], "minValue": 0, "maxValue": top}
    components = [image("face.svg", (0, 0, s, s)),
                  image("pedals.svg", (0, 0, s * CRANK_STEPS, s), manipulations=[strip]),
                  image("hub.svg", (0, 0, s, s)),
                  text("value", (c, 140), 72, bold=True, precision=0),
                  text("unit", (c, 192), 26, "accent2")]
    write(name, (s, s), components, drawings, ["cadence"])


def map_gauge(name, lap, streets=False, span=0):
    """The route (or the lap under way) as a line; where the rider is, an arrow pointing the way
    with the speed and the distance beside it. With `streets`, on a street map (dimmed, so the
    line and the texts stand out) in a plate with rounded corners. With `span`, only that many
    meters around the rider, who stays in the middle while the map moves: on a round plate, or
    on the street map's."""
    s = 420
    arrow = (f"<path d='M20,6 L33,34 L20,27 L7,34 Z' {theme('accent')} stroke='#000000' stroke-opacity='0.4' "
             "stroke-width='1.5' stroke-linejoin='round'/>")
    ring = (f"<path d='{ring_path(20, 20, 20, 16.5, -150, 60)}' fill='@foreground' fill-opacity='0.55'/>")
    drawings = {"arrow.svg": svg(40, 40, arrow), "ring.svg": svg(40, 40, ring)}
    knob = [image("ring.svg", (-20, -20, 40, 40)),
            dict(image("arrow.svg", (-20, -20, 40, 40), manipulations=[
                rotate(0, 360, (0, 0), minValue=0, maxValue=360, wrap=True)]), channel="heading"),
            dict(text("valueAndUnit", (16, 26), 15, align="left", italic=True, upperCase=True, precision=0), channel="speed"),
            dict(text("valueAndUnit", (16, 44), 15, align="left", italic=True, upperCase=True, precision=1), channel="distance")]
    route = {"type": "lapMap" if lap else "trackMap", "frame": [24, 24, s - 48, s - 48], "color": "foreground",
             "lineWidth": 5, "padding": 20, "knob": knob}
    if streets:
        route.update({"frame": [0, 0, s, s], "padding": 50, "color": "accent", "lineWidth": 6,
                      "tiles": True, "tileOpacity": 0.72, "cornerRadius": 30})
    if lap:
        squares = "".join(f"<rect x='{4 * (i % 8)}' y='{4 * (i // 8)}' width='4' height='4' "
                          f"fill='{'#ffffff' if (i % 8 + i // 8) % 2 else '#111111'}'/>" for i in range(24))
        drawings["start.svg"] = svg(32, 12, squares)
        route["startLine"] = [image("start.svg", (-16, -6, 32, 12))]
    components = [route]
    if span:
        route.update({"span": span, "padding": 0})
    if span and not streets:
        route.update({"frame": [6, 6, s - 12, s - 12], "cornerRadius": (s - 12) / 2, "lineWidth": 6})
        drawings["plate.svg"] = svg(s, s, f"<circle cx='{s / 2}' cy='{s / 2}' r='{s / 2}' fill='@background' fill-opacity='0.6'/>")
        drawings["rim.svg"] = svg(s, s, f"<circle cx='{s / 2}' cy='{s / 2}' r='{s / 2 - 3}' fill='none' "
                                        "stroke='@foreground' stroke-opacity='0.55' stroke-width='3'/>")
        components = [image("plate.svg", (0, 0, s, s)), route, image("rim.svg", (0, 0, s, s))]
    if streets:
        drawings["plate.svg"] = svg(s, s, f"<rect width='{s}' height='{s}' rx='30' fill='#10141a'/>")
        drawings["rim.svg"] = svg(s, s, f"<rect x='1.5' y='1.5' width='{s - 3}' height='{s - 3}' rx='28.5' fill='none' "
                                        "stroke='@foreground' stroke-opacity='0.55' stroke-width='3'/>")
        components = [image("plate.svg", (0, 0, s, s)), route, image("rim.svg", (0, 0, s, s))]
    write(name, (s, s), components, drawings, ["speed"])


def half_dial(name, side):
    """Half a dial on one side, filled up to the value; its dark band runs on a little past the
    start of the scale and carries the value there."""
    w, h, cx, cy = 380, 400, 190, 200
    start, end = (-150, 30) if side == "left" else (150, -30)
    lo, hi = min(start, end), max(start, end)
    # the scale's band and a short tail past its start, under the value
    band = (145, 390) if side == "left" else (-30, 215)
    face = (f"<path d='{ring_path(cx, cy, 188, 104, *band)}' fill='@background' fill-opacity='0.6'/>"
            f"<path d='{ring_path(cx, cy, 188, 184, lo, hi)}' fill='#ffffff' fill-opacity='0.25'/>"
            f"<path d='{ring_path(cx, cy, 168, 110, lo, hi)}' fill='#ffffff' fill-opacity='0.06'/>")
    scale = ticks(cx, cy, start, end, 7, 182, 14, 4) + ticks(cx, cy, start, end, 31, 182, 11, 1.4, skip_every=5, opacity=0.6)
    # the fill reaches up to the ticks, the numbers sit on it; darker towards the middle
    shade = (f"<radialGradient id='shade' gradientUnits='userSpaceOnUse' cx='{cx}' cy='{cy}' r='168'>"
             "<stop offset='0.65' stop-color='#000000' stop-opacity='0.5'/>"
             "<stop offset='1' stop-color='#000000' stop-opacity='0'/></radialGradient>")
    drawings = {"face.svg": svg(w, h, face), "scale.svg": svg(w, h, scale),
                "fill.svg": svg(w, h, f"<path d='{ring_path(cx, cy, 168, 110, lo, hi)}' {theme('accent')}/>"
                                      f"<path d='{ring_path(cx, cy, 168, 110, lo, hi)}' fill='url(#shade)'/>", shade)}
    # in the middle of the tail
    vx = 196 if side == "left" else w - 196
    components = [image("face.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(start, end, (cx, cy))]),
                  image("scale.svg", (0, 0, w, h))]
    components += markings(cx, cy, 147, start, end, 7, 20, italic=True)
    components += [text("value", (vx, 332), 48, bold=True, italic=True, precision=0),
                   text("unit", (vx, 367), 20, "accent2", italic=True)]
    write(name, (w, h), components, drawings, ROUND_TYPES)


def tape(name):
    """A tall scale that slides past a fixed mark, the value in a box on the mark."""
    w, h = 170, 640
    defs = ("<linearGradient id='fade' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#000000' stop-opacity='0'/>"
            "<stop offset='0.12' stop-color='#000000' stop-opacity='1'/>"
            "<stop offset='0.88' stop-color='#000000' stop-opacity='1'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0'/></linearGradient>")
    plate_ = (f"<rect x='20' y='44' width='96' height='{h - 44}' fill='url(#fade)' fill-opacity='0.45'/>"
              f"<rect x='18' y='54' width='2' height='{h - 74}' {theme('accent')}/>")
    middle = 44 + (h - 44) / 2
    mark = (f"<path d='M8,{fmt(middle - 10)} L22,{fmt(middle)} L8,{fmt(middle + 10)} Z' {theme('accent')}/>"
            f"<rect x='24' y='{fmt(middle - 21)}' width='{w - 26}' height='42' rx='3' fill='@background' fill-opacity='0.95'/>"
            f"<rect x='24' y='{fmt(middle - 21)}' width='{w - 26}' height='42' rx='3' fill='none' {theme('accent', 'stroke')} stroke-width='2'/>")
    drawings = {"plate.svg": svg(w, h, plate_, defs), "mark.svg": svg(w, h, mark)}
    length = h - 104
    scale = {"type": "tape", "frame": [20, 74 - 12, 96, length], "color": "foreground",
             "font": {"family": FONT, "size": 18, "italic": True}, "align": "left", "valign": "center",
             "scale": {"minValue": -500, "maxValue": 9000, "orientation": "numbersRight", "length": length,
                       "spacing": 70, "labelOffset": 8,
                       "major": {"unit": 10, "length": 18, "width": 2.5, "color": "accent2"},
                       "minor": {"unit": 2, "length": 9, "width": 1.2, "color": "accent2"}}}
    components = [image("plate.svg", (0, 0, w, h)), scale, image("mark.svg", (0, 0, w, h)),
                  text("valueAndUnit", (w - 10, middle), 26, align="right", bold=True, precision=0),
                  text("label", (20, 20), 20, "accent2", align="left", italic=True, upperCase=True)]
    write(name, (w, h), components, drawings, ["elevation"])


def g_rings(name):
    """Rings at a quarter and half a g (as much as a bicycle gets), lines every 45 degrees, and a
    ball pushed the way the rider is: back when speeding up, outwards in a bend."""
    face = (f"<circle cx='{C}' cy='{C}' r='186' fill='@background' fill-opacity='0.2'/>"
            f"<circle cx='{C}' cy='{C}' r='79' fill='#ffffff' fill-opacity='0.08'/>"
            f"<circle cx='{C}' cy='{C}' r='79' {stroke('accent2', 6, 0.6)}/>")
    for i in range(8):
        a = i * 45 + 2
        face += f"<path d='{ring_path(C, C, 186, 172, a, a + 41)}' fill='@accent2' fill-opacity='0.6'/>"
    face += ticks(C, C, 0, 315, 8, 172, 172, 1.5, "foreground", opacity=0.25)
    ball = f"<circle cx='22' cy='22' r='20' {theme('accent')}/><circle cx='22' cy='22' r='20' fill='none' stroke='#000000' stroke-opacity='0.35' stroke-width='2'/>"
    drawings = {"face.svg": svg(400, 400, face), "ball.svg": svg(44, 44, ball)}
    components = [image("face.svg", (0, 0, 400, 400)),
                  text("fixed", (C + 79, C - 16), 20, "accent2", italic=True, text="0.25"),
                  text("fixed", (C + 168, C - 16), 20, "accent2", align="right", italic=True, text="0.5 g"),
                  image("ball.svg", (C - 22, C - 22, 44, 44), manipulations=[
                      {"type": "translate2d", "maxRadius": 158, "xChannel": "gForceLateral",
                       "yChannel": "gForceLongitudinal", "minValue": -0.5, "maxValue": 0.5, "invertY": True}])]
    write(name, (400, 400), components, drawings, ["gForceLateral", "gForceLongitudinal"])


def g_plot(name):
    """The G-forces as a ball with the way it went over the last three seconds behind it, as a
    fading line: a braking into a bend reads as a curve from the bottom round to the side. Rings
    at half a g and one g, enough for a car or a motorcycle."""
    face = (f"<circle cx='{C}' cy='{C}' r='186' fill='@background' fill-opacity='0.35'/>"
            f"<circle cx='{C}' cy='{C}' r='170' {stroke('accent2', 3, 0.7)}/>"
            f"<circle cx='{C}' cy='{C}' r='85' {stroke('accent2', 2, 0.5)}/>"
            f"<path d='M{C - 170},{C} L{C + 170},{C} M{C},{C - 170} L{C},{C + 170}' {stroke('foreground', 1.5, 0.3)}/>")
    ball = (f"<circle cx='16' cy='16' r='14' {theme('accent')}/>"
            f"<circle cx='16' cy='16' r='14' fill='none' stroke='#000000' stroke-opacity='0.35' stroke-width='2'/>")
    drawings = {"face.svg": svg(400, 400, face), "ball.svg": svg(32, 32, ball)}
    components = [image("face.svg", (0, 0, 400, 400)),
                  text("fixed", (C + 85, C - 14), 18, "accent2", italic=True, text="0.5"),
                  text("fixed", (C + 166, C - 14), 18, "accent2", align="right", italic=True, text="1 g"),
                  image("ball.svg", (C - 16, C - 16, 32, 32), manipulations=[
                      {"type": "translate2d", "maxRadius": 170, "xChannel": "gForceLateral",
                       "yChannel": "gForceLongitudinal", "minValue": -1.0, "maxValue": 1.0, "invertY": True,
                       "trailSeconds": 3}])]
    write(name, (400, 400), components, drawings, ["gForceLateral", "gForceLongitudinal"])


def lean_angle(name):
    """A motorcycle and its rider seen from behind, leaning as far as the ride does, under an arc
    up to 60 degrees either way that fills from the middle; the angle in numbers below."""
    w, h = 400, 320
    cx, cy = 200, 250          # where the tire meets the road: what the bike leans about
    r = 190
    lo, hi = -60, 60
    face = (f"<path d='{ring_path(cx, cy, r + 8, 0, lo - 4, hi + 4)}' fill='@background' fill-opacity='0.35'/>"
            f"<path d='{ring_path(cx, cy, r, r - 16, lo, hi)}' fill='#ffffff' fill-opacity='0.08'/>"
            + ticks(cx, cy, lo, hi, 13, r - 18, 14, 2.5, "foreground", opacity=0.8)
            + f"<path d='M{cx - 150},{cy} L{cx + 150},{cy}' {stroke('foreground', 2, 0.4)}/>")
    fill = f"<path d='{ring_path(cx, cy, r, r - 16, lo, hi)}' {theme('accent')}/>"
    # from behind: the tire, the tail of the bike over it, the rider's back and shoulders over
    # the tank, the helmet on top; well under the arc
    rider = (f"<rect x='{cx - 9}' y='{cy - 52}' width='18' height='52' rx='8' fill='#1a1a1a'/>"
             f"<path d='M{cx - 16},{cy - 40} L{cx + 16},{cy - 40} L{cx + 24},{cy - 66} L{cx - 24},{cy - 66} Z' {theme('accent2')}/>"
             f"<path d='M{cx - 18},{cy - 64} C{cx - 30},{cy - 84} {cx - 34},{cy - 104} {cx - 30},{cy - 112} "
             f"L{cx + 30},{cy - 112} C{cx + 34},{cy - 104} {cx + 30},{cy - 84} {cx + 18},{cy - 64} Z' {theme('foreground')}/>"
             f"<path d='M{cx - 34},{cy - 106} L{cx - 44},{cy - 84} M{cx + 34},{cy - 106} L{cx + 44},{cy - 84}' "
             f"{stroke('foreground', 9)} stroke-linecap='round'/>"
             f"<circle cx='{cx}' cy='{cy - 128}' r='17' {theme('accent')}/>"
             f"<path d='M{cx - 12},{cy - 130} L{cx + 12},{cy - 130}' {stroke('background', 5)} stroke-linecap='round'/>")
    drawings = {"face.svg": svg(w, h, face), "fill.svg": svg(w, h, fill), "rider.svg": svg(w, h, rider)}
    mid = (lo + hi) / 2
    components = [image("face.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(mid, hi, (cx, cy)) | {"minValue": 0, "maxValue": 60}]),
                  image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(mid, lo, (cx, cy)) | {"minValue": 0, "maxValue": -60}]),
                  text("fixed", polar(cx, cy, r + 2, lo - 9), 20, "accent2", italic=True, text="60"),
                  text("fixed", polar(cx, cy, r + 2, hi + 9), 20, "accent2", italic=True, text="60"),
                  image("rider.svg", (0, 0, w, h), manipulations=[rotate(lo, hi, (cx, cy), minValue=-60, maxValue=60)]),
                  text("value", (cx + 30, cy + 40), 44, bold=True, align="right", precision=0),
                  text("unit", (cx + 32, cy + 32), 26, align="left")]
    write(name, (w, h), components, drawings, ["leanAngle"])


# --- batch 3: arcs, readouts, bars ----------------------------------------

G_TOP = 0.5          # g at the ends of a scale with 0 in the middle: as much as a bicycle gets


def centerd_arc(start, end, pivot, file="fill.svg", frame=(0, 0, 400, 400)):
    """A fill from the middle of an arc towards its end for positive values and towards its start
    for negative ones, and a mark that rides from start to end: (fill components, mark rotation)."""
    mid = (start + end) / 2
    fills = [image(file, frame, manipulations=[radial_clip(mid, end, pivot) | {"minValue": 0, "maxValue": G_TOP}]),
             image(file, frame, manipulations=[radial_clip(mid, start, pivot) | {"minValue": 0, "maxValue": -G_TOP}])]
    return fills, rotate(start - mid, end - mid, pivot, minValue=-G_TOP, maxValue=G_TOP)


def side_arc(name, side, centerd=False):
    """A narrow arc down one side of a tall gauge, part of a large circle: it fills from the
    bottom and a mark rides on it. Its dark band runs on past both ends: the channel's picture
    sits in it at the top, the value at the bottom."""
    w, h = 200, 500
    sign = 1 if side == "right" else -1
    cx = -100 if side == "right" else w + 100
    cy, r_out, r_in = 240, 286, 256
    start, end = 125 * sign, 55 * sign
    lo, hi = min(start, end), max(start, end)
    band = ring_path(cx, cy, r_out, r_in, lo, hi)
    # wide enough for the ticks inside the scale, long enough for the icon and the value
    plate_lo, plate_hi = (43, 144) if side == "right" else (-144, -43)
    plate_ = (f"<path d='{ring_path(cx, cy, r_out + 6, r_in - 26, plate_lo, plate_hi)}' fill='@background' fill-opacity='0.6'/>"
              f"<path d='{band}' fill='#ffffff' fill-opacity='0.07'/>")
    scale = (ticks(cx, cy, start, end, 5, r_in - 2, 14, 4.5) + ticks(cx, cy, start, end, 21, r_in - 2, 7, 1.2, skip_every=5, opacity=0.6))
    # with 0 in the middle the mark rests there, else at the start
    rest = (start + end) / 2 if centerd else start
    x0, y0 = polar(cx, cy, r_in - 4, rest)
    x1, y1 = polar(cx, cy, r_out + 4, rest)
    # the fill darker towards the middle of the circle, as on the half dials
    shade = (f"<radialGradient id='shade' gradientUnits='userSpaceOnUse' cx='{cx}' cy='{cy}' r='{r_out}'>"
             f"<stop offset='{fmt(r_in / r_out)}' stop-color='#000000' stop-opacity='0.5'/>"
             "<stop offset='1' stop-color='#000000' stop-opacity='0'/></radialGradient>")
    drawings = {"plate.svg": svg(w, h, plate_), "scale.svg": svg(w, h, scale),
                "fill.svg": svg(w, h, f"<path d='{band}' {theme('accent')}/><path d='{band}' fill='url(#shade)'/>", shade),
                "mark.svg": svg(w, h, f"<path d='M{fmt(x0)},{fmt(y0)} L{fmt(x1)},{fmt(y1)}' {stroke('foreground', 5)}/>")}
    middle = (r_in - 26 + r_out + 6) / 2
    ix, iy = polar(cx, cy, middle, 48 * sign)
    vx, vy = polar(cx, cy, middle, 136 * sign)
    number = dict(precision=2, showPlus=True) if centerd else dict(precision=0)
    if centerd:
        fills, turn = centerd_arc(start, end, (cx, cy), frame=(0, 0, w, h))
    else:
        fills = [image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(start, end, (cx, cy))])]
        turn = rotate(0, end - start, (cx, cy))
    components = [image("plate.svg", (0, 0, w, h)),
                  *fills,
                  image("scale.svg", (0, 0, w, h)),
                  image("mark.svg", (0, 0, w, h), manipulations=[turn]),
                  {"type": "image", "channelIcon": True, "color": "foreground", "frame": [round(ix - 13), round(iy - 13), 26, 26]},
                  text("value", (round(vx), round(vy) - 4), 30, bold=True, italic=True, **number),
                  text("unit", (round(vx), round(vy) + 22), 16, "accent2", italic=True)]
    write(name, (w, h), components, drawings, ["gForceLongitudinal"] if centerd else
          ["elevation", "grade", "speed", "cadence", "heartRate", "power"])


def crown_arc(name, centerd=False):
    """A shallow arc along the top that fills from the left, a mark riding on it. Its dark band
    runs on past both ends: the value at the left, where it starts, the unit at the right."""
    w, h = 460, 160
    cx, cy, r_out, r_in = 230, 430, 392, 360
    start, end = -24, 24
    band = ring_path(cx, cy, r_out, r_in, start, end)
    plate_ = (f"<path d='{ring_path(cx, cy, r_out + 6, r_in - 26, -33, 30)}' fill='@background' fill-opacity='0.6'/>"
              f"<path d='{band}' fill='#ffffff' fill-opacity='0.07'/>")
    scale = (ticks(cx, cy, start, end, 5, r_in - 2, 14, 4.5) + ticks(cx, cy, start, end, 21, r_in - 2, 7, 1.2, skip_every=5, opacity=0.6))
    # with 0 in the middle the mark rests there, else at the start
    rest = (start + end) / 2 if centerd else start
    x0, y0 = polar(cx, cy, r_in - 4, rest)
    x1, y1 = polar(cx, cy, r_out + 4, rest)
    shade = (f"<radialGradient id='shade' gradientUnits='userSpaceOnUse' cx='{cx}' cy='{cy}' r='{r_out}'>"
             f"<stop offset='{fmt(r_in / r_out)}' stop-color='#000000' stop-opacity='0.5'/>"
             "<stop offset='1' stop-color='#000000' stop-opacity='0'/></radialGradient>")
    drawings = {"plate.svg": svg(w, h, plate_), "scale.svg": svg(w, h, scale),
                "fill.svg": svg(w, h, f"<path d='{band}' {theme('accent')}/><path d='{band}' fill='url(#shade)'/>", shade),
                "mark.svg": svg(w, h, f"<path d='M{fmt(x0)},{fmt(y0)} L{fmt(x1)},{fmt(y1)}' {stroke('foreground', 5)}/>")}
    middle = (r_in - 26 + r_out + 6) / 2
    vx, vy = polar(cx, cy, middle, -29)
    ux, uy = polar(cx, cy, middle, 27.5)
    number = dict(precision=2, showPlus=True) if centerd else dict(precision=0)
    if centerd:
        fills, turn = centerd_arc(start, end, (cx, cy), frame=(0, 0, w, h))
    else:
        fills = [image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(start, end, (cx, cy))])]
        turn = rotate(0, end - start, (cx, cy))
    components = [image("plate.svg", (0, 0, w, h)),
                  *fills,
                  image("scale.svg", (0, 0, w, h)),
                  image("mark.svg", (0, 0, w, h), manipulations=[turn]),
                  text("value", (round(vx), round(vy)), 24 if centerd else 32, bold=True, italic=True, **number),
                  text("unit", (round(ux), round(uy)), 24, "accent2", italic=True)]
    write(name, (w, h), components, drawings, ["gForceLateral"] if centerd else
          ["grade", "temperature", "speed", "cadence", "heartRate", "power"])


def compass_ring(name):
    """A rose that turns under a mark, in a ring of the accent color; a faint wedge points the way."""
    s, c = 300, 150
    defs = ("<linearGradient id='ring' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#ffffff' stop-opacity='0.25'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0.35'/></linearGradient>")
    face = (f"<circle cx='{c}' cy='{c}' r='144' {theme('accent')}/>"
            f"<circle cx='{c}' cy='{c}' r='144' fill='url(#ring)'/>"
            f"<path d='{ring_path(c, c, 144, 124, -22, 22)}' fill='#ffffff' fill-opacity='0.18'/>"
            f"<circle cx='{c}' cy='{c}' r='124' fill='#141414' fill-opacity='0.85'/>"
            f"<circle cx='{c}' cy='{c}' r='124' fill='none' stroke='#000000' stroke-opacity='0.6' stroke-width='3'/>")
    rose = ticks(c, c, 0, 360, 73, 121, 8, 1.4, "foreground", opacity=0.5) + ticks(c, c, 0, 360, 9, 121, 14, 3, "foreground")
    for label, angle, size in (("N", 0, 34), ("E", 90, 34), ("S", 180, 34), ("W", 270, 34),
                               ("NE", 45, 22), ("SE", 135, 22), ("SW", 225, 22), ("NW", 315, 22)):
        x, y = polar(c, c, 88, angle)
        rose += (f"<text x='{fmt(x)}' y='{fmt(y + size * 0.36)}' font-family='{FONT}' font-size='{size}' "
                 f"font-weight='bold' text-anchor='middle' transform='rotate({angle} {fmt(x)} {fmt(y)})' "
                 f"{theme('accent' if label == 'N' else 'foreground')}>{label}</text>")
    wedge = (f"<path d='M{c},{c} L{c - 26},{c - 118} L{c + 26},{c - 118} Z' fill='#ffffff' fill-opacity='0.07'/>"
             f"<path d='M{c},{c - 120} L{c - 11},{c - 140} L{c + 11},{c - 140} Z' fill='#ffffff'/>")
    drawings = {"face.svg": svg(s, s, face, defs), "rose.svg": svg(s, s, rose), "mark.svg": svg(s, s, wedge)}
    components = [image("face.svg", (0, 0, s, s)),
                  image("rose.svg", (0, 0, s, s), manipulations=[rotate(0, -360, (c, c), minValue=0, maxValue=360, wrap=True)]),
                  image("mark.svg", (0, 0, s, s)),
                  text("valueAndUnit", (c, c + 4), 30, bold=True, precision=0)]
    write(name, (s, s), components, drawings, ["heading"])


def heading_tape(name):
    """Compass points and ticks sliding past a mark in the middle; the heading under it."""
    w, h = 1000, 100
    k = 2.4                  # pixels a degree: the whole compass shows, with a little over
    mid = w / 2
    first, last = -225, 585  # drawn more than twice round, so any heading has points on both sides
    x0 = mid + first * k
    def at(deg):
        return deg * k - first * k
    marks = []
    for deg in range(first, last + 1, 15):
        tall = 18 if deg % 45 == 0 else 9
        marks.append(f"M{fmt(at(deg))},{62} L{fmt(at(deg))},{62 - tall}")
    strip = f"<path d='{' '.join(marks)}' {stroke('foreground', 2, 0.7)}/>"
    names = {0: "N", 45: "NE", 90: "E", 135: "SE", 180: "S", 225: "SW", 270: "W", 315: "NW"}
    for deg in range(first, last + 1, 45):
        label = names[deg % 360]
        size, color = (26, "accent") if label == "N" else (24 if len(label) == 1 else 18, "foreground")
        strip += (f"<text x='{fmt(at(deg))}' y='30' font-family='{FONT}' font-size='{size}' font-weight='bold' "
                  f"text-anchor='middle' {theme(color)}>{label}</text>")
    span = (last - first) * k
    defs = ("<linearGradient id='fade' x1='0' y1='0' x2='1' y2='0'>"
            "<stop offset='0' stop-color='#000000' stop-opacity='0'/>"
            "<stop offset='0.15' stop-color='#000000' stop-opacity='0.55'/>"
            "<stop offset='0.85' stop-color='#000000' stop-opacity='0.55'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0'/></linearGradient>")
    plate_ = (f"<rect x='0' y='4' width='{w}' height='62' fill='url(#fade)'/>"
              f"<rect x='{fmt(w * 0.1)}' y='64' width='{fmt(w * 0.8)}' height='2' fill='@accent2' fill-opacity='0.5'/>")
    needle_ = f"<path d='M{mid},50 L{mid - 10},68 L{mid + 10},68 Z' {theme('accent')}/>"
    drawings = {"plate.svg": svg(w, h, plate_, defs), "strip.svg": svg(span, h, strip), "mark.svg": svg(w, h, needle_)}
    # nothing past the ends of the plate
    move = translate(0, -360 * k, minValue=0, maxValue=360, wrap=True, clip=[40, 0, w - 80, h])
    components = [image("plate.svg", (0, 0, w, h)),
                  image("strip.svg", (x0, 0, span, h), manipulations=[move]),
                  image("mark.svg", (0, 0, w, h)),
                  text("valueAndUnit", (mid, 84), 20, "accent2", bold=True, precision=0)]
    write(name, (w, h), components, drawings, ["heading"])


def readout_right(name, duration=False):
    """A label and a value, aligned right, on nothing: for a corner of the picture."""
    w, h = 320, 100
    value = text("value" if duration else "valueAndUnit", (w - 8, 66), 44, align="right", bold=True,
                 precision=1 if duration else 0)
    if duration:
        value["format"] = "duration"
    components = [text("label", (w - 8, 24), 22, "accent2", align="right", italic=True, upperCase=True), value]
    types = (["lapTime", "bestLapTime", "previousLapTime", "sectorTime", "elapsedTime"] if duration
             else ["lap", "speed", "distance", "heartRate", "power", "cadence"])
    write(name, (w, h), components, {}, types)


def slant_readout(name):
    """A slanted plate, the value large on the right, under it a row of slanted stripes that
    fills from the left, an accent line along the bottom."""
    w, h = 340, 112
    lean = 14
    plate_ = (f"<path d='M{lean},0 L{w},0 L{w - lean},{h - 8} L0,{h - 8} Z' fill='@background' fill-opacity='0.55'/>"
              f"<rect x='0' y='{h - 5}' width='{w - lean}' height='4' {theme('accent')}/>")
    # stripes leaning well forward, like a speed mark
    top, bottom, x0, x1 = 68, 92, 26, 300
    slope = 11
    stripes = " ".join(f"M{fmt(x + slope)},{top} L{fmt(x + slope + 8)},{top} L{x + 8},{bottom} L{x},{bottom} Z"
                       for x in range(x0, x1 - 8, 13))
    drawings = {"plate.svg": svg(w, h, plate_),
                "track.svg": svg(w, h, f"<path d='{stripes}' fill='#ffffff' fill-opacity='0.12'/>"),
                "stripes.svg": svg(w, h, f"<path d='{stripes}' {theme('accent')}/>")}
    angle = round(math.degrees(math.atan2(slope, bottom - top)), 2)
    components = [image("plate.svg", (0, 0, w, h)),
                  image("track.svg", (0, 0, w, h)),
                  image("stripes.svg", (0, 0, w, h), manipulations=[
                      {"type": "widthClip", "minX": x0, "maxX": x1 + slope, "clipAngle": angle}]),
                  text("value", (w - 96, 36), 46, align="right", bold=True, italic=True, precision=0),
                  text("unit", (w - 88, 44), 24, "accent2", align="left", italic=True)]
    write(name, (w, h), components, drawings, ROUND_TYPES + ["distance", "elevation"])


def pill_readout(name):
    """The label and the value on one line, on a pill."""
    w, h = 364, 56
    # fading out towards both ends
    defs = ("<linearGradient id='fade' x1='0' y1='0' x2='1' y2='0'>"
            "<stop offset='0' stop-color='@background' stop-opacity='0'/>"
            "<stop offset='0.2' stop-color='@background' stop-opacity='0.6'/>"
            "<stop offset='0.8' stop-color='@background' stop-opacity='0.6'/>"
            "<stop offset='1' stop-color='@background' stop-opacity='0'/></linearGradient>")
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='28' fill='url(#fade)'/>"
    components = [image("plate.svg", (0, 0, w, h)),
                  text("label", (74, 29), 20, "accent2", align="left", bold=True, upperCase=True),
                  text("valueAndUnit", (w - 72, 29), 28, "accent", align="right", bold=True, upperCase=True, precision=0)]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_, defs)}, ROUND_TYPES + ["distance", "elevation"])


def accel_bar(name):
    """A straight bar that fills from its middle: to the left when braking, to the right when
    speeding up; the force under it."""
    w, h, mid = 440, 86, 220
    bar = f"M24,12 L{w - 24},12 L{w - 24},40 L24,40 Z"
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.45'/>"
              f"<path d='{bar}' fill='#ffffff' fill-opacity='0.1'/>"
              f"<rect x='{mid - 1.5}' y='6' width='3' height='40' {theme('foreground')}/>")
    drawings = {"plate.svg": svg(w, h, plate_), "fill.svg": svg(w, h, f"<path d='{bar}' {theme('accent')}/>")}
    clip = {"type": "widthClip"}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[dict(clip, minX=mid, maxX=24, minValue=0, maxValue=-0.5)]),
                  image("fill.svg", (0, 0, w, h), manipulations=[dict(clip, minX=mid, maxX=w - 24, minValue=0, maxValue=0.5)]),
                  text("valueAndUnit", (mid, 64), 22, italic=True, precision=2, showPlus=True)]
    write(name, (w, h), components, drawings, ["gForceLongitudinal", "gForceLateral"])


def thermometer(name):
    """A glass tube with a gray rim, light at the top and dark at the bottom, that fills up to
    the value; the value in its bulb."""
    w, h = 170, 400
    cx, top, bottom = 85, 22, 292
    half = 26                      # of the tube
    bulb_y, bulb_r = bottom + 46, 54
    defs = ("<linearGradient id='rim' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#e6e6e6'/><stop offset='0.5' stop-color='#8a8a8a'/>"
            "<stop offset='1' stop-color='#3a3a3a'/></linearGradient>")
    tube = f"<rect x='{cx - half}' y='{top}' width='{2 * half}' height='{bottom - top + 30}' rx='{half}'"
    plate_ = (f"{tube} fill='@background' fill-opacity='0.55'/>"
              f"{tube} fill='none' stroke='url(#rim)' stroke-width='4'/>")
    marks = []
    for i in range(13):
        y = bottom - 6 - (bottom - top - 30) * i / 12
        long = i % 4 == 0
        marks.append(f"<rect x='{cx - (17 if long else 11)}' y='{fmt(y - (2.5 if long else 1.5))}' "
                     f"width='{34 if long else 22}' height='{5 if long else 3}' "
                     f"fill='#ffffff' fill-opacity='{0.95 if long else 0.45}'/>")
    column = f"<rect x='{cx - 15}' y='{top + 10}' width='30' height='{bottom - top + 10}' {theme('accent')}/>"
    drawings = {"plate.svg": svg(w, h, plate_, defs), "marks.svg": svg(w, h, "".join(marks)),
                "fill.svg": svg(w, h, column),
                "bulb.svg": svg(w, h, f"<circle cx='{cx}' cy='{bulb_y}' r='{bulb_r}' {theme('accent')}/>")}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[{"type": "heightClip", "minY": bottom + 12, "maxY": top + 24}]),
                  image("bulb.svg", (0, 0, w, h)),
                  image("marks.svg", (0, 0, w, h)),
                  text("value", (cx, bulb_y - 10), 44, bold=True, precision=0),
                  text("unit", (cx, bulb_y + 26), 22)]
    write(name, (w, h), components, drawings, ["temperature", "heartRate", "power"])


PULSE_STEPS = 16     # pictures of one heartbeat
TOP_HEART = 240


def heart_pulse(name):
    """Rings that ripple out once for every heart beat, at the real rate; the heart rate in the
    middle."""
    s, c = 300, 150
    face = (f"<circle cx='{c}' cy='{c}' r='146' fill='@background' fill-opacity='0.35'/>"
            + "".join(f"<circle cx='{c}' cy='{c}' r='{r}' fill='none' stroke='#000000' stroke-opacity='0.45' stroke-width='3'/>"
                      for r in (124, 134, 144)))
    core = (f"<circle cx='{c}' cy='{c}' r='70' fill='#141414' fill-opacity='0.85'/>")
    def beat(i):
        t = i / PULSE_STEPS
        out = ""
        # the inner ring swells on the beat, two ripples run out one after the other
        swell = max(0.0, 1.0 - t * 3)
        out += (f"<circle cx='{c}' cy='{c}' r='{fmt(78 + 6 * swell)}' {stroke('accent', 6 + 6 * swell)}/>")
        for phase in (t, (t + 0.5) % 1.0):
            r = 88 + 56 * phase
            out += (f"<circle cx='{c}' cy='{c}' r='{fmt(r)}' "
                    f"{stroke('accent', 5, round(0.9 * (1 - phase), 2))}/>")
        return out
    drawn, frame, rect = strip_of((0, 0, s, s), PULSE_STEPS, beat)
    drawings = {"face.svg": svg(s, s, face), "core.svg": svg(s, s, core), "beat.svg": drawn}
    strip = {"type": "animationStrip", "frames": PULSE_STEPS, "minFps": 0, "maxFps": TOP_HEART / 60 * PULSE_STEPS,
             "frameRect": rect, "minValue": 0, "maxValue": TOP_HEART}
    components = [image("face.svg", (0, 0, s, s)),
                  image("beat.svg", frame, manipulations=[strip]),
                  image("core.svg", (0, 0, s, s)),
                  text("value", (c, c - 6), 52, bold=True, italic=True, precision=0),
                  text("unit", (c, c + 34), 20, "accent2")]
    write(name, (s, s), components, drawings, ["heartRate", "cadence"])


def odometer(name):
    """Rolling number wheels: the last one, a tenth, turns all the time; the others turn on only
    as the one after them goes from 9 to 0, as on a real odometer."""
    digit_w, digit_h, gap = 40, 54, 4
    count = 5                         # 1000s, 100s, 10s, 1s, tenths
    left, top = 16, 16
    w = left * 2 + count * (digit_w + gap) + 50
    h = top * 2 + digit_h
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='8' fill='@background' fill-opacity='0.6'/>"
    for i in range(count):
        x = left + i * (digit_w + gap)
        fill = f"{theme('accent')}" if i == count - 1 else "fill='#000000' fill-opacity='0.55'"
        plate_ += f"<rect x='{x}' y='{top}' width='{digit_w}' height='{digit_h}' rx='4' {fill}/>"
    shade = ("<defs><linearGradient id='roll' x1='0' y1='0' x2='0' y2='1'>"
             "<stop offset='0' stop-color='#000000' stop-opacity='0.55'/>"
             "<stop offset='0.3' stop-color='#000000' stop-opacity='0'/>"
             "<stop offset='0.7' stop-color='#000000' stop-opacity='0'/>"
             "<stop offset='1' stop-color='#000000' stop-opacity='0.55'/></linearGradient></defs>"
             + "".join(f"<rect x='{left + i * (digit_w + gap)}' y='{top}' width='{digit_w}' height='{digit_h}' "
                       "rx='4' fill='url(#roll)'/>" for i in range(count)))
    column = "".join(f"<text x='{digit_w / 2}' y='{fmt(d * digit_h + digit_h * 0.72)}' font-family='{FONT}' "
                     f"font-size='{fmt(digit_h * 0.78)}' font-weight='bold' text-anchor='middle' "
                     f"{theme('foreground')}>{d % 10}</text>" for d in range(11))
    drawings = {"plate.svg": svg(w, h, plate_), "shade.svg": svg(w, h, shade),
                "digits.svg": svg(digit_w, digit_h * 11, column)}
    components = [image("plate.svg", (0, 0, w, h))]
    for i in range(count):
        step = 10 ** (count - 2 - i)             # what one turn of the wheel before it is worth: 0.1 for the last
        span = step * 10
        x = left + i * (digit_w + gap)
        m = translate(0, 0, 0, -10 * digit_h, minValue=0, maxValue=span, wrap=True,
                      clip=[x, top, digit_w, digit_h])
        if i < count - 1:
            # stands still on each digit until the wheel after it rolls from 9 to 0
            curve = [[0, 0]]
            for d in range(10):
                curve += [[round(d * step + step * 0.9, 4), d / 10], [round((d + 1) * step, 4), (d + 1) / 10]]
            m["curve"] = curve
        components.append(image("digits.svg", (x, top, digit_w, digit_h * 11), manipulations=[m]))
    components += [image("shade.svg", (0, 0, w, h)),
                   text("unit", (w - 34, top + digit_h / 2), 22, "accent2", italic=True)]
    write(name, (w, h), components, drawings, ["distance"])


def circle_readout(name):
    """A dark disc with a white rim; a short arc on its right side fills up; the value in the
    middle, the label under the disc."""
    s, c = 300, 140
    plate_ = (f"<circle cx='{c + 10}' cy='{c}' r='112' fill='@background' fill-opacity='0.6'/>"
              f"<circle cx='{c + 10}' cy='{c}' r='112' {stroke('foreground', 6)}/>")
    drawings = {"plate.svg": svg(s, s, plate_),
                "track.svg": svg(s, s, f"<path d='{ring_path(c + 10, c, 136, 118, 40, 140)}' fill='#ffffff' fill-opacity='0.1'/>"),
                "fill.svg": svg(s, s, f"<path d='{ring_path(c + 10, c, 136, 118, 40, 140)}' {theme('accent')}/>")}
    components = [image("plate.svg", (0, 0, s, s)), image("track.svg", (0, 0, s, s)),
                  image("fill.svg", (0, 0, s, s), manipulations=[radial_clip(140, 40, (c + 10, c))]),
                  text("value", (c + 10, c - 8), 60, bold=True, italic=True, precision=0),
                  text("unit", (c + 10, c + 46), 22, "accent2"),
                  text("label", (c + 10, 280), 26, italic=True)]
    write(name, (s, s), components, drawings, ["grade", "temperature", "speed", "cadence", "heartRate", "power"])


def ring_readout(name):
    """A dark disc whose rim fills round from the bottom; the value, unit and label inside."""
    s, c = 300, 150
    plate_ = f"<circle cx='{c}' cy='{c}' r='140' fill='@background' fill-opacity='0.6'/>"
    band = ring_path(c, c, 140, 104, 0, 359.99)
    drawings = {"plate.svg": svg(s, s, plate_),
                "fill.svg": svg(s, s, f"<path d='{band}' {theme('accent2')}/>")}
    components = [image("plate.svg", (0, 0, s, s)),
                  image("fill.svg", (0, 0, s, s), manipulations=[radial_clip(180, 540, (c, c))]),
                  text("value", (c, c - 14), 60, bold=True, precision=0),
                  text("unit", (c, c + 34), 24, "accent", upperCase=True),
                  text("label", (c, c + 72), 18, italic=True, upperCase=True)]
    write(name, (s, s), components, drawings, ROUND_TYPES)


def column_scale(name):
    """A column that fills up along a scale with three numbers; the label above, the unit below.
    The fill in the second accent color, a little darker than it is."""
    w, h = 170, 320
    top, bottom = 50, 270
    x, width = 72, 62
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='4' fill='@background' fill-opacity='0.6'/>"
              f"<rect x='{x}' y='{top}' width='{width}' height='{bottom - top}' fill='#ffffff' fill-opacity='0.1'/>")
    marks = []
    for i in range(11):
        y = bottom - (bottom - top) * i / 10
        long = i % 5 == 0
        size = (42, 5) if long else (26, 3)
        marks.append(f"<rect x='{fmt(x + (width - size[0]) / 2)}' y='{fmt(y - size[1] / 2)}' width='{size[0]}' "
                     f"height='{size[1]}' fill='#ffffff' fill-opacity='{0.95 if long else 0.5}'/>")
    drawings = {"plate.svg": svg(w, h, plate_), "marks.svg": svg(w, h, "".join(marks)),
                "fill.svg": svg(w, h, f"<rect x='{x}' y='{top}' width='{width}' height='{bottom - top}' fill='@accent2'/>"
                                      f"<rect x='{x}' y='{top}' width='{width}' height='{bottom - top}' fill='#000000' fill-opacity='0.25'/>")}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[{"type": "heightClip", "minY": bottom, "maxY": top}]),
                  image("marks.svg", (0, 0, w, h)),
                  text("label", (w / 2, 26), 20, italic=True, upperCase=True)]
    components += [text("intervalMarking", (x - 10, y), 18, align="right", italic=True, precision=0)
                   for y in (bottom, (top + bottom) / 2, top)]
    components.append(text("unit", (w / 2, 296), 20, "accent2", italic=True, upperCase=True))
    write(name, (w, h), components, drawings, ["elevation", "speed", "temperature", "heartRate", "power"])


def dome(name):
    """Half a dial over a glowing dome: a scale arc that fills from the left, the value in the dome."""
    w, h, cx, cy = 400, 250, 200, 214
    defs = ("<radialGradient id='glow' gradientUnits='userSpaceOnUse' cx='200' cy='214' r='120'>"
            "<stop offset='0' stop-color='@accent' stop-opacity='0.75'/>"
            "<stop offset='1' stop-color='@accent' stop-opacity='0.12'/></radialGradient>")
    plate_ = (f"<path d='M{cx - 112},{cy} A112,112 0 0 1 {cx + 112},{cy} Z' fill='@background' fill-opacity='0.55'/>"
              f"<path d='M{cx - 112},{cy} A112,112 0 0 1 {cx + 112},{cy} Z' fill='url(#glow)'/>"
              f"<path d='{ring_path(cx, cy, 186, 182, -90, 90)}' fill='@accent' fill-opacity='0.5'/>")
    scale = ticks(cx, cy, -90, 90, 7, 178, 16, 3, "accent") + ticks(cx, cy, -90, 90, 31, 178, 8, 1.4, "accent", skip_every=5, opacity=0.7)
    drawings = {"plate.svg": svg(w, h, plate_, defs), "scale.svg": svg(w, h, scale),
                "fill.svg": svg(w, h, f"<path d='{ring_path(cx, cy, 150, 140, -90, 90)}' {theme('foreground')}/>")}
    components = [image("plate.svg", (0, 0, w, h)), image("scale.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(-90, 90, (cx, cy))]),
                  text("value", (cx, cy - 52), 56, bold=True, precision=0),
                  text("unit", (cx, cy - 16), 20, upperCase=True)]
    write(name, (w, h), components, drawings, ROUND_TYPES)


# --- batch 4: the rest -----------------------------------------------------

def fill_shade(cx, cy, r_in, r_out, gid="shade"):
    """A fill darker towards the middle of its circle."""
    return (f"<radialGradient id='{gid}' gradientUnits='userSpaceOnUse' cx='{cx}' cy='{cy}' r='{r_out}'>"
            f"<stop offset='{fmt(r_in / r_out)}' stop-color='#000000' stop-opacity='0.5'/>"
            "<stop offset='1' stop-color='#000000' stop-opacity='0'/></radialGradient>")


def shaded_band(cx, cy, r_out, r_in, start, end, color="accent"):
    band = ring_path(cx, cy, r_out, r_in, min(start, end), max(start, end))
    return f"<path d='{band}' {theme(color)}/><path d='{band}' fill='url(#shade)'/>", fill_shade(cx, cy, r_in, r_out)


def dial_notched(name):
    """A dial in a gray bezel with notches, an accent fill up to the needle, the value in a box."""
    defs = ("<linearGradient id='bezel' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#d0d0d0'/><stop offset='1' stop-color='#4a4a4a'/></linearGradient>")
    face = (f"<circle cx='{C}' cy='{C}' r='192' fill='url(#bezel)'/>"
            f"<circle cx='{C}' cy='{C}' r='182' fill='@background' fill-opacity='0.8'/>")
    for a in range(0, 360, 45):
        x, y = polar(C, C, 187, a + 22.5)
        face += f"<rect x='{fmt(x - 6)}' y='{fmt(y - 4)}' width='12' height='8' fill='#202020' transform='rotate({a + 22.5} {fmt(x)} {fmt(y)})'/>"
    face += (f"<rect x='{C - 62}' y='{C - 38}' width='124' height='92' rx='8' fill='#000000' fill-opacity='0.55'/>")
    band, shade = shaded_band(C, C, 172, 92, *SWEEP)
    scale = ticks(C, C, *SWEEP, 7, 178, 22, 4.5) + ticks(C, C, *SWEEP, 31, 178, 12, 1.4, skip_every=5, opacity=0.6)
    drawings = {"face.svg": svg(400, 400, face, defs), "fill.svg": svg(400, 400, band, shade),
                "scale.svg": svg(400, 400, scale),
                "needle.svg": svg(400, 400, outer_needle("accent2", tip=180, base=96, inverted=True))}
    components = [image("face.svg", (0, 0, 400, 400)),
                  image("fill.svg", (0, 0, 400, 400), manipulations=[radial_clip(*SWEEP, (C, C))]),
                  image("scale.svg", (0, 0, 400, 400))]
    components += markings(C, C, 140, *SWEEP, 7, 24, italic=True)
    components += [text("value", (C, C - 4), 52, bold=True, precision=0),
                   text("unit", (C, C + 34), 22, "accent2"),
                   image("needle.svg", (0, 0, 400, 400), manipulations=[rotate(*SWEEP, (C, C))])]
    write(name, (400, 400), components, drawings, ROUND_TYPES)


def dial_pair(name):
    """Speed on a dial round the left and the top, cadence on a band down the right side that
    fills upwards, each with its value."""
    main = (-135, 45)
    side = (165, 55)                # bottom right up to the right, filling upwards
    face = (f"<circle cx='{C}' cy='{C}' r='190' fill='@background' fill-opacity='0.6'/>"
            f"<path d='{ring_path(C, C, 190, 150, 55, 165)}' fill='#000000' fill-opacity='0.3'/>"
            f"<circle cx='{C}' cy='{C}' r='96' fill='#000000' fill-opacity='0.35'/>"
            f"<path d='M{C - 70},{C + 120} L{C + 70},{C + 120} L{C + 56},{C + 178} L{C - 56},{C + 178} Z' fill='#000000' fill-opacity='0.45'/>")
    band, shade = shaded_band(C, C, 146, 104, *main)
    side_band = ring_path(C, C, 186, 156, 55, 165)
    scale = (ticks(C, C, *main, 7, 146, 18, 4.5) + ticks(C, C, *main, 31, 146, 9, 1.4, skip_every=5, opacity=0.6)
             + ticks(C, C, *side, 5, 192, 12, 4.5, "foreground"))
    drawings = {"face.svg": svg(400, 400, face), "fill.svg": svg(400, 400, band, shade),
                "side.svg": svg(400, 400, f"<path d='{side_band}' {theme('accent2')}/>"),
                "scale.svg": svg(400, 400, scale),
                "needle.svg": svg(400, 400, outer_needle("accent", tip=148, base=100))}
    components = [image("face.svg", (0, 0, 400, 400)),
                  image("fill.svg", (0, 0, 400, 400), manipulations=[radial_clip(*main, (C, C))]),
                  dict(image("side.svg", (0, 0, 400, 400), manipulations=[radial_clip(*side, (C, C))]), channel="cadence"),
                  image("scale.svg", (0, 0, 400, 400))]
    components += markings(C, C, 122, *main, 7, 18, italic=True)
    components += [dict(m, channel="cadence") for m in markings(C, C, 140, *side, 5, 16, italic=True)]
    components += [text("value", (C, C - 8), 56, bold=True, italic=True, precision=0),
                   text("unit", (C, C + 34), 20, "accent2", italic=True, upperCase=True),
                   dict(text("value", (C, C + 142), 34, bold=True, italic=True, precision=0), channel="cadence"),
                   dict(text("unit", (C, C + 168), 16, "accent2", italic=True, upperCase=True), channel="cadence"),
                   image("needle.svg", (0, 0, 400, 400), manipulations=[rotate(*main, (C, C))])]
    write(name, (400, 400), components, drawings, ["speed"])


def half_round(name):
    """Half a round dial standing on its flat side: a fill and a needle, the value in the middle."""
    w, h, cx, cy = 400, 230, 200, 210
    start, end = -90, 90
    face = (f"<path d='M{cx - 190},{cy} A190,190 0 0 1 {cx + 190},{cy} Z' fill='@background' fill-opacity='0.6'/>"
            f"<path d='{ring_path(cx, cy, 190, 184, -90, 90)}' fill='#ffffff' fill-opacity='0.3'/>"
            f"<path d='M{cx - 76},{cy} A76,76 0 0 1 {cx + 76},{cy} Z' fill='#000000' fill-opacity='0.4'/>"
            f"<rect x='{cx - 190}' y='{cy}' width='380' height='4' fill='#000000' fill-opacity='0.6'/>")
    band, shade = shaded_band(cx, cy, 176, 80, start, end)
    scale = ticks(cx, cy, start, end, 5, 180, 20, 4.5) + ticks(cx, cy, start, end, 21, 180, 10, 1.4, skip_every=5, opacity=0.6)
    drawings = {"face.svg": svg(w, h, face), "fill.svg": svg(w, h, band, shade), "scale.svg": svg(w, h, scale),
                "needle.svg": svg(w, h, f"<path d='M{cx - 2.5},{cy - 74} L{cx - 1},{cy - 182} L{cx + 1},{cy - 182} L{cx + 2.5},{cy - 74} Z' {theme('accent2')}/>")}
    components = [image("face.svg", (0, 0, w, h)),
                  image("fill.svg", (0, 0, w, h), manipulations=[radial_clip(start, end, (cx, cy))]),
                  image("scale.svg", (0, 0, w, h))]
    components += markings(cx, cy, 150, start, end, 5, 20, italic=True)
    components += [text("value", (cx, cy - 34), 48, bold=True, precision=0),
                   text("unit", (cx, cy - 8), 18, "accent2"),
                   image("needle.svg", (0, 0, w, h), manipulations=[rotate(start, end, (cx, cy))])]
    write(name, (w, h), components, drawings, ROUND_TYPES)


def segment_ring(name):
    """A ring of segments that light up one after another; the value in the middle."""
    s, c = 300, 150
    count = 22
    start, end = -150, 150
    step = (end - start) / count
    outlines, lit = [], []
    for i in range(count):
        a = start + i * step + step * 0.12
        path = ring_path(c, c, 128, 104, a, a + step * 0.76)
        outlines.append(f"<path d='{path}' {stroke('foreground', 1.6, 0.45)}/>")
        lit.append(f"<path d='{path}' {theme('accent')}/>")
    face = (f"<circle cx='{c}' cy='{c}' r='142' fill='@background' fill-opacity='0.55'/>"
            f"<circle cx='{c}' cy='{c}' r='142' fill='none' stroke='#bdbdbd' stroke-opacity='0.6' stroke-width='2'/>")
    drawings = {"face.svg": svg(s, s, face + "".join(outlines)), "lit.svg": svg(s, s, "".join(lit))}
    components = [image("face.svg", (0, 0, s, s)),
                  image("lit.svg", (0, 0, s, s), manipulations=[radial_clip(start, end, (c, c))]),
                  text("value", (c, c - 6), 64, bold=True, italic=True, precision=0),
                  text("unit", (c, c + 46), 20, "accent2", italic=True, upperCase=True)]
    write(name, (s, s), components, drawings, ROUND_TYPES)


def dial_fill(name):
    """A wide fill round a dark middle, a silver rim, ticks outside the fill, the value low."""
    d, b = metal_bezel(C, C, 196, 188, gid="rim")
    face = (f"<circle cx='{C}' cy='{C}' r='190' fill='@background' fill-opacity='0.7'/>"
            f"<circle cx='{C}' cy='{C}' r='88' fill='#000000' fill-opacity='0.4'/>" + b)
    band, shade = shaded_band(C, C, 162, 90, *SWEEP)
    scale = ticks(C, C, *SWEEP, 13, 184, 18, 4.5) + ticks(C, C, *SWEEP, 61, 184, 9, 1.4, skip_every=5, opacity=0.6)
    drawings = {"face.svg": svg(400, 400, face, d), "fill.svg": svg(400, 400, band, shade), "scale.svg": svg(400, 400, scale)}
    components = [image("face.svg", (0, 0, 400, 400)),
                  image("fill.svg", (0, 0, 400, 400), manipulations=[radial_clip(*SWEEP, (C, C))]),
                  image("scale.svg", (0, 0, 400, 400))]
    components += markings(C, C, 126, *SWEEP, 13, 20, italic=True)
    components += [text("value", (C, C + 112), 52, bold=True, italic=True, precision=0),
                   text("unit", (C, C + 148), 20, "accent2", italic=True, upperCase=True)]
    write(name, (400, 400), components, drawings, ROUND_TYPES)


def open_arc_thin(name):
    """A thin line round three quarters, from 6 o'clock to 3, drawn as far as the value; the
    value and unit beside its end."""
    start, end = 180, 450
    track = f"<path d='{ring_path(C, C, 172, 167, 180, 450)}' fill='#ffffff' fill-opacity='0.15'/>"
    line = f"<path d='{ring_path(C, C, 172, 167, 180, 450)}' {theme('foreground')}/>"
    drawings = {"track.svg": svg(400, 400, track), "line.svg": svg(400, 400, line)}
    components = [image("track.svg", (0, 0, 400, 400)),
                  image("line.svg", (0, 0, 400, 400), manipulations=[radial_clip(start, end, (C, C))]),
                  text("valueAndUnit", (C + 120, C - 52), 30, align="left", italic=True, precision=0)]
    write(name, (400, 400), components, drawings, ROUND_TYPES)


def graph_window(name):
    """The channel over the two minutes before and after the moment, scrolling past a mark in the
    middle."""
    w, h = 800, 150
    defs = ("<linearGradient id='fade' x1='0' y1='0' x2='1' y2='0'>"
            "<stop offset='0' stop-color='@background' stop-opacity='0'/>"
            "<stop offset='0.08' stop-color='@background' stop-opacity='0.55'/>"
            "<stop offset='0.92' stop-color='@background' stop-opacity='0.55'/>"
            "<stop offset='1' stop-color='@background' stop-opacity='0'/></linearGradient>")
    drawings = {"plate.svg": svg(w, h, f"<rect x='0' y='0' width='{w}' height='{h}' fill='url(#fade)'/>", defs),
                "mark.svg": svg(2, 200, "<rect x='0' y='0' width='2' height='200' fill='@foreground' fill-opacity='0.6'/>"),
                "dot.svg": svg(16, 16, f"<circle cx='8' cy='8' r='6' {theme('foreground')}/>")}
    g = {"type": "graph", "frame": [0, 34, w, h - 44], "color": "accent", "lineWidth": 3, "fillAlpha": 70,
         "window": [120, 120], "xMarker": [image("mark.svg", (-1, 0, 2, h - 44))], "knob": [image("dot.svg", (-8, -8, 16, 16))]}
    components = [image("plate.svg", (0, 0, w, h)), g,
                  text("labelValueUnit", (w / 2, 18), 18, italic=True, precision=1)]
    write(name, (w, h), components, drawings, ["elevation", "speed", "heartRate", "power", "cadence"])


def field_box(name):
    """A box with the label on a strip across its top and the value large under it."""
    w, h = 320, 120
    plate_ = (f"<rect x='2' y='2' width='{w - 4}' height='{h - 4}' rx='3' fill='@background' fill-opacity='0.65'/>"
              f"<rect x='2' y='2' width='{w - 4}' height='38' fill='@accent' fill-opacity='0.4'/>"
              f"<rect x='2' y='2' width='{w - 4}' height='{h - 4}' rx='3' {stroke('accent2', 2, 0.6)}/>")
    components = [image("plate.svg", (0, 0, w, h)),
                  text("label", (16, 22), 22, align="left", upperCase=True),
                  text("valueAndUnit", (16, 80), 40, align="left", bold=True, precision=0)]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_)},
          ["heading", "speed", "elevation", "distance", "heartRate", "power", "cadence", "temperature"])


def label_plate(name):
    """The label over the value, both centerd, on a plate that fades out at its sides."""
    w, h = 340, 130
    defs = ("<linearGradient id='fade' x1='0' y1='0' x2='1' y2='0'>"
            "<stop offset='0' stop-color='@background' stop-opacity='0'/>"
            "<stop offset='0.15' stop-color='@background' stop-opacity='0.6'/>"
            "<stop offset='0.85' stop-color='@background' stop-opacity='0.6'/>"
            "<stop offset='1' stop-color='@background' stop-opacity='0'/></linearGradient>")
    components = [image("plate.svg", (0, 0, w, h)),
                  text("label", (w / 2, 34), 26, upperCase=True),
                  text("valueAndUnit", (w / 2, 82), 48, bold=True, upperCase=True, precision=0)]
    write(name, (w, h), components, {"plate.svg": svg(w, h, f"<rect x='0' y='0' width='{w}' height='{h}' fill='url(#fade)'/>", defs)},
          ["elevation", "speed", "distance", "heartRate", "power", "cadence", "temperature", "grade"])


def grid_level(name):
    """A grid of squares lit from the bottom up to the value, the value under it."""
    cols, rows, cell, gap = 7, 6, 34, 6
    w = cols * (cell + gap) + gap
    grid_h = rows * (cell + gap) + gap
    h = grid_h + 84
    dim, lit = [], []
    for r in range(rows):
        for c in range(cols):
            x, y = gap + c * (cell + gap), gap + r * (cell + gap)
            dim.append(f"<rect x='{x}' y='{y}' width='{cell}' height='{cell}' rx='3' fill='@accent' fill-opacity='0.22'/>")
            lit.append(f"<rect x='{x}' y='{y}' width='{cell}' height='{cell}' rx='3' {theme('accent')}/>")
    plate_ = f"<rect x='{w / 2 - 110}' y='{grid_h + 10}' width='220' height='70' rx='4' fill='@background' fill-opacity='0.7'/>"
    drawings = {"dim.svg": svg(w, h, "".join(dim) + plate_), "lit.svg": svg(w, h, "".join(lit))}
    components = [image("dim.svg", (0, 0, w, h)),
                  image("lit.svg", (0, 0, w, h), manipulations=[{"type": "heightClip", "minY": grid_h, "maxY": 0}]),
                  text("valueAndUnit", (w / 2, grid_h + 45), 40, italic=True, precision=0)]
    write(name, (w, h), components, drawings, ["cadence", "heartRate", "power", "speed"])


def tile_bar(name):
    """A tile with the label and the value, and a bar along its bottom that fills up."""
    w, h = 360, 110
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.35'/>"
              f"<rect x='16' y='{h - 22}' width='{w - 32}' height='8' rx='4' fill='#ffffff' fill-opacity='0.12'/>")
    drawings = {"plate.svg": svg(w, h, plate_),
                "bar.svg": svg(w, h, f"<rect x='16' y='{h - 22}' width='{w - 32}' height='8' rx='4' {theme('accent')}/>")}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("bar.svg", (0, 0, w, h), manipulations=[{"type": "widthClip", "minX": 16, "maxX": w - 16}]),
                  text("label", (20, 28), 20, "accent2", align="left", upperCase=True),
                  text("valueAndUnit", (20, 62), 36, align="left", bold=True, upperCase=True, precision=0)]
    write(name, (w, h), components, drawings, ["speed", "heartRate", "power", "cadence", "elevation", "temperature"])


def gear(name):
    """The gear: its number big, the chainring and the sprocket beside it, and a bar from the easiest
    gear to the hardest along the bottom. Recorded by electronic shifting or worked out from the
    speed and the cadence."""
    w, h = 360, 110
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.35'/>"
              f"<rect x='0' y='0' width='5' height='{h}' {theme('accent')}/>"
              f"<rect x='20' y='{h - 20}' width='{w - 40}' height='8' rx='4' fill='#ffffff' fill-opacity='0.12'/>")
    drawings = {"plate.svg": svg(w, h, plate_),
                "bar.svg": svg(w, h, f"<rect x='20' y='{h - 20}' width='{w - 40}' height='8' rx='4' {theme('accent')}/>")}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("bar.svg", (0, 0, w, h), manipulations=[{"type": "widthClip", "minX": 20, "maxX": w - 20}]),
                  text("label", (22, 26), 20, "accent2", align="left", upperCase=True),
                  text("value", (22, 60), 44, align="left", bold=True, precision=0),
                  dict(text("value", (250, 60), 34, align="right", bold=True, precision=0), channel="frontGear"),
                  dict(text("fixed", (268, 60), 28, "accent2"), text="×"),
                  dict(text("value", (286, 60), 34, align="left", bold=True, precision=0), channel="rearGear")]
    write(name, (w, h), components, drawings, ["rearGearNumber"])


def cassette(name):
    """The bike's chainrings and sprockets as bars, those in use lit and the chain between them,
    sliding over at a shift; the teeth under them."""
    w, h = 400, 170
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='8' fill='@background' fill-opacity='0.35'/>"
    drawings = {"plate.svg": svg(w, h, plate_)}
    components = [image("plate.svg", (0, 0, w, h)),
                  {"type": "gears", "frame": [20, 14, w - 40, 104], "color": "foreground", "activeColor": "accent",
                   "lineWidth": 3},
                  dict(text("value", (w / 2 - 16, 144), 28, align="right", bold=True, precision=0), channel="frontGear"),
                  dict(text("fixed", (w / 2, 144), 24, "accent2"), text="×"),
                  dict(text("value", (w / 2 + 16, 144), 28, align="left", bold=True, precision=0), channel="rearGear")]
    write(name, (w, h), components, drawings, ["rearGearNumber"])


def lap_table(name):
    """The last laps and the one under way: number, time and how far behind the best, the best
    lap lit."""
    w, h = 300, 250
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='10' fill='@background' fill-opacity='0.45'/>"
    components = [image("plate.svg", (0, 0, w, h)),
                  text("label", (18, 26), 22, "accent2", align="left", italic=True, upperCase=True),
                  {"type": "lapTable", "frame": [18, 46, w - 36, 190], "color": "foreground", "activeColor": "accent",
                   "rows": 5, "font": {"family": FONT, "size": 26, "bold": True}}]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_)}, ["lap", "lapTime", "bestLapTime"])


def sector_bar(name):
    """The sectors of the lap side by side, lit when faster than the best of them, the one being
    driven filling up; the last sector against the best of it beside them."""
    w, h = 460, 60
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='8' fill='@background' fill-opacity='0.45'/>"
    components = [image("plate.svg", (0, 0, w, h)),
                  {"type": "sectorBar", "frame": [12, 14, 330, 32], "color": "foreground", "activeColor": "accent",
                   "padding": 6, "cornerRadius": 4},
                  dict(text("value", (w - 12, 30), 28, align="right", bold=True, precision=2, showPlus=True,
                            format="number"), channel="sectorDelta")]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_)}, ["sector", "sectorTime", "sectorDelta"])


def skid_ball(name):
    """A curved glass tube with a ball that rolls to the side of the force: to the right in a
    right-hand bend; two marks for the middle."""
    w, h = 420, 130
    cx, cy, r = 210, -470, 560
    tube = ring_path(cx, cy, r + 18, r - 18, 164, 196)
    defs = ("<linearGradient id='glass' x1='0' y1='0' x2='0' y2='1'>"
            "<stop offset='0' stop-color='#ffffff' stop-opacity='0.35'/>"
            "<stop offset='0.5' stop-color='#ffffff' stop-opacity='0.08'/>"
            "<stop offset='1' stop-color='#ffffff' stop-opacity='0.25'/></linearGradient>")
    plate_ = (f"<path d='{tube}' fill='@background' fill-opacity='0.55'/><path d='{tube}' fill='url(#glass)'/>")
    marks = "".join(f"<path d='M{fmt(polar(cx, cy, r - 20, a)[0])},{fmt(polar(cx, cy, r - 20, a)[1])} "
                    f"L{fmt(polar(cx, cy, r + 20, a)[0])},{fmt(polar(cx, cy, r + 20, a)[1])}' {stroke('foreground', 3)}/>"
                    for a in (177.6, 182.4))
    bx, by = polar(cx, cy, r, 180)
    drawings = {"plate.svg": svg(w, h, plate_, defs), "marks.svg": svg(w, h, marks),
                "ball.svg": svg(w, h, f"<circle cx='{fmt(bx)}' cy='{fmt(by)}' r='14' {theme('foreground')}/>")}
    components = [image("plate.svg", (0, 0, w, h)),
                  dict(image("ball.svg", (0, 0, w, h), manipulations=[rotate(13, -13, (cx, cy), minValue=-0.5, maxValue=0.5)]),
                       channel="gForceLateral"),
                  image("marks.svg", (0, 0, w, h))]
    write(name, (w, h), components, drawings, ["gForceLateral"])


def horizon(name):
    """Sky over ground, the line between them rising and falling with the slope of the road, a
    ladder of degrees moving with it; a fixed mark in the middle, the grade under it."""
    s = 360
    c = s / 2
    k = 6.0                      # pixels a degree of slope
    world = (f"<rect x='-200' y='-400' width='760' height='{400 + c}' fill='#7aa7c7' fill-opacity='0.55'/>"
             f"<rect x='-200' y='{c}' width='760' height='600' fill='#6b4f32' fill-opacity='0.6'/>"
             f"<rect x='-200' y='{c - 1.5}' width='760' height='3' fill='#ffffff'/>")
    for deg in (-20, -15, -10, -5, 5, 10, 15, 20):
        y = c - deg * k
        half = 40 if deg % 10 == 0 else 22
        world += f"<rect x='{c - half}' y='{fmt(y - 1)}' width='{2 * half}' height='2' fill='#ffffff' fill-opacity='0.85'/>"
        if deg % 10 == 0:
            world += (f"<text x='{c + half + 8}' y='{fmt(y + 6)}' font-family='{FONT}' font-size='16' "
                      f"fill='#ffffff'>{abs(deg)}</text>")
    mark = (f"<path d='M{c - 90},{c} L{c - 34},{c} L{c - 20},{c + 14} M{c + 90},{c} L{c + 34},{c} L{c + 20},{c + 14}' "
            f"{stroke('accent', 6)} stroke-linecap='round' stroke-linejoin='round'/>"
            f"<circle cx='{c}' cy='{c}' r='5' {theme('accent')}/>")
    rim = (f"<rect x='3' y='3' width='{s - 6}' height='{s - 6}' rx='24' fill='none' stroke='#bdbdbd' stroke-opacity='0.7' stroke-width='5'/>")
    drawings = {"world.svg": svg(s, s, world), "mark.svg": svg(s, s, mark + rim)}
    # the road climbing: the horizon drops below the mark
    move = translate(0, 0, -20 * k, 20 * k, minValue=-20, maxValue=20, clip=[6, 6, s - 12, s - 12])
    components = [dict(image("world.svg", (0, 0, s, s), manipulations=[move]), channel="gradeAngle"),
                  image("mark.svg", (0, 0, s, s)),
                  dict(text("valueAndUnit", (c, s - 34), 28, bold=True, precision=0), channel="grade")]
    write(name, (s, s), components, drawings, ["gradeAngle", "grade"])


def pedal_offset(name, side):
    """A pedal seen from above, a line across it where the foot presses: to the outside or the
    inside of the middle by the platform center offset."""
    w, h = 240, 330
    cx = w / 2
    body = (f"M{cx - 62},70 Q{cx - 70},40 {cx - 40},30 L{cx + 40},30 Q{cx + 70},40 {cx + 62},70 "
            f"L{cx + 70},250 Q{cx + 70},276 {cx + 44},276 L{cx - 44},276 Q{cx - 70},276 {cx - 70},250 Z")
    spindle_x = cx + 70 if side == "left" else cx - 110
    plate_ = (f"<rect x='{spindle_x}' y='140' width='40' height='14' fill='#2a2a2a'/>"
              f"<path d='{body}' fill='#1e1e1e' fill-opacity='0.9'/>"
              f"<path d='{body}' fill='none' stroke='#9a9a9a' stroke-width='3'/>"
              f"<rect x='{cx - 36}' y='196' width='72' height='26' rx='4' fill='#000000' fill-opacity='0.5'/>")
    center = "".join(f"<rect x='{cx - 1.5}' y='{y}' width='3' height='10' fill='#ffffff'/>" for y in range(36, 272, 18))
    drawings = {"plate.svg": svg(w, h, plate_ + center),
                "line.svg": svg(w, h, f"<rect x='{cx - 3}' y='40' width='6' height='226' {theme('accent')}/>")}
    # outwards is away from the bike: to the left on the left pedal
    out = -1 if side == "left" else 1
    components = [image("plate.svg", (0, 0, w, h)),
                  image("line.svg", (0, 0, w, h), manipulations=[translate(-48 * out, 48 * out, minValue=-12, maxValue=12)]),
                  text("valueAndUnit", (cx, 306), 26, bold=True, precision=0, showPlus=True),
                  text("fixed", (24 if side == "left" else w - 24, 306), 26, "accent2", bold=True,
                       text="L" if side == "left" else "R")]
    channel = "leftPlatformCenterOffset" if side == "left" else "rightPlatformCenterOffset"
    write(name, (w, h), components, drawings, [channel])


def power_phase(name, side):
    """The turn of the crank as a ring, seen from that leg's side: an arc where the leg gives power
    and a stronger one where it gives most, each starting where it starts; the leg's power in the
    middle."""
    s, c = 300, 150
    l = side == "left"
    pre = "left" if l else "right"
    face = (f"<circle cx='{c}' cy='{c}' r='140' fill='@background' fill-opacity='0.5'/>"
            f"<path d='{ring_path(c, c, 128, 96, 0, 359.99)}' fill='#ffffff' fill-opacity='0.08'/>"
            f"<circle cx='{c}' cy='{c}' r='90' fill='#000000' fill-opacity='0.35'/>"
            f"<rect x='{c - 2}' y='4' width='4' height='26' fill='#ffffff' fill-opacity='0.8'/>"
            f"<rect x='{c - 2}' y='{s - 30}' width='4' height='26' fill='#ffffff' fill-opacity='0.8'/>")
    drawings = {"face.svg": svg(s, s, face),
                "phase.svg": svg(s, s, f"<path d='{ring_path(c, c, 128, 96, 0, 359.99)}' fill='@accent' fill-opacity='0.55'/>"),
                "peak.svg": svg(s, s, f"<path d='{ring_path(c, c, 128, 108, 0, 359.99)}' {theme('accent')}/>")}
    # the left crank seen from the left goes round the other way
    turn = -360 if l else 360
    def arc(file, kind):
        # turned to where it starts, then shown for as long as it lasts
        return group([dict(image(file, (0, 0, s, s), manipulations=[radial_clip(0, turn, (c, c)) | {"minValue": 0, "maxValue": 360}]),
                           channel=f"{pre}PowerPhase{kind}Length")],
                     [rotate(0, turn, (c, c), minValue=0, maxValue=360)]) | {"channel": f"{pre}PowerPhase{kind}Start"}
    components = [image("face.svg", (0, 0, s, s)), arc("phase.svg", ""), arc("peak.svg", "Peak"),
                  dict(text("value", (c, c - 6), 52, bold=True, precision=0), channel=f"{pre}Power"),
                  dict(text("unit", (c, c + 34), 20, "accent2"), channel=f"{pre}Power"),
                  text("fixed", (30 if l else s - 30, s - 26), 30, bold=True, text="L" if l else "R")]
    write(name, (s, s), components, drawings, [f"{pre}PowerPhaseStart"])


def pedals(name):
    """Both pedals with their platform center offsets, each leg's power under its pedal, and the
    balance between the legs on a bar in the middle."""
    w, h = 560, 360
    drawings, components = {}, []
    for side, x0 in (("left", 20), ("right", 300)):
        cx = x0 + 120
        body = (f"M{cx - 52},70 Q{cx - 60},44 {cx - 34},36 L{cx + 34},36 Q{cx + 60},44 {cx + 52},70 "
                f"L{cx + 58},230 Q{cx + 58},252 {cx + 36},252 L{cx - 36},252 Q{cx - 58},252 {cx - 58},230 Z")
        dashes = "".join(f"<rect x='{cx - 1.5}' y='{y}' width='3' height='9' fill='#ffffff'/>" for y in range(42, 248, 16))
        drawings[f"{side}.svg"] = svg(w, h, f"<path d='{body}' fill='#1e1e1e' fill-opacity='0.9'/>"
                                            f"<path d='{body}' fill='none' stroke='#9a9a9a' stroke-width='3'/>" + dashes)
        drawings[f"{side}-line.svg"] = svg(w, h, f"<rect x='{cx - 3}' y='44' width='6' height='204' {theme('accent')}/>")
        out = -1 if side == "left" else 1
        components += [image(f"{side}.svg", (0, 0, w, h)),
                       dict(image(f"{side}-line.svg", (0, 0, w, h), manipulations=[
                           translate(-40 * out, 40 * out, minValue=-12, maxValue=12)]), channel=f"{side}PlatformCenterOffset"),
                       dict(text("valueAndUnit", (cx, 280), 22, bold=True, precision=0, showPlus=True),
                            channel=f"{side}PlatformCenterOffset"),
                       dict(text("valueAndUnit", (cx, 312), 26, "accent", bold=True, precision=0), channel=f"{side}Power")]
    # the balance: the bar's split moves towards the weaker leg
    bar = (f"<rect x='200' y='334' width='160' height='12' rx='6' fill='@accent2' fill-opacity='0.5'/>")
    drawings["bar.svg"] = svg(w, h, bar)
    drawings["split.svg"] = svg(w, h, f"<rect x='278' y='326' width='4' height='28' {theme('foreground')}/>"
                                      f"<rect x='200' y='334' width='80' height='12' rx='6' {theme('accent')}/>")
    components += [image("bar.svg", (0, 0, w, h)),
                   dict(image("split.svg", (0, 0, w, h), manipulations=[
                       translate(-80, 80, minValue=0, maxValue=100, clip=[196, 320, 168, 40])]), channel="powerBalanceLeft"),
                   dict(text("valueAndUnit", (186, 340), 20, align="right", bold=True, precision=0), channel="powerBalanceLeft"),
                   text("fixed", (374, 340), 20, "accent2", align="left", bold=True, text="L | R")]
    write(name, (w, h), components, drawings, ["leftPower", "power"])


def g_dial(name):
    """A small dial of g on a fixed scale, a whole turn from -3 to 5 g, 45 degrees a g: 1 g, riding
    level, points to 9 o'clock. A thin silver rim, a see-through face, a needle on a knob."""
    c = 100
    low, high = -3, 5
    def angle(g):
        return -270 + (g - low) * 45
    defs, body = plate(c, c, 86, opacity=0.4)
    d, b = thin_metal_bezel(c, c, 98, 86)
    defs += d
    body += b
    scale = ""
    for q in range(-8, 21):           # every quarter g from -2 to 5, the whole ones longer
        g = q / 4
        a = angle(g)
        length, width, alpha = (12, 3, None) if q % 4 == 0 else (8, 1.4, 0.8) if q % 2 == 0 else (5, 1.2, 0.55)
        x0, y0 = polar(c, c, 85, a)
        x1, y1 = polar(c, c, 85 - length, a)
        scale += f"<path d='M{fmt(x0)},{fmt(y0)} L{fmt(x1)},{fmt(y1)}' {stroke('accent2', width, alpha)}/>"
    # between 5 and -2, where the scale ends: two thin lines
    scale += "".join(f"<path d='{ring_path(c, c, r + 1, r - 1, angle(5), angle(-2))}' fill='#ffffff' fill-opacity='0.6'/>"
                     for r in (82, 77))
    drawings = {"face.svg": svg(200, 200, body, defs), "scale.svg": svg(200, 200, scale),
                "needle.svg": svg(200, 200, f"<path d='M{c - 2.2},{c + 10} L{c - 2.2},{c - 78} L{c + 2.2},{c - 78} "
                                             f"L{c + 2.2},{c + 10} Z' {theme('accent')}/>"),
                "knob.svg": svg(200, 200, knob(c, c, 18))}
    components = [image("face.svg", (0, 0, 200, 200)), image("scale.svg", (0, 0, 200, 200))]
    for g in range(-2, 6):
        x, y = polar(c, c, 62, angle(g))
        components.append(text("fixed", (round(x, 1), round(y, 1)), 15, italic=True, text=str(g)))
    components += [text("unit", (c, 64), 14, "accent2", italic=True),
                   text("value", (c, c + 34), 18, bold=True, italic=True, precision=1),
                   image("needle.svg", (0, 0, 200, 200), manipulations=[
                       rotate(angle(low), angle(high), (c, c), minValue=low, maxValue=high)]),
                   image("knob.svg", (0, 0, 200, 200))]
    write(name, (200, 200), components, drawings, ["gForceVertical", "gForceLongitudinal", "gForceLateral"])


# --- batch 5: flying, places and clocks, cars ------------------------------

LCD = "DSEG7 Classic"


def lcd_text(auto, at, size, color, align="right", **extra):
    c = text(auto, at, size, color, align=align, **extra)
    c["font"]["family"] = LCD
    return c


def numbers_round(cx, cy, r, values, size, color="foreground", start=0, end=360, bold=False):
    """Fixed numbers evenly round a circle; with a whole turn the last is left out (it is the first)."""
    out = []
    count = len(values)
    span = end - start
    for i, v in enumerate(values):
        angle = start + span * i / (count if span % 360 == 0 else count - 1)
        x, y = polar(cx, cy, r, angle)
        out.append(text("fixed", (round(x, 1), round(y, 1)), size, color, bold=bold, text=str(v)))
    return out


def coordinates(name, decimal=False):
    """Latitude over longitude, as degrees, minutes and seconds or as decimal degrees."""
    w, h = 440, 110
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.45'/>"
              f"<rect x='0' y='0' width='5' height='{h}' {theme('accent')}/>")
    components = [image("plate.svg", (0, 0, w, h))]
    for row, (label, channel) in enumerate((("LAT", "positionLat"), ("LON", "positionLon"))):
        y = 32 + row * 46
        value = text("value", (w - 18, y), 34, align="right", bold=True, precision=6 if decimal else 1)
        if not decimal:
            value["format"] = "degreesMinutesSeconds"
        components += [text("fixed", (22, y), 22, "accent2", align="left", bold=True, text=label),
                       dict(value, channel=channel)]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_)}, ["positionLat", "positionLon"])


def clock(name):
    """An analog clock of the recording's own time, the date under its middle."""
    s, c = 400, 200
    defs, body = plate(c, c, 186, opacity=0.55)
    body += f"<circle cx='{c}' cy='{c}' r='186' fill='none' {theme('accent2', 'stroke')} stroke-width='4'/>"
    body += ticks(c, c, 0, 360, 61, 176, 8, 2, "foreground", skip_every=5, opacity=0.6)
    body += ticks(c, c, 0, 360, 13, 176, 20, 6, "foreground")
    drawings = {"face.svg": svg(s, s, body, defs),
                "hour.svg": svg(s, s, f"<path d='M{c - 8},{c + 22} L{c - 5},{c - 96} L{c},{c - 108} L{c + 5},{c - 96} "
                                      f"L{c + 8},{c + 22} Z' {theme('foreground')}/>"),
                "minute.svg": svg(s, s, f"<path d='M{c - 6},{c + 26} L{c - 3},{c - 150} L{c},{c - 160} L{c + 3},{c - 150} "
                                        f"L{c + 6},{c + 26} Z' {theme('foreground')}/>"),
                "second.svg": svg(s, s, f"<rect x='{c - 1.5}' y='{c - 166}' width='3' height='206' {theme('accent')}/>"
                                        f"<circle cx='{c}' cy='{c}' r='9' {theme('accent')}/>")}
    def hand(file, period):
        return image(file, (0, 0, s, s), manipulations=[rotate(0, 360, (c, c), minValue=0, maxValue=period, wrap=True)])
    components = [image("face.svg", (0, 0, s, s))]
    components += numbers_round(c, c, 134, [12] + list(range(1, 12)), 36, bold=True)
    components += [dict(text("value", (c, c + 74), 22, "accent2", bold=True), channel="date"),
                   hand("hour.svg", 43200), hand("minute.svg", 3600), hand("second.svg", 60)]
    write(name, (s, s), components, drawings, ["timeOfDay"])


def date_time(name):
    """The time of day large, the date over it: for a dashcam's corner."""
    w, h = 360, 120
    defs = ("<linearGradient id='fade' x1='0' y1='0' x2='1' y2='0'>"
            "<stop offset='0' stop-color='@background' stop-opacity='0.65'/>"
            "<stop offset='0.75' stop-color='@background' stop-opacity='0.5'/>"
            "<stop offset='1' stop-color='@background' stop-opacity='0'/></linearGradient>")
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' fill='url(#fade)'/>"
              f"<rect x='0' y='0' width='5' height='{h}' {theme('accent')}/>")
    components = [image("plate.svg", (0, 0, w, h)),
                  dict(text("value", (22, 30), 26, "accent2", align="left", bold=True), channel="date"),
                  dict(text("value", (20, 80), 58, align="left", bold=True), channel="timeOfDay")]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_, defs)}, ["timeOfDay", "date", "dateAndTime"])


MONO = "Fira Mono"

# a drone's flight: what its own screen shows, and the decimals worth reading (None: the channel's own)
DRONE_ROWS = [("speed", 1), ("heightAboveStart", 0), ("distanceFromStart", 0), ("verticalSpeed", None),
              ("elevation", 0), ("heading", 0)]


def data_list(name):
    """Labels down the left, values down the right, a thin line between the rows; all in a
    fixed-width font, so the numbers stand in columns."""
    rows = DRONE_ROWS
    w, step = 440, 44
    h = 24 + step * len(rows)
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.55'/>"
    plate_ += "".join(f"<rect x='16' y='{12 + step * i}' width='{w - 32}' height='1.5' fill='@accent2' fill-opacity='0.3'/>"
                      for i in range(1, len(rows)))
    components = [image("plate.svg", (0, 0, w, h))]
    for i, (channel, decimals) in enumerate(rows):
        y = 12 + step * i + step / 2
        label = dict(text("label", (18, y), 22, "accent2", align="left"), channel=channel)
        value = dict(text("valueAndUnit", (w - 18, y), 26, align="right", bold=True), channel=channel)
        if decimals is not None:
            value["precision"] = decimals
        for c in (label, value):
            c["font"]["family"] = MONO
        components += [label, value]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_)}, [channel for channel, _ in rows])


def lcd_panel(name):
    """A gray-green liquid crystal display in a dark case: four fields in seven-segment numbers,
    each with its name on a dark tab."""
    w, h = 460, 300
    ink, glass = "#1f2a1c", "#b7c4a2"
    fields = [("heightAboveStart", 24, 52), ("elevation", 240, 52), ("distanceFromStart", 24, 172), ("speed", 240, 172)]
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='26' fill='#2b2b2b'/>"
              f"<rect x='12' y='12' width='{w - 24}' height='{h - 24}' rx='18' fill='{glass}'/>"
              f"<rect x='12' y='12' width='{w - 24}' height='{h - 24}' rx='18' fill='none' stroke='#000000' "
              "stroke-opacity='0.35' stroke-width='3'/>")
    for _, x, y in fields:
        plate_ += f"<rect x='{x}' y='{y - 30}' width='176' height='24' rx='4' fill='{ink}'/>"
    components = [image("plate.svg", (0, 0, w, h))]
    for channel, x, y in fields:
        components += [dict(text("label", (x + 8, y - 18), 16, glass, align="left", bold=True, upperCase=True), channel=channel),
                       dict(lcd_text("value", (x + 156, y + 46), 48, ink, precision=0), channel=channel),
                       dict(text("unit", (x + 162, y + 62), 20, ink, align="left", bold=True), channel=channel)]
    write(name, (w, h), components, {"plate.svg": svg(w, h, plate_)}, ["heightAboveStart", "elevation", "speed"])


def led_bars(name):
    """Rows of light segments from green through yellow to red, each lit up to its value, with the
    value in seven-segment numbers before it."""
    rows = ["speed", "heightAboveStart", "distanceFromStart"]
    seg, gap, x0 = 14, 4, 168
    count = 22
    w = x0 + count * (seg + gap) + 16
    rh = 52
    h = rh * len(rows) + 12
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='#000000' fill-opacity='0.6'/>"
    dim, lit = "", ""
    for r in range(len(rows)):
        y = 12 + r * rh
        for i in range(count):
            x = x0 + i * (seg + gap)
            color = "#3ddc4a" if i < count * 0.6 else "#f5d22e" if i < count * 0.85 else "#ff3b30"
            dim += f"<rect x='{x}' y='{y}' width='{seg}' height='{rh - 18}' rx='2' fill='{color}' fill-opacity='0.16'/>"
            lit += f"<rect x='{x}' y='{y}' width='{seg}' height='{rh - 18}' rx='2' fill='{color}'/>"
    drawings = {"plate.svg": svg(w, h, plate_ + dim), "lit.svg": svg(w, h, lit)}
    components = [image("plate.svg", (0, 0, w, h))]
    for r, channel in enumerate(rows):
        y = 12 + r * rh
        clip = {"type": "widthClip", "minX": x0, "maxX": x0 + count * (seg + gap) - gap, "clip": [0, y - 2, w, rh - 14]}
        components += [dict(image("lit.svg", (0, 0, w, h), manipulations=[clip]), channel=channel),
                       dict(lcd_text("value", (118, y + 18), 26, "accent", precision=0), channel=channel),
                       dict(text("unit", (124, y + 18), 18, "accent2", align="left", bold=True), channel=channel)]
    write(name, (w, h), components, drawings, rows)


# heart rate zones as beats a minute: half, 60, 70, 80 and 90 % of a maximum of 190
HEART_ZONES = [95, 114, 133, 152, 171]


def heart_zones(name):
    """Five blocks, gray, blue, green, orange and red, lit up to the zone the heart is in; the
    rate beside them."""
    w, h = 460, 100
    colors = ["#9e9e9e", "#3d8bfd", "#36c35a", "#ff9f1a", "#ff3b30"]
    bw, gap, x0, y0 = 50, 6, 20, 46
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='6' fill='@background' fill-opacity='0.45'/>"
    dim, lit = "", ""
    for i, color in enumerate(colors):
        x = x0 + i * (bw + gap)
        dim += f"<rect x='{x}' y='{y0}' width='{bw}' height='34' rx='3' fill='{color}' fill-opacity='0.2'/>"
        lit += f"<rect x='{x}' y='{y0}' width='{bw}' height='34' rx='3' fill='{color}'/>"
    end = x0 + 5 * (bw + gap)
    # whole blocks: the place along the bar jumps at each zone's start
    curve = [[0, 0]]
    for i, start in enumerate(HEART_ZONES):
        curve += [[start - 0.01, i / 5], [start, (i + 1) / 5]]
    curve.append([250, 1])
    clip = {"type": "widthClip", "minX": x0, "maxX": end, "minValue": 0, "maxValue": 250, "curve": curve}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("lit.svg", (0, 0, w, h), manipulations=[clip]),
                  text("label", (x0, 24), 20, "accent2", align="left", upperCase=True)]
    components += [text("fixed", (x0 + i * (bw + gap) + bw / 2, y0 + 17), 18, "#ffffff", bold=True, text=f"Z{i + 1}")
                   for i in range(5)]
    components += [text("value", (w - 70, 56), 50, align="right", bold=True, precision=0),
                   text("unit", (w - 64, 66), 20, "accent2", align="left")]
    drawings = {"plate.svg": svg(w, h, plate_ + dim), "lit.svg": svg(w, h, lit)}
    write(name, (w, h), components, drawings, ["heartRate"])


def instrument_case(s, c, r_face):
    """A square black instrument case with rounded corners and four screws, a round face in it."""
    defs, bezel = metal_bezel(c, c, r_face + 14, r_face, gid="bezel")
    body = (f"<rect x='4' y='4' width='{s - 8}' height='{s - 8}' rx='34' fill='#1b1b1b' fill-opacity='0.92'/>"
            + "".join(f"<circle cx='{x}' cy='{y}' r='9' fill='#555555'/><path d='M{x - 6},{y} L{x + 6},{y}' "
                      "stroke='#1b1b1b' stroke-width='2.5'/>" for x in (30, s - 30) for y in (30, s - 30))
            + f"<circle cx='{c}' cy='{c}' r='{r_face}' fill='#0d0d0d'/>" + bezel)
    return defs, body


def altimeter(name):
    """A pilot's altimeter: numbers 0 to 9 round the face, a long hand for hundreds, a short one for
    thousands, a thin one with a triangle for tens of thousands, and the height in a window."""
    s, c = 400, 200
    defs, body = instrument_case(s, c, 170)
    body += ticks(c, c, 0, 360, 51, 166, 10, 2, "foreground", skip_every=5)
    body += ticks(c, c, 0, 360, 11, 166, 22, 5, "foreground")
    body += f"<rect x='{c - 52}' y='{c + 56}' width='104' height='38' rx='3' fill='#000000' stroke='#777777' stroke-width='2'/>"
    drawings = {"face.svg": svg(s, s, body, defs),
                "ten.svg": svg(s, s, f"<rect x='{c - 1.5}' y='{c - 150}' width='3' height='150' fill='#ffffff'/>"
                                     f"<path d='M{c},{c - 168} L{c - 9},{c - 148} L{c + 9},{c - 148} Z' fill='#ffffff'/>"),
                "thousand.svg": svg(s, s, f"<path d='M{c - 9},{c + 16} L{c - 9},{c - 70} L{c},{c - 92} L{c + 9},{c - 70} "
                                          f"L{c + 9},{c + 16} Z' fill='#ffffff'/>"),
                "hundred.svg": svg(s, s, f"<path d='M{c - 5},{c + 26} L{c - 5},{c - 140} L{c},{c - 156} L{c + 5},{c - 140} "
                                         f"L{c + 5},{c + 26} Z' fill='#ffffff'/><circle cx='{c}' cy='{c}' r='12' fill='#333333'/>")}
    def hand(file, per_turn):
        return image(file, (0, 0, s, s), manipulations=[rotate(0, 360, (c, c), minValue=0, maxValue=per_turn, wrap=True)])
    components = [image("face.svg", (0, 0, s, s))]
    components += numbers_round(c, c, 126, list(range(10)), 38, "#ffffff", bold=True)
    components += [text("unit", (c, c + 38), 18, "#bbbbbb", upperCase=True),
                   text("label", (c, c - 56), 18, "#bbbbbb", upperCase=True),
                   text("value", (c + 46, c + 75), 26, "#ffffff", align="right", bold=True, precision=0),
                   hand("ten.svg", 100000), hand("thousand.svg", 10000), hand("hundred.svg", 1000)]
    write(name, (s, s), components, drawings, ["elevation", "heightAboveStart"])


def airspeed(name):
    """An airspeed dial: the scale nearly a whole turn, and on it the colored arcs pilots know:
    green in the middle, yellow towards the top, a red line at the end. Placed by their share of
    the scale, not by an aircraft's speeds."""
    s, c = 400, 200
    start, end = 30, 330
    defs, body = instrument_case(s, c, 170)
    def at(f):
        return start + (end - start) * f
    body += (f"<path d='{ring_path(c, c, 166, 152, at(0.2), at(0.72))}' fill='#2fbf4a'/>"
             f"<path d='{ring_path(c, c, 166, 152, at(0.72), at(0.9))}' fill='#f2c522'/>"
             f"<path d='{ring_path(c, c, 168, 140, at(0.9) - 0.8, at(0.9) + 0.8)}' fill='#ff2a2a'/>")
    body += ticks(c, c, start, end, 41, 166, 10, 2, "foreground") + ticks(c, c, start, end, 9, 166, 22, 4.5, "foreground")
    drawings = {"face.svg": svg(s, s, body, defs),
                "needle.svg": svg(s, s, f"<path d='M{c - 6},{c + 30} L{c - 4},{c - 120} L{c},{c - 160} L{c + 4},{c - 120} "
                                        f"L{c + 6},{c + 30} Z' fill='#ffffff'/><circle cx='{c}' cy='{c}' r='14' fill='#333333'/>")}
    components = [image("face.svg", (0, 0, s, s))]
    components += markings(c, c, 118, start, end, 9, 28, "#ffffff")
    components += [text("label", (c, c - 52), 20, "#bbbbbb", upperCase=True),
                   text("unit", (c, c + 56), 20, "#bbbbbb", upperCase=True),
                   image("needle.svg", (0, 0, s, s), manipulations=[rotate(start, end, (c, c))])]
    write(name, (s, s), components, drawings, ["speed"])


def vertical_speed(name, feet=False):
    """A pilot's vertical speed indicator: level flight points to 9 o'clock, climbing turns the
    needle up, sinking turns it down, as far as 10 m/s (2000 ft/min) either way."""
    s, c = 400, 200
    defs, body = instrument_case(s, c, 170)
    body += ticks(c, c, -260, 80, 41, 166, 10, 2, "foreground") + ticks(c, c, -260, 80, 9, 166, 24, 4.5, "foreground")
    # UP and DN arrows by the middle mark
    body += (f"<path d='M{c - 90},{c - 30} L{c - 80},{c - 44} L{c - 70},{c - 30} Z' fill='#ffffff'/>"
             f"<path d='M{c - 90},{c + 30} L{c - 80},{c + 44} L{c - 70},{c + 30} Z' fill='#ffffff'/>")
    drawings = {"face.svg": svg(s, s, body, defs),
                "needle.svg": svg(s, s, f"<path d='M{c - 6},{c + 30} L{c - 4},{c - 120} L{c},{c - 160} L{c + 4},{c - 120} "
                                        f"L{c + 6},{c + 30} Z' fill='#ffffff'/><circle cx='{c}' cy='{c}' r='14' fill='#333333'/>")}
    top = 2000 if feet else 10
    values = [0, 0.5, 1, 1.5, 2, 1.5, 1, 0.5] if feet else [0, 2.5, 5, 7.5, 10, 7.5, 5, 2.5]
    components = [image("face.svg", (0, 0, s, s))]
    # from level (9 o'clock) up the left, over the top and down the right to the greatest climb, and the same below
    for i, v in enumerate(values):
        angle = -90 + i * 42.5 if i <= 4 else -90 - (8 - i) * 42.5
        x, y = polar(c, c, 120, angle)
        components.append(text("fixed", (round(x, 1), round(y, 1)), 28, "#ffffff", bold=True,
                               text=fmt(v)))
    components += [text("fixed", (c - 34, c - 30), 18, "#bbbbbb", bold=True, text="UP"),
                   text("fixed", (c - 34, c + 30), 18, "#bbbbbb", bold=True, text="DN"),
                   text("fixed", (c + 40, c - 34), 16, "#bbbbbb", text="1000 FT/MIN" if feet else "m/s"),
                   dict(text("valueAndUnit", (c + 40, c + 40), 24, "#ffffff", bold=True, showPlus=True), channel="verticalSpeed"),
                   dict(image("needle.svg", (0, 0, s, s), manipulations=[
                       rotate(-260, 80, (c, c), minValue=-top, maxValue=top)]), channel="verticalSpeed", unit="ft/min" if feet else "m/s")]
    write(name, (s, s), components, drawings, ["verticalSpeed"])


def turn_coordinator(name):
    """An airplane seen from behind that banks with the lean, over marks for level and for a
    standard turn; a ball in a tube under it for the sideways force."""
    s, c = 400, 200
    defs, body = instrument_case(s, c, 170)
    for a in (-90, 90, -110, 110):
        x0, y0 = polar(c, c, 166, a)
        x1, y1 = polar(c, c, 140, a)
        body += f"<path d='M{fmt(x0)},{fmt(y0)} L{fmt(x1)},{fmt(y1)}' stroke='#ffffff' stroke-width='6'/>"
    tube_y = c + 84
    body += (f"<rect x='{c - 80}' y='{tube_y - 16}' width='160' height='32' rx='16' fill='#2a2a2a' stroke='#888888' stroke-width='2'/>"
             f"<rect x='{c - 20}' y='{tube_y - 18}' width='3' height='36' fill='#dddddd'/>"
             f"<rect x='{c + 17}' y='{tube_y - 18}' width='3' height='36' fill='#dddddd'/>")
    plane = (f"<path d='M{c - 130},{c - 4} L{c - 30},{c - 8} Q{c},{c - 34} {c + 30},{c - 8} L{c + 130},{c - 4} "
             f"L{c + 130},{c + 6} L{c + 30},{c + 8} Q{c},{c + 26} {c - 30},{c + 8} L{c - 130},{c + 6} Z' fill='#ffffff'/>"
             f"<rect x='{c - 3}' y='{c - 54}' width='6' height='30' fill='#ffffff'/>"
             f"<circle cx='{c}' cy='{c}' r='12' fill='#333333' stroke='#ffffff' stroke-width='3'/>")
    drawings = {"face.svg": svg(s, s, body, defs), "plane.svg": svg(s, s, plane),
                "ball.svg": svg(s, s, f"<circle cx='{c}' cy='{tube_y}' r='13' fill='#111111' stroke='#cccccc' stroke-width='2'/>")}
    components = [image("face.svg", (0, 0, s, s)),
                  text("fixed", (c - 128, c + 58), 26, "#ffffff", bold=True, text="L"),
                  text("fixed", (c + 128, c + 58), 26, "#ffffff", bold=True, text="R"),
                  dict(image("ball.svg", (0, 0, s, s), manipulations=[translate(-62, 62, minValue=-0.5, maxValue=0.5)]),
                       channel="gForceLateral"),
                  dict(image("plane.svg", (0, 0, s, s), manipulations=[rotate(-45, 45, (c, c), minValue=-45, maxValue=45)]),
                       channel="leanAngle"),
                  dict(text("valueAndUnit", (c, c - 100), 22, "#bbbbbb", precision=0), channel="leanAngle")]
    write(name, (s, s), components, drawings, ["leanAngle"])


def skydive_altimeter(name, metric=False):
    """A skydiver's altimeter: a large white face, one turn of the hand for 12 000 ft (4 km), the
    height to open in yellow and red below 4000 and 2500 ft (1.2 and 0.8 km)."""
    s, c = 400, 200
    top = 4000 if metric else 12000
    def at(v):
        return v / top * 360
    yellow, red = (1200, 800) if metric else (4000, 2500)
    face = (f"<circle cx='{c}' cy='{c}' r='192' fill='#222222'/>"
            f"<circle cx='{c}' cy='{c}' r='180' fill='#f4f4f4'/>"
            f"<path d='{ring_path(c, c, 180, 112, at(red), at(yellow))}' fill='#ffc400'/>"
            f"<path d='{ring_path(c, c, 180, 112, 0.01, at(red))}' fill='#ff2a1a'/>")
    step = 200 if metric else 500
    face += ticks(c, c, 0, 360, top // step + 1, 180, 14, 2.5, "foreground", opacity=1).replace("@foreground", "#111111")
    face += ticks(c, c, 0, 360, (4 if metric else 12) + 1, 180, 30, 6, "foreground", opacity=1).replace("@foreground", "#111111")
    hand = (f"<path d='M{c - 7},{c + 30} L{c - 3},{c - 160} L{c},{c - 172} L{c + 3},{c - 160} L{c + 7},{c + 30} Z' "
            f"fill='#111111'/><circle cx='{c}' cy='{c}' r='16' fill='#111111'/>")
    drawings = {"face.svg": svg(s, s, face), "hand.svg": svg(s, s, hand)}
    components = [image("face.svg", (0, 0, s, s))]
    components += numbers_round(c, c, 140, list(range(4 if metric else 12)), 40, "#111111", bold=True)
    components += [text("fixed", (c, c + 54), 18, "#333333", bold=True, text="KM" if metric else "× 1000 FT"),
                   dict(image("hand.svg", (0, 0, s, s), manipulations=[rotate(0, 360, (c, c), minValue=0, maxValue=top)]),
                        unit="m" if metric else "ft")]
    write(name, (s, s), components, drawings, ["heightAboveStart", "elevation"])


def glide_bar(name):
    """A tall bar, red at the bottom through yellow to green at the top, filling up with the glide
    ratio; the ratio over it."""
    w, h = 130, 420
    top, bottom = 70, 370
    defs = ("<linearGradient id='glide' x1='0' y1='1' x2='0' y2='0'>"
            "<stop offset='0' stop-color='#ff3b30'/><stop offset='0.45' stop-color='#f5d22e'/>"
            "<stop offset='1' stop-color='#36c35a'/></linearGradient>")
    plate_ = (f"<rect x='0' y='0' width='{w}' height='{h}' rx='10' fill='@background' fill-opacity='0.6'/>"
              f"<rect x='35' y='{top}' width='60' height='{bottom - top}' rx='4' fill='#ffffff' fill-opacity='0.12'/>")
    bar = f"<rect x='35' y='{top}' width='60' height='{bottom - top}' rx='4' fill='url(#glide)'/>"
    drawings = {"plate.svg": svg(w, h, plate_), "bar.svg": svg(w, h, bar, defs)}
    components = [image("plate.svg", (0, 0, w, h)),
                  image("bar.svg", (0, 0, w, h), manipulations=[
                      {"type": "heightClip", "minY": bottom, "maxY": top, "minValue": 0, "maxValue": 4}]),
                  text("value", (w / 2, 38), 40, bold=True, italic=True, precision=1),
                  text("label", (w / 2, 396), 18, "accent2", bold=True)]
    write(name, (w, h), components, drawings, ["glideRatio"])


def rev_bar(name):
    """A race car's rev band: segments rising from the left in a curve, green, then yellow, then red
    near the limit, lit up to the engine speed; the gear big at the right end, the speed under it."""
    w, h = 560, 170
    count = 26
    seg_dim, seg_lit = "", ""
    for i in range(count):
        f = i / (count - 1)
        x = 20 + i * 15.6
        top = 96 - 70 * f ** 1.6
        color = "#3ddc4a" if f < 0.6 else "#f5d22e" if f < 0.85 else "#ff3b30"
        path = f"M{fmt(x)},{fmt(top)} L{fmt(x + 11)},{fmt(top - 3)} L{fmt(x + 11)},112 L{fmt(x)},112 Z"
        seg_dim += f"<path d='{path}' fill='{color}' fill-opacity='0.18'/>"
        seg_lit += f"<path d='{path}' fill='{color}'/>"
    plate_ = (f"<path d='M0,20 Q0,0 20,0 L{w - 20},0 Q{w},0 {w},20 L{w},{h - 20} Q{w},{h} {w - 20},{h} L20,{h} "
              f"Q0,{h} 0,{h - 20} Z' fill='#000000' fill-opacity='0.6'/>"
              f"<rect x='{w - 140}' y='14' width='124' height='{h - 28}' rx='10' fill='#ffffff' fill-opacity='0.08'/>")
    drawings = {"plate.svg": svg(w, h, plate_ + seg_dim), "lit.svg": svg(w, h, seg_lit)}
    end = 20 + (count - 1) * 15.6 + 11
    components = [image("plate.svg", (0, 0, w, h)),
                  image("lit.svg", (0, 0, w, h), manipulations=[{"type": "widthClip", "minX": 20, "maxX": end}]),
                  text("valueAndUnit", (20, 142), 24, "accent2", align="left", bold=True, italic=True, precision=0),
                  dict(text("value", (w - 78, 78), 96, bold=True, precision=0, hideWhenUnknown=True), channel="gear"),
                  dict(text("valueAndUnit", (w - 78, 146), 24, "accent", bold=True, precision=0), channel="speed")]
    write(name, (w, h), components, drawings, ["engineRpm"])


def throttle_brake(name):
    """Two bars: the throttle filling green, the brake filling red, each with its name on it."""
    w, h = 300, 150
    rows = (("THROTTLE", "throttlePosition", "#2fbf4a", 18, 0, 100), ("BRAKE", "braking", "#ff3b30", 84, 0, 1))
    plate_ = f"<rect x='0' y='0' width='{w}' height='{h}' rx='8' fill='@background' fill-opacity='0.45'/>"
    for _, _, _, y, _, _ in rows:
        plate_ += f"<rect x='14' y='{y}' width='{w - 28}' height='48' rx='6' fill='#ffffff' fill-opacity='0.85'/>"
    drawings = {"plate.svg": svg(w, h, plate_)}
    components = [image("plate.svg", (0, 0, w, h))]
    for label, channel, color, y, low, high in rows:
        file = f"{label.lower()}.svg"
        drawings[file] = svg(w, h, f"<rect x='14' y='{y}' width='{w - 28}' height='48' rx='6' fill='{color}'/>")
        components += [dict(image(file, (0, 0, w, h), manipulations=[
                           {"type": "widthClip", "minX": 14, "maxX": w - 14, "minValue": low, "maxValue": high}]), channel=channel),
                       text("fixed", (w / 2, y + 25), 32, "#2a2a2a", bold=True, text=label)]
    write(name, (w, h), components, drawings, ["throttlePosition", "braking"])


def steering_wheel(name):
    """A steering wheel that turns with the steering angle, a mark at its top, the angle under it."""
    s, c = 400, 190
    rim = (f"<circle cx='{c + 10}' cy='{c}' r='160' fill='none' stroke='#1c1c1c' stroke-width='34'/>"
           f"<circle cx='{c + 10}' cy='{c}' r='160' fill='none' stroke='#ffffff' stroke-opacity='0.12' stroke-width='2'/>"
           f"<path d='M{c + 10 - 140},{c + 10} L{c + 10 - 40},{c + 26} L{c + 10 - 28},{c + 130} L{c + 10 + 28},{c + 130} "
           f"L{c + 10 + 40},{c + 26} L{c + 10 + 140},{c + 10} L{c + 10 + 140},{c - 16} L{c + 10 - 140},{c - 16} Z' fill='#2a2a2a'/>"
           f"<circle cx='{c + 10}' cy='{c + 6}' r='46' fill='#3a3a3a' stroke='#8a8a8a' stroke-width='3'/>"
           f"<rect x='{c + 10 - 7}' y='{c - 178}' width='14' height='36' rx='3' {theme('accent')}/>")
    cx = c + 10
    drawings = {"wheel.svg": svg(s, s, rim)}
    components = [image("wheel.svg", (0, 0, s, s), manipulations=[rotate(-540, 540, (cx, c), minValue=-540, maxValue=540)]),
                  text("value", (cx + 8, s - 14), 26, align="right", bold=True, precision=0, showPlus=True),
                  text("fixed", (cx + 10, s - 14), 26, align="left", bold=True, text="°")]
    write(name, (s, s), components, drawings, ["steeringAngle"])


def corner_dial(name):
    """A quarter of a dial for the picture's lower right corner: the scale round its edge from the
    left up to the top, a band filling up along it, the value large inside and the height under it."""
    s = 400
    px, py = 380, 380                        # the pivot, at the corner
    r_out, r_in = 360, 318
    start, end = -85, -5                     # 5 degrees in from each edge, so the end numbers fit
    face = (f"<path d='M{px},{py} L{px - 372},{py} A372,372 0 0 1 {px},{py - 372} Z' fill='@background' fill-opacity='0.55'/>"
            f"<path d='{ring_path(px, py, r_out, r_in, start, end)}' fill='#ffffff' fill-opacity='0.1'/>")
    face += ticks(px, py, start, end, 31, r_in - 4, 12, 2, "foreground", opacity=0.6) + ticks(px, py, start, end, 7, r_in - 4, 26, 4, "foreground")
    drawings = {"face.svg": svg(s, s, face),
                "band.svg": svg(s, s, f"<path d='{ring_path(px, py, r_out, r_in, start, end)}' {theme('accent')}/>")}
    components = [image("face.svg", (0, 0, s, s)),
                  image("band.svg", (0, 0, s, s), manipulations=[radial_clip(start, end, (px, py))])]
    components += markings(px, py, r_in - 52, start, end, 7, 26, italic=True)
    components += [text("value", (300, 270), 84, bold=True, italic=True, precision=0, align="right"),
                   text("unit", (308, 284), 26, "accent2", italic=True, align="left"),
                   dict(text("valueAndUnit", (360, 340), 30, "accent", bold=True, precision=0, align="right"), channel="elevation")]
    write(name, (s, s), components, drawings, ["speed"])


def skinned_dial(name, skin):
    """A round speedometer in a look of its own: carbon fiber, a cream face with a brass rim, or a
    blue neon ring."""
    s, c = 400, 200
    defs, body = "", ""
    ink, needle_color, label_color = "#ffffff", "#ff3020", "#ffffff"
    if skin == "carbon":
        d, b = metal_bezel(c, c, 196, 172, gid="chrome")
        defs += d + ("<linearGradient id='weave' x1='0' y1='0' x2='1' y2='1'>"
                     "<stop offset='0' stop-color='#3a3a3a'/><stop offset='1' stop-color='#151515'/></linearGradient>")
        body += f"<circle cx='{c}' cy='{c}' r='172' fill='#111111'/>"
        cells = []
        for gx in range(28, 372, 16):
            for gy in range(28, 372, 16):
                if (gx - c) ** 2 + (gy - c) ** 2 < 168 ** 2:
                    tall = ((gx + gy) // 16) % 2
                    cells.append(f"<rect x='{gx}' y='{gy}' width='{14 if tall else 7}' height='{7 if tall else 14}' fill='url(#weave)'/>")
        body += "".join(cells) + b
    elif skin == "white":
        defs += ("<linearGradient id='brass' x1='0' y1='0' x2='1' y2='1'>"
                 "<stop offset='0' stop-color='#f6e3a1'/><stop offset='0.5' stop-color='#a9822f'/>"
                 "<stop offset='1' stop-color='#e8cf7a'/></linearGradient>"
                 "<radialGradient id='cream' cx='0.5' cy='0.4' r='0.7'>"
                 "<stop offset='0' stop-color='#fffdf5'/><stop offset='1' stop-color='#e9e1cc'/></radialGradient>")
        body += (f"<circle cx='{c}' cy='{c}' r='194' fill='#1a1a1a'/><circle cx='{c}' cy='{c}' r='186' fill='url(#brass)'/>"
                 f"<circle cx='{c}' cy='{c}' r='170' fill='url(#cream)'/>")
        ink, needle_color, label_color = "#1c1c1c", "#1c1c1c", "#1c1c1c"
    else:   # neon
        defs += ("<radialGradient id='deep' cx='0.5' cy='0.5' r='0.5'>"
                 "<stop offset='0' stop-color='#000000'/><stop offset='0.8' stop-color='#05121f'/>"
                 "<stop offset='1' stop-color='#0a3a66'/></radialGradient>")
        body += (f"<circle cx='{c}' cy='{c}' r='194' fill='#101418'/>"
                 f"<circle cx='{c}' cy='{c}' r='186' fill='none' stroke='#b9c3cc' stroke-width='8'/>"
                 f"<circle cx='{c}' cy='{c}' r='176' fill='url(#deep)'/>"
                 + "".join(f"<circle cx='{c}' cy='{c}' r='{r}' fill='none' stroke='#29a3ff' stroke-opacity='{o}' stroke-width='{wd}'/>"
                           for r, o, wd in ((168, 0.25, 12), (168, 0.6, 5), (168, 1, 2))))
        ink, needle_color, label_color = "#bfe6ff", "#ffb020", "#29a3ff"
    scale = (ticks(c, c, *SWEEP, 41, 166, 10, 2, "foreground", skip_every=5, opacity=1)
             + ticks(c, c, *SWEEP, 9, 166, 22, 5, "foreground", opacity=1)).replace("@foreground", ink)
    needle_ = (f"<path d='M{c - 6},{c + 34} L{c - 2},{c - 150} L{c + 2},{c - 150} L{c + 6},{c + 34} Z' fill='{needle_color}'/>"
               f"<circle cx='{c}' cy='{c}' r='18' fill='#2a2a2a' stroke='#9a9a9a' stroke-width='3'/>")
    drawings = {"face.svg": svg(s, s, body, defs), "scale.svg": svg(s, s, scale), "needle.svg": svg(s, s, needle_)}
    components = [image("face.svg", (0, 0, s, s)), image("scale.svg", (0, 0, s, s))]
    components += markings(c, c, 122, *SWEEP, 9, 30, ink, italic=skin != "white")
    components += [text("unit", (c, c + 60), 24, label_color, bold=True, upperCase=True),
                   text("value", (c, c + 110), 40, ink, bold=True, precision=0),
                   image("needle.svg", (0, 0, s, s), manipulations=[rotate(*SWEEP, (c, c))])]
    write(name, (s, s), components, drawings, ROUND_TYPES)


def main():
    os.makedirs(GAUGES, exist_ok=True)
    # numbers every major tick, the needle only outside the inner disc
    # no rim: long ticks reaching a little past the face's edge, the thin ones see-through
    round_dial("Dial", bezel=None, needle_style="outer", labels=13, label_radius=124, label_size=19, value_y=196,
               tick_outer=171, major_length=32, minor_length=18, minor_width=1.2, minor_opacity=0.5,
               needle_base=75, needle_tip=164)
    # a thin rim, the ticks reaching out over a shade to it, the thin ones see-through
    metal_ticks = dict(bezel="thin metal", tick_outer=168, major_length=30, minor_length=18, minor_width=1.2,
                       minor_opacity=0.5)
    round_dial("Dial metal", sweep="silver", needle_style="outer", labels=13, label_radius=124, label_size=19,
               value_y=196, needle_base=75, needle_tip=168, needle_inverted=True, **metal_ticks)
    round_dial("Dial metal arc", sweep="silver+accent", needle_style="pointer", labels=13, label_radius=124,
               label_size=19, value_y=186, second_readout=True, needle_base=75, needle_tip=168, **metal_ticks)
    round_dial("Dial ring", bezel=None, labels=7, needle_style="outer", unit_caps=True, value_size=72,
               major_length=18, minor_length=14, minor_width=1.2, minor_opacity=0.5, needle_base=75)
    # the value low, clear of the needle, which starts in the middle without a pin
    round_dial("Dial sport", bezel="shade", face="sport", needle_style="glow", inner_disc=False, value_y=284,
               value_size=60, unit_gap=0.6, major_length=18, minor_length=14, minor_width=1.2, minor_opacity=0.5,
               tick_outer=168)
    round_dial("Dial glass", bezel="rim", gloss_on="half", needle_style="taper", inner_disc=False, labels=13,
               label_radius=130, label_size=26, label_italic=False, value_y=300, value_size=50, unit_gap=0.6,
               tick_outer=165, major_length=11, minor_length=7, minor_width=1.2, minor_opacity=0.5)
    segmented_dial("Dial small")
    small_metal_dial("Dial small metal")
    open_arc("Open arc")
    compass("Compass rose")
    wind("Wind")
    gear("Gear")
    cassette("Cassette")
    heart("Heart")
    tile("Tile")
    tile("Tile speed", "speed", ["speed"])
    tile("Tile elevation", "elevation", ["elevation"])
    tile("Tile heading", "heading", ["heading"])
    tile("Tile grade", "grade", ["grade"])
    tile("Tile cadence", "arc", ["cadence", "power", "engineRpm", "heartRate"])
    ride_cluster("Ride cluster")
    ride_cluster("Ride cluster woman", RiderWoman)
    ride_cluster_power("Ride cluster power")
    graph("Graph")
    graph_pair("Graph pair")
    progress("Progress")
    progress("Progress woman", RiderWoman)
    climb_wedge("Climb wedge")
    column("Column glass")
    crank("Crank")
    map_gauge("Route map arrow", lap=False)
    map_gauge("Lap map arrow", lap=True)
    map_gauge("Route map streets", lap=False, streets=True)
    map_gauge("Lap map streets", lap=True, streets=True)
    map_gauge("Route map close-up", lap=False, span=600)
    map_gauge("Route map streets close-up", lap=False, streets=True, span=600)
    half_dial("Half dial left", "left")
    half_dial("Half dial right", "right")
    tape("Tape elevation")
    g_rings("G-force rings")
    g_plot("G-plot")
    lean_angle("Lean angle")
    run_cluster("Run cluster")
    run_cluster("Run cluster woman", RunnerWoman)
    pace_readout("Pace")
    pace_readout("Pace woman", RunnerWoman)
    side_arc("Side arc right", "right")
    side_arc("Side arc left", "left")
    crown_arc("Crown arc")
    crown_arc("Crown arc centered", centerd=True)
    side_arc("Side arc centered", "right", centerd=True)
    compass_ring("Compass ring")
    heading_tape("Heading tape")
    readout_right("Readout right")
    readout_right("Lap time right", duration=True)
    slant_readout("Slant readout")
    pill_readout("Pill readout")
    accel_bar("Accel bar")
    thermometer("Thermometer")
    heart_pulse("Heart pulse")
    odometer("Odometer")
    circle_readout("Circle readout")
    ring_readout("Ring readout")
    column_scale("Column scale")
    dome("Dome")
    dial_notched("Dial notched")
    dial_pair("Dial pair")
    half_round("Half round")
    segment_ring("Segment ring")
    dial_fill("Dial fill")
    open_arc_thin("Open arc thin")
    graph_window("Graph window")
    field_box("Field box")
    label_plate("Label plate")
    grid_level("Grid level")
    tile_bar("Tile bar")
    skid_ball("Skid ball")
    horizon("Horizon")
    pedal_offset("Pedal offset left", "left")
    pedal_offset("Pedal offset right", "right")
    power_phase("Power phase left", "left")
    power_phase("Power phase right", "right")
    pedals("Pedals")
    g_dial("Dial g")
    lap_table("Lap table")
    sector_bar("Sector bar")
    coordinates("Coordinates")
    coordinates("Coordinates decimal", decimal=True)
    clock("Clock")
    date_time("Date and time")
    data_list("Data list")
    lcd_panel("LCD panel")
    led_bars("LED bars")
    heart_zones("Heart zones")
    altimeter("Altimeter")
    airspeed("Airspeed")
    vertical_speed("Vertical speed")
    vertical_speed("Vertical speed feet", feet=True)
    turn_coordinator("Turn coordinator")
    skydive_altimeter("Skydive altimeter")
    skydive_altimeter("Skydive altimeter metric", metric=True)
    glide_bar("Glide ratio bar")
    rev_bar("Rev bar")
    throttle_brake("Throttle and brake")
    steering_wheel("Steering wheel")
    corner_dial("Corner dial")
    skinned_dial("Dial carbon", "carbon")
    skinned_dial("Dial white", "white")
    skinned_dial("Dial neon", "neon")


if __name__ == "__main__":
    main()
