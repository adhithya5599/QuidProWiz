"""
SM_SnitchWinged: the Snitch with wings, semi-realistic (gallery art; SM_Snitch stays the
gameplay placeholder until this is approved).

An engraved gold sphere with a raised band around its flight axis and four ribs from nose to
tail, plus a pair of silver wings, each fanned from seven feather blades with a quill ridge.

  * 25 cm ball (the gameplay size), wings span about 80 cm
  * flies along +X (Blender +X -> Unreal +X); wings at +/-Y, swept back
  * one material slot after baking (M_SnitchWinged)
"""

import math
import os
import sys

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "SM_SnitchWinged"
RADIUS = 0.125
GRID = 26
FEATHERS = 7


def _body_radius(d):
    """Raised band around the flight axis (X) and four raised ribs running nose to tail."""
    r = RADIUS
    band = abs(d.x)
    r += 0.0035 * (1.0 - qpw.smoothstep(0.035, 0.05, band))               # the band itself
    r -= 0.0015 * math.exp(-((band - 0.07) / 0.008) ** 2)                 # engraved line beside it
    angle = math.atan2(d.z, d.y)
    for k in range(4):
        rib_angle = k * math.pi * 0.5 + math.pi * 0.25                     # ribs clear of the wings
        off = abs(math.remainder(angle - rib_angle, 2.0 * math.pi)) * math.sqrt(max(0.0, 1.0 - d.x * d.x))
        r += 0.0018 * math.exp(-(off / 0.012) ** 2) * qpw.smoothstep(0.08, 0.2, band)
    return r


def _body(mat):
    verts, faces, index = [], [], {}

    def vert(p):
        key = tuple(round(c, 6) for c in p)
        if key not in index:
            index[key] = len(verts)
            d = Vector(p).normalized()
            verts.append(d * _body_radius(d))
        return index[key]

    for axis in range(3):
        for sign in (-1.0, 1.0):
            u_axis, v_axis = [i for i in range(3) if i != axis]
            grid = []
            for i in range(GRID + 1):
                row = []
                for j in range(GRID + 1):
                    p = [0.0, 0.0, 0.0]
                    p[axis] = sign
                    p[u_axis] = math.tan((i / GRID * 2.0 - 1.0) * math.pi / 4.0)
                    p[v_axis] = math.tan((j / GRID * 2.0 - 1.0) * math.pi / 4.0)
                    row.append(vert(p))
                grid.append(row)
            for i in range(GRID):
                for j in range(GRID):
                    faces.append([grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]])
    return qpw.mesh_object("Body", verts, faces, mat)


def _feather(length, width, mat):
    """A blade lying in the local XY plane along +X, thickest along its quill (+Z ridge)."""
    steps = 18
    verts, faces = [], []
    for i in range(steps + 1):
        u = i / steps
        x = u * length
        # Narrow quill at the root, widening quickly, full width along the middle, rounded tip.
        rise = math.sin(0.5 * math.pi * min(1.0, max(0.0, (u - 0.04) / 0.3)))
        tip = math.sqrt(max(0.0, 1.0 - ((u - 0.68) / 0.32) ** 2)) if u > 0.68 else 1.0
        half = 0.0 if i == steps else max(0.004, width * 0.5 * rise * tip)
        ridge = 0.0025 * (1.0 - u) + 0.0006
        sweep = 0.012 * u * u                                                # tip curls back slightly
        verts.extend([
            Vector((x, half, 0.0 - sweep)),         # leading edge
            Vector((x, -half, 0.0 - sweep)),        # trailing edge
            Vector((x, 0.0, ridge - sweep)),        # quill, top
            Vector((x, 0.0, -ridge * 0.5 - sweep)), # quill, bottom
        ])
    for i in range(steps):
        a, b = i * 4, (i + 1) * 4
        faces += [
            [a + 0, a + 2, b + 2, b + 0], [a + 2, a + 1, b + 1, b + 2],   # top
            [a + 3, a + 0, b + 0, b + 3], [a + 1, a + 3, b + 3, b + 1],   # bottom
        ]
    faces += [[0, 3, 1, 2]]                                              # root cap
    return qpw.mesh_object("Feather", verts, faces, mat)


