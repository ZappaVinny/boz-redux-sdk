"""What the BOZ overlays show: visibility switches, link lines and the selected-object panel."""

from __future__ import annotations

import json

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator, Panel

try:
    import gpu
    from gpu_extras.batch import batch_for_shader
except ImportError:  # background mode without a GPU backend
    gpu = None

MARKER_TYPES = [
    ("perk", "Perks", ""), ("pack_a_punch", "Pack-a-Punch", ""), ("mystery_box", "Mystery box", ""),
    ("door", "Doors", ""), ("power", "Power", ""), ("trap", "Traps", ""),
    ("wall_buy", "Wall buys", ""), ("barricade", "Barricades", ""), ("teleporter", "Teleporters", ""),
    ("easter_egg", "Easter eggs", ""), ("ride", "Rides", ""), ("spawn", "Spawns", ""),
    ("effect", "Effects", ""), ("interact", "Interact", ""), ("trigger", "Triggers", ""),
    ("sound", "Sounds", ""), ("jump", "Jump points", ""), ("locator", "Locators", ""),
    ("camera", "Cameras", ""), ("ai", "AI", ""), ("collision", "Collision entities", ""),
    ("entity", "Other", ""),
]
LINK_COLOURS = {
    # By bozkit.links kind (the editor's Links box and the shipped files' links alike).
    "power": (1.0, 0.95, 0.1, 1.0), "traps": (1.0, 0.15, 0.1, 1.0),
    "siblings": (1.0, 0.55, 0.1, 1.0), "spawns": (0.2, 1.0, 0.3, 1.0),
    "unlocks": (0.1, 0.9, 1.0, 1.0), "member": (0.7, 0.45, 1.0, 1.0),
    "zones": (0.1, 0.9, 1.0, 1.0), "zone": (0.1, 0.9, 1.0, 1.0),
    "destination": (1.0, 0.4, 0.9, 1.0), "stop_over": (1.0, 0.4, 0.9, 1.0),
    "jump": (0.95, 0.95, 0.95, 1.0), "drop": (0.47, 0.78, 1.0, 1.0),
    "trap": (1.0, 0.15, 0.1, 1.0), "sibling": (1.0, 0.55, 0.1, 1.0),   # blend files saved before
}
SWITCH_HELP = {
    "boz_show_markers": "Markers for spawns and game objects that draw nothing in the game",
    "boz_show_badges": "Labels over the shipped level's game objects",
    "boz_show_areas": "The shipped level's areas (zones)",
    "boz_show_volumes": "Volumes: your trigger, use, hit, sector and portal boxes, and the "
                        "shipped level's own (pick which with the arrow)",
    "boz_show_collision": "The shipped level's collision",
    "boz_show_portals": "The shipped level's portals (room culling)",
    "boz_show_navigation": "The shipped level's navmesh connections (climbs, windows)",
    "boz_show_navmesh": "The shipped level's navmesh (walkable area)",
}
# The Volumes filter: your volume kinds (link.VOLUME_ITEMS) and the shipped level's shapes.
# Zones are not here: their markers show with the Links filter's Zones (the zoning view).
VOLUME_KINDS = [("trigger", "Trigger", ""), ("use", "Use", ""), ("hit", "Hit", ""),
                ("sector", "Sector", ""), ("portal", "Portal", ""),
                ("lure", "Lure", ""), ("marker", "Marker", ""),
                ("shipped", "Shipped level", "The shipped level's trigger and collision shapes")]
# Scene switch -> object kinds it shows.
SWITCHES = {
    "boz_show_markers": {"entity"},
    "boz_show_badges": {"badge"},
    "boz_show_areas": {"area"},
    "boz_show_collision": {"collision", "collision_piece"},
    "boz_show_portals": {"portal"},
    "boz_show_navigation": {"navigation_connection"},
    "boz_show_navmesh": {"navmesh"},
}


# The Links filter: groups of link kinds (bozkit.links names); None takes every other kind
# (links scripts declare).
LINK_GROUPS = [("power", "Power", {"power"}), ("traps", "Traps", {"traps", "trap"}),
               ("doors", "Opens with", {"siblings", "sibling"}),
               ("windows", "Window spawns", {"spawns"}),
               ("zones", "Zones", {"zones", "zone", "unlocks"}),
               ("teleport", "Teleporting", {"destination", "stop_over"}),
               ("jumps", "Zombie jumps", {"jump"}),
               ("drops", "Dropdowns", {"drop"}),
               ("scripts", "Script links", None)]


