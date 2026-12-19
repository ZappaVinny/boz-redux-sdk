"""The palettes: the game's props, triggers, effects, models and textures as a Blender asset
library ("BOZ Game") shown in the World tab's asset browser.

The asset file is built from the SDK's asset library by palette_build.py in a background
Blender, the first time the editor opens and whenever the library changes. Assets are light
stand-ins; when one is dropped into the world it becomes the real entity, model or texture.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import bpy
from bpy.app.handlers import persistent

from ._bozkit import library, toolkit, world

from . import convert, game
from . import link

LIBRARY_NAME = "BOZ Game"
PALETTE_VERSION = 10  # 7: one Zombie spawn (Type), trap kinds, Window; 8: Marker; 9: Zombie jump;
                      # 10: Dropdown
_build = {"process": None}


def palette_dir() -> Path:
    return library.library_dir() / "blender"


def _stamp() -> dict | None:
    try:
        source = json.loads((library.library_dir() / "stamp.json").read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return {"palette": PALETTE_VERSION, "library": source, "pieces": _pieces_fingerprint()}


def _pieces_fingerprint() -> str:
    """Changes whenever the palette's contents could: the piece list (bozkit.toolkit) or the
    palette builder, so an editor update rebuilds the palette without a version bump."""
    import hashlib
    from ._bozkit import toolkit
    digest = hashlib.sha256()
    for path in (Path(toolkit.__file__), Path(__file__).with_name("palette_build.py")):
        try:
            digest.update(path.read_bytes())
        except OSError:
            pass
    return digest.hexdigest()[:16]


def needs_build() -> bool:
    stamp = _stamp()
    if stamp is None:
        return False      # no asset library yet: nothing to build from
    try:
        return json.loads((palette_dir() / "stamp.json").read_text(encoding='utf-8')) != stamp
    except (OSError, ValueError):
        return True


def register_library() -> None:
    libraries = bpy.context.preferences.filepaths.asset_libraries
    entry = libraries.get(LIBRARY_NAME)
    if entry is None:
        entry = libraries.new(name=LIBRARY_NAME, directory=str(palette_dir()))
    entry.path = str(palette_dir())
    entry.import_method = "APPEND"
    show_palette()


def show_palette() -> None:
    """Point every asset browser at the game's palette (not Blender's own assets) and reload it
    from disk (Blender keeps showing the old file's assets after a rebuild otherwise)."""
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "FILE_BROWSER" or area.ui_type != "ASSETS":
                continue
            for space in area.spaces:
                params = getattr(space, "params", None)
                if params is not None and hasattr(params, "asset_library_reference"):
                    try:
                        params.asset_library_reference = LIBRARY_NAME
                    except TypeError:
                        pass
            area.tag_redraw()
    _refresh_asset_browsers()


def _refresh_asset_browsers() -> None:
    wm = bpy.context.window_manager
    for window in (wm.windows if wm else []):
        for area in window.screen.areas:
            if area.type == "FILE_BROWSER" and area.ui_type == "ASSETS":
                try:
                    with bpy.context.temp_override(window=window, area=area):
                        bpy.ops.asset.library_refresh()
                except (RuntimeError, TypeError, AttributeError):
                    pass


def start_build() -> bool:
    """Start building the palette in the background; False when one is running or not needed."""
    if _build["process"] is not None or not needs_build():
        return False
    here = Path(__file__).resolve().parent
    vendor = here / "_vendor"
    bozkit_dir = vendor if (vendor / "bozkit").is_dir() else here.parents[1] / "tools" / "bozkit"
    command = [bpy.app.binary_path, "-b", "--factory-startup", "--python",
               str(here / "palette_build.py"), "--", str(bozkit_dir), str(library.library_dir()),
               str(palette_dir())]
    _build["process"] = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding='utf-8', errors='replace')
    return True


