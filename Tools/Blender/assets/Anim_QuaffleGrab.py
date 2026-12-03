"""
Anim_QuaffleGrab: the rider reaches out with the free (left) hand, catches the Quaffle and tucks it
high and tight against the chest, like a running back carrying a football: the forearm under the
ball, the hand cupping its front, the elbow in by the ribs. The last frame is the carry pose, which
the game holds while the ball is carried.

Built on the real rig (see qpw_rig.py): every frame starts from the piloting pose, so the game can
blend the arm in and out over the live loop. An analytic two-bone IK puts the wrist on a keyed
target with the elbow toward a keyed pole, the hand turns so the palm faces the ball, and the
fingers open for the reach and wrap the ball on the catch. Every frame is baked as keys.

  * 30 fps, frames 0-24 (0.8 s); the catch is at CATCH_FRAME
  * only the left arm moves (clavicle_l and everything below it); the game layers just that branch
  * the tuck is sized for a 30 cm Quaffle (Tools/Unreal/ImportRiderAnim.py sizes the game's ball)
  * outputs: Anim_QuaffleGrab.fbx (skeleton + animation), a preview strip and a .blend
"""

import math
import os
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402
from qpw_rig import (FINGERS, clear_meshes, export_anim, import_rig, in_branch, key_all, reset, rotate_bone_world,  # noqa: E402
                     render_views, start_from_piloting, stick_figure, two_bone_ik, update, world_head)

ASSET_NAME = "Anim_QuaffleGrab"
FPS = 30
LAST_FRAME = 24
CATCH_FRAME = 9
BALL_RADIUS = 0.15            # a 30 cm Quaffle (metres; the rig imports in metres)

# Key poses, in the rig's space (metres; the rider faces -Y, +X is their left, +Z up).
#   hand:   where the wrist goes, as an offset from the shoulder (reach) or from the ball (carry)
#   palm:   which way the palm faces (toward the ball);  fingers: which way they point (made perpendicular)
#   pole:   which way the elbow points;  curl: extra finger curl in degrees (negative opens)
#   clavicle: shoulder pulled forward (degrees) to lengthen the reach
KEYS = {
    "reach": dict(hand_dir=Vector((0.48, -0.80, -0.36)), reach=0.96, palm=Vector((0.15, -0.35, 0.92)),
                  fingers=Vector((0.40, -0.85, -0.30)), pole=Vector((0.85, 0.15, -0.5)), curl=-12.0, clavicle=14.0),
    "catch": dict(hand_dir=Vector((0.46, -0.78, -0.32)), reach=0.88, palm=Vector((0.10, -0.25, 0.96)),
                  fingers=Vector((0.40, -0.85, -0.25)), pole=Vector((0.85, 0.2, -0.5)), curl=30.0, clavicle=10.0),
    # The tuck: the ball sits on the left side of the chest, a little forward. The hand cups its
    # front from below (palm facing back, up and in) with the fingers wrapping up over the front,
    # the forearm runs back under it and the elbow comes in low by the ribs.
    "carry": dict(ball=Vector((0.20, -0.06, 0.96)), palm=Vector((-0.25, 0.60, 0.76)),
                  fingers=Vector((-0.10, -0.75, 0.60)), pole=Vector((0.25, 0.50, -0.80)), curl=38.0, clavicle=4.0),
}

# (frame, key or "rest"), eased between.
TIMELINE = [(0, "rest"), (7, "reach"), (CATCH_FRAME, "catch"), (12, "catch"), (20, "carry"), (LAST_FRAME, "carry")]


# --- Hand helpers ---------------------------------------------------------------------------------

def hand_frame(rig):
    """(palm normal, finger direction) of the left hand in world space."""
    wrist = world_head(rig, "hand_l")
    index = world_head(rig, "index_01_l")
    pinky = world_head(rig, "pinky_01_l")
    middle = world_head(rig, "middle_01_l")
    fingers = (middle - wrist).normalized()
    # For a left hand in a right-handed space, (index x pinky) points out of the back of the hand.
    normal = -(index - wrist).cross(pinky - wrist).normalized()
    return normal, fingers


def basis(normal, fingers):
    n = normal.normalized()
    f = (fingers - n * fingers.dot(n)).normalized()
    return Matrix((f, n, f.cross(n))).transposed()


def palm_centre(rig):
    return (world_head(rig, "hand_l") * 0.45 + world_head(rig, "middle_01_l") * 0.55)


def curl_fingers(rig, degrees, normal):
    for finger in FINGERS + ["thumb"]:
        share = (0.35, 0.4, 0.25) if finger != "thumb" else (0.15, 0.3, 0.25)
        for segment, weight in zip(("01", "02", "03"), share):
            name = f"{finger}_{segment}_l"
            nxt = f"{finger}_{int(segment) + 1:02d}_l"
            head = world_head(rig, name)
            tip = world_head(rig, nxt) if nxt in rig.pose.bones else rig.matrix_world @ rig.pose.bones[name].tail
            direction = (tip - head).normalized()
            axis = direction.cross(normal)
            if axis.length < 1e-4:
                continue
            angle = math.radians(degrees * weight * 3.0) * (0.6 if finger == "thumb" else 1.0)
            rotate_bone_world(rig, name, Quaternion(axis.normalized(), angle))


