"""The Sky panel (3D view, BOZ tab): the map's skies, the sky material and the sky box.

A sky is six faces of a cube (source/skies/<name>/<face>.png) or the game's own (Kino's). Any face
with a sky material shows the sky in the view direction, in the game and in the viewport (the
material reads an Environment Texture with the view direction, like the game's skyboxQuad shader).
Everything here is in bozkit.sky, so scripts can do the same.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import bpy
import mathutils
from bpy.props import EnumProperty, StringProperty
from bpy.types import Operator, Panel

from ._bozkit import blender_scene, sky
from . import convert, link

MATERIAL_PREFIX = "BOZ Sky: "
SKY_BOX = "Sky box"
FACE_LABELS = {"right": "Right", "left": "Left", "up": "Up", "down": "Down", "front": "Front",
               "back": "Back"}
# Words in six pictures' file names that say the face (checked in this order).
FACE_WORDS = [("right", ("right", "rt", "px", "posx")), ("left", ("left", "lf", "nx", "negx")),
              ("up", ("up", "top", "py", "posy")), ("down", ("down", "dn", "bottom", "bot", "ny", "negy")),
              ("front", ("front", "ft", "pz", "posz")), ("back", ("back", "bk", "nz", "negz"))]


def _source() -> Path | None:
    return link.source_dir()


def _read():
    from ._bozkit import library, sdkhome
    client = os.environ.get("BOZ_CLIENT") or sdkhome.Settings.load().client
    pack = library.open_game(client or None)
    return pack.read if pack is not None else None


def skies() -> list[dict]:
    source = _source()
    if source is None:
        return []
    try:
        return sky.load_skies(source)
    except sky.SkyError:
        return []


def _entry(name: str) -> dict | None:
    return next((s for s in skies() if s.get("name") == name), None)


# The sky material ---------------------------------------------------------------------------------

def _panorama_image(name: str, faces: dict):
    """The sky as Blender's equirectangular picture (packed in the .blend, made from the faces)."""
    import numpy
    pano = sky.blender_panorama(faces, 256)
    image_name = f"boz_sky_{name}_view"
    image = bpy.data.images.get(image_name)
    if image is None or tuple(image.size) != (512, 256):
        if image is not None:
            bpy.data.images.remove(image)
        image = bpy.data.images.new(image_name, 512, 256)
    rgba = numpy.concatenate([pano[::-1].astype(numpy.float32) / 255.0,
                              numpy.ones((256, 512, 1), dtype=numpy.float32)], axis=-1)
    image.pixels.foreach_set(rgba.ravel())
    image.colorspace_settings.name = "sRGB"
    image.pack()
    return image


def refresh_view(name: str) -> None:
    """Remake the viewport picture of the sky *name* (after its faces changed)."""
    entry = _entry(name)
    material = bpy.data.materials.get(MATERIAL_PREFIX + name)
    if entry is None or material is None:
        return
    try:
        faces = sky.faces_of(_source(), entry, _read())
    except (sky.SkyError, OSError):
        return
    node = material.node_tree.nodes.get("BOZ Sky")
    if node is not None:
        node.image = _panorama_image(name, faces)


def sky_material(name: str):
    """The material that shows the sky *name* (made once; any face can use it)."""
    material = bpy.data.materials.get(MATERIAL_PREFIX + name)
    if material is not None:
        return material
    material = bpy.data.materials.new(MATERIAL_PREFIX + name)
    material["boz_sky"] = name
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.clear()
    geometry = nodes.new("ShaderNodeNewGeometry")
    flip = nodes.new("ShaderNodeVectorMath")
    flip.operation = "SCALE"
    flip.inputs["Scale"].default_value = -1.0
    environment = nodes.new("ShaderNodeTexEnvironment")
    environment.name = "BOZ Sky"
    emission = nodes.new("ShaderNodeEmission")
    output = nodes.new("ShaderNodeOutputMaterial")
    links.new(geometry.outputs["Incoming"], flip.inputs[0])
    links.new(flip.outputs["Vector"], environment.inputs["Vector"])
    links.new(environment.outputs["Color"], emission.inputs["Color"])
    links.new(emission.outputs["Emission"], output.inputs["Surface"])
    for index, node in enumerate((geometry, flip, environment, emission, output)):
        node.location = (index * 220 - 440, 0)
    refresh_view(name)
    return material


def sky_of(material) -> str:
    """The sky a material shows ('' for an ordinary one)."""
    return str(material.get("boz_sky", "")) if material is not None else ""


def used_skies(scene) -> set[str]:
    out = set()
    for obj in scene.objects:
        if obj.type == "MESH":
            out |= {sky_of(slot.material) for slot in obj.material_slots} - {""}
    return out