def poll_build():
    """Timer: finish a background palette build."""
    process = _build["process"]
    if process is None:
        if needs_build():
            start_build()
            _log("palette", "building the palettes from the asset library (about a minute)")
        elif palette_dir().is_dir():
            register_library()
            return None
        return 2.0
    if process.poll() is None:
        return 2.0
    output = process.stdout.read() if process.stdout else ""
    _build["process"] = None
    if "BOZ_PALETTE_OK" in output:
        (palette_dir() / "stamp.json").write_text(json.dumps(_stamp(), indent=2) + "\n",
                                                  encoding='utf-8', newline='\n')
        register_library()
        from . import link, prefab_library
        prefab_library.rebuild(link.project_root())
        count = output.split("BOZ_PALETTE_OK", 1)[1].split()[0]
        _log("palette", f"palettes ready: {count} game assets in the World tab's asset browser")
        return None
    _log("palette", "the palettes could not be built: " + output.strip().splitlines()[-1:][0]
         if output.strip() else "the palettes could not be built")
    return None


def _log(tag: str, text: str) -> None:
    from . import link
    link.append_log(f"{tag:<5} {text}")


def _pending(scene) -> bool:
    return any("boz_asset_kind" in obj for obj in scene.objects) or any(
        "boz_asset_texture" in m and not m.get("boz_realized") for m in bpy.data.materials
        if m.users)


def realize() -> None:
    """Turn dropped palette assets into the real entity, model or texture."""
    scene = link.map_scene()
    for obj in [o for o in scene.objects if "boz_asset_kind" in o]:
        kind, source = obj["boz_asset_kind"], obj.get("boz_source", "")
        position, rotation, _scale = convert.game_transform(obj)
        label = obj.name.split(".")[0]
        made = None
        if kind == "piece":
            made = _place_piece(scene, obj["boz_piece"], label, position, rotation)
        elif kind == "entity":
            made = convert.game_prefab_object(world.Prefab(label, position, rotation,
                                                           source=source,
                                                           group=obj.get("boz_group", "")),
                                              scene.boz.base, scene)
        elif kind == "prefab":
            from . import objects
            made = objects.place_library_prefab(scene, obj.get("boz_prefab", ""), position, rotation)
            if made is not None:
                label = made.name
        elif kind == "asset":
            from . import assets_tab
            made = assets_tab.place_asset(scene, obj.get("boz_asset", ""), position, rotation)
            if made is not None:
                label = made.name
        elif kind == "window":
            made = _place_window(scene, position, rotation)
        elif kind == "debris":
            made = _place_debris(scene, position, rotation)
        elif kind == "teleporter":
            made = _place_teleporter(scene, position, rotation)
        elif kind == "zombie_jump":
            made = _place_zombie_jump(scene, position, rotation)
        elif kind == "dropdown":
            made = _place_dropdown(scene, position, rotation)
        elif kind == "wormhole":
            made = _place_wormhole(scene, position, rotation)
        elif kind == "volume":
            volume = obj.get("boz_volume", "trigger")
            made = convert.volume_object(world.Volume(label, volume, position, rotation,
                                                      size=VOLUME_SIZES.get(volume, (100.0,) * 3)),
                                         scene)
        else:
            made = convert.model_object(world.Model(label, position, rotation, game=source,
                                                    collision="solid", shape="box"), scene)
            _land_at(made, convert.world_matrix(obj).translation)
        bpy.data.objects.remove(obj)
        if made is None:
            continue
        if kind not in ("prefab", "asset"):
            made.name = convert.clean_name(label)
        for other in bpy.context.selected_objects:
            other.select_set(False)
        made.select_set(True)
        bpy.context.view_layer.objects.active = made
    for material in [m for m in bpy.data.materials if "boz_asset_texture" in m
                     and not m.get("boz_realized") and m.users]:
        path, _, value = material["boz_asset_texture"].partition("#")
        built = game.texture_material(path, int(value, 16))
        material["boz_realized"] = True
        if built is None:
            continue
        # The dropped stand-in gives way to a game-shaded material on every object using it.
        for obj in scene.objects:
            if obj.type != "MESH":
                continue
            for slot in obj.material_slots:
                if slot.material == material:
                    slot.material = built
                    game.ensure_colour(obj.data)
        if material.users == 0:
            bpy.data.materials.remove(material)