# --- Solving one frame ---------------------------------------------------------------------------

class Pose:
    def __init__(self, wrist, palm, fingers, pole, curl, clavicle):
        self.wrist, self.palm, self.fingers, self.pole = wrist, palm, fingers, pole
        self.curl, self.clavicle = curl, clavicle


def solve(rig, pose):
    """Poses the left arm for one frame, starting from the piloting pose."""
    # Clavicle: pull the shoulder forward (around the vertical axis) for reach, or back for the tuck.
    if abs(pose.clavicle) > 0.01:
        rotate_bone_world(rig, "clavicle_l", Quaternion(Vector((0, 0, 1)), math.radians(pose.clavicle)))

    two_bone_ik(rig, "l", pose.wrist, pose.pole)

    # Hand: turn from its rest orientation onto the wanted palm/finger frame.
    normal, fingers = hand_frame(rig)
    current = basis(normal, fingers)
    wanted = basis(pose.palm, pose.fingers)
    rotate_bone_world(rig, "hand_l", (wanted @ current.inverted()).to_quaternion())

    normal, _ = hand_frame(rig)
    curl_fingers(rig, pose.curl, normal)


def key_pose(rig, key, rest):
    data = KEYS[key]
    if "ball" in data:
        palm = data["palm"].normalized()
        fingers = (data["fingers"] - palm * data["fingers"].dot(palm)).normalized()
        # The wrist sits under the ball: the palm centre is about 9 cm along the fingers from it.
        wrist = data["ball"] - palm * (BALL_RADIUS + 0.02) - fingers * 0.09
    else:
        shoulder = rest["shoulder"]
        wrist = shoulder + data["hand_dir"].normalized() * rest["arm_length"] * data["reach"]
    return Pose(wrist, data["palm"].normalized(), data["fingers"].normalized(), data["pole"].normalized(),
                data["curl"], data["clavicle"])


def ease(t):
    return t * t * (3.0 - 2.0 * t)


def pose_at(frame, rig, rest):
    for (f0, k0), (f1, k1) in zip(TIMELINE, TIMELINE[1:]):
        if f0 <= frame <= f1:
            t = ease((frame - f0) / max(f1 - f0, 1))
            a = rest["pose"] if k0 == "rest" else key_pose(rig, k0, rest)
            b = rest["pose"] if k1 == "rest" else key_pose(rig, k1, rest)
            qa, qb = basis(a.palm, a.fingers).to_quaternion(), basis(b.palm, b.fingers).to_quaternion()
            q = qa.slerp(qb, t)
            m = q.to_matrix()
            return Pose(a.wrist.lerp(b.wrist, t), m.col[1], m.col[0], a.pole.lerp(b.pole, t).normalized(),
                        a.curl + (b.curl - a.curl) * t, a.clavicle + (b.clavicle - a.clavicle) * t)
    raise ValueError(frame)


# --- Build ---------------------------------------------------------------------------------------

def build():
    qpw.reset_scene()
    rig = import_rig()
    base, piloting = start_from_piloting(rig, FPS)

    normal, fingers = hand_frame(rig)
    shoulder, elbow, wrist = (world_head(rig, n) for n in ("upperarm_l", "lowerarm_l", "hand_l"))
    axis = (wrist - shoulder).normalized()
    rest_pole = ((elbow - shoulder) - axis * (elbow - shoulder).dot(axis)).normalized()
    print(f"QPW_ANIM rest wrist={tuple(round(v, 3) for v in wrist)} palm={tuple(round(v, 2) for v in normal)} "
          f"fingers={tuple(round(v, 2) for v in fingers)} pole={tuple(round(v, 2) for v in rest_pole)}")
    rest = {
        "shoulder": shoulder,
        "arm_length": (elbow - shoulder).length + (wrist - elbow).length,
        "pose": Pose(wrist, normal, fingers, rest_pole, 0.0, 0.0),
    }

    action = bpy.data.actions.new(ASSET_NAME)
    rig.animation_data.action = action
    arm_bones = [b.name for b in rig.pose.bones if in_branch(b, "clavicle_l")]
    track = {"wrist": [], "ball": [], "palm": []}

    for frame in range(0, LAST_FRAME + 1):
        reset(rig, base)
        if frame > 0:
            solve(rig, pose_at(frame, rig, rest))
        key_all(rig, frame)
        n, _ = hand_frame(rig)
        track["wrist"].append(world_head(rig, "hand_l"))
        track["palm"].append(n)
        track["ball"].append(palm_centre(rig) + n * (BALL_RADIUS + 0.012))

    bpy.context.scene.frame_start, bpy.context.scene.frame_end = 0, LAST_FRAME
    bpy.data.actions.remove(piloting)
    report(rig, track, arm_bones)

    out = qpw.output_dir(ASSET_NAME)
    export_anim(rig, os.path.join(out, f"{ASSET_NAME}.fbx"))
    preview(rig, track, os.path.join(out, f"{ASSET_NAME}_preview.png"))
    qpw.save_blend(os.path.join(out, f"{ASSET_NAME}.blend"))