def problems(scene) -> list[tuple[str, str]]:
    source = _source()
    if source is None:
        return []
    return [(message, "") for message in sky.check_skies(source, used_skies(scene))]


# Adding skies -------------------------------------------------------------------------------------

def _unique_name(base: str) -> str:
    name = re.sub(r"[^a-z0-9_]", "_", base.lower()).strip("_") or "sky"
    if not name[0].isalpha():
        name = "sky_" + name
    name = name[:32]
    taken = {s.get("name") for s in skies()}
    candidate, number = name, 2
    while candidate in taken:
        candidate = f"{name[:28]}_{number}"
        number += 1
    return candidate


def _after_add(context, name: str) -> None:
    context.scene["boz_sky_open"] = name
    if bpy.data.materials.get(MATERIAL_PREFIX + name) is not None:
        refresh_view(name)
    link.write_source(link.map_scene())


LAYOUT_ITEMS = [("auto", "Tell from its shape", "Cross, strip, grid or panorama, from the picture's shape")] + \
    [(key, label, "") for key, label in sky.LAYOUT_LABELS.items() if key != "faces"]


class BOZ_OT_sky_add_image(Operator):
    bl_idname = "boz.sky_add_image"
    bl_label = "Add a sky from a picture"
    bl_description = ("A skybox picture (a cross, strip or grid of six faces, or a 2:1 panorama): "
                      "it is cut into the six faces")
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp", options={"HIDDEN"})
    layout_kind: EnumProperty(name="Layout", items=LAYOUT_ITEMS)
    name: StringProperty(name="Name", description="The sky's name (a-z, 0-9, _), as scripts use it")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        from PIL import Image
        source = _source()
        if source is None:
            self.report({"ERROR"}, "Open a map from the SDK launcher first")
            return {"CANCELLED"}
        try:
            picture = Image.open(self.filepath)
            layout = None if self.layout_kind == "auto" else self.layout_kind
            faces = sky.faces_from(picture, layout)
            name = self.name.strip() or _unique_name(Path(self.filepath).stem)
            sky.add_sky(source, name, faces)
            folder = source / "skies" / name
            picture.convert("RGB").save(folder / "picture.png")   # kept to cut it again
            used = layout or sky.layout_of(*picture.size)
        except (OSError, sky.SkyError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _after_add(context, name)
        self.report({"INFO"}, f"Sky {name}: {sky.LAYOUT_LABELS.get(used, used)}, "
                              f"{faces['up'].size[0]} px faces")
        return {"FINISHED"}


class BOZ_OT_sky_add_faces(Operator):
    bl_idname = "boz.sky_add_faces"
    bl_label = "Add a sky from six pictures"
    bl_description = ("Six face pictures, named with right, left, up, down, front and back "
                      "(or px, nx, py, ny, pz, nz)")
    bl_options = {"REGISTER", "UNDO"}

    directory: StringProperty(subtype="DIR_PATH")
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement)
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp", options={"HIDDEN"})
    name: StringProperty(name="Name", description="The sky's name (a-z, 0-9, _), as scripts use it")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        from PIL import Image
        source = _source()
        if source is None:
            self.report({"ERROR"}, "Open a map from the SDK launcher first")
            return {"CANCELLED"}
        pictures = {}
        for item in self.files:
            words = re.split(r"[^a-z0-9]+", Path(item.name).stem.lower())
            for face, keys in FACE_WORDS:
                if face not in pictures and any(word in keys for word in words):
                    pictures[face] = Path(self.directory) / item.name
                    break
        try:
            faces = sky.faces_from_files({face: Image.open(path) for face, path in pictures.items()})
            name = self.name.strip() or _unique_name(Path(self.directory.rstrip("/\\")).name)
            sky.add_sky(source, name, faces)
        except (OSError, sky.SkyError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _after_add(context, name)
        return {"FINISHED"}


class BOZ_OT_sky_add_game(Operator):
    bl_idname = "boz.sky_add_game"
    bl_label = "Add Kino's sky"
    bl_description = "The clouds Kino der Toten shows through its windows"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        source = _source()
        if source is None:
            self.report({"ERROR"}, "Open a map from the SDK launcher first")
            return {"CANCELLED"}
        name = "kino" if _entry("kino") is None else _unique_name("kino")
        sky.add_sky(source, name, game="kino")
        _after_add(context, name)
        return {"FINISHED"}


class BOZ_OT_sky_recut(Operator):
    bl_idname = "boz.sky_recut"
    bl_label = "Cut again"
    bl_description = "Cut the sky's picture again with another layout"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()
    layout_kind: EnumProperty(name="Layout", items=LAYOUT_ITEMS[1:])

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from PIL import Image
        source = _source()
        picture = source / "skies" / self.name / "picture.png" if source else None
        if picture is None or not picture.is_file():
            self.report({"ERROR"}, "This sky was not made from one picture")
            return {"CANCELLED"}
        try:
            image = Image.open(picture)
            sky.add_sky(source, self.name, sky.faces_from(image, self.layout_kind))
        except (OSError, sky.SkyError) as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        _after_add(context, self.name)
        return {"FINISHED"}


class BOZ_OT_sky_swap(Operator):
    bl_idname = "boz.sky_swap"
    bl_label = "Swap two faces"
    bl_description = "Swap two of the sky's faces (when a picture put them in another order)"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()
    first: EnumProperty(name="Face", items=[(f, FACE_LABELS[f], "") for f in sky.FACES])
    second: EnumProperty(name="With", items=[(f, FACE_LABELS[f], "") for f in sky.FACES], default="back")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        folder = _source() / "skies" / self.name
        a, b = folder / f"{self.first}.png", folder / f"{self.second}.png"
        if self.first == self.second or not a.is_file() or not b.is_file():
            return {"CANCELLED"}
        temp = folder / "swap.tmp"
        a.rename(temp)
        b.rename(a)
        temp.rename(b)
        _after_add(context, self.name)
        return {"FINISHED"}


class BOZ_OT_sky_turn(Operator):
    bl_idname = "boz.sky_turn"
    bl_label = "Turn a face"
    bl_description = "Turn one face a quarter clockwise (an up or down face that does not line up)"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()
    face: EnumProperty(name="Face", items=[(f, FACE_LABELS[f], "") for f in sky.FACES], default="up")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        from PIL import Image
        path = _source() / "skies" / self.name / f"{self.face}.png"
        if not path.is_file():
            return {"CANCELLED"}
        Image.open(path).transpose(Image.Transpose.ROTATE_270).save(path)
        _after_add(context, self.name)
        return {"FINISHED"}


class BOZ_OT_sky_remove(Operator):
    bl_idname = "boz.sky_remove"
    bl_label = "Remove the sky"
    bl_description = "Remove this sky from the map (faces that show it lose it)"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        sky.remove_sky(_source(), self.name)
        material = bpy.data.materials.get(MATERIAL_PREFIX + self.name)
        if material is not None:
            bpy.data.materials.remove(material)
        link.write_source(link.map_scene())
        return {"FINISHED"}


# Using a sky --------------------------------------------------------------------------------------

class BOZ_OT_sky_use(Operator):
    bl_idname = "boz.sky_use"
    bl_label = "Show on the selection"
    bl_description = ("Give the selected objects (or, in Edit Mode, the selected faces) this sky: "
                      "a window or a hole in the ceiling then shows it")
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()

    def execute(self, context):
        material = sky_material(self.name)
        targets = [obj for obj in context.selected_objects if obj.type == "MESH"]
        if not targets:
            self.report({"ERROR"}, "Select a model first")
            return {"CANCELLED"}
        for obj in targets:
            data = obj.data
            if material.name not in data.materials:
                data.materials.append(material)
            index = list(data.materials).index(material)
            if obj.mode == "EDIT":
                import bmesh
                mesh = bmesh.from_edit_mesh(data)
                for face in mesh.faces:
                    if face.select:
                        face.material_index = index
                bmesh.update_edit_mesh(data)
            else:
                data.materials.clear()
                data.materials.append(material)
        link.write_source(link.map_scene())
        return {"FINISHED"}


def _map_bounds(scene):
    """(low, high) of the map's models and base level, in game centimetres."""
    low, high = [float("inf")] * 3, [float("-inf")] * 3
    for obj in scene.objects:
        if obj.type != "MESH" or obj.name == SKY_BOX or obj.boz.role not in ("model", "reference"):
            continue
        for corner in obj.bound_box:
            point = blender_scene.from_blender(tuple(obj.matrix_world @ mathutils.Vector(corner)))
            for axis in range(3):
                low[axis] = min(low[axis], point[axis])
                high[axis] = max(high[axis], point[axis])
    if low[0] == float("inf"):
        return (-1000.0, -200.0, -1000.0), (1000.0, 800.0, 1000.0)
    return tuple(low), tuple(high)


class BOZ_OT_sky_box(Operator):
    bl_idname = "boz.sky_box"
    bl_label = "Add sky box"
    bl_description = ("A box round the whole map that shows the sky all round (made again round the "
                      "map when the map grew). Nothing collides with it")
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()

    def execute(self, context):
        scene = link.map_scene()
        low, high = _map_bounds(scene)
        vertices, triangles = sky.sky_box(low, high, margin=1000.0)
        data = bpy.data.meshes.new(SKY_BOX)
        data.from_pydata([blender_scene.to_blender(v) for v in vertices], [], [tuple(t) for t in triangles])
        data.uv_layers.new(name="UVMap")
        data.materials.append(sky_material(self.name))
        data.update()
        obj = bpy.data.objects.get(SKY_BOX)
        if obj is not None and obj.type == "MESH":
            old = obj.data
            obj.data = data
            if old.users == 0:
                bpy.data.meshes.remove(old)
        else:
            obj = bpy.data.objects.new(SKY_BOX, data)
            convert.map_collection(scene).objects.link(obj)
        obj.location = (0.0, 0.0, 0.0)
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        obj.scale = (1.0, 1.0, 1.0)
        obj.boz.role = "model"
        obj.boz.collision = "none"
        obj.boz.shape = "mesh"
        obj.hide_select = True          # clicks go through it to the map
        link.write_source(scene)
        self.report({"INFO"}, f"Sky box round the map, showing {self.name}")
        return {"FINISHED"}


# The panel ----------------------------------------------------------------------------------------

def _face_icons(name: str) -> dict:
    """Preview icons of the sky's faces (Blender images of the PNG files)."""
    source = _source()
    out = {}
    for face in sky.FACES:
        path = source / "skies" / name / f"{face}.png" if source else None
        if path is None or not path.is_file():
            continue
        key = f"boz_sky_{name}_{face}"
        image = bpy.data.images.get(key)
        if image is None or Path(bpy.path.abspath(image.filepath)) != path:
            if image is not None:
                bpy.data.images.remove(image)
            image = bpy.data.images.load(str(path))
            image.name = key
        else:
            stamp = path.stat().st_mtime
            if image.get("boz_stamp") != stamp:
                image.reload()
        image["boz_stamp"] = path.stat().st_mtime
        out[face] = image.preview_ensure().icon_id
    return out


class BOZ_PT_sky(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BOZ"
    bl_label = "Sky"
    bl_order = 5
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        project = link.current_project()
        return project is not None and project.kind == "map"

    def draw(self, context):
        layout = self.layout
        column = layout.column(align=True)
        column.operator(BOZ_OT_sky_add_image.bl_idname, text="Add a sky from a picture…", icon="IMAGE_DATA")
        column.operator(BOZ_OT_sky_add_faces.bl_idname, text="Add a sky from six pictures…",
                        icon="FILE_IMAGE")
        column.operator(BOZ_OT_sky_add_game.bl_idname, text="Add Kino's sky", icon="WORLD")
        listed = skies()
        if not listed:
            layout.label(text="No skies yet", icon="INFO")
            return
        used = used_skies(link.map_scene())
        for entry in listed:
            name = entry.get("name", "")
            box = layout.box()
            row = box.row()
            row.label(text=name + ("  (shown)" if name in used else ""),
                      icon="WORLD" if entry.get("game") else "IMAGE_DATA")
            row.operator(BOZ_OT_sky_remove.bl_idname, text="", icon="X").name = name
            if entry.get("game"):
                box.label(text=sky.GAME_SKIES.get(entry["game"], entry["game"]))
            else:
                icons = _face_icons(name)
                grid = box.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
                for face in ("left", "front", "right", "back", "up", "down"):
                    cell = grid.column(align=True)
                    if face in icons:
                        cell.template_icon(icon_value=icons[face], scale=3.0)
                    cell.label(text=FACE_LABELS[face])
                fix = box.row(align=True)
                if (_source() / "skies" / name / "picture.png").is_file():
                    fix.operator(BOZ_OT_sky_recut.bl_idname, text="Cut again…").name = name
                fix.operator(BOZ_OT_sky_swap.bl_idname, text="Swap…").name = name
                fix.operator(BOZ_OT_sky_turn.bl_idname, text="Turn…").name = name
            use = box.row(align=True)
            use.operator(BOZ_OT_sky_box.bl_idname, text="Sky box", icon="CUBE").name = name
            use.operator(BOZ_OT_sky_use.bl_idname, text="On selection", icon="MATERIAL").name = name
        layout.label(text="Scripts: boz.sky.set(\"name\")", icon="SCRIPT")


CLASSES = [BOZ_OT_sky_add_image, BOZ_OT_sky_add_faces, BOZ_OT_sky_add_game, BOZ_OT_sky_recut,
           BOZ_OT_sky_swap, BOZ_OT_sky_turn, BOZ_OT_sky_remove, BOZ_OT_sky_use, BOZ_OT_sky_box,
           BOZ_PT_sky]


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