def _land_at(obj, point) -> None:
    """Move a dropped game model so its geometry (often far from its own origin: rooms are built
    in place) sits where it was dropped: the bottom centre of its bounds at *point*."""
    if obj.type != "MESH" or not obj.data.vertices:
        return
    from mathutils import Vector

    # Just made: neither matrix_world nor bound_box is evaluated yet, so use the object's own
    # transform and its mesh's vertices.
    matrix = convert.world_matrix(obj)
    points = [v.co for v in obj.data.vertices]
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    corners = [matrix @ Vector((x, y, z)) for x in (low.x, high.x) for y in (low.y, high.y)
               for z in (low.z, high.z)]
    bottom = Vector(((min(c.x for c in corners) + max(c.x for c in corners)) / 2,
                     (min(c.y for c in corners) + max(c.y for c in corners)) / 2,
                     min(c.z for c in corners)))
    obj.location += point - bottom


# A placed volume's first size (cm): a room for sectors and zones, a doorway for portals.
VOLUME_SIZES = {"sector": (600.0, 300.0, 600.0), "zone": (100.0, 100.0, 100.0),
                "portal": (20.0, 250.0, 150.0), "lure": (60.0, 60.0, 60.0),
                "marker": (20.0, 20.0, 20.0)}


def _place_piece(scene, key: str, label: str, position, rotation):
    """A toolkit piece resolved on the project's base level, with its settings."""
    found = game.resolve_piece(scene.boz.base, key)
    if found is None:
        _log("check", f"{label} is not available on the {scene.boz.base} base level")
        return None
    source = found.name
    if key == "player_spawn":
        taken = {world.Placement(o.boz.source, (0, 0, 0)).hash for o in scene.objects
                 if o.boz.role == "prefab" and o.boz.source}
        free = [f"spawn_player_{n}" for n in range(1, 5)
                if world.Placement(f"spawn_player_{n}", (0, 0, 0)).hash not in taken]
        if not free:
            _log("check", "the map already has all four player spawns")
            return None
        source = free[0]
    return convert.game_prefab_object(world.Prefab(label, position, rotation, source=source,
                                                   group=found.group, piece=key,
                                                   settings=dict(found.defaults)),
                                      scene.boz.base, scene)


WINDOW_BARRICADE = "barricade:0xd3473f79"   # Kino's lobby window boards
WINDOW_SPAWN_OFFSET = 150.0   # cm outside the barricade (its window crossing starts 100 out)


def _place_window(scene, position, rotation):
    """A barricade and a window zombie spawn just outside it (the side zombies climb in from),
    grouped into a prefab of yours called Window. Not linked: that is the modder's call."""
    from . import objects
    from ._bozkit import spec_fields
    barricade = _place_piece(scene, WINDOW_BARRICADE, "Barricade", position, rotation)
    outside = spec_fields.rotate(tuple(rotation), (0.0, 0.0, -WINDOW_SPAWN_OFFSET))
    spawn = _place_piece(scene, "zombie_window", "Spawn",
                         tuple(position[i] + outside[i] for i in range(3)), rotation)
    parts = [obj for obj in (barricade, spawn) if obj is not None]
    if len(parts) < 2:
        for obj in parts:
            bpy.data.objects.remove(obj)
        return None
    barricade.name, spawn.name = "Barricade", "Spawn"
    return objects.group_into_prefab(parts, "Window")


def _place_debris(scene, position, rotation):
    """Debris (boz.Debris, a door of yours): a model that blocks walking and a Use volume,
    grouped into a prefab of yours. Swap the model for any of your own."""
    from . import objects, shapes
    model = convert.model_object(world.Model("Rubble", position, rotation, collision="solid",
                                             shape="box"), scene,
                                 data=shapes.shape_mesh("wall", "debris"))
    model.boz.role = "model"
    use = convert.volume_object(world.Volume("Use", "use", position, rotation, who="players",
                                             prompt="Clear the debris", cost=750), scene)
    prefab = objects.group_into_prefab([model, use], "Debris")
    prefab["boz_piece"] = "debris"
    return prefab


