"""
SM_GoalHoop: a goal hoop on a short display post, semi-realistic.

A brass ring wrapped with iron bands, held by a turned iron collar and two curved support arms on
a painted wooden post (paint chipped back to the wood) with a bolted iron foot. The pitch uses
tall poles; this display version keeps the post short so it fits the gallery.

  * ring opening 2.5 m across, facing +X like the game's goal rings
  * about 5.5 m tall, pivot at the bottom of the foot
  * one material slot after baking (M_GoalHoop)
"""

import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "SM_GoalHoop"
RING_RADIUS = 1.25
RING_THICKNESS = 0.07
POST_TOP = 2.4
COLLAR_TOP = 2.95
RING_CENTRE = COLLAR_TOP + RING_RADIUS + RING_THICKNESS * 0.6
BANDS = 10


def _ring_point(angle, radius=RING_RADIUS):
    """Point on the hoop, angle 0 at the bottom, in the YZ plane."""
    return Vector((0.0, radius * math.sin(angle), RING_CENTRE - radius * math.cos(angle)))


def _ring(brass, iron):
    steps = 160
    points = [_ring_point(2.0 * math.pi * i / steps) for i in range(steps)]
    ring = qpw.tube("Ring", points, RING_THICKNESS, sides=20, closed=True, mat=brass)
    parts = [ring]
    # Iron wraps, skipping the bottom where the collar holds the ring.
    for k in range(BANDS):
        angle = 2.0 * math.pi * (k + 0.5) / BANDS
        if abs(math.remainder(angle, 2.0 * math.pi)) < 0.5:
            continue
        span = [angle + d for d in (-0.03, -0.022, 0.022, 0.03)]
        radii = [RING_THICKNESS * 1.02, RING_THICKNESS * 1.16, RING_THICKNESS * 1.16, RING_THICKNESS * 1.02]
        parts.append(qpw.tube("Band", [_ring_point(a) for a in span], radii, sides=20, mat=iron))
    return parts


def _post(paint, iron):
    foot = qpw.lathe("Foot", [(0.0, 0.0), (0.0, 0.30), (0.035, 0.30), (0.05, 0.26), (0.06, 0.16),
                              (0.10, 0.125), (0.14, 0.12), (0.14, 0.0)], segments=40, axis="Z", mat=iron)
    bolts = []
    for k in range(6):
        a = 2.0 * math.pi * k / 6.0 + math.pi / 6.0
        centre = Vector((math.cos(a) * 0.23, math.sin(a) * 0.23, 0.035))
        bolts.append(qpw.lathe("Bolt", [(0.0, 0.022), (0.012, 0.022), (0.02, 0.014), (0.022, 0.0)],
                               segments=6, axis="Z", mat=iron, origin=centre))
    post = qpw.lathe("Post", [
        (0.12, 0.0), (0.12, 0.105), (0.30, 0.100), (0.32, 0.112), (0.36, 0.112), (0.38, 0.098),
        (1.40, 0.090), (2.20, 0.084), (2.22, 0.094), (2.26, 0.094), (2.28, 0.083), (POST_TOP + 0.02, 0.082),
        (POST_TOP + 0.02, 0.0)], segments=28, axis="Z", mat=paint)
    collar = qpw.lathe("Collar", [
        (POST_TOP - 0.10, 0.0), (POST_TOP - 0.10, 0.098), (POST_TOP, 0.104), (POST_TOP + 0.08, 0.125),
        (POST_TOP + 0.22, 0.118), (POST_TOP + 0.30, 0.095), (COLLAR_TOP - 0.12, 0.08), (COLLAR_TOP - 0.04, 0.10),
        (COLLAR_TOP + 0.02, 0.10), (COLLAR_TOP + 0.04, 0.0)], segments=28, axis="Z", mat=iron)
    return [foot, post, collar] + bolts


def _arms(iron):
    arms = []
    for side in (-1.0, 1.0):
        start = Vector((0.0, side * 0.09, POST_TOP + 0.2))
        end = _ring_point(side * math.radians(42.0), RING_RADIUS - RING_THICKNESS * 0.4)
        bend = Vector((0.0, side * 0.42, POST_TOP + 0.38))
        points = []
        for i in range(17):
            t = i / 16.0
            # Quadratic curve from the collar, out and up to the ring.
            points.append(start * (1 - t) ** 2 + bend * 2 * (1 - t) * t + end * t * t)
        radii = [0.032 - 0.012 * (i / 16.0) for i in range(17)]
        arms.append(qpw.tube("Arm", points, radii, sides=12, mat=iron))
        # Scroll end where the arm meets the ring.
        arms.append(qpw.lathe("ArmCap", [(-0.03, 0.0), (-0.02, 0.026), (0.02, 0.026), (0.03, 0.0)],
                              segments=12, axis="X", mat=iron, origin=end))
    return arms