def shown_link_kind(scene, kind: str) -> bool:
    """Whether the Links filter draws links of this kind."""
    for group, _text, members in LINK_GROUPS:
        if members is not None and kind in members:
            return getattr(scene, f"boz_link_{group}", True)
    return getattr(scene, "boz_link_scripts", True)


def draw_link_kinds(layout, scene) -> None:
    """One checkbox per group of links: any mix can show."""
    column = layout.column(align=True)
    column.active = scene.boz_show_links
    for group, text, _members in LINK_GROUPS:
        column.prop(scene, f"boz_link_{group}", text=text)


def shown_volume_kinds(scene) -> set[str]:
    """The volume kinds shown now: Volumes' kinds (none while it is off), and zone markers unless
    the Links filter's Zones is unticked (Links itself off or on)."""
    kinds = set()
    if scene.boz_show_volumes:
        kinds = {kind for kind, _text, _help in VOLUME_KINDS if getattr(scene, f"boz_volume_{kind}")}
    if getattr(scene, "boz_link_zones", True):
        kinds.add("zone")
    return kinds


def draw_volume_kinds(layout, scene) -> None:
    """One checkbox per volume kind: any mix can show."""
    column = layout.column(align=True)
    column.active = scene.boz_show_volumes
    for kind, text, _help in VOLUME_KINDS:
        column.prop(scene, f"boz_volume_{kind}", text=text)


def apply_visibility(context=None):
    context = context or bpy.context
    scene = context.scene
    types = set(scene.boz_marker_types)
    kinds = {kind for switch, members in SWITCHES.items() if getattr(scene, switch)
             for kind in members}
    volumes = shown_volume_kinds(scene)
    for obj in scene.objects:
        settings = getattr(obj, "boz", None)   # the editor's settings (not in shipped-map tests)
        own = settings is not None and settings.role == "volume"
        if own or obj.get("boz_kind") == "shape":
            visible = (settings.volume if own else "shipped") in volumes
            if obj.visible_get() != visible:
                try:
                    obj.hide_set(not visible)
                except RuntimeError:
                    pass
            continue
        kind = obj.get("boz_kind")
        if kind not in {k for members in SWITCHES.values() for k in members}:
            continue
        visible = kind in kinds
        if kind in {"entity", "badge"}:
            visible = visible and obj.get("boz_category", "entity") in types
        if obj.visible_get() != visible:
            try:
                obj.hide_set(not visible)
            except RuntimeError:  # not in the active view layer
                pass


def _update(self, context):
    apply_visibility(context)
    for area in context.screen.areas if context.screen else []:
        if area.type == "VIEW_3D":
            area.tag_redraw()


def _links_changed(self, context):
    apply_visibility(context)    # zone markers follow Links' Zones
    _redraw(self, context)


def _redraw(self, context):
    global draw_error
    draw_error = ""
    for area in context.screen.areas if context.screen else []:
        if area.type == "VIEW_3D":
            area.tag_redraw()


def links_of(obj) -> list[dict]:
    try:
        return json.loads(obj.get("boz_links", "[]"))
    except ValueError:
        return []


def link_index(scene) -> dict[str, bpy.types.Object]:
    index = {}
    for obj in scene.objects:
        identity = obj.get("boz_link_id")
        if identity and obj.get("boz_kind") in {"entity", "placed_model", "area"}:
            index.setdefault(identity, obj)
    return index


def _hex(value) -> str:
    return f"0x{int(value):08x}"


_handle = None
draw_error = ""   # why link drawing stopped (shown in the panels; cleared by toggling Links)


def _draw_links():
    global draw_error
    if draw_error:
        return
    try:
        _draw_link_lines()
        _draw_crossing_arrows()
    except Exception as exc:  # a draw callback must never break the viewport
        # Blend data cannot be changed while drawing, so Links stays on and the error is shown.
        draw_error = f"{type(exc).__name__}: {exc}"
        print(f"BOZ Redux: link drawing failed: {draw_error}")


