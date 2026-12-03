"""
Shared helpers for rider animations built in Blender on the real mannequin rig.

Tools/Unreal/RunEditorScript.ps1 -Script ExportRider.py exports the skeleton with the piloting loop
to SourceArt/Generated/Rider/Anim_Piloting.fbx. Every rider animation starts from the loop's first
frame, so the game can layer it over the live loop (the grab replaces the arm; the turning poses
add only what they change).

Bones are posed procedurally: rotations about world axes, and an analytic two-bone IK that puts a
wrist on a target with the elbow toward a pole. Rig space is metres: the rider faces -Y, +X is
their left, +Z is up.
"""

import math
import os

import bpy
from mathutils import Matrix, Quaternion, Vector

import qpw_blender as qpw

FORWARD = Vector((0.0, -1.0, 0.0))
UP = Vector((0.0, 0.0, 1.0))
LEFT = Vector((1.0, 0.0, 0.0))
FINGERS = ["index", "middle", "ring", "pinky"]


def import_rig():
    path = os.path.join(os.getcwd(), "SourceArt", "Generated", "Rider", "Anim_Piloting.fbx")
    if not os.path.exists(path):
        raise RuntimeError("Export the rig first: Tools/Unreal/RunEditorScript.ps1 -Script ExportRider.py")
    bpy.ops.import_scene.fbx(filepath=path, automatic_bone_orientation=False, ignore_leaf_bones=False)
    rig = next(o for o in bpy.context.scene.objects if o.type == "ARMATURE")
    for bone in rig.pose.bones:
        bone.rotation_mode = "QUATERNION"
    return rig


def start_from_piloting(rig, fps):
    """Goes to the piloting loop's first frame; returns (base pose to reset to, the loop's action)."""
    scene = bpy.context.scene
    scene.render.fps = fps
    piloting = rig.animation_data.action
    scene.frame_set(int(piloting.frame_range[0]))
    base = {b.name: b.matrix_basis.copy() for b in rig.pose.bones}
    return base, piloting


def reset(rig, base):
    for bone in rig.pose.bones:
        bone.matrix_basis = base[bone.name]
    update()


def update():
    bpy.context.view_layer.update()


def world_head(rig, name):
    return rig.matrix_world @ rig.pose.bones[name].head


def world_rotation(rig, name):
    return (rig.matrix_world @ rig.pose.bones[name].matrix).to_quaternion()


def rotate_bone_world(rig, name, rotation, pivot=None):
    """Rotates a pose bone by a world-space rotation about its head (children follow)."""
    bone = rig.pose.bones[name]
    to_arm = rig.matrix_world.inverted()
    rot_arm = (to_arm.to_quaternion() @ rotation @ rig.matrix_world.to_quaternion()).to_matrix().to_4x4()
    head = bone.head.copy() if pivot is None else to_arm @ pivot
    bone.matrix = Matrix.Translation(head) @ rot_arm @ Matrix.Translation(-head) @ bone.matrix
    update()


def turn(axis, degrees):
    return Quaternion(axis, math.radians(degrees))


def set_world_rotation(rig, name, wanted):
    """Turns a bone about its head so its world rotation becomes wanted."""
    rotate_bone_world(rig, name, wanted @ world_rotation(rig, name).inverted())


def aim_bone(rig, name, child, target_world):
    """Swings a bone about its head so its child's head moves onto target_world's direction."""
    head = world_head(rig, name)
    current = world_head(rig, child) - head
    wanted = target_world - head
    rotate_bone_world(rig, name, current.rotation_difference(wanted))


def arm_pole(rig, side):
    """Which way the elbow points now (perpendicular to shoulder->wrist)."""
    shoulder, elbow, wrist = (world_head(rig, f"{n}_{side}") for n in ("upperarm", "lowerarm", "hand"))
    axis = (wrist - shoulder).normalized()
    return ((elbow - shoulder) - axis * (elbow - shoulder).dot(axis)).normalized()


def two_bone_ik(rig, side, wrist_target, pole):
    """Puts the wrist on wrist_target (or as close as the arm reaches) with the elbow toward pole."""
    shoulder = world_head(rig, f"upperarm_{side}")
    upper = (world_head(rig, f"lowerarm_{side}") - shoulder).length
    lower = (world_head(rig, f"hand_{side}") - world_head(rig, f"lowerarm_{side}")).length

    to_target = wrist_target - shoulder
    distance = min(to_target.length, (upper + lower) * 0.995)
    axis = to_target.normalized()
    cos_a = (upper * upper + distance * distance - lower * lower) / (2.0 * upper * distance)
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))
    side_dir = (pole - axis * pole.dot(axis)).normalized()
    elbow = shoulder + axis * upper * cos_a + side_dir * upper * sin_a
    wrist = shoulder + axis * distance

    aim_bone(rig, f"upperarm_{side}", f"lowerarm_{side}", elbow)
    aim_bone(rig, f"lowerarm_{side}", f"hand_{side}", wrist)


def in_branch(bone, root):
    while bone:
        if bone.name == root:
            return True
        bone = bone.parent
    return False


def key_all(rig, frame):
    for bone in rig.pose.bones:
        bone.keyframe_insert("location", frame=frame, group=bone.name)
        bone.keyframe_insert("rotation_quaternion", frame=frame, group=bone.name)
        bone.keyframe_insert("scale", frame=frame, group=bone.name)


def export_anim(rig, path):
    """Skeleton + the rig's current action, for Tools/Unreal/ImportRiderAnim.py."""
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


def stick_figure(rig, offset, highlight=(), skip_right_fingers=True, limb=0.03):
    """Sticks between joints for previews (the rig itself doesn't render). Highlighted bones are orange.
    limb is the stick radius (about 0.045 shows real arm thickness)."""
    body_mat = qpw.material("M_Body", (0.55, 0.57, 0.62), roughness=0.6)
    hot_mat = qpw.material("M_Arm", (0.95, 0.55, 0.2), roughness=0.5)
    for bone in rig.pose.bones:
        if not bone.parent or bone.name.startswith(("ik_", "interaction", "center_of_mass", "root")):
            continue
        finger = any(bone.name.startswith(f) for f in FINGERS + ["thumb"])
        if finger and skip_right_fingers and bone.name.endswith("_r"):
            continue
        a = rig.matrix_world @ bone.parent.head + offset
        b = rig.matrix_world @ bone.head + offset
        if (a - b).length < 0.01:
            continue
        qpw.tube("Stick", [a, b], 0.012 if finger else limb, sides=8,
                 mat=hot_mat if bone.name in highlight else body_mat)


def clear_meshes():
    for obj in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
        bpy.data.objects.remove(obj, do_unlink=True)


def render_views(path_stem, views, distance_scale=2.6, resolution=700):
    """Renders the scene's meshes from several directions: {suffix: view vector}."""
    paths = []
    for suffix, view in views.items():
        path = f"{path_stem}_{suffix}.png"
        qpw.render_preview(path, resolution=resolution, view=view, distance_scale=distance_scale)
        print(f"QPW_OUTPUT preview={path}")
        paths.append(path)
    return paths
