"""
SM_BeaterBat: the beater's club for hitting Bludgers, semi-realistic (gallery art until beaters
are built).

A turned ash club: a knob, a handle wrapped in a leather strip, and a heavy barrel with an iron
band near the striking end, scuffed where it meets iron balls.

  * 75 cm long, along +X from the knob (x = 0) to the striking end
  * pivot at the knob; the grip centre is 12 cm along (a future hand socket)
  * one material slot after baking (M_BeaterBat)
"""

import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "SM_BeaterBat"
LENGTH = 0.75
GRIP_START, GRIP_END = 0.035, 0.25
HANDLE_RADIUS = 0.0165


def _club(wood):
    profile = [
        (0.0, 0.0), (0.0, 0.022), (0.006, 0.030), (0.016, 0.031), (0.026, 0.024), (0.034, HANDLE_RADIUS),
        (0.26, HANDLE_RADIUS), (0.32, 0.019), (0.42, 0.028), (0.52, 0.037), (0.62, 0.043), (0.70, 0.046),
        (0.73, 0.044), (0.745, 0.036), (LENGTH - 0.002, 0.018), (LENGTH, 0.0)]
    return qpw.lathe("Club", profile, segments=32, axis="X", mat=wood)


def _grip(leather):
    """A leather strip wound in a helix along the handle."""
    turns = (GRIP_END - GRIP_START) / 0.015
    steps = int(turns * 24)
    points = []
    for i in range(steps + 1):
        t = i / steps
        angle = t * turns * 2.0 * math.pi
        x = GRIP_START + (GRIP_END - GRIP_START) * t
        points.append(Vector((x, math.cos(angle) * (HANDLE_RADIUS + 0.0012), math.sin(angle) * (HANDLE_RADIUS + 0.0012))))
    strip = qpw.tube("Grip", points, 0.0078, sides=8, mat=leather)
    # Flatten the round strip against the handle: squash each vertex toward the handle axis.
    for v in strip.data.vertices:
        radial = Vector((0.0, v.co.y, v.co.z))
        distance = radial.length
        target = HANDLE_RADIUS + 0.0012 + (distance - HANDLE_RADIUS - 0.0012) * 0.3
        if distance > 1e-6:
            v.co.y, v.co.z = (radial / distance * target).yz
    return strip


def _band(iron):
    profile = [(0.0, 0.0445), (0.003, 0.0485), (0.025, 0.0490), (0.028, 0.0455)]
    return qpw.lathe("Band", profile, segments=32, axis="X", mat=iron, origin=(0.655, 0.0, 0.0))


def _ash():
    s = qpw.Shader("M_BatAsh")
    cavity = s.ao(0.02)
    coords = s.scaled(scale=(0.08, 1.0, 1.0))
    # Long grain: bands across Z, stretched along the club's length (X).
    grain = s.wave(55.0, kind="BANDS", direction="Z", distortion=6.0, detail=5.0, coords=coords)
    dents = s.voronoi(60.0, feature="F1")
    # The striking end is scuffed and darker from hitting iron.
    split = s.node("ShaderNodeSeparateXYZ")
    s.links.new(s.coords, split.inputs["Vector"])
    strike = s.remap(split.outputs["X"], 0.5, 0.75)
    wood = s.ramp(grain, [(0.2, (0.20, 0.12, 0.055)), (0.6, (0.32, 0.20, 0.095)), (0.9, (0.40, 0.27, 0.13))])
    color = s.mix(wood, (0.18, 0.12, 0.07), s.math("MULTIPLY", strike, s.remap(dents, 0.0, 0.25, 0.8, 0.0)))
    color = s.mix((0.05, 0.03, 0.02), color, s.remap(cavity, 0.4, 1.0, 0.3, 1.0))
    roughness = s.remap(grain, 0.2, 0.8, 0.38, 0.55)
    height = s.math("SUBTRACT", s.math("MULTIPLY", grain, 0.15),
                    s.math("MULTIPLY", strike, s.remap(dents, 0.0, 0.2, 0.6, 0.0)))
    return s.surface(color, roughness, 0.0, height=height, bump_strength=0.35, bump_distance=0.0008)


def _leather():
    s = qpw.Shader("M_BatGrip")
    cavity = s.ao(0.01)
    grain = s.voronoi(600.0, feature="SMOOTH_F1")
    sweat = s.noise(25.0, detail=5.0)
    color = s.mix((0.02, 0.012, 0.008),
                  s.ramp(sweat, [(0.3, (0.06, 0.035, 0.02)), (0.7, (0.13, 0.075, 0.04))]),
                  s.remap(cavity, 0.3, 1.0, 0.2, 1.0))
    return s.surface(color, s.remap(sweat, 0.3, 0.7, 0.45, 0.7), 0.0, height=grain, bump_strength=0.3,
                     bump_distance=0.0003)


def _iron():
    s = qpw.Shader("M_BatIron")
    cavity = s.ao(0.01)
    scratches = s.noise(300.0, detail=3.0, distortion=6.0)
    color = s.mix((0.04, 0.04, 0.045), (0.32, 0.32, 0.33), s.remap(scratches, 0.55, 0.7))
    color = s.mix((0.15, 0.06, 0.02), color, s.remap(cavity, 0.5, 0.9))
    return s.surface(color, s.remap(scratches, 0.4, 0.7, 0.55, 0.35), 0.85, height=scratches, bump_strength=0.1)


def build():
    qpw.reset_scene()
    bat = qpw.join([_club(_ash()), _grip(_leather()), _band(_iron())], ASSET_NAME)
    qpw.finalize(bat, smooth_angle_degrees=50.0)
    textures = qpw.bake_pbr(bat, ASSET_NAME, size=1024, ao_distance=0.02)
    qpw.publish(bat, ASSET_NAME, textures, preview_view=(0.4, -1.0, 0.6))


build()