def report(rig, track, arm_bones):
    """Clearance checks: the carried ball must not sink into the body."""
    bpy.context.scene.frame_set(LAST_FRAME)
    ball = track["ball"][-1]
    body = ["pelvis", "spine_01", "spine_02", "spine_03", "spine_04", "spine_05", "thigh_l", "calf_l"]
    # Rough body radii (m) around each bone's head.
    radii = {"pelvis": 0.15, "spine_01": 0.14, "spine_02": 0.14, "spine_03": 0.15, "spine_04": 0.15,
             "spine_05": 0.14, "thigh_l": 0.09, "calf_l": 0.06}
    for name in body:
        gap = (ball - world_head(rig, name)).length - radii[name] - BALL_RADIUS
        print(f"QPW_ANIM clearance {name} {gap * 100:.1f} cm")
    # The arm itself must wrap the ball, not pass through it (limb radius about 5 cm).
    shoulder, elbow, wrist = (world_head(rig, n) for n in ("upperarm_l", "lowerarm_l", "hand_l"))
    # The hand cups the ball, so the forearm squashes into it near the wrist like a real one would:
    # only its first two thirds (elbow side) must stay clear.
    for label, a, b, reach in (("upperarm", shoulder, elbow, 1.0), ("forearm", elbow, wrist, 0.65)):
        segment = b - a
        t = max(0.0, min(reach, (ball - a).dot(segment) / segment.length_squared))
        gap = (ball - (a + segment * t)).length - BALL_RADIUS - 0.05
        print(f"QPW_ANIM clearance {label} {gap * 100:.1f} cm")
    print(f"QPW_ANIM carry shoulder={tuple(round(v, 3) for v in shoulder)} elbow={tuple(round(v, 3) for v in elbow)} "
          f"wrist={tuple(round(v, 3) for v in wrist)} arm_bend={math.degrees((elbow - shoulder).angle(wrist - elbow)):.0f}")
    wanted = KEYS["carry"]["ball"]
    print(f"QPW_ANIM carry_target_miss {(ball - wanted).length * 100:.1f} cm")
    print(f"QPW_ANIM ball_carry=({ball.x:.3f}, {ball.y:.3f}, {ball.z:.3f}) wrist_reach="
          f"{tuple(round(v, 3) for v in track['wrist'][7])} catch_frame={CATCH_FRAME} "
          f"arm_bones={len(arm_bones)}")


def preview(rig, track, path):
    """A strip of frames with a stand-in body (sticks between joints) and the ball."""
    ball_mat = qpw.material("M_Ball", (0.55, 0.06, 0.04), roughness=0.5)
    frames = [0, 4, 7, CATCH_FRAME, 14, LAST_FRAME]
    arm_set = {b.name for b in rig.pose.bones if in_branch(b, "clavicle_l")}
    for slot, frame in enumerate(frames):
        bpy.context.scene.frame_set(frame)
        # 3 x 2 grid, read left to right then top to bottom from the front-left camera.
        offset = Vector(((slot % 3) * 1.5 - 1.5, (slot % 3) * 0.35, -(slot // 3) * 1.3))
        stick_figure(rig, offset, arm_set)
        if frame >= CATCH_FRAME:
            centre = track["ball"][frame] + offset
        else:
            # Before the catch the ball is out in front, flying in.
            start = track["ball"][CATCH_FRAME] + Vector((0.15, -0.55, -0.2))
            centre = start.lerp(track["ball"][CATCH_FRAME], ease(frame / CATCH_FRAME)) + offset
        bpy.ops.mesh.primitive_uv_sphere_add(radius=BALL_RADIUS, location=centre, segments=24, ring_count=12)
        qpw.assign_material(bpy.context.active_object, ball_mat)
    rig.hide_render = True
    qpw.render_preview(path, resolution=1100, view=(0.35, -1.0, 0.18), distance_scale=2.3)
    print(f"QPW_OUTPUT preview={path}")

    # Close-ups of the carry with limbs at real thickness, to check the tuck from each side.
    clear_meshes()
    bpy.context.scene.frame_set(LAST_FRAME)
    stick_figure(rig, Vector(), arm_set, limb=0.045)
    bpy.ops.mesh.primitive_uv_sphere_add(radius=BALL_RADIUS, location=track["ball"][LAST_FRAME], segments=24, ring_count=12)
    qpw.assign_material(bpy.context.active_object, ball_mat)
    render_views(path.replace("_preview.png", "_carry"),
                 {"left": (1.0, -0.15, 0.1), "front": (0.25, -1.0, 0.1), "above": (0.7, -0.6, 0.8)}, distance_scale=1.6)


build()
