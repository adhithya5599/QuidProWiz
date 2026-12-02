"""
Shared helpers for QuidProWiz asset scripts that run inside Blender.

Asset scripts live in Tools/Blender/assets/ and are run headless through
Tools/Blender/BuildAsset.ps1, e.g.

    .\\Tools\\Blender\\BuildAsset.ps1 -Asset SM_PipelineTest

Conventions (keep these so assets import into Unreal correctly):
  * Units: model in metres (Blender default). 1 m in Blender = 100 Unreal units.
  * Facing: the asset's front faces Blender +X (arrives as Unreal +X, an actor's forward),
    up is +Z. Blender -Y becomes Unreal +Y. Pivot at the world origin.
  * Names: Unreal prefixes (SM_ static mesh, SK_ skeletal mesh, M_ material slot).
  * Each script builds the asset from scratch, so every asset is reproducible.

Outputs go to SourceArt/Generated/<AssetName>/: the .fbx Unreal imports, a .blend
for hand-tweaking, and a _preview.png render for quick review.
"""

import math
import os
import random
import sys

import bmesh
import bpy
from mathutils import Matrix, Vector


# --- Arguments ---------------------------------------------------------------------------------

def script_args():
    """Arguments passed after '--' on the Blender command line, as a dict of --key value pairs."""
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    args = {}
    key = None
    for token in argv:
        if token.startswith("--"):
            key = token[2:]
            args[key] = True
        elif key:
            args[key] = token
            key = None
    return args


def output_dir(asset_name):
    args = script_args()
    root = args.get("out") or os.path.join(os.getcwd(), "SourceArt", "Generated")
    path = os.path.join(root, asset_name)
    os.makedirs(path, exist_ok=True)
    return path


# --- Scene --------------------------------------------------------------------------------------

def reset_scene():
    """Start from an empty scene with metric units."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    return scene


def material(name, color, roughness=0.6, metallic=0.0):
    """Creates (or reuses) a simple principled material; its name becomes the Unreal slot name."""
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = (*color, 1.0)
        bsdf.inputs["Roughness"].default_value = roughness
        bsdf.inputs["Metallic"].default_value = metallic
    mat.diffuse_color = (*color, 1.0)  # used by the Workbench preview render
    return mat


def assign_material(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


def join(objects, name):
    """Joins objects into one mesh object called name."""
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]
    bpy.ops.object.join()
    result = bpy.context.view_layer.objects.active
    result.name = name
    result.data.name = name
    return result


def finalize(obj, smooth_angle_degrees=40.0):
    """Applies transforms, sets smoothing and generates UVs so the mesh imports cleanly."""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if hasattr(bpy.ops.object, "shade_smooth_by_angle"):
        # Blender 4.1+: marks sharp edges directly (no modifier to evaluate on export).
        bpy.ops.object.shade_smooth_by_angle(angle=math.radians(smooth_angle_degrees))
    else:
        bpy.ops.object.shade_auto_smooth(angle=math.radians(smooth_angle_degrees))

    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.0)
    # Repack so every island gets texture space in proportion to its real surface area
    # (small parts such as stitches or twigs would otherwise eat the margins).
    try:
        bpy.ops.uv.pack_islands(rotate=True, margin_method="FRACTION", margin=0.004, shape_method="CONCAVE")
    except TypeError:
        bpy.ops.uv.pack_islands(rotate=True, margin=0.004)
    bpy.ops.object.mode_set(mode="OBJECT")
    return obj


# --- Geometry -----------------------------------------------------------------------------------
# Small procedural builders. They return mesh objects linked to the scene with outward normals.

def mesh_object(name, verts, faces, mat=None):
    """Creates a mesh object from raw vertex/face lists and makes its normals point outward."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], faces)
    mesh.validate()
    bm = bmesh.new()
    bm.from_mesh(mesh)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    if mat:
        obj.data.materials.append(mat)
    return obj