def _brass():
    s = qpw.Shader("M_HoopBrass")
    cavity = s.ao(0.12)
    blotch = s.noise(3.0, detail=6.0, roughness=0.6)
    brushed = s.noise(160.0, detail=3.0, distortion=8.0)
    patina = s.math("MULTIPLY", s.remap(cavity, 0.85, 0.5), s.remap(blotch, 0.4, 0.65, 0.3, 1.0), clamp=True)
    brass = s.ramp(blotch, [(0.3, (0.62, 0.42, 0.16)), (0.7, (0.80, 0.58, 0.26))])
    color = s.mix(brass, (0.20, 0.33, 0.27), patina)
    metallic = s.math("SUBTRACT", 1.0, patina)
    roughness = s.math("ADD", s.remap(brushed, 0.35, 0.65, 0.26, 0.42), s.math("MULTIPLY", patina, 0.4), clamp=True)
    return s.surface(color, roughness, metallic, height=brushed, bump_strength=0.15, bump_distance=0.0005)


def _iron():
    s = qpw.Shader("M_HoopIron")
    cavity = s.ao(0.06)
    blotch = s.noise(8.0, detail=6.0)
    hammered = s.voronoi(45.0, feature="SMOOTH_F1")
    rust = s.math("MULTIPLY", s.remap(cavity, 0.8, 0.45), s.remap(blotch, 0.45, 0.7), clamp=True)
    edge_wear = s.remap(cavity, 0.97, 1.0)
    color = s.mix(s.mix((0.05, 0.05, 0.055), (0.30, 0.30, 0.31), edge_wear), (0.24, 0.09, 0.03), rust)
    metallic = s.math("MULTIPLY", s.math("ADD", 0.45, s.math("MULTIPLY", edge_wear, 0.5)),
                      s.math("SUBTRACT", 1.0, rust))
    roughness = s.math("ADD", 0.5, s.math("MULTIPLY", rust, 0.35), clamp=True)
    return s.surface(color, roughness, metallic, height=hammered, bump_strength=0.2, bump_distance=0.002)


def _paint():
    s = qpw.Shader("M_HoopPostPaint")
    cavity = s.ao(0.08)
    grain_coords = s.scaled(scale=(1.0, 1.0, 0.08))
    grain = s.wave(18.0, kind="BANDS", direction="X", distortion=6.0, detail=4.0, coords=grain_coords)
    chips = s.noise(7.0, detail=9.0, roughness=0.75)
    chipped = s.remap(chips, 0.63, 0.66)                     # where the paint has flaked off
    wood = s.ramp(grain, [(0.2, (0.16, 0.09, 0.045)), (0.8, (0.30, 0.18, 0.09))])
    paint = s.ramp(s.noise(2.0, detail=4.0), [(0.3, (0.66, 0.64, 0.58)), (0.7, (0.76, 0.74, 0.68))])
    grime = s.remap(cavity, 0.85, 0.4, 0.0, 0.6)
    color = s.mix(s.mix(paint, wood, chipped), (0.08, 0.07, 0.06), grime)
    roughness = s.remap(chipped, 0.0, 1.0, 0.55, 0.8)
    height = s.math("ADD", s.math("MULTIPLY", chipped, -1.0), s.math("MULTIPLY", grain, 0.15))
    return s.surface(color, roughness, 0.0, height=height, bump_strength=0.4, bump_distance=0.0015)


def build():
    qpw.reset_scene()
    brass, iron, paint = _brass(), _iron(), _paint()
    parts = _ring(brass, iron) + _post(paint, iron) + _arms(iron)
    hoop = qpw.join(parts, ASSET_NAME)
    qpw.finalize(hoop, smooth_angle_degrees=40.0)
    textures = qpw.bake_pbr(hoop, ASSET_NAME, size=2048, ao_distance=0.15)
    qpw.publish(hoop, ASSET_NAME, textures, preview_view=(1.6, -1.2, 0.5))


build()