def _draw_link_lines():
    context = bpy.context
    scene = context.scene
    if gpu is None or not getattr(scene, "boz_show_links", False):
        return
    index = link_index(scene)
    selected = {obj for obj in context.selected_objects} if scene.boz_links_selected_only else None
    lines: dict[str, list] = {}
    from . import prefab_links
    defaults: dict[str, list] = {}   # links prefabs keep unless set (drawn fainter)
    for chosen, found in ((lines, prefab_links.lines(scene)),
                          (defaults, prefab_links.default_lines(scene))):
        for kind, source, target in found:
            if not shown_link_kind(scene, kind):
                continue
            if selected is None or source in selected or target in selected:
                chosen.setdefault(kind, []).extend(
                    [source.matrix_world.translation[:], target.matrix_world.translation[:]])
    for source in scene.objects:
        if prefab_links.is_linkable(source):
            continue   # a new-map prefab: its set and default links are drawn above
        links = links_of(source) if "boz_links" in source else []
        overridden = prefab_links.set_links(source) if prefab_links.SET_KEY in source else {}
        for link in links:
            if link["kind"] in overridden or not shown_link_kind(scene, link["kind"]):
                continue    # the user set this link (drawn above), or its kind is filtered out
            for target_id in link["targets"]:
                target = index.get(_hex(target_id))
                if target is None:
                    continue
                if selected is not None and source not in selected and target not in selected:
                    continue
                lines.setdefault(link["kind"], []).extend(
                    [source.matrix_world.translation[:], target.matrix_world.translation[:]])
    if not lines and not defaults:
        return
    region = context.region
    try:
        shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        wide = True
    except (ValueError, SystemError):
        shader, wide = gpu.shader.from_builtin("UNIFORM_COLOR"), False
    gpu.state.depth_test_set("NONE")
    gpu.state.blend_set("ALPHA")
    for found, width, alpha in ((defaults, 1.2, 0.45), (lines, 2.5, 1.0)):
        for kind, coordinates in found.items():
            batch = batch_for_shader(shader, "LINES", {"pos": coordinates})
            shader.bind()
            if wide and region is not None:
                shader.uniform_float("viewportSize", (region.width, region.height))
                shader.uniform_float("lineWidth", width)
            colour = LINK_COLOURS.get(kind, (1.0, 1.0, 1.0, 1.0))
            shader.uniform_float("color", (*colour[:3], alpha))
            batch.draw(shader)
    gpu.state.blend_set("NONE")


# One-way objects: a barricade's window crossing goes one way only (zombies climb in from outside),
# kept as the barricade faces. A black arrow on each shows the way; turning it is up to the user.
_crossings: dict = {}    # (source, group, base) -> (start, end) in the barricade's own space, or None
ARROW_COLOUR = (0.0, 0.0, 0.0, 1.0)


def _crossing(obj, base: str):
    """The barricade's window crossing in its own space (Blender units), from its home level's
    navmesh, or None when it has none or the game data is missing."""
    from . import game
    key = (obj.boz.source, obj.boz.group, base)
    if key not in _crossings:
        if game.game_pack() is None:
            return None     # the asset library is not loaded yet: try again on the next draw
        _crossings[key] = None
        try:
            from ._bozkit import blender_scene, group, hashing, levels, resources, spec_fields, \
                world_compile
            pack = game.game_pack()
            path = obj.boz.group or f"levels/{base}/{base}_statics.group.bin"
            parsed = group.parse(pack.read(path))
            value = int(obj.boz.source, 16) if obj.boz.source.startswith("0x") else \
                hashing.iw_hash(obj.boz.source)
            spec = next(resources.decode_entity_spec(r.body) for t in parsed.types()
                        if t.class_hash == levels.ENTITY_SPEC for r in t.resources
                        if r.in_group_hash == value)
            navmesh = next(r.body for t in parsed.types() if t.class_hash == levels.NAVMESH
                           for r in t.resources)
            home = spec_fields.local_transform(spec)[:2]
            found = world_compile.window_links(navmesh, value, home, ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0)))
            if found:
                start, end = found[0][0], found[0][1]
                _crossings[key] = (blender_scene.to_blender(tuple(c * 100 for c in start)),
                                   blender_scene.to_blender(tuple(c * 100 for c in end)))
        except StopIteration:
            pass   # its level has no such entity or no navmesh: no arrow
        except Exception as exc:  # noqa: BLE001 - logged once per barricade (cached as None)
            print(f"BOZ Redux: no window arrow for {obj.name}: {type(exc).__name__}: {exc}")
    return _crossings[key]


