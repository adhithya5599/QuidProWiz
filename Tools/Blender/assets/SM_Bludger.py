"""
SM_Bludger: the iron ball that chases players, semi-realistic.

Cast iron with a raised mould seam, a lumpy surface and a dozen dents from bat hits. The paint-free
iron is dark oxide, worn shiny on the high spots and rusty in the dents (all baked into PBR maps).

  * 25 cm diameter, pivot at the centre
  * one material slot after baking (M_Bludger)
"""

import math
import os
import sys

import bpy
from mathutils import Vector, noise

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "SM_Bludger"
RADIUS = 0.125
GRID = 28
SEAM_AXIS = Vector((0.0, 0.25, 1.0)).normalized()   # the mould seam is slightly tilted
SEAM_HEIGHT = 0.004
SEAM_WIDTH = 0.016                                  # radians either side of the seam line


def _dents(rng):
    dents = []
    for _ in range(14):
        direction = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0, 1))).normalized()
        dents.append((direction, rng.uniform(0.006, 0.012), rng.uniform(0.17, 0.30)))
    return dents


def _radius(direction, dents):
    r = RADIUS
    # Casting lumps.
    r += 0.0016 * noise.noise(direction * 3.0)
    r += 0.0005 * noise.noise(direction * 14.0)
    # Raised mould seam where the two halves of the mould met.
    off_seam = abs(math.asin(max(-1.0, min(1.0, direction.dot(SEAM_AXIS)))))
    r += SEAM_HEIGHT * (1.0 - qpw.smoothstep(0.0, SEAM_WIDTH, off_seam))
    # Dents: smooth craters with a slightly raised lip.
    for centre, depth, width in dents:
        angle = direction.angle(centre)
        x = angle / width
        r -= depth * math.exp(-x * x * 2.5)
        r += depth * 0.18 * math.exp(-(x - 1.1) ** 2 * 8.0)
    return r


def _ball(mat):
    rng = qpw.seeded(7)
    dents = _dents(rng)
    verts, faces, index = [], [], {}

    def vert(p):
        key = tuple(round(c, 6) for c in p)
        if key not in index:
            index[key] = len(verts)
            direction = Vector(p).normalized()
            verts.append(direction * _radius(direction, dents))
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
                    # Tangent spacing evens out the cube-sphere cells.
                    p[u_axis] = math.tan((i / GRID * 2.0 - 1.0) * math.pi / 4.0)
                    p[v_axis] = math.tan((j / GRID * 2.0 - 1.0) * math.pi / 4.0)
                    row.append(vert(p))
                grid.append(row)
            for i in range(GRID):
                for j in range(GRID):
                    faces.append([grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]])

    return qpw.mesh_object(ASSET_NAME, verts, faces, mat)


def _iron():
    s = qpw.Shader("M_BludgerIron")
    cavity = s.ao(0.08, samples=24)
    pits = s.voronoi(160.0, feature="SMOOTH_F1")
    blotch = s.noise(5.0, detail=8.0, roughness=0.65)
    fine = s.noise(240.0, detail=4.0)
    scratches = s.noise(70.0, detail=10.0, roughness=0.6, distortion=6.0)

    # Rust gathers in patches and in the dents; bright wear is only thin scratches on exposed metal.
    rust_mask = s.math("ADD", s.remap(blotch, 0.6, 0.7, 0.0, 0.6), s.remap(cavity, 0.9, 0.7, 0.0, 0.7), clamp=True)
    wear_mask = s.math("MULTIPLY", s.remap(scratches, 0.6, 0.66), s.remap(cavity, 0.9, 1.0), clamp=True)
    wear_mask = s.math("MULTIPLY", wear_mask, s.math("SUBTRACT", 1.0, rust_mask), clamp=True)

    oxide = s.ramp(fine, [(0.3, (0.03, 0.03, 0.033)), (0.7, (0.06, 0.058, 0.056))])
    polished = (0.40, 0.40, 0.41)
    rust = s.ramp(s.noise(30.0, detail=6.0), [(0.3, (0.09, 0.035, 0.014)), (0.7, (0.20, 0.075, 0.026))])

    color = s.mix(s.mix(oxide, polished, wear_mask), rust, rust_mask)
    metallic = s.math("ADD", s.math("MULTIPLY", wear_mask, 0.75), 0.25)
    metallic = s.math("MULTIPLY", metallic, s.math("SUBTRACT", 1.0, rust_mask), clamp=True)
    roughness = s.math("ADD", s.remap(wear_mask, 0.0, 1.0, 0.62, 0.32), s.math("MULTIPLY", rust_mask, 0.3), clamp=True)

    height = s.math("ADD", s.math("MULTIPLY", pits, 0.7), s.math("MULTIPLY", fine, 0.3))
    return s.surface(color, roughness, metallic, height=height, bump_strength=0.45, bump_distance=0.0008)


def build():
    qpw.reset_scene()
    bludger = _ball(_iron())
    qpw.finalize(bludger, smooth_angle_degrees=60.0)
    textures = qpw.bake_pbr(bludger, ASSET_NAME, size=1024, ao_distance=0.04)
    qpw.publish(bludger, ASSET_NAME, textures)


build()
