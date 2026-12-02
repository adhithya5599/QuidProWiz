"""
SM_Broomstick: a racing broom, semi-realistic (gallery art; broom_mesh stays in the game until
this is approved, since the rider is posed on it).

A polished walnut shaft with a gentle upward sweep and a carved tip, brass ferrules, iron
footrests, and a tail of about 240 birch twigs gathered under two bindings and flaring out.

  * about 2.1 m long; the handle points along +X (the broom's forward), the tail along -X
  * pivot at the rider's seat on the shaft
  * one material slot after baking (M_Broomstick)
"""

import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "SM_Broomstick"
FRONT = 1.05
TAIL_START = -0.36
TAIL_END = -1.08
TWIGS = 240


def _shaft_centre(x):
    """The shaft rises gently toward the tip."""
    t = max(0.0, (x - 0.35) / (FRONT - 0.35))
    return Vector((x, 0.0, 0.07 * t * t))


def _shaft_radius(x):
    r = 0.0185 + 0.004 * qpw.smoothstep(0.2, -0.3, x)           # thicker toward the tail
    r -= 0.003 * qpw.smoothstep(0.7, FRONT - 0.06, x)            # slim neck before the tip
    # Carved grooves near the front.
    for groove in (0.62, 0.66, 0.70):
        r -= 0.0022 * math.exp(-((x - groove) / 0.004) ** 2)
    # Rounded, slightly bulbous tip.
    if x > FRONT - 0.05:
        u = (x - (FRONT - 0.05)) / 0.05
        r = 0.019 * math.sqrt(max(0.0, 1.0 - u * u))
    return r


def _shaft(wood):
    xs = [TAIL_START - 0.06 + i * 0.01 for i in range(int((FRONT - TAIL_START + 0.06) / 0.01) + 1)]
    xs[-1] = FRONT
    points = [_shaft_centre(x) for x in xs]
    radii = [_shaft_radius(x) for x in xs]
    radii[-1] = 0.0
    return qpw.tube("Shaft", points, radii, sides=16, mat=wood)


def _ring_on_shaft(name, x, width, extra, mat):
    centre = _shaft_centre(x)
    base = _shaft_radius(x)
    profile = [(-width * 0.5, base * 0.98), (-width * 0.4, base + extra), (width * 0.4, base + extra),
               (width * 0.5, base * 0.98)]
    return qpw.lathe(name, profile, segments=20, axis="X", mat=mat, origin=centre)


def _tail(twig_mat, band_mat):
    rng = qpw.seeded(11)
    parts = []
    # A solid core keeps the bundle from looking hollow between twigs.
    parts.append(qpw.lathe("Core", [(TAIL_START + 0.02, 0.0), (TAIL_START + 0.02, 0.034), (-0.55, 0.05),
                                    (-0.82, 0.085), (-0.92, 0.0)], segments=16, axis="X", mat=twig_mat))
    for _ in range(TWIGS):
        # Start inside the bindings on a disc; spread out (and droop a little) toward the end.
        angle = rng.uniform(0.0, 2.0 * math.pi)
        radial = math.sqrt(rng.random())
        start = Vector((TAIL_START + rng.uniform(0.0, 0.05), math.cos(angle) * radial * 0.036,
                        math.sin(angle) * radial * 0.036))
        length_end = TAIL_END + rng.uniform(-0.05, 0.12)
        spread = 0.10 + 0.07 * radial + rng.uniform(-0.02, 0.03)
        end = Vector((length_end, math.cos(angle) * spread, math.sin(angle) * spread * 0.85 - 0.03))
        wobble = Vector((0.0, rng.uniform(-0.015, 0.015), rng.uniform(-0.015, 0.015)))
        points = []
        for i in range(6):
            t = i / 5.0
            # Ease-out so twigs stay bundled near the bindings, then fan out.
            fan = t ** 1.8
            p = start.lerp(end, t)
            p.y = start.y + (end.y - start.y) * fan
            p.z = start.z + (end.z - start.z) * fan
            points.append(p + wobble * math.sin(t * math.pi))
        thickness = rng.uniform(0.0028, 0.0042)
        radii = [thickness, thickness, thickness * 0.85, thickness * 0.7, thickness * 0.5, thickness * 0.25]
        parts.append(qpw.tube("Twig", points, radii, sides=5, mat=twig_mat))
    # Bindings: twisted wire bands around the bundle.
    for x, radius in ((TAIL_START - 0.01, 0.043), (TAIL_START - 0.11, 0.052)):
        profile = [(-0.022, radius - 0.004), (-0.018, radius + 0.004), (-0.006, radius + 0.006),
                   (0.0, radius + 0.003), (0.006, radius + 0.006), (0.018, radius + 0.004), (0.022, radius - 0.004)]
        parts.append(qpw.lathe("Binding", profile, segments=28, axis="X", mat=band_mat, origin=(x, 0.0, 0.0)))
    return parts