def _place_teleporter(scene, position, rotation):
    """A teleporter of yours (boz.Teleporter): a Use volume as a prefab, its settings at their
    defaults. Link its Destination (and Stop over at); add a model for a pad if you like."""
    from . import objects
    use = convert.volume_object(world.Volume("Use", "use", position, rotation, who="players",
                                             prompt="Teleport", cost=1500), scene)
    prefab = objects.group_into_prefab([use], "Teleporter")
    prefab["boz_piece"] = "teleporter"
    objects.sync_properties(prefab)
    return prefab


JUMP_AHEAD, JUMP_DROP = 200.0, 300.0   # cm: where To starts from From


def _place_zombie_jump(scene, position, rotation):
    """A zombie jump: From and To markers as a prefab of yours. Zombies path through it, From to
    To, jumping down (or climbing when To is higher). Put From on the upper floor's edge."""
    from . import objects
    from ._bozkit import spec_fields
    ahead = spec_fields.rotate(tuple(rotation), (0.0, 0.0, JUMP_AHEAD))
    landing = tuple(position[i] + ahead[i] - (JUMP_DROP if i == 1 else 0.0) for i in range(3))
    start = convert.volume_object(world.Volume("From", "marker", position, rotation,
                                               size=(50.0,) * 3), scene)
    end = convert.volume_object(world.Volume("To", "marker", landing, rotation,
                                             size=(50.0,) * 3), scene)
    prefab = objects.group_into_prefab([start, end], "Zombie_jump")
    prefab["boz_piece"] = "zombie_jump"
    return prefab


DROP_AHEAD, DROP_DEPTH = 250.0, 300.0     # cm: where the Landing starts from the Ledge
LEDGE_SIZE, LANDING_SIZE = (200.0, 100.0, 100.0), (200.0, 150.0, 150.0)


def _place_dropdown(scene, position, rotation):
    """A dropdown (boz.Dropdown): a Ledge box over the edge of the upper floor and a Landing box
    on the floor below, as a prefab of yours. Players walking off the Ledge floor fly down onto
    the Landing (the game's own drop); zombies jump there too unless its setting is off."""
    from . import objects
    from ._bozkit import spec_fields
    ahead = spec_fields.rotate(tuple(rotation), (0.0, 0.0, DROP_AHEAD))
    ledge_at = (position[0], position[1] + LEDGE_SIZE[1] / 4, position[2])
    landing_at = tuple(position[i] + ahead[i] + ((LANDING_SIZE[1] / 3 - DROP_DEPTH) if i == 1 else 0.0)
                       for i in range(3))
    ledge = convert.volume_object(world.Volume("Ledge", "marker", ledge_at, rotation,
                                               size=LEDGE_SIZE), scene)
    landing = convert.volume_object(world.Volume("Landing", "trigger", landing_at, rotation,
                                                 size=LANDING_SIZE, who="players"), scene)
    prefab = objects.group_into_prefab([ledge, landing], "Dropdown")
    prefab["boz_piece"] = "dropdown"
    objects.sync_properties(prefab)
    return prefab


def _place_wormhole(scene, position, rotation):
    """The wormhole as a prefab of yours: the game's models and effects and four Spot volumes."""
    from . import objects
    obj = convert.prefab_object(toolkit.wormhole_prefab("Wormhole", position, rotation),
                                scene.boz.base, scene, {})
    objects.sync_all(scene)
    return obj


def _realize_timer():
    try:
        realize()
    except (ReferenceError, RuntimeError, ValueError, KeyError) as exc:
        print(f"boz_suite: a dropped asset could not be placed: {exc}")
    return None


@persistent
def on_depsgraph(scene, _depsgraph=None):
    if _pending(scene) and not bpy.app.timers.is_registered(_realize_timer):
        bpy.app.timers.register(_realize_timer, first_interval=0.05)


def register():
    bpy.app.handlers.depsgraph_update_post.append(on_depsgraph)
    if not bpy.app.background:
        bpy.app.timers.register(poll_build, first_interval=3.0, persistent=True)


def unregister():
    if on_depsgraph in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(on_depsgraph)
    if bpy.app.timers.is_registered(poll_build):
        bpy.app.timers.unregister(poll_build)
