"""
Puts the Blender art in the gym's art gallery (editor Python).

    .\\Tools\\Unreal\\RunEditorScript.ps1 -Script SetupGallery.py            # apply
    .\\Tools\\Unreal\\RunEditorScript.ps1 -Script SetupGallery.py -Arguments probe

  * fills DA_GymArtGallery: the back row keeps what the game uses now (relabelled "in game now")
    plus the Blender animations on the mannequin (the Quaffle grab and the two turning poses); the
    front row is the Blender art in EXHIBITS, each in front of the piece it would replace. Safe to re-run.
  * sits each model on its pedestal from its bounds, so a new model only needs a scale
  * lays the gallery out in Lvl_Gym (two rows that line up) and saves the level
  * "probe" only prints what is there
"""

import sys

import unreal

GALLERY_DATA = "/Game/Quidditch/Gym/DA_GymArtGallery"
LEVEL = "/Game/Levels/Lvl_Gym"
ART = "/Game/Quidditch/Art"
ANIMS = "/Game/Quidditch/Animations/Rider"
RIDER_MESH = "/Game/Characters/Mannequins/Meshes/SKM_Manny_Simple"

assets = unreal.EditorAssetLibrary
PROBE = "probe" in sys.argv[1:]

# title, description, mesh, scale, extra lift (cm), rotation (pitch, yaw, roll)
EXHIBITS = [
    ("Quaffle", "Stitched leather, 30 cm. Shown x3.5.", f"{ART}/Quaffle/SM_Quaffle", 3.5, 25.0, (0, 0, 0)),
    ("Bludger", "Dented cast iron, 25 cm. Shown x4.", f"{ART}/Bludger/SM_Bludger", 4.0, 25.0, (0, 0, 0)),
    ("Golden Snitch", "Gold with silver feather wings. Shown x2.5.", f"{ART}/SnitchWinged/SM_SnitchWinged", 2.5, 40.0, (0, 0, 0)),
    ("Goal Hoop", "Brass ring on a painted post, 5.5 m. Shown x0.4.", f"{ART}/GoalHoop/SM_GoalHoop", 0.4, 0.0, (0, 0, 0)),
    ("Broomstick", "Walnut shaft, brass bindings, birch twigs. Full size.", f"{ART}/Broomstick/SM_Broomstick", 1.0, 40.0, (0, 0, 0)),
    ("Beater's Bat", "Ash with a leather grip, 75 cm. Shown x2.", f"{ART}/BeaterBat/SM_BeaterBat", 2.0, 0.0, (90, 0, 0)),
]
# Blender animations shown on the mannequin: title, animation, description.
ANIMATION_EXHIBITS = [
    ("Quaffle Grab", "Anim_QuaffleGrab",
     "Animated in Blender on the mannequin. Catches the Quaffle and tucks it high and tight, like a running back."),
    ("Turning Left", "Anim_RiderTurnLeft",
     "Blender pose, blended in by how hard the broom turns: lean in, look through the turn, knees in."),
    ("Turning Right", "Anim_RiderTurnRight",
     "Blender pose, blended in by how hard the broom turns: the free arm swings out for balance."),
]
ANIMATION_TITLES = {title for title, _, _ in ANIMATION_EXHIBITS}
# The meshes the game uses today, in the same column order as EXHIBITS.
IN_GAME_TITLES = {
    "ball_mesh": "Quaffle (in game now)",
    "bludger_mesh": "Bludger (in game now)",
    "SM_Snitch": "Snitch (in game now)",
    "broom_mesh": "Broom (in game now)",
}


def log(message):
    unreal.log(f"QPW_GALLERY {message}")


def fail(message):
    unreal.log_error(f"QPW_GALLERY_FAILED {message}")


def describe_exhibit(exhibit):
    mesh = exhibit.get_editor_property("static_mesh") or exhibit.get_editor_property("skeletal_mesh")
    log(f"  exhibit '{exhibit.get_editor_property('title')}' mesh={mesh.get_path_name() if mesh else None} "
        f"scale={exhibit.get_editor_property('display_scale')} height={exhibit.get_editor_property('display_height')} "
        f"rot={exhibit.get_editor_property('display_rotation')} turntable={exhibit.get_editor_property('turntable')}")


def mesh_bounds(mesh):
    bounds = mesh.get_bounding_box()
    nanite = mesh.get_editor_property("nanite_settings").get_editor_property("enabled")
    return bounds.min, bounds.max, nanite


def rotated_bottom(mesh, rotation, scale):
    """Lowest point of the mesh after rotating it (as the gallery does), relative to its pivot."""
    low, high, _ = mesh_bounds(mesh)
    rotator = unreal.Rotator(roll=rotation[2], pitch=rotation[0], yaw=rotation[1])
    corners = [unreal.MathLibrary.greater_greater_vector_rotator(unreal.Vector(x, y, z), rotator) * scale
               for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)]
    return min(c.z for c in corners), corners


