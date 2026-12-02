"""
SM_Quaffle: the scoring ball, semi-realistic.

A worn leather ball sewn from six puffed panels (a cube-sphere layout), with recessed seams
and raised cross-stitching. Colour, grain, wear and stitching are baked into PBR maps.

  * 30 cm diameter, pivot at the centre
  * one material slot after baking (M_Quaffle)
"""

import math
import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "SM_Quaffle"
RADIUS = 0.15
GRID = 30                  # subdivisions per panel edge
SEAM_WIDTH = 0.07          # in cube-face units (0 = seam line, 1 = panel centre)
SEAM_DEPTH = 0.03          # fraction of the radius
PANEL_PUFF = 0.02        # how much each panel bulges, as a fraction of the radius
STITCHES_PER_SEAM = 11


def _bunch(s):
    """Packs grid lines toward the panel edges so the seams get enough detail."""
    return math.copysign(1.0 - (1.0 - abs(s)) ** 2, s)


def _surface_radius(cube_point):
    """Radius at a point on the unit cube: puffed panels, recessed seams."""
    a, b, _ = sorted((abs(c) for c in cube_point), reverse=True)
    edge = 1.0 - b / a                       # 0 on a seam, 1 at the panel centre
    groove = SEAM_DEPTH * (1.0 - qpw.smoothstep(0.0, SEAM_WIDTH, edge))
    puff = PANEL_PUFF * math.sin(min(edge, 1.0) * math.pi * 0.5)
    return RADIUS * (1.0 + puff - groove)


def _ball(mat):
    verts, faces, index = [], [], {}

    def vert(p):
        key = tuple(round(c, 6) for c in p)
        if key not in index:
            index[key] = len(verts)
            direction = Vector(p).normalized()
            verts.append(direction * _surface_radius(p))
        return index[key]

    # Six faces of the cube: (axis, sign).
    for axis in range(3):
        for sign in (-1.0, 1.0):
            u_axis, v_axis = [i for i in range(3) if i != axis]
            grid = []
            for i in range(GRID + 1):
                row = []
                for j in range(GRID + 1):
                    p = [0.0, 0.0, 0.0]
                    p[axis] = sign
                    p[u_axis] = _bunch(i / GRID * 2.0 - 1.0)
                    p[v_axis] = _bunch(j / GRID * 2.0 - 1.0)
                    row.append(vert(p))
                grid.append(row)
            for i in range(GRID):
                for j in range(GRID):
                    faces.append([grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]])

    return qpw.mesh_object("Ball", verts, faces, mat)


def _stitches(mat):
    """Short thread loops across each of the 12 seams."""
    stitches = []
    seam_radius = RADIUS * (1.0 - SEAM_DEPTH) + 0.0012
    corners = [Vector((x, y, z)) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
    edges = [(a, b) for i, a in enumerate(corners) for b in corners[i + 1:] if (a - b).length == 2.0]
    for a, b in edges:
        along = (b - a).normalized()
        # The two panels meeting at this edge face along the axes where a and b agree.
        fixed = [i for i in range(3) if a[i] == b[i]]
        n1 = Vector([a[i] if i == fixed[0] else 0.0 for i in range(3)])
        n2 = Vector([a[i] if i == fixed[1] else 0.0 for i in range(3)])
        for k in range(STITCHES_PER_SEAM):
            t = (k + 0.5) / STITCHES_PER_SEAM * 1.6 - 0.8        # stay clear of the corners
            cube_point = (a + b) * 0.5 + along * t
            centre = cube_point.normalized()
            across = (n1 - n2)
            across = (across - centre * across.dot(centre)).normalized()
            points = [(centre + across * s).normalized() * seam_radius for s in (-0.07, -0.035, 0.0, 0.035, 0.07)]
            # Lift the middle so each stitch sits proud of the groove like a thread loop.
            lift = (0.0, 0.006, 0.008, 0.006, 0.0)
            points = [p * (1.0 + lift[i]) for i, p in enumerate(points)]
            stitches.append(qpw.tube("Stitch", points, [0.0011, 0.0017, 0.0019, 0.0017, 0.0011], sides=6, mat=mat))
    return stitches


def _leather():
    s = qpw.Shader("M_QuaffleLeather")
    grain = s.voronoi(420.0, feature="SMOOTH_F1", out="Distance")
    mottling = s.noise(9.0, detail=6.0, roughness=0.6)
    scuffs = s.noise(55.0, detail=8.0, roughness=0.7, distortion=1.5)
    cavity = s.ao(0.025)

    base = s.ramp(mottling, [(0.3, (0.16, 0.018, 0.012)), (0.7, (0.30, 0.04, 0.022))])
    # Worn, slightly lighter leather where scuffed; darker and dirtier in the seams.
    worn = s.mix(base, (0.55, 0.18, 0.10), s.remap(scuffs, 0.62, 0.75, 0.0, 0.45))
    color = s.mix((0.06, 0.01, 0.01), worn, s.remap(cavity, 0.4, 1.0, 0.25, 1.0))

    roughness = s.remap(scuffs, 0.4, 0.8, 0.48, 0.72)
    height = s.math("ADD", s.math("MULTIPLY", grain, 0.6), s.math("MULTIPLY", scuffs, 0.15))
    return s.surface(color, roughness, 0.0, height=height, bump_strength=0.35, bump_distance=0.0006)


def _thread():
    s = qpw.Shader("M_QuaffleThread")
    fibres = s.wave(900.0, kind="BANDS", direction="DIAGONAL", distortion=2.0, detail=2.0)
    dirt = s.ao(0.01)
    color = s.mix((0.30, 0.24, 0.15), (0.78, 0.70, 0.52), s.remap(dirt, 0.3, 1.0, 0.0, 1.0))
    return s.surface(color, 0.85, 0.0, height=fibres, bump_strength=0.4, bump_distance=0.0003)


def build():
    qpw.reset_scene()
    ball = _ball(_leather())
    stitches = _stitches(_thread())
    quaffle = qpw.join([ball] + stitches, ASSET_NAME)
    qpw.finalize(quaffle, smooth_angle_degrees=50.0)
    textures = qpw.bake_pbr(quaffle, ASSET_NAME, size=1024, ao_distance=0.03)
    qpw.publish(quaffle, ASSET_NAME, textures)


build()