def _draw_crossing_arrows():
    from mathutils import Vector
    context = bpy.context
    scene = context.scene
    if gpu is None:
        return
    base = getattr(scene.boz, "base", "") or "kino"
    lines = []
    for obj in scene.objects:
        if not str(obj.get("boz_piece", "")).startswith("barricade") or not obj.visible_get():
            continue
        crossing = _crossing(obj, base)
        if crossing is None:
            continue
        matrix = obj.matrix_world.normalized()
        start, end = (matrix @ Vector(c) for c in crossing)
        start.z = end.z = obj.matrix_world.translation.z + 60.0
        along = end - start
        if along.length < 1e-3:
            continue
        side = along.cross(Vector((0.0, 0.0, 1.0))).normalized() * 25.0
        tip = end
        back = tip - along.normalized() * 40.0
        lines += [start[:], tip[:], tip[:], (back + side)[:], tip[:], (back - side)[:]]
    if not lines:
        return
    region = context.region
    try:
        shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        wide = True
    except (ValueError, SystemError):
        shader, wide = gpu.shader.from_builtin("UNIFORM_COLOR"), False
    gpu.state.depth_test_set("NONE")
    batch = batch_for_shader(shader, "LINES", {"pos": lines})
    shader.bind()
    if wide and region is not None:
        shader.uniform_float("viewportSize", (region.width, region.height))
        shader.uniform_float("lineWidth", 3.0)
    shader.uniform_float("color", ARROW_COLOUR)
    batch.draw(shader)


class BOZ_OT_link_select(Operator):
    bl_idname = "boz.link_select"
    bl_label = "Select"
    bl_description = "Select the linked object"
    bl_options = {"REGISTER", "UNDO"}

    target: StringProperty()
    name: StringProperty()

    def execute(self, context):
        target = (context.scene.objects.get(self.name) if self.name
                  else link_index(context.scene).get(self.target))
        if target is None:
            self.report({"WARNING"}, "The linked object is not in this scene")
            return {"CANCELLED"}
        if not target.visible_get():
            target.hide_set(False)
        for obj in context.selected_objects:
            obj.select_set(False)
        target.select_set(True)
        context.view_layer.objects.active = target
        return {"FINISHED"}


def _edit_link(obj, component, field, change):
    links = links_of(obj)
    link = next((link for link in links if link["component"] == component
                 and link["field"] == field), None)
    if link is None:
        raise ValueError(f"{obj.name} has no {field} link")
    change(link)
    obj["boz_links"] = json.dumps(links)


class BOZ_OT_link_remove(Operator):
    bl_idname = "boz.link_remove"
    bl_label = "Remove link"
    bl_description = "Remove this link (saved with Save to mod)"
    bl_options = {"REGISTER", "UNDO"}

    component: bpy.props.IntProperty()
    field: StringProperty()
    target: StringProperty()

    def execute(self, context):
        obj = context.active_object
        value = int(self.target, 16)
        _edit_link(obj, self.component, self.field,
                   lambda link: link.update(targets=[t for t in link["targets"] if t != value]))
        return {"FINISHED"}


class BOZ_OT_link_add_selected(Operator):
    bl_idname = "boz.link_add_selected"
    bl_label = "Link selected"
    bl_description = ("Link the other selected objects here (a single link such as power is "
                      "replaced)")
    bl_options = {"REGISTER", "UNDO"}

    component: bpy.props.IntProperty()
    field: StringProperty()

    def execute(self, context):
        obj = context.active_object
        targets = [other for other in context.selected_objects if other is not obj]
        if not targets:
            self.report({"ERROR"}, "Select the objects to link, then the one to link from last")
            return {"CANCELLED"}
        unnamed = [other.name for other in targets if not other.get("boz_link_id")]
        if unnamed:
            self.report({"ERROR"}, f"{unnamed[0]} has no game name, so it cannot be linked to")
            return {"CANCELLED"}
        values = [int(other["boz_link_id"], 16) for other in targets]

        def change(link):
            if link["list"]:
                link["targets"] = link["targets"] + [v for v in values if v not in link["targets"]]
            else:
                link["targets"] = values[-1:]
        try:
            _edit_link(obj, self.component, self.field, change)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class BOZ_PT_selected(Panel):
    bl_label = "Selected"
    bl_idname = "BOZ_PT_selected"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Shipped files"
    bl_parent_id = "BOZ_PT_shipped_files"

    @classmethod
    def poll(cls, context):
        obj = context.active_object
        return obj is not None and "boz_kind" in obj

    def draw(self, context):
        layout = self.layout
        obj = context.active_object
        if obj.get("boz_kind") == "badge" and obj.parent is not None:
            obj = obj.parent
        layout.label(text=obj.name.split(":", 1)[-1])
        description = obj.get("boz_description")
        if description:
            for line in _wrap(description, 38):
                layout.label(text=line)
        index = link_index(context.scene)
        for link in links_of(obj):
            box = layout.box()
            row = box.row()
            row.label(text=f"{link['kind']}: {link['field']}")
            add = row.operator(BOZ_OT_link_add_selected.bl_idname, text="", icon="ADD")
            add.component, add.field = link["component"], link["field"]
            if not link["targets"]:
                box.label(text="(none)")
            for target in link["targets"]:
                key = _hex(target)
                other = index.get(key)
                row = box.row(align=True)
                select = row.operator(BOZ_OT_link_select.bl_idname,
                                      text=other.name.split(":", 1)[-1] if other else key,
                                      icon="RESTRICT_SELECT_OFF" if other else "QUESTION")
                select.target = key
                remove = row.operator(BOZ_OT_link_remove.bl_idname, text="", icon="X")
                remove.component, remove.field, remove.target = link["component"], link["field"], key
        incoming = [other for other in context.scene.objects if "boz_links" in other
                    and any(_hex(t) == obj.get("boz_link_id")
                            for link in links_of(other) for t in link["targets"])]
        if incoming:
            box = layout.box()
            box.label(text="Linked from")
            for other in incoming[:12]:
                select = box.operator(BOZ_OT_link_select.bl_idname,
                                      text=other.name.split(":", 1)[-1], icon="LINKED")
                select.name = other.name


