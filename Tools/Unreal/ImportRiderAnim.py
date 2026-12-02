"""
Imports a Blender rider animation onto the mannequin skeleton and checks it (editor Python).

    .\\Tools\\Unreal\\RunEditorScript.ps1 -Script ImportRiderAnim.py -Arguments Anim_QuaffleGrab

  * imports SourceArt/Generated/<Name>/<Name>.fbx to /Game/Quidditch/Animations/Rider/<Name>
  * round-trip check: frame 0 must match the piloting loop's first frame (it was built from it),
    so a scale or axis mix-up in the Blender export fails loudly here
  * for the Quaffle grab, works out where the ball sits in the carry pose relative to the hand's
    grip socket and writes it to DA_Quaffle (HeldOffset), so the ball rests in the palm
"""

import os
import sys

import unreal

PROJECT_DIR = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
SOURCE_ROOT = os.path.join(PROJECT_DIR, "SourceArt", "Generated")
DEST = "/Game/Quidditch/Animations/Rider"
SKELETON = "/Game/Characters/Mannequins/Meshes/SK_Mannequin"
RIDER_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple"
PILOTING = "/Game/Quidditch/Animations/Piloting/Anim_Piloting"
QUAFFLE_DATA = "/Game/Quidditch/Items/Data/DA_Quaffle"
QUAFFLE_BP = "/Game/Quidditch/Items/BP_Quaffle"
CHECK_BONES = ["pelvis", "spine_05", "head", "hand_r", "hand_l", "foot_l"]

assets = unreal.EditorAssetLibrary
WORLD = unreal.AnimPoseSpaces.WORLD


def log(message):
    unreal.log(f"QPW_ANIM {message}")


def fail(message):
    unreal.log_error(f"QPW_ANIM_FAILED {message}")


def import_options(skeleton):
    """Animation-only import onto an existing skeleton with the classic FBX importer.

    Interchange (the 5.x default) reports "nothing to import" for a skeleton-only FBX, so the
    classic importer is switched on for this import.
    """
    unreal.SystemLibrary.execute_console_command(None, "Interchange.FeatureFlags.Import.FBX false")
    ui = unreal.FbxImportUI()
    ui.set_editor_property("import_mesh", False)
    ui.set_editor_property("import_as_skeletal", True)
    ui.set_editor_property("import_animations", True)
    ui.set_editor_property("import_materials", False)
    ui.set_editor_property("import_textures", False)
    ui.set_editor_property("skeleton", skeleton)
    ui.set_editor_property("mesh_type_to_import", unreal.FBXImportType.FBXIT_ANIMATION)
    anim_data = ui.get_editor_property("anim_sequence_import_data")
    anim_data.set_editor_property("animation_length", unreal.FBXAnimationLengthImportType.FBXALIT_EXPORTED_TIME)
    anim_data.set_editor_property("import_bone_tracks", True)
    anim_data.set_editor_property("remove_redundant_keys", False)
    return ui


def import_anim(name):
    skeleton = assets.load_asset(SKELETON)
    fbx = os.path.join(SOURCE_ROOT, name, f"{name}.fbx")
    if not os.path.exists(fbx):
        raise RuntimeError(f"Build it first: Tools/Blender/BuildAsset.ps1 -Asset {name}")

    before = set(assets.list_assets(DEST, recursive=False)) if assets.does_directory_exist(DEST) else set()
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", fbx)
    task.set_editor_property("destination_path", DEST)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    task.set_editor_property("options", import_options(skeleton))
    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])

    target = f"{DEST}/{name}"
    if not assets.does_asset_exist(target):
        # Importers sometimes name the clip after the take; adopt the new sequence.
        created = [p for p in assets.list_assets(DEST, recursive=False) if p not in before]
        sequences = [p for p in created if isinstance(assets.load_asset(p), unreal.AnimSequence)]
        if not sequences:
            raise RuntimeError(f"No animation was created from {fbx} (new assets: {created})")
        assets.rename_asset(sequences[0], target)
    anim = assets.load_asset(target)
    for leftover in assets.list_assets(DEST, recursive=False):
        if leftover.split(".")[0] != target and leftover not in before:
            assets.delete_asset(leftover)
    assets.save_loaded_asset(anim)
    log(f"imported {target} length={anim.get_play_length():.3f}s skeleton={anim.get_editor_property('skeleton').get_name()}")
    return anim


