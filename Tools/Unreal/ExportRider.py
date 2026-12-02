"""
Exports the rider rig for animating in Blender (runs inside the Unreal editor's Python).

Writes SourceArt/Generated/Rider/Anim_Piloting.fbx: the mannequin skeleton and mesh with the
piloting loop, which Blender animations start from so they blend cleanly with it. Also prints
the rider setup (mesh, skeleton, the Quaffle socket and the held-ball offsets).

    .\\Tools\\Unreal\\RunEditorScript.ps1 -Script ExportRider.py
"""

import os
import sys

import unreal

PROJECT_DIR = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
OUT_DIR = os.path.join(PROJECT_DIR, "SourceArt", "Generated", "Rider")
assets = unreal.EditorAssetLibrary


def log(message):
    unreal.log(f"QPW_RIG {message}")


def find_asset(class_name, name_contains):
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    found = registry.get_assets_by_class(unreal.TopLevelAssetPath("/Script/Engine", class_name), True)
    return [a for a in found if name_contains.lower() in str(a.asset_name).lower()
            and str(a.package_path).startswith("/Game")]


def describe_rider():
    broom_bp = assets.load_asset("/Game/Quidditch/Items/BP_Broom")
    broom = unreal.get_default_object(broom_bp.generated_class())
    rider = broom.get_editor_property("rider_mesh")
    mesh = rider.get_editor_property("skeletal_mesh_asset") if rider else None
    log(f"rider mesh={mesh.get_path_name() if mesh else None} "
        f"anim_class={rider.get_editor_property('anim_class') if rider else None} "
        f"relative={rider.get_relative_transform() if rider else None}")
    if not mesh:
        return None
    skeleton = mesh.get_editor_property("skeleton")
    log(f"skeleton={skeleton.get_path_name()}")
    # Mesh sockets first, then the skeleton's (get_socket_by_index walks both).
    for index in range(mesh.num_sockets()):
        socket = mesh.get_socket_by_index(index)
        log(f"socket {socket.get_editor_property('socket_name')} bone={socket.get_editor_property('bone_name')} "
            f"loc={socket.get_editor_property('relative_location')} "
            f"rot={socket.get_editor_property('relative_rotation')}")
    return mesh


def describe_data():
    for data in find_asset("DataAsset", "Quaffle") + find_asset("PrimaryDataAsset", "RiderAnim"):
        asset = data.get_asset()
        log(f"data {asset.get_path_name()} class={asset.get_class().get_name()}")
    rider_anims = find_asset("PrimaryDataAsset", "RiderAnim")
    for entry in rider_anims:
        piloting = entry.get_asset().get_editor_property("piloting_animation")
        if piloting:
            log(f"piloting={piloting.get_path_name()} length={piloting.get_play_length():.3f} "
                f"skeleton={piloting.get_editor_property('skeleton').get_path_name()}")
            return piloting
    return None


def describe_quaffle_offsets():
    registry = unreal.AssetRegistryHelpers.get_asset_registry()
    for data in registry.get_assets_by_path("/Game/Quidditch/Items/Data", True):
        if "quaffle" in str(data.asset_name).lower():
            asset = data.get_asset()
            try:
                log(f"quaffle data {asset.get_path_name()} socket={asset.get_editor_property('socket_name')} "
                    f"held_offset={asset.get_editor_property('held_offset')} "
                    f"held_rotation={asset.get_editor_property('held_rotation_offset')}")
            except Exception as error:
                log(f"quaffle data {asset.get_path_name()} ({error})")


def export(asset, filename, exporter):
    """FBX export. The mesh and the animation go to separate files: baking a preview mesh into an
    animation export needs a renderer, which the headless editor doesn't have."""
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, filename)
    task = unreal.AssetExportTask()
    task.set_editor_property("object", asset)
    task.set_editor_property("filename", path)
    task.set_editor_property("automated", True)
    task.set_editor_property("prompt", False)
    task.set_editor_property("replace_identical", True)
    task.set_editor_property("exporter", exporter)
    options = unreal.FbxExportOption()
    options.set_editor_property("export_preview_mesh", False)
    options.set_editor_property("ascii", False)
    options.set_editor_property("force_front_x_axis", False)
    task.set_editor_property("options", options)
    ok = unreal.Exporter.run_asset_export_task(task)
    size = os.path.getsize(path) if os.path.exists(path) else 0
    log(f"export {'ok' if ok and size else 'FAILED'} path={path} size={size}")


mesh = describe_rider()
piloting = describe_data()
describe_quaffle_offsets()
if piloting:
    export(piloting, "Anim_Piloting.fbx", unreal.AnimSequenceExporterFBX())
# The skinned mesh is only for previews in Blender, and exporting it needs a renderer, so it is
# exported only when running inside the full editor (pass "mesh").
if mesh and "mesh" in sys.argv[1:]:
    export(mesh, "SKM_Manny_Simple.fbx", unreal.SkeletalMeshExporterFBX())
log("done")