def lathe(name, profile, segments=24, axis="X", mat=None, origin=(0.0, 0.0, 0.0)):
    """Revolves a profile of (position along axis, radius) pairs around X or Z.

    A radius of 0 closes that end with a single point, so solid shapes need no separate caps.
    """
    verts, faces, rings = [], [], []
    for along, radius in profile:
        if radius <= 1e-6:
            rings.append([len(verts)])
            verts.append(_axis_point(axis, along, 0.0, 0.0))
            continue
        ring = []
        for s in range(segments):
            angle = 2.0 * math.pi * s / segments
            ring.append(len(verts))
            verts.append(_axis_point(axis, along, radius * math.cos(angle), radius * math.sin(angle)))
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        faces.extend(_bridge(a, b))
    # Close open ends with a cap so the mesh stays watertight for baking.
    for ring in (rings[0], rings[-1]):
        if len(ring) > 2:
            faces.append(list(ring))
    offset = Vector(origin)
    return mesh_object(name, [v + offset for v in verts], faces, mat)


def _axis_point(axis, along, a, b):
    if axis == "X":
        return Vector((along, a, b))
    if axis == "Y":
        return Vector((b, along, a))
    return Vector((a, b, along))


def _bridge(a, b):
    """Faces joining two vertex rings (either may be a single point)."""
    if len(a) == 1 and len(b) == 1:
        return []
    if len(a) == 1:
        return [[a[0], b[i], b[(i + 1) % len(b)]] for i in range(len(b))]
    if len(b) == 1:
        return [[a[i], b[0], a[(i + 1) % len(a)]] for i in range(len(a))]
    n = len(a)
    return [[a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]] for i in range(n)]


def tube(name, points, radii, sides=8, closed=False, cap=True, mat=None, twist_up=None):
    """Sweeps a circle along a polyline. radii is one radius per point (or a single number).

    Uses parallel-transport frames so the tube doesn't twist; closed=True joins the ends into a loop.
    """
    points = [Vector(p) for p in points]
    if not isinstance(radii, (list, tuple)):
        radii = [radii] * len(points)
    count = len(points)

    tangents = []
    for i in range(count):
        if closed:
            prev, nxt = points[i - 1], points[(i + 1) % count]
        else:
            prev, nxt = points[max(i - 1, 0)], points[min(i + 1, count - 1)]
        tangents.append((nxt - prev).normalized())

    up = Vector(twist_up) if twist_up else (Vector((0, 0, 1)) if abs(tangents[0].z) < 0.9 else Vector((1, 0, 0)))
    normal = (up - tangents[0] * up.dot(tangents[0])).normalized()

    verts, faces, rings = [], [], []
    for i in range(count):
        t = tangents[i]
        normal = (normal - t * normal.dot(t)).normalized()
        binormal = t.cross(normal)
        r = radii[i]
        if r <= 1e-6:
            rings.append([len(verts)])
            verts.append(points[i].copy())
            continue
        ring = []
        for s in range(sides):
            angle = 2.0 * math.pi * s / sides
            ring.append(len(verts))
            verts.append(points[i] + (normal * math.cos(angle) + binormal * math.sin(angle)) * r)
        rings.append(ring)

    for a, b in zip(rings, rings[1:]):
        faces.extend(_bridge(a, b))
    if closed:
        faces.extend(_bridge(rings[-1], rings[0]))
    elif cap:
        for ring in (rings[0], rings[-1]):
            if len(ring) > 2:
                faces.append(list(ring))
    return mesh_object(name, verts, faces, mat)


def smoothstep(edge0, edge1, x):
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def seeded(seed):
    """A private random generator so asset scripts are reproducible."""
    return random.Random(seed)


# --- Procedural materials -----------------------------------------------------------------------

