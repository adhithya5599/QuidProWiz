"""
Anim_RiderTurnLeft / Anim_RiderTurnRight: how the rider sits a hard turn, one pose per side.

Built on the real rig (see qpw_rig.py) from the piloting loop's first frame. The game adds only what
each pose changes from that frame, scaled by how hard the broom turns, so the piloting loop keeps
playing underneath and a gentle turn shows a little of the pose.

The pose, for a turn toward side S:
  * the spine rolls into the turn and the shoulders twist toward it
  * the head turns to look through the turn, and tilts back toward level against the lean
  * both knees swing toward S (the inside knee opens, the outside one squeezes the broom)
  * the steering (right) hand stays exactly where it grips the broom (two-bone IK back onto it)
  * the free (left) arm swings out for balance on a right turn, and on a left turn swings out a
    little against the lean so it hangs clear of the opened knee
    (the Quaffle grab replaces this arm while the ball is carried)

  * 30 fps, 3 frames of the same pose (the game reads the first)
  * outputs: SourceArt/Generated/Anim_RiderTurnLeft|Right/<name>.fbx, a preview and a .blend
"""

import os
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402
from qpw_rig import (FORWARD, UP, arm_pole, clear_meshes, export_anim, import_rig, key_all,  # noqa: E402
                     render_views, reset, rotate_bone_world, set_world_rotation, start_from_piloting,
                     stick_figure, turn, two_bone_ik, world_head, world_rotation)

FPS = 30
LAST_FRAME = 2
ASSETS = {"Anim_RiderTurnRight": 1.0, "Anim_RiderTurnLeft": -1.0}

# Degrees at a full-rate turn (the broom itself also banks; see BroomDataAsset BankAngle).
SPINE_ROLL = 16.0          # lean into the turn, spread up the spine
SPINE_TWIST = 14.0         # shoulders turn toward the turn
SPINE_SHARES = (("spine_01", 0.12), ("spine_02", 0.18), ("spine_03", 0.2), ("spine_04", 0.22), ("spine_05", 0.28))
HEAD_LOOK = 34.0           # look through the turn
HEAD_LEVEL = 14.0          # tilt back toward level against the lean
HEAD_SHARES = (("neck_01", 0.3), ("neck_02", 0.2), ("head", 0.5))
INSIDE_KNEE = 14.0         # inside knee opens toward the turn
OUTSIDE_KNEE = 7.0         # outside knee squeezes in toward the turn
FREE_ARM_OUT = 14.0        # left arm out for balance on a right turn
FREE_ARM_HANG = 16.0       # and out against the lean on a left turn, clear of the opened knee
GRIP_SIDE = "r"            # the hand that steers stays on the broom


def pose_turn(rig, s):
    """Poses a turn toward the rider's right (s = 1) or left (s = -1)."""
    grip_wrist = world_head(rig, f"hand_{GRIP_SIDE}")
    grip_rotation = world_rotation(rig, f"hand_{GRIP_SIDE}")
    grip_pole = arm_pole(rig, GRIP_SIDE)

    # Spine: roll about the forward axis (positive leans to the rider's right) and twist about up
    # (negative turns the shoulders right). Each bone carries the ones above it, so the shares add up.
    for bone, share in SPINE_SHARES:
        rotate_bone_world(rig, bone, turn(FORWARD, s * SPINE_ROLL * share) @ turn(UP, -s * SPINE_TWIST * share))

    for bone, share in HEAD_SHARES:
        rotate_bone_world(rig, bone, turn(FORWARD, -s * HEAD_LEVEL * share) @ turn(UP, -s * HEAD_LOOK * share))

    # Knees toward the turn (the thighs point forward, so a yaw swings the knee sideways).
    inside, outside = ("r", "l") if s > 0 else ("l", "r")
    rotate_bone_world(rig, f"thigh_{inside}", turn(UP, -s * INSIDE_KNEE))
    rotate_bone_world(rig, f"thigh_{outside}", turn(UP, -s * OUTSIDE_KNEE))

    # Free arm: out to the left (about the forward axis) for balance, or just clear of the thigh.
    rotate_bone_world(rig, "upperarm_l", turn(FORWARD, FREE_ARM_OUT if s > 0 else FREE_ARM_HANG))

    # The steering hand goes back onto the broom with the same grip.
    two_bone_ik(rig, GRIP_SIDE, grip_wrist, grip_pole)
    set_world_rotation(rig, f"hand_{GRIP_SIDE}", grip_rotation)
    return grip_wrist


def build_side(rig, base, name, s):
    action = bpy.data.actions.new(name)
    rig.animation_data.action = action
    for frame in range(0, LAST_FRAME + 1):
        reset(rig, base)
        grip = pose_turn(rig, s)
        key_all(rig, frame)
    head_shift = world_head(rig, "head") - base_points["head"]
    grip_miss = (world_head(rig, f"hand_{GRIP_SIDE}") - grip).length
    print(f"QPW_ANIM {name}: head moved {head_shift.x * 100:+.1f} cm sideways (+ = rider's left), "
          f"steering hand off the broom by {grip_miss * 100:.2f} cm, pelvis moved "
          f"{(world_head(rig, 'pelvis') - base_points['pelvis']).length * 100:.2f} cm")
    out = qpw.output_dir(name)
    export_anim(rig, os.path.join(out, f"{name}.fbx"))
    return out


def preview(rig, base, path_stem):
    """Left turn, piloting, right turn side by side, from in front and from behind."""
    figures = (("Anim_RiderTurnLeft", -1.0, Vector((1.1, 0.0, 0.0))), (None, 0.0, Vector()),
               ("Anim_RiderTurnRight", 1.0, Vector((-1.1, 0.0, 0.0))))
    rig.animation_data.action = None  # pose by hand from here on
    for name, s, offset in figures:
        reset(rig, base)
        if s:
            pose_turn(rig, s)
        stick_figure(rig, offset, highlight={"head", "neck_01", "neck_02", "spine_05", "spine_04"} if s else ())
    rig.hide_render = True
    render_views(path_stem, {"front": (0.0, -1.0, 0.25), "behind": (0.0, 1.0, 0.35)}, distance_scale=2.4,
                 resolution=900)
    clear_meshes()


def build():
    global base_points
    qpw.reset_scene()
    rig = import_rig()
    base, piloting = start_from_piloting(rig, FPS)
    base_points = {n: world_head(rig, n) for n in ("head", "pelvis")}
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 0, LAST_FRAME  # the export bakes this range

    outs = [build_side(rig, base, name, s) for name, s in ASSETS.items()]
    bpy.data.actions.remove(piloting)

    preview(rig, base, os.path.join(outs[0], "Anim_RiderTurn_preview"))
    qpw.save_blend(os.path.join(outs[0], "Anim_RiderTurn.blend"))


base_points = {}
build()