def build_exhibit(title, description, mesh_path, scale, lift, rotation):
    mesh = assets.load_asset(mesh_path)
    if not mesh:
        raise RuntimeError(f"missing {mesh_path}: run Tools/Unreal/ImportArt.ps1 first")
    bottom, corners = rotated_bottom(mesh, rotation, scale)
    centre_x = (max(c.x for c in corners) + min(c.x for c in corners)) * 0.5
    centre_y = (max(c.y for c in corners) + min(c.y for c in corners)) * 0.5
    low, high, nanite = mesh_bounds(mesh)
    log(f"{title}: bounds {low} .. {high} nanite={nanite} off-centre=({centre_x:.0f}, {centre_y:.0f}) cm")

    exhibit = unreal.GymExhibit()
    exhibit.set_editor_property("title", unreal.Text(title))
    exhibit.set_editor_property("description", unreal.Text(description))
    exhibit.set_editor_property("static_mesh", mesh)
    exhibit.set_editor_property("display_scale", unreal.Vector(scale, scale, scale))
    exhibit.set_editor_property("display_height", -bottom + lift)
    exhibit.set_editor_property("display_rotation", unreal.Rotator(roll=rotation[2], pitch=rotation[0], yaw=rotation[1]))
    exhibit.set_editor_property("turntable", True)
    return exhibit


def animation_exhibit(title, anim_name, description):
    anim = assets.load_asset(f"{ANIMS}/{anim_name}")
    if not anim:
        raise RuntimeError(f"missing {ANIMS}/{anim_name}: run Tools/Unreal/ImportRiderAnim.py first")
    exhibit = unreal.GymExhibit()
    exhibit.set_editor_property("title", unreal.Text(title))
    exhibit.set_editor_property("description", unreal.Text(description))
    exhibit.set_editor_property("skeletal_mesh", assets.load_asset(RIDER_MESH))
    exhibit.set_editor_property("animation", anim)
    exhibit.set_editor_property("display_height", 20.0)
    exhibit.set_editor_property("display_rotation", unreal.Rotator(yaw=90.0))  # face the entrance
    exhibit.set_editor_property("turntable", False)
    return exhibit


def mesh_name(exhibit):
    mesh = exhibit.get_editor_property("static_mesh") or exhibit.get_editor_property("skeletal_mesh")
    return mesh.get_name() if mesh else ""


def setup_gallery_data():
    """Back row: what the game uses now (plus the rider and the animations). Front row, nearest the
    entrance: the new art, each piece in front of the in-game version it would replace."""
    data = assets.load_asset(GALLERY_DATA)
    current = list(data.get_editor_property("exhibits"))
    log(f"{GALLERY_DATA} has {len(current)} exhibits")
    for exhibit in current:
        describe_exhibit(exhibit)

    new = [build_exhibit(*entry) for entry in EXHIBITS]
    if PROBE:
        return
    new_meshes = {mesh_name(e) for e in new}
    kept = [e for e in current if mesh_name(e) not in new_meshes and str(e.get_editor_property("title")) not in ANIMATION_TITLES]
    for exhibit in kept:
        title = IN_GAME_TITLES.get(mesh_name(exhibit))
        if title:
            exhibit.set_editor_property("title", unreal.Text(title))
    order = list(IN_GAME_TITLES)
    kept.sort(key=lambda e: order.index(mesh_name(e)) if mesh_name(e) in order else len(order))

    animations = [animation_exhibit(*entry) for entry in ANIMATION_EXHIBITS]
    exhibits = kept + animations + new
    data.set_editor_property("exhibits", exhibits)
    assets.save_loaded_asset(data)
    log(f"gallery now has {len(exhibits)} exhibits ({len(new)} new art, {len(kept)} in-game pieces, "
        f"{len(animations)} animations)")
    return len(kept) + len(animations)


def setup_level(back_row):
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
    galleries = [a for a in actors if isinstance(a, unreal.GymArtGallery)]
    if not galleries:
        raise RuntimeError(f"no GymArtGallery in {LEVEL}")
    for gallery in galleries:
        # Two rows that line up column by column, inside the 50 m wide pavilion.
        per_row = max(back_row, len(EXHIBITS))
        gallery.set_editor_property("exhibits_per_row", per_row)
        gallery.set_editor_property("spacing", min(700.0, 4600.0 / max(per_row - 1, 1)))
        gallery.set_editor_property("row_spacing", 900.0)
        gallery.call_method("Refresh")  # editor button; the layout also rebuilds whenever the level loads
        built = [c for c in gallery.get_components_by_class(unreal.MeshComponent)
                 if c.component_has_tag("GymExhibit") and c.get_attach_parent()
                 and c.get_attach_parent().get_attach_parent() != gallery.root_component]
        log(f"{gallery.get_actor_label()} rebuilt: {max(back_row, len(EXHIBITS))} per row, "
            f"{len(built)} exhibit meshes, bounds {gallery.get_actor_bounds(False)[1]}")
    subsystem.save_current_level()


def describe_level():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    subsystem.load_level(LEVEL)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem).get_all_level_actors()
    for actor in actors:
        if isinstance(actor, unreal.GymArtGallery):
            log(f"gallery actor {actor.get_actor_label()} at {actor.get_actor_location()} yaw={actor.get_actor_rotation().yaw:.0f} "
                f"spacing={actor.get_editor_property('spacing')} per_row={actor.get_editor_property('exhibits_per_row')} "
                f"row_spacing={actor.get_editor_property('row_spacing')} folder={actor.get_folder_path()}")
    for actor in actors:
        folder = str(actor.get_folder_path())
        if "Art" in folder or "Gallery" in actor.get_actor_label():
            box = actor.get_actor_bounds(False)
            log(f"  {folder}/{actor.get_actor_label()} {actor.get_class().get_name()} at {box[0]} extent {box[1]}")


try:
    back_row = setup_gallery_data()
    describe_level()
    if not PROBE:
        setup_level(back_row)
except Exception as error:
    fail(str(error))
log("done")