def pose_at(anim, time):
    options = unreal.AnimPoseEvaluationOptions()
    options.set_editor_property("optional_skeletal_mesh", assets.load_asset(RIDER_MESH))
    return unreal.AnimPoseExtensions.get_anim_pose_at_time(anim, time, options)


def location(pose, bone):
    return unreal.AnimPoseExtensions.get_bone_pose(pose, bone, WORLD).translation


def check_round_trip(anim):
    piloting = assets.load_asset(PILOTING)
    ours, theirs = pose_at(anim, 0.0), pose_at(piloting, 0.0)
    worst = 0.0
    for bone in CHECK_BONES:
        gap = (location(ours, bone) - location(theirs, bone)).length()
        worst = max(worst, gap)
        log(f"frame0 {bone} differs by {gap:.2f} cm")
    if worst > 1.0:
        fail(f"frame 0 is {worst:.1f} cm off the piloting pose: the Blender export's scale or axes are wrong")
    else:
        log("round trip ok: frame 0 matches the piloting pose")


def quaffle_radius():
    """Radius of the ball you see (the collision sphere is padded to make pickups easier)."""
    blueprint = assets.load_asset(QUAFFLE_BP)
    ball = unreal.get_default_object(blueprint.generated_class())
    collision = ball.get_editor_property("collision_component").get_scaled_sphere_radius()
    mesh_component = ball.get_editor_property("ball_mesh")
    mesh = mesh_component.get_editor_property("static_mesh")
    extent = mesh.get_bounds().box_extent
    scale = (mesh_component.get_editor_property("relative_scale3d")
             * ball.get_editor_property("collision_component").get_editor_property("relative_scale3d"))
    visual = max(extent.x * scale.x, extent.y * scale.y, extent.z * scale.z)
    log(f"quaffle collision radius={collision:.1f} visible radius={visual:.1f} mesh={mesh.get_name()}")
    return visual


def place_quaffle(anim):
    """Ball centre for the carry pose (sitting in the palm), as an offset from the grip socket."""
    data = assets.load_asset(QUAFFLE_DATA)
    socket = data.get_editor_property("socket_name")
    radius = quaffle_radius()
    pose = pose_at(anim, anim.get_play_length())

    wrist = location(pose, "hand_l")
    index = location(pose, "index_01_l")
    pinky = location(pose, "pinky_01_l")
    middle = location(pose, "middle_01_l")
    thumb = location(pose, "thumb_03_l")
    normal = (index - wrist).cross(pinky - wrist).normal()
    if normal.dot(thumb - wrist) < 0.0:   # the palm side is the side the thumb sits on
        normal = -normal
    palm = wrist * 0.45 + middle * 0.55
    centre = palm + normal * (radius + 1.2)

    grip = unreal.AnimPoseExtensions.get_socket_pose(pose, socket, WORLD)
    offset = grip.inverse_transform_location(centre)
    data.set_editor_property("held_offset", offset)
    assets.save_loaded_asset(data)
    log(f"quaffle radius={radius:.1f} carry centre={centre} socket={socket} held_offset={offset}")


def main(names):
    for name in names:
        try:
            anim = import_anim(name)
            check_round_trip(anim)
            if name == "Anim_QuaffleGrab":
                place_quaffle(anim)
        except Exception as error:
            fail(f"{name}: {error}")
    log("done")


main([a for a in sys.argv[1:] if not a.startswith("-")])
