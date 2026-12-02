"""
Imports Blender pipeline assets into the project (runs inside the Unreal editor's Python).

For each asset name (e.g. SM_Quaffle) it reads SourceArt/Generated/<Asset>/ and creates, under
/Game/Quidditch/Art/<Short>/:
  * SM_<Short>                the static mesh (Blender's material slot is replaced)
  * T_<Short>_BaseColor       sRGB colour
  * T_<Short>_Normal          tangent-space normal (Blender bakes OpenGL, so green is flipped)
  * T_<Short>_ORM             occlusion / roughness / metallic masks
  * MI_<Short>                an instance of the shared master material M_QPWBaked

Re-running replaces the assets in place, so references (e.g. the gallery) stay valid.
Run it through Tools/Unreal/ImportArt.ps1, or from the editor's Python console:
    py "Tools/Unreal/ImportArt.py" SM_Quaffle SM_Bludger
"""

import os
import sys

import unreal

PROJECT_DIR = unreal.Paths.convert_relative_path_to_full(unreal.Paths.project_dir())
SOURCE_ROOT = os.path.join(PROJECT_DIR, "SourceArt", "Generated")
ART_ROOT = "/Game/Quidditch/Art"
MASTER_PATH = f"{ART_ROOT}/Materials/M_QPWBaked"

asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
assets = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary


def log(message):
    unreal.log(f"QPW_IMPORT {message}")


def short_name(asset_name):
    return asset_name[3:] if asset_name.startswith("SM_") else asset_name


def import_file(filename, folder, name, options=None):
    task = unreal.AssetImportTask()
    task.set_editor_property("filename", filename)
    task.set_editor_property("destination_path", folder)
    task.set_editor_property("destination_name", name)
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", True)
    task.set_editor_property("save", False)
    if options:
        task.set_editor_property("options", options)
    asset_tools.import_asset_tasks([task])
    path = f"{folder}/{name}"
    if not assets.does_asset_exist(path):
        raise RuntimeError(f"Import failed for {filename}")
    return assets.load_asset(path)


def import_texture(path, folder, name, kind):
    texture = import_file(path, folder, name)
    if kind == "Normal":
        texture.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        texture.set_editor_property("srgb", False)
        texture.set_editor_property("flip_green_channel", True)
    elif kind == "ORM":
        texture.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        texture.set_editor_property("srgb", False)
    else:
        texture.set_editor_property("srgb", True)
    assets.save_loaded_asset(texture)
    return texture


def mesh_import_options():
    """Mesh only: materials and textures come from our own textures and master material."""
    pipeline = None
    try:
        pipeline = unreal.InterchangeGenericAssetsPipeline()
        material_pipeline = pipeline.get_editor_property("material_pipeline")
        material_pipeline.set_editor_property("import_materials", False)
        texture_pipeline = material_pipeline.get_editor_property("texture_pipeline")
        texture_pipeline.set_editor_property("import_textures", False)
    except Exception as error:  # Older import path: fall back to the legacy FBX options.
        log(f"Interchange options unavailable ({error}); using FBX import UI")
        pipeline = unreal.FbxImportUI()
        pipeline.set_editor_property("import_materials", False)
        pipeline.set_editor_property("import_textures", False)
        pipeline.set_editor_property("import_as_skeletal", False)
    return pipeline


def ensure_master(defaults):
    """The one master material every baked asset shares (base colour x tint, normal, ORM)."""
    if assets.does_asset_exist(MASTER_PATH):
        return assets.load_asset(MASTER_PATH)

    folder, name = MASTER_PATH.rsplit("/", 1)
    material = asset_tools.create_asset(name, folder, unreal.Material, unreal.MaterialFactoryNew())

    def sampler(param, texture, sampler_type, x, y):
        node = mel.create_material_expression(material, unreal.MaterialExpressionTextureSampleParameter2D, x, y)
        node.set_editor_property("parameter_name", param)
        node.set_editor_property("texture", texture)
        node.set_editor_property("sampler_type", sampler_type)
        return node

    base = sampler("BaseColorMap", defaults["BaseColor"], unreal.MaterialSamplerType.SAMPLERTYPE_COLOR, -700, -300)
    normal = sampler("NormalMap", defaults["Normal"], unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL, -700, 50)
    orm = sampler("ORMMap", defaults["ORM"], unreal.MaterialSamplerType.SAMPLERTYPE_MASKS, -700, 350)

    tint = mel.create_material_expression(material, unreal.MaterialExpressionVectorParameter, -700, -520)
    tint.set_editor_property("parameter_name", "Tint")
    tint.set_editor_property("default_value", unreal.LinearColor(1.0, 1.0, 1.0, 1.0))
    multiply = mel.create_material_expression(material, unreal.MaterialExpressionMultiply, -350, -350)
    mel.connect_material_expressions(base, "RGB", multiply, "A")
    mel.connect_material_expressions(tint, "", multiply, "B")

    mel.connect_material_property(multiply, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(normal, "RGB", unreal.MaterialProperty.MP_NORMAL)
    mel.connect_material_property(orm, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    mel.connect_material_property(orm, "G", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(orm, "B", unreal.MaterialProperty.MP_METALLIC)

    mel.recompile_material(material)
    assets.save_loaded_asset(material)
    log(f"created {MASTER_PATH}")
    return material


def import_asset(asset_name):
    short = short_name(asset_name)
    source = os.path.join(SOURCE_ROOT, asset_name)
    folder = f"{ART_ROOT}/{short}"
    if not os.path.isdir(source):
        raise RuntimeError(f"Nothing built for {asset_name}: run Tools/Blender/BuildAsset.ps1 -Asset {asset_name}")

    textures = {}
    for kind in ("BaseColor", "Normal", "ORM"):
        png = os.path.join(source, f"T_{short}_{kind}.png")
        textures[kind] = import_texture(png, folder, f"T_{short}_{kind}", kind)

    master = ensure_master(textures)

    instance_path = f"{folder}/MI_{short}"
    if assets.does_asset_exist(instance_path):
        instance = assets.load_asset(instance_path)
    else:
        instance = asset_tools.create_asset(f"MI_{short}", folder, unreal.MaterialInstanceConstant,
                                            unreal.MaterialInstanceConstantFactoryNew())
    mel.set_material_instance_parent(instance, master)
    mel.set_material_instance_texture_parameter_value(instance, "BaseColorMap", textures["BaseColor"])
    mel.set_material_instance_texture_parameter_value(instance, "NormalMap", textures["Normal"])
    mel.set_material_instance_texture_parameter_value(instance, "ORMMap", textures["ORM"])
    assets.save_loaded_asset(instance)

    mesh = import_file(os.path.join(source, f"{asset_name}.fbx"), folder, asset_name, mesh_import_options())
    mesh.set_material(0, instance)
    assets.save_loaded_asset(mesh)

    bounds = mesh.get_bounding_box()
    size = bounds.max - bounds.min
    log(f"{asset_name} -> {folder} tris={mesh.get_num_triangles(0)} "
        f"size=({size.x:.1f}, {size.y:.1f}, {size.z:.1f}) material={instance.get_path_name()}")


def main(names):
    if not names:
        raise RuntimeError("Pass one or more asset names, e.g. SM_Quaffle")
    failures = 0
    for name in names:
        try:
            import_asset(name)
        except Exception as error:
            failures += 1
            unreal.log_error(f"QPW_IMPORT_FAILED {name}: {error}")
    log(f"done ({len(names) - failures} imported, {failures} failed)")


main([a for a in sys.argv[1:] if not a.startswith("-")])
