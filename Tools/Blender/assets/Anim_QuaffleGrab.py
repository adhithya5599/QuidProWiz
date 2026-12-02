"""
Anim_QuaffleGrab: the rider reaches out with the free (left) hand, catches the Quaffle and tucks it
against their side. The last frame is the carry pose, which the game holds while the ball is carried.

Built on the real rig: Tools/Unreal/RunEditorScript.ps1 -Script ExportRider.py exports the mannequin
skeleton with the piloting loop to SourceArt/Generated/Rider/Anim_Piloting.fbx, and every frame here
starts from the piloting pose, so the game can blend the arm in and out over the live loop.

The arm is posed procedurally rather than by hand-keyed rotations: an analytic two-bone IK puts the
wrist on a keyed target with the elbow toward a keyed pole, the hand turns so the palm faces the ball,
and the fingers open for the reach and cup the ball on the catch. Every frame is baked as keys.

  * 30 fps, frames 0-24 (0.8 s); the catch is at CATCH_FRAME
  * only the left arm moves (clavicle_l and everything below it); the game layers just that branch
  * outputs: Anim_QuaffleGrab.fbx (skeleton + animation), a preview strip and a .blend
"""

import math
import os
import sys

import bpy
from mathutils import Matrix, Quaternion, Vector

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import qpw_blender as qpw  # noqa: E402

ASSET_NAME = "Anim_QuaffleGrab"
FPS = 30
LAST_FRAME = 24
CATCH_FRAME = 9
BALL_RADIUS = 0.25            # the game's Quaffle (BP_Quaffle) is 50 cm across (metres; the rig imports in metres)

FINGERS = ["index", "middle", "ring", "pinky"]

# Key poses, in the rig's space (metres; the rider faces -Y, +X is their left, +Z up).
#   hand:   where the wrist goes, as an offset from the shoulder (reach) or absolute (carry)
#   palm:   which way the palm faces;  fingers: which way the fingers point (made perpendicular)
#   pole:   which way the elbow points;  curl: extra finger curl in degrees (negative opens)
#   clavicle: shoulder pulled forward (degrees) to lengthen the reach
KEYS = {
    "reach": dict(hand_dir=Vector((0.48, -0.80, -0.36)), reach=0.96, palm=Vector((0.15, -0.35, 0.92)),
                  fingers=Vector((0.40, -0.85, -0.30)), pole=Vector((0.85, 0.15, -0.5)), curl=-12.0, clavicle=14.0),
    "catch": dict(hand_dir=Vector((0.46, -0.78, -0.32)), reach=0.90, palm=Vector((0.10, -0.25, 0.96)),
                  fingers=Vector((0.40, -0.85, -0.25)), pole=Vector((0.85, 0.2, -0.5)), curl=30.0, clavicle=10.0),
    # The 50 cm ball rests on an upturned palm at chest height out on the left, elbow tucked down
    # under it: ready to throw. (A hip-height carry can't work with a ball this big: the rider leans
    # back, so the arm would have to pass through the ball to get under it.)
    "carry": dict(ball=Vector((0.47, -0.05, 1.04)), palm=Vector((0.2, 0.05, 0.98)),
                  fingers=Vector((0.05, -1.0, 0.0)), pole=Vector((0.65, 0.3, -0.7)), curl=22.0, clavicle=4.0),
}

# (frame, key or "rest"), eased between.
TIMELINE = [(0, "rest"), (7, "reach"), (CATCH_FRAME, "catch"), (12, "catch"), (20, "carry"), (LAST_FRAME, "carry")]


# --- Rig helpers ----------------------------------------------------------------------------------

def import_rig():
    path = os.path.join(os.getcwd(), "SourceArt", "Generated", "Rider", "Anim_Piloting.fbx")
    if not os.path.exists(path):
        raise RuntimeError("Export the rig first: Tools/Unreal/RunEditorScript.ps1 -Script ExportRider.py")
    bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=False, ignore_leaf_bones=False)
    rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
    for bone in rig.pose.bones:
        bone.rotation_mode = "QUATERNION"
    return rig