def _footrests(iron):
    parts = []
    mount_x = -0.16
    parts.append(_ring_on_shaft("FootMount", mount_x, 0.05, 0.006, iron))
    for side in (-1.0, 1.0):
        points = [Vector((mount_x, side * 0.012, -0.015)), Vector((mount_x - 0.02, side * 0.05, -0.09)),
                  Vector((mount_x - 0.05, side * 0.085, -0.15)), Vector((mount_x - 0.07, side * 0.10, -0.165))]
        parts.append(qpw.tube("FootArm", points, [0.0065, 0.006, 0.0055, 0.0055], sides=8, mat=iron))
        # The step itself: a short bar across the arm's end.
        bar = [Vector((mount_x - 0.035, side * 0.10, -0.168)), Vector((mount_x - 0.11, side * 0.10, -0.168))]
        parts.append(qpw.tube("FootBar", bar, 0.008, sides=8, mat=iron))
    return parts


def _walnut():
    s = qpw.Shader("M_BroomWalnut")
    cavity = s.ao(0.02)
    coords = s.scaled(scale=(0.06, 1.0, 1.0))            # grain runs along the shaft
    grain = s.wave(90.0, kind="BANDS", direction="Z", distortion=5.0, detail=5.0, coords=coords)
    figure = s.noise(3.0, detail=6.0, coords=coords)
    wood = s.ramp(s.math("ADD", s.math("MULTIPLY", grain, 0.7), s.math("MULTIPLY", figure, 0.3)),
                  [(0.25, (0.07, 0.035, 0.018)), (0.55, (0.17, 0.085, 0.04)), (0.85, (0.24, 0.13, 0.06))])
    color = s.mix((0.02, 0.012, 0.008), wood, s.remap(cavity, 0.4, 1.0, 0.3, 1.0))
    roughness = s.remap(grain, 0.2, 0.8, 0.22, 0.34)       # polished, varnished
    return s.surface(color, roughness, 0.0, height=grain, bump_strength=0.08, bump_distance=0.0005)


def _twigs():
    s = qpw.Shader("M_BroomTwigs")
    cavity = s.ao(0.03)
    tone = s.noise(40.0, detail=4.0)
    bark = s.noise(900.0, detail=2.0)
    twig = s.ramp(tone, [(0.25, (0.17, 0.10, 0.05)), (0.5, (0.30, 0.20, 0.10)), (0.8, (0.42, 0.31, 0.17))])
    color = s.mix((0.03, 0.02, 0.012), twig, s.remap(cavity, 0.3, 1.0, 0.15, 1.0))
    return s.surface(color, 0.8, 0.0, height=bark, bump_strength=0.3, bump_distance=0.0003)


def _brass():
    s = qpw.Shader("M_BroomBrass")
    cavity = s.ao(0.02)
    wear = s.noise(50.0, detail=4.0)
    color = s.mix((0.25, 0.17, 0.07), s.ramp(wear, [(0.3, (0.70, 0.50, 0.22)), (0.7, (0.86, 0.66, 0.32))]),
                  s.remap(cavity, 0.5, 1.0))
    return s.surface(color, s.remap(wear, 0.3, 0.7, 0.22, 0.4), 1.0, height=wear, bump_strength=0.05)


def _iron():
    s = qpw.Shader("M_BroomIron")
    cavity = s.ao(0.02)
    grime = s.noise(30.0, detail=5.0)
    color = s.mix((0.03, 0.03, 0.032), (0.22, 0.22, 0.23), s.remap(cavity, 0.8, 1.0))
    roughness = s.remap(grime, 0.3, 0.7, 0.35, 0.6)
    return s.surface(color, roughness, 0.8, height=grime, bump_strength=0.1)


def build():
    qpw.reset_scene()
    walnut, twigs, brass, iron = _walnut(), _twigs(), _brass(), _iron()
    parts = [_shaft(walnut)]
    # Brass ferrules: one behind the carving, one at the tail end of the shaft.
    parts.append(_ring_on_shaft("Ferrule", 0.56, 0.035, 0.0025, brass))
    parts.append(_ring_on_shaft("Ferrule", TAIL_START + 0.06, 0.05, 0.003, brass))
    parts += _tail(twigs, brass)
    parts += _footrests(iron)
    broom = qpw.join(parts, ASSET_NAME)
    qpw.finalize(broom, smooth_angle_degrees=50.0)
    textures = qpw.bake_pbr(broom, ASSET_NAME, size=2048, ao_distance=0.05)
    qpw.publish(broom, ASSET_NAME, textures, preview_view=(0.5, -1.0, 0.45))


build()