def _wrap(text, width):
    words, line, lines = text.split(), "", []
    for word in words:
        if line and len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + ([line] if line else [])


def draw_switches(layout, scene):
    box = layout.box()
    box.label(text="Show")
    grid = box.grid_flow(columns=2, even_columns=True, align=True)
    for switch, text in (("boz_show_markers", "Markers"), ("boz_show_badges", "Badges"),
                         ("boz_show_areas", "Areas"), ("boz_show_links", "Links"),
                         ("boz_show_volumes", "Volumes"), ("boz_show_collision", "Collision"),
                         ("boz_show_portals", "Portals"), ("boz_show_navigation", "Nav links"),
                         ("boz_show_navmesh", "Navmesh")):
        grid.prop(scene, switch, text=text, toggle=True)
    if scene.boz_show_volumes:
        draw_volume_kinds(box, scene)
    if scene.boz_show_links:
        box.prop(scene, "boz_links_selected_only")
        draw_link_kinds(box, scene)
        if draw_error:
            box.label(text=f"Links could not be drawn: {draw_error}", icon="ERROR")
    if scene.boz_show_markers or scene.boz_show_badges:
        box.prop(scene, "boz_marker_types_expanded", text="Marker types",
                 icon="TRIA_DOWN" if scene.boz_marker_types_expanded else "TRIA_RIGHT",
                 emboss=False)
        if scene.boz_marker_types_expanded:
            box.prop(scene, "boz_marker_types")


CLASSES = (BOZ_OT_link_select, BOZ_OT_link_remove, BOZ_OT_link_add_selected, BOZ_PT_selected)

_PROPERTIES = {
    **{switch: BoolProperty(default=False, update=_update, description=SWITCH_HELP[switch])
       for switch in SWITCHES},
    "boz_show_volumes": BoolProperty(default=True, update=_update,
                                     description=SWITCH_HELP["boz_show_volumes"]),
    **{f"boz_volume_{kind}": BoolProperty(name=text, default=kind != "shipped", update=_update,
                                           description=help or f"Show your {text.lower()} volumes")
       for kind, text, help in VOLUME_KINDS},
    **{f"boz_link_{group}": BoolProperty(name=text, default=True, update=_links_changed,
                                          description=f"Draw {text.lower()} links"
                                          + (" (unticked also hides the zone markers)" if group == "zones" else ""))
       for group, text, _members in LINK_GROUPS},
    "boz_show_links": BoolProperty(default=False, update=_links_changed,
                                   description="Lines between linked objects (power, traps, doors, "
                                   "window spawns); faint lines are defaults you have not set"),
    "boz_links_selected_only": BoolProperty(
        name="Only selected", default=True, update=_redraw,
        description="Draw only the links of the selected objects"),
    "boz_marker_types": EnumProperty(items=MARKER_TYPES, options={"ENUM_FLAG"},
                                     default={item[0] for item in MARKER_TYPES}, update=_update),
    "boz_marker_types_expanded": BoolProperty(default=False),
}


def register():
    global _handle
    for name, prop in _PROPERTIES.items():
        setattr(bpy.types.Scene, name, prop)
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    if gpu is not None and not bpy.app.background:
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw_links, (), "WINDOW", "POST_VIEW")


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    for name in _PROPERTIES:
        if hasattr(bpy.types.Scene, name):
            delattr(bpy.types.Scene, name)