def world_head(rig, name):
    return rig.matrix_world @ rig.pose.bones[name].head


def update():
    bpy.context.view_layer.update()


def rotate_bone_world(rig, name, rotation, pivot=None):
    """Rotates a pose bone by a world-space rotation about its head (children follow)."""
    bone = rig.pose.bones[name]
    to_arm = rig.matrix_world.inverted()
    rot_arm = (to_arm.to_quaternion() @ rotation @ rig.matrix_world.to_quaternion()).to_matrix().to_4x4()
    head = bone.head.copy() if pivot is None else to_arm @ pivot
    bone.matrix = Matrix.Translation(head) @ rot_arm @ Matrix.Translation(-head) @ bone.matrix
    update()


def aim_bone(rig, name, child, target_world):
    """Swings a bone about its head so its child's head moves onto target_world's direction."""
    head = world_head(rig, name)
    current = world_head(rig, child) - head
    wanted = target_world - head
    rotate_bone_world(rig, name, current.rotation_difference(wanted))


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


def solve(rig, pose, rest_frame):
    """Poses the left arm for one frame, starting from the piloting pose."""
    # Clavicle: pull the shoulder forward (around the vertical axis) for reach.
    if abs(pose.clavicle) > 0.01:
        rotate_bone_world(rig, "clavicle_l", Quaternion(Vector((0, 0, 1)), math.radians(pose.clavicle)))

    shoulder = world_head(rig, "upperarm_l")
    upper = (world_head(rig, "lowerarm_l") - shoulder).length
    lower = (world_head(rig, "hand_l") - world_head(rig, "lowerarm_l")).length

    to_target = pose.wrist - shoulder
    distance = min(to_target.length, (upper + lower) * 0.995)
    axis = to_target.normalized()
    cos_a = (upper * upper + distance * distance - lower * lower) / (2.0 * upper * distance)
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    side = (pose.pole - axis * pose.pole.dot(axis)).normalized()
    elbow = shoulder + axis * upper * cos_a + side * upper * sin_a
    wrist = shoulder + axis * distance

    aim_bone(rig, "upperarm_l", "lowerarm_l", elbow)
    aim_bone(rig, "lowerarm_l", "hand_l", wrist)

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
    scene = bpy.context.scene
    scene.render.fps = FPS
    rig = import_rig()
    piloting = rig.animation_data.action
    rest_frame = int(piloting.frame_range[0])
    scene.frame_set(rest_frame)
    base = {b.name: b.matrix_basis.copy() for b in rig.pose.bones}

    normal, fingers = hand_frame(rig)
    shoulder, elbow, wrist = (world_head(rig, n) for n in ("upperarm_l", "lowerarm_l", "hand_l"))
    axis = (wrist - shoulder).normalized()
    rest_pole = ((elbow - shoulder) - axis * (elbow - shoulder).dot(axis)).normalized()
    thumb_side = normal.dot(world_head(rig, "thumb_03_l") - wrist)
    print(f"QPW_ANIM rest wrist={tuple(round(v, 3) for v in wrist)} palm={tuple(round(v, 2) for v in normal)} "
          f"fingers={tuple(round(v, 2) for v in fingers)} pole={tuple(round(v, 2) for v in rest_pole)} "
          f"thumb_on_palm_side={thumb_side > 0}")
    rest = {
        "shoulder": shoulder,
        "arm_length": (elbow - shoulder).length + (wrist - elbow).length,
        "pose": Pose(wrist, normal, fingers, rest_pole, 0.0, 0.0),
    }

    action = bpy.data.actions.new(ASSET_NAME)
    rig.animation_data.action = action
    arm_bones = [b.name for b in rig.pose.bones if _in_branch(b, "clavicle_l")]
    track = {"wrist": [], "ball": [], "palm": []}

    for frame in range(0, LAST_FRAME + 1):
        for bone in rig.pose.bones:
            bone.matrix_basis = base[bone.name]
        update()
        if frame > 0:
            solve(rig, pose_at(frame, rig, rest), rest_frame)
        for bone in rig.pose.bones:
            bone.keyframe_insert("location", frame=frame, group=bone.name)
            bone.keyframe_insert("rotation_quaternion", frame=frame, group=bone.name)
            bone.keyframe_insert("scale", frame=frame, group=bone.name)
        n, _ = hand_frame(rig)
        track["wrist"].append(world_head(rig, "hand_l"))
        track["palm"].append(n)
        track["ball"].append(palm_centre(rig) + n * (BALL_RADIUS + 0.012))

    scene.frame_start, scene.frame_end = 0, LAST_FRAME
    bpy.data.actions.remove(piloting)
    report(rig, track, arm_bones)

    out = qpw.output_dir(ASSET_NAME)
    export(rig, os.path.join(out, f"{ASSET_NAME}.fbx"))
    preview(rig, track, os.path.join(out, f"{ASSET_NAME}_preview.png"))
    qpw.save_blend(os.path.join(out, f"{ASSET_NAME}.blend"))