def _wing(side, mat):
    """Seven feathers fanned from a hinge on the body's side; side is +1 (right, +Y) or -1."""
    parts = []
    hinge = Vector((-0.01, side * RADIUS * 0.93, 0.035))
    for k in range(FEATHERS):
        t = k / (FEATHERS - 1)
        length = 0.34 - 0.13 * t
        width = 0.085 - 0.02 * t
        feather = _feather(length, width, mat)
        # Fan from pointing mostly sideways (front, longest) to swept back (rear, shortest),
        # tilted up and stacked so neighbours overlap into one wing surface.
        yaw = math.radians(side * (98.0 + 42.0 * t))
        rotation = (Matrix.Rotation(yaw, 4, "Z")
                    @ Matrix.Rotation(math.radians(-22.0 + 6.0 * t), 4, "Y")
                    @ Matrix.Rotation(math.radians(side * 10.0), 4, "X"))
        feather.matrix_world = Matrix.Translation(hinge + Vector((0, 0, -0.004 * k))) @ rotation
        parts.append(feather)
    # Hinge knuckle where the wing meets the body.
    knuckle = qpw.lathe("Knuckle", [(-0.022, 0.0), (-0.018, 0.012), (0.0, 0.016), (0.018, 0.012), (0.022, 0.0)],
                        segments=16, axis="Y", mat=mat, origin=hinge - Vector((0, side * 0.006, 0)))
    parts.append(knuckle)
    return parts


def _gold():
    s = qpw.Shader("M_SnitchGold")
    cavity = s.ao(0.02)
    engraving = s.wave(70.0, kind="RINGS", direction="X", distortion=9.0, detail=4.0, profile="SAW")
    scratches = s.noise(400.0, detail=2.0, distortion=4.0)
    lines = s.remap(engraving, 0.0, 0.12, 0.0, 1.0)                # thin engraved lines
    tarnish = s.remap(cavity, 0.4, 0.95, 1.0, 0.0)
    gold = s.ramp(s.noise(6.0), [(0.3, (0.90, 0.64, 0.24)), (0.7, (1.0, 0.76, 0.36))])
    color = s.mix(s.mix(gold, (0.45, 0.28, 0.08), tarnish), (0.55, 0.36, 0.12), s.math("SUBTRACT", 1.0, lines))
    roughness = s.math("ADD", s.remap(scratches, 0.4, 0.7, 0.16, 0.3), s.math("MULTIPLY", tarnish, 0.25), clamp=True)
    height = s.math("ADD", lines, s.math("MULTIPLY", scratches, 0.05))
    return s.surface(color, roughness, 1.0, height=height, bump_strength=0.5, bump_distance=0.0004)


def _silver():
    s = qpw.Shader("M_SnitchWing")
    cavity = s.ao(0.015)
    # Concentric fine ribs around the body read as feather barbs.
    barbs = s.wave(260.0, kind="RINGS", direction="SPHERICAL", distortion=1.5, detail=1.0)
    sheen = s.noise(30.0, detail=3.0)
    color = s.mix(s.ramp(sheen, [(0.3, (0.58, 0.59, 0.62)), (0.7, (0.70, 0.71, 0.74))]),
                  (0.22, 0.22, 0.24), s.remap(cavity, 0.95, 0.5))
    roughness = s.remap(sheen, 0.3, 0.7, 0.28, 0.4)
    return s.surface(color, roughness, 1.0, height=barbs, bump_strength=0.25, bump_distance=0.0003)


def build():
    qpw.reset_scene()
    gold, silver = _gold(), _silver()
    body = _body(gold)
    parts = [body] + _wing(1.0, silver) + _wing(-1.0, silver)
    snitch = qpw.join(parts, ASSET_NAME)
    qpw.finalize(snitch, smooth_angle_degrees=45.0)
    textures = qpw.bake_pbr(snitch, ASSET_NAME, size=1024, ao_distance=0.02)
    qpw.publish(snitch, ASSET_NAME, textures, preview_view=(0.6, -1.0, 1.2))


build()