class Shader:
    """Builds a procedural Principled material node by node.

    Inputs accept a node socket or a constant. Every texture defaults to Object coordinates
    (metres), so patterns keep their real-world size whatever the UV layout.
    Nodes are looked up by type, never by name, so this works in any Blender language.
    """

    def __init__(self, name):
        self.mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.tree = self.mat.node_tree
        self.nodes = self.tree.nodes
        self.links = self.tree.links
        self.bsdf = next(n for n in self.nodes if n.type == "BSDF_PRINCIPLED")
        self.coords = self.node("ShaderNodeTexCoord").outputs["Object"]

    # Plumbing.
    def node(self, idname, **props):
        n = self.nodes.new(idname)
        for key, value in props.items():
            setattr(n, key, value)
        return n

    def feed(self, socket, value):
        if hasattr(value, "is_output"):
            self.links.new(value, socket)
        elif isinstance(value, (tuple, list)) and len(value) == 3 and socket.type == "RGBA":
            socket.default_value = (*value, 1.0)
        elif isinstance(value, (int, float)) and socket.type == "RGBA":
            socket.default_value = (value, value, value, 1.0)
        else:
            socket.default_value = value

    @staticmethod
    def _sock(sockets, name, kind=None):
        return next(s for s in sockets if s.name == name and (kind is None or s.type == kind) and s.enabled)

    # Textures (return a float or colour socket).
    def noise(self, scale, detail=4.0, roughness=0.5, distortion=0.0, out="Fac", coords=None):
        n = self.node("ShaderNodeTexNoise")
        self.feed(n.inputs["Scale"], scale)
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = roughness
        n.inputs["Distortion"].default_value = distortion
        self.links.new(coords or self.coords, n.inputs["Vector"])
        return n.outputs[out]

    def voronoi(self, scale, feature="F1", randomness=1.0, out="Distance", coords=None):
        n = self.node("ShaderNodeTexVoronoi", feature=feature)
        n.inputs["Scale"].default_value = scale
        n.inputs["Randomness"].default_value = randomness
        self.links.new(coords or self.coords, n.inputs["Vector"])
        return n.outputs[out]

    def wave(self, scale, kind="RINGS", direction="X", distortion=4.0, detail=3.0, profile="SIN", coords=None):
        n = self.node("ShaderNodeTexWave", wave_type=kind, wave_profile=profile)
        if kind == "RINGS":
            n.rings_direction = direction
        else:
            n.bands_direction = direction
        n.inputs["Scale"].default_value = scale
        n.inputs["Distortion"].default_value = distortion
        n.inputs["Detail"].default_value = detail
        self.links.new(coords or self.coords, n.inputs["Vector"])
        return n.outputs["Fac"]

    def ao(self, distance, samples=16):
        n = self.node("ShaderNodeAmbientOcclusion", samples=samples, only_local=True)
        n.inputs["Distance"].default_value = distance
        return n.outputs["AO"]

    def scaled(self, coords_offset=None, scale=(1.0, 1.0, 1.0)):
        """Object coordinates stretched per axis (e.g. to make grain run along a shaft)."""
        n = self.node("ShaderNodeMapping")
        self.links.new(self.coords, n.inputs["Vector"])
        n.inputs["Scale"].default_value = scale
        if coords_offset:
            n.inputs["Location"].default_value = coords_offset
        return n.outputs["Vector"]

    # Maths.
    def ramp(self, fac, stops):
        """Colour (or grey) ramp: stops is a list of (position, value)."""
        n = self.node("ShaderNodeValToRGB")
        self.feed(n.inputs["Fac"], fac)
        elements = n.color_ramp.elements
        while len(elements) < len(stops):
            elements.new(0.5)
        for element, (position, value) in zip(elements, stops):
            element.position = position
            element.color = (*value, 1.0) if isinstance(value, (tuple, list)) else (value, value, value, 1.0)
        return n.outputs["Color"]

    def mix(self, a, b, fac, blend="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.feed(self._sock(n.inputs, "Factor", "VALUE"), fac)
        self.feed(self._sock(n.inputs, "A", "RGBA"), a)
        self.feed(self._sock(n.inputs, "B", "RGBA"), b)
        return self._sock(n.outputs, "Result", "RGBA")

    def math(self, op, a, b=0.0, clamp=False):
        n = self.node("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.feed(n.inputs[0], a)
        self.feed(n.inputs[1], b)
        return n.outputs[0]

    def remap(self, value, from_min, from_max, to_min=0.0, to_max=1.0):
        n = self.node("ShaderNodeMapRange", clamp=True)
        self.feed(n.inputs["Value"], value)
        n.inputs["From Min"].default_value = from_min
        n.inputs["From Max"].default_value = from_max
        n.inputs["To Min"].default_value = to_min
        n.inputs["To Max"].default_value = to_max
        return n.outputs["Result"]

    # Output.
    def surface(self, base_color, roughness, metallic=0.0, height=None, bump_strength=0.3, bump_distance=0.001):
        self.feed(self.bsdf.inputs["Base Color"], base_color)
        self.feed(self.bsdf.inputs["Roughness"], roughness)
        self.feed(self.bsdf.inputs["Metallic"], metallic)
        if height is not None:
            bump = self.node("ShaderNodeBump")
            bump.inputs["Strength"].default_value = bump_strength
            bump.inputs["Distance"].default_value = bump_distance
            self.links.new(height, bump.inputs["Height"])
            self.links.new(bump.outputs["Normal"], self.bsdf.inputs["Normal"])
        # Workbench previews read the viewport colour.
        if isinstance(base_color, (tuple, list)):
            self.mat.diffuse_color = (*base_color, 1.0)
        return self.mat


# --- Texture baking -----------------------------------------------------------------------------

def _use_cycles(samples):
    scene = bpy.context.scene
    try:
        scene.render.engine = "CYCLES"
    except TypeError as error:
        raise RuntimeError(f"Cycles is needed for baking: {error}")
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    return scene


def _ensure_world(ao_distance):
    scene = bpy.context.scene
    world = scene.world or bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    background.inputs["Color"].default_value = (0.35, 0.37, 0.40, 1.0)
    background.inputs["Strength"].default_value = 1.0
    world.light_settings.distance = ao_distance
    return world


def _new_image(name, size, non_color):
    image = bpy.data.images.new(name, size, size, alpha=False)
    image.colorspace_settings.name = "Non-Color" if non_color else "sRGB"
    return image


def _set_bake_target(materials, image):
    for mat in materials:
        nodes = mat.node_tree.nodes
        target = next((n for n in nodes if n.type == "TEX_IMAGE" and n.get("qpw_bake_target")), None)
        if not target:
            target = nodes.new("ShaderNodeTexImage")
            target["qpw_bake_target"] = True
        target.image = image
        for n in nodes:
            n.select = False
        target.select = True
        nodes.active = target


def _bake(obj, kind, image, materials, margin=16, **kwargs):
    _set_bake_target(materials, image)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.bake(type=kind, margin=margin, use_clear=True, **kwargs)


def _bake_input_as_emission(obj, materials, input_name, image):
    """Bakes one Principled input (e.g. Base Color, Metallic) by routing it through emission.

    Baking emission captures the input exactly, whatever the lighting or metalness.
    """
    saved = []
    for mat in materials:
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        links = mat.node_tree.links
        source = bsdf.inputs[input_name]
        emission = bsdf.inputs["Emission Color"]
        strength = bsdf.inputs["Emission Strength"]
        saved.append((mat, tuple(emission.default_value), strength.default_value,
                      [l.from_socket for l in emission.links]))
        for link in list(emission.links):
            links.remove(link)
        if source.links:
            links.new(source.links[0].from_socket, emission)
        else:
            value = source.default_value
            emission.default_value = (*value[:3], 1.0) if hasattr(value, "__len__") else (value, value, value, 1.0)
        strength.default_value = 1.0

    _bake(obj, "EMIT", image, materials)

    for mat, color, power, sources in saved:
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        emission = bsdf.inputs["Emission Color"]
        for link in list(emission.links):
            mat.node_tree.links.remove(link)
        for source in sources:
            mat.node_tree.links.new(source, emission)
        emission.default_value = color
        bsdf.inputs["Emission Strength"].default_value = power


def _pixels(image):
    import numpy as np
    data = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(-1, 4)


def bake_pbr(obj, asset_name, size=1024, ao_distance=0.05, samples=16, ao_samples=48):
    """Bakes the object's procedural materials into an Unreal-ready texture set.

    Writes T_<Name>_BaseColor (sRGB), T_<Name>_Normal (tangent space, OpenGL / green up) and
    T_<Name>_ORM (R = ambient occlusion, G = roughness, B = metallic) next to the FBX, then
    swaps the object to a single material that uses them, so the export has one slot.
    Unreal imports the normal map with "Flip Green Channel" on.
    """
    import numpy as np

    short = asset_name[3:] if asset_name.startswith("SM_") else asset_name
    out = output_dir(asset_name)
    materials = [m for m in obj.data.materials if m]
    _use_cycles(samples)
    _ensure_world(ao_distance)

    base = _new_image(f"T_{short}_BaseColor", size, non_color=False)
    _bake_input_as_emission(obj, materials, "Base Color", base)

    rough = _new_image(f"T_{short}_Rough", size, non_color=True)
    _bake_input_as_emission(obj, materials, "Roughness", rough)

    metal = _new_image(f"T_{short}_Metal", size, non_color=True)
    _bake_input_as_emission(obj, materials, "Metallic", metal)

    normal = _new_image(f"T_{short}_Normal", size, non_color=True)
    _bake(obj, "NORMAL", normal, materials, normal_space="TANGENT")

    bpy.context.scene.cycles.samples = ao_samples
    occlusion = _new_image(f"T_{short}_AO", size, non_color=True)
    _bake(obj, "AO", occlusion, materials)

    orm = _new_image(f"T_{short}_ORM", size, non_color=True)
    packed = np.ones((size * size, 4), dtype=np.float32)
    packed[:, 0] = _pixels(occlusion)[:, 0]
    packed[:, 1] = _pixels(rough)[:, 0]
    packed[:, 2] = _pixels(metal)[:, 0]
    orm.pixels.foreach_set(packed.ravel())

    textures = {}
    for image, suffix in ((base, "BaseColor"), (normal, "Normal"), (orm, "ORM")):
        path = os.path.join(out, f"T_{short}_{suffix}.png")
        image.filepath_raw = path
        image.file_format = "PNG"
        image.save()
        textures[suffix] = path

    _use_baked_material(obj, f"M_{short}", base, normal, orm)
    return textures


def _use_baked_material(obj, name, base, normal, orm):
    """Replaces every slot with one material driven by the baked maps (what Unreal will rebuild)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")

    base_node = nodes.new("ShaderNodeTexImage")
    base_node.image = base
    links.new(base_node.outputs["Color"], bsdf.inputs["Base Color"])

    orm_node = nodes.new("ShaderNodeTexImage")
    orm_node.image = orm
    split = nodes.new("ShaderNodeSeparateColor")
    links.new(orm_node.outputs["Color"], split.inputs["Color"])
    links.new(split.outputs[1], bsdf.inputs["Roughness"])
    links.new(split.outputs[2], bsdf.inputs["Metallic"])

    normal_node = nodes.new("ShaderNodeTexImage")
    normal_node.image = normal
    normal_map = nodes.new("ShaderNodeNormalMap")
    links.new(normal_node.outputs["Color"], normal_map.inputs["Color"])
    links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])

    obj.data.materials.clear()
    obj.data.materials.append(mat)
    for polygon in obj.data.polygons:
        polygon.material_index = 0


# --- Output -------------------------------------------------------------------------------------

def export_fbx(obj, path):
    """Exports one mesh object as an Unreal-ready FBX."""
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.fbx(
        filepath=path,
        use_selection=True,
        object_types={"MESH"},
        apply_unit_scale=True,
        apply_scale_options="FBX_SCALE_NONE",
        axis_forward="-Z",
        axis_up="Y",
        mesh_smooth_type="FACE",
        use_tspace=True,
        add_leaf_bones=False,
        bake_anim=False,
    )
    return path


def render_preview(path, resolution=512, realistic=False, view=(1.0, -1.4, 0.8), distance_scale=3.2):
    """Renders a three-quarter view of everything in the scene to a PNG.

    realistic=True renders with Cycles and a simple light rig (used for baked assets);
    otherwise a fast Workbench render of the material colours.
    """
    scene = bpy.context.scene

    meshes = [o for o in scene.objects if o.type == "MESH"]
    corners = [o.matrix_world @ Vector(c) for o in meshes for c in o.bound_box]
    center = sum(corners, Vector()) / len(corners)
    radius = max((c - center).length for c in corners)

    camera_data = bpy.data.cameras.new("PreviewCamera")
    camera = bpy.data.objects.new("PreviewCamera", camera_data)
    scene.collection.objects.link(camera)
    direction = Vector(view).normalized()
    camera.location = center + direction * radius * distance_scale
    camera.rotation_euler = (center - camera.location).to_track_quat("-Z", "Y").to_euler()
    camera_data.lens = 50
    camera_data.clip_start = radius * 0.05
    camera_data.clip_end = radius * 20.0
    scene.camera = camera

    temporary = [camera]
    if realistic:
        _use_cycles(48)
        scene.cycles.use_denoising = True
        _ensure_world(radius)
        for name, energy, rotation in (("Key", 4.0, (50, 10, 30)), ("Rim", 2.5, (60, 0, 200))):
            light_data = bpy.data.lights.new(name, "SUN")
            light_data.energy = energy
            light_data.angle = math.radians(8.0)
            light = bpy.data.objects.new(name, light_data)
            light.rotation_euler = [math.radians(a) for a in rotation]
            scene.collection.objects.link(light)
            temporary.append(light)
        scene.view_settings.view_transform = "AgX" if "AgX" in [
            i.identifier for i in type(scene.view_settings).bl_rna.properties["view_transform"].enum_items] else "Standard"
    else:
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.display.shading.light = "STUDIO"
        scene.display.shading.color_type = "MATERIAL"
        scene.display.shading.show_cavity = True
    scene.render.resolution_x = resolution
    scene.render.resolution_y = resolution
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)

    for obj in temporary:
        bpy.data.objects.remove(obj, do_unlink=True)
    return path


def save_blend(path):
    bpy.ops.wm.save_as_mainfile(filepath=path, check_existing=False)
    return path


def publish(obj, asset_name, textures=None, preview_view=(1.0, -1.4, 0.8)):
    """Writes the FBX, preview and .blend for an asset and prints a summary line.

    Pass the result of bake_pbr as textures to get a lit preview and list the maps.
    """
    out = output_dir(asset_name)
    fbx = export_fbx(obj, os.path.join(out, f"{asset_name}.fbx"))
    preview = render_preview(os.path.join(out, f"{asset_name}_preview.png"),
                             realistic=bool(textures), view=preview_view)
    blend = save_blend(os.path.join(out, f"{asset_name}.blend"))
    for suffix, path in (textures or {}).items():
        print(f"QPW_OUTPUT texture_{suffix}={path}")

    dims = obj.dimensions
    tris = sum(len(p.vertices) - 2 for p in obj.data.polygons)
    print(f"QPW_ASSET name={asset_name} tris={tris} "
          f"size_cm=({dims.x * 100:.1f}, {dims.y * 100:.1f}, {dims.z * 100:.1f}) "
          f"materials={[m.name for m in obj.data.materials]}")
    print(f"QPW_OUTPUT fbx={fbx}")
    print(f"QPW_OUTPUT preview={preview}")
    print(f"QPW_OUTPUT blend={blend}")