def _in_branch(bone, root):
    while bone:
        if bone.name == root:
            return True
        bone = bone.parent
    return False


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
    # The last part of the forearm meets the palm, which is meant to touch the ball.
    for label, a, b, reach in (("upperarm", shoulder, elbow, 1.0), ("forearm", elbow, wrist, 0.8)):
        segment = b - a
        t = max(0.0, min(reach, (ball - a).dot(segment) / segment.length_squared))
        gap = (ball - (a + segment * t)).length - BALL_RADIUS - 0.05
        print(f"QPW_ANIM clearance {label} {gap * 100:.1f} cm")
    wanted = KEYS["carry"]["ball"]
    print(f"QPW_ANIM carry_target_miss {(ball - wanted).length * 100:.1f} cm")
    print(f"QPW_ANIM ball_carry=({ball.x:.3f}, {ball.y:.3f}, {ball.z:.3f}) wrist_reach="
          f"{tuple(round(v, 3) for v in track['wrist'][7])} catch_frame={CATCH_FRAME} "
          f"arm_bones={len(arm_bones)}")


def export(rig, path):
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.export_scene.fbx(
        filepath=path, use_selection=True, object_types={"ARMATURE"}, add_leaf_bones=False,
        bake_anim=True, bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False,
        bake_anim_force_startend_keying=True, bake_anim_step=1.0, bake_anim_simplify_factor=0.0,
        apply_unit_scale=True, use_armature_deform_only=False, primary_bone_axis="Y", secondary_bone_axis="X",
        armature_nodetype="NULL")
    print(f"QPW_OUTPUT fbx={path}")


def preview(rig, track, path):
    """A strip of frames with a stand-in body (sticks between joints) and the ball."""
    body_mat = qpw.material("M_Body", (0.55, 0.57, 0.62), roughness=0.6)
    arm_mat = qpw.material("M_Arm", (0.95, 0.55, 0.2), roughness=0.5)
    ball_mat = qpw.material("M_Ball", (0.55, 0.06, 0.04), roughness=0.5)
    frames = [0, 4, 7, CATCH_FRAME, 14, LAST_FRAME]
    arm_set = {b.name for b in rig.pose.bones if _in_branch(b, "clavicle_l")}
    for slot, frame in enumerate(frames):
        bpy.context.scene.frame_set(frame)
        # 3 x 2 grid, read left to right then top to bottom from the front-left camera.
        offset = Vector(((slot % 3) * 1.5 - 1.5, (slot % 3) * 0.35, -(slot // 3) * 1.3))
        for bone in rig.pose.bones:
            if not bone.parent or bone.name.startswith(("ik_", "interaction", "center_of_mass", "root")):
                continue
            if any(bone.name.startswith(f) and bone.name.endswith("_r") for f in FINGERS + ["thumb"]):
                continue
            a = rig.matrix_world @ bone.parent.head + offset
            b = rig.matrix_world @ bone.head + offset
            if (a - b).length < 0.01:
                continue
            thick = 0.012 if any(bone.name.startswith(f) for f in FINGERS + ["thumb"]) else 0.03
            qpw.tube("Stick", [a, b], thick, sides=8, mat=arm_mat if bone.name in arm_set else body_mat)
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


build()
