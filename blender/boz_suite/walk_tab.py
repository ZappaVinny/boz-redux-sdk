"""Walkable paint (3D view, World tab): brushes over the generated walkable area.

The paint is bozkit.navpaint cells, kept in the scene as text (so undo and map.blend have it) and
written to source/walkable.json with the rest of the map. walk_live rebuilds the tiles under a
stroke. New maps only: a map made from a game level keeps the level's own walkable area.
"""
from __future__ import annotations

import json

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty, StringProperty
from bpy.types import Operator, Panel, PropertyGroup, WorkSpaceTool
from mathutils import Vector

from ._bozkit import blender_scene, navpaint
from . import convert, link, walk_live

KEY = "boz_walk_paint"      # scene: the paint (navpaint.to_json)
TOOL = "boz.walk_paint_tool"
CHUNK = 48                  # cells: the drawn paint is rebuilt in squares of this size
HOPS = 64                   # things a ray may pass through
LEAN = 2.5                  # steepest surface a brush follows (rise per metre)
BRUSHES = [
    ("walkable", "Walkable", "Surfaces under the brush become walkable, however steep, high or close "
     "to a wall"),
    ("blocked", "Blocked", "Nobody walks here"),
    ("floor", "Smooth floor", "An invisible smooth floor over lumpy models and holes"),
    ("ramp", "Ramp", "Drag from one point to another: smooth floor straight between them"),
    ("area", "Named area", "An area scripts open and close (boz.walkable)"),
    ("erase", "Erase", "Back to what was generated"),
]
COLOURS = {navpaint.WALKABLE: (0.2, 0.9, 0.3, 0.45), navpaint.BLOCKED: (1.0, 0.15, 0.1, 0.5),
           navpaint.FLOOR: (0.1, 0.85, 0.9, 0.45), navpaint.NONE: (0.75, 0.4, 1.0, 0.45)}
AREA_COLOUR = (0.75, 0.4, 1.0, 0.45)


# The paint in the scene ------------------------------------------------------------------------

_cache = {"text": None, "paint": navpaint.Paint()}
_stroke = None      # the Stroke being painted


def read(scene) -> navpaint.Paint:
    """The scene's paint (shared: change it through a Stroke or write)."""
    text = scene.get(KEY, "") or ""
    if _cache["text"] != text:
        try:
            paint = navpaint.from_json(json.loads(text)) if text else navpaint.Paint()
        except (ValueError, navpaint.PaintError) as exc:
            link.append_log(f"sdk   walkable paint: {exc}")
            paint = navpaint.Paint()
        _cache.update(text=text, paint=paint)
    return _cache["paint"]


def write(scene, paint: navpaint.Paint, drawn: bool = False) -> None:
    """Keep the paint in the scene. *drawn*: what changed is marked for drawing already."""
    text = json.dumps(navpaint.to_json(paint), separators=(",", ":")) if paint or paint.areas else ""
    if text:
        scene[KEY] = text
    elif KEY in scene:
        del scene[KEY]
    _cache.update(text=text, paint=paint)
    if drawn and _drawn.text is not None:
        _drawn.text = text
    else:
        _drawn.forget()


def painting() -> navpaint.Paint:
    return read(link.map_scene())


def refused(scene) -> str:
    """Why this map cannot be painted, or ''."""
    project = link.current_project()
    if project is None or project.kind != "map":
        return "open this map from the SDK launcher to paint"
    if scene.boz.inherit:
        return "walkable paint is for new maps (this one keeps its game level's walkable area)"
    return ""


# What is under the brush -------------------------------------------------------------------------

class Surface:
    """Heights of the map's models, whatever their Walking setting (smoothing over debris people
    walk through is what the floor brush is for). Metres, the game's axes."""

    def __init__(self, context, up: float = navpaint.BUMP):
        self.scene = link.map_scene()
        self.depsgraph = context.evaluated_depsgraph_get()
        self.up = up
        self._known: dict = {}

    def _counts(self, obj) -> bool:
        obj = obj.original
        known = self._known.get(obj.name_full)
        if known is None:
            from . import sky_tab
            known = (obj.type == "MESH" and obj.boz.role in ("model", "prefab")
                     and not convert.is_helper(obj) and not convert.is_marker(obj)
                     and not obj.name.startswith(sky_tab.SKY_BOX))
            self._known[obj.name_full] = known
        return known

    def cast(self, origin, direction, distance: float):
        """The first hit of a ray in the scene's units: (location, normal) or None."""
        origin, left = Vector(origin), distance
        for _ in range(HOPS):
            hit, location, normal, _index, obj, _matrix = self.scene.ray_cast(
                self.depsgraph, origin, direction, distance=left)
            if not hit:
                return None
            if self._counts(obj):
                return location, normal
            step = (location - origin).length + 0.05
            origin, left = origin + direction * step, left - step
            if left <= 0:
                return None
        return None

    def __call__(self, x: float, z: float, near: float):
        start = Vector(walk_live.to_blender((x, near + self.up + 0.05, z)))
        found = self.cast(start, Vector((0.0, 0.0, -1.0)), (self.up + 0.05 + navpaint.LAYER) * 100)
        return found[0].z / 100 if found else None


def near_surface(context) -> Surface:
    """Surfaces close enough to painted cells that the builder takes them for what was painted."""
    return Surface(context, navpaint.REACH - 0.05)


def point_of(location, normal=None) -> tuple:
    """A hit as a stroke point: its place, and how the surface leans."""
    x, y, z = walk_live.from_blender(location)
    if normal is None:
        return x, y, z
    nx, ny, nz = blender_scene.from_blender(tuple(normal))
    if ny < 0:
        nx, ny, nz = -nx, -ny, -nz
    if ny < 0.05:
        return x, y, z
    lean = [max(-LEAN, min(LEAN, -n / ny)) for n in (nx, nz)]
    return x, y, z, lean[0], lean[1]


class Stroke:
    """One brush stroke: points come in as the mouse moves; finish() keeps it, cancel() undoes it."""

    def __init__(self, scene, brush: str, radius: float, surface, smooth: float = 0.6,
                 flat: bool = False, area: str = ""):
        self.scene, self.brush, self.radius, self.surface = scene, brush, radius, surface
        self.smooth, self.flat, self.area = smooth, flat, area
        self.paint = read(scene)
        self.before: dict = {}
        self.changed: set = set()
        self.first = self.last = None

    def add(self, point) -> set:
        """The brush moved to a point (x, y, z[, lean]); returns the columns painted."""
        if self.first is None:
            self.first = point
        points = [point]
        if self.last is not None:
            gap = max(abs(a - b) for a, b in zip(point[:3], self.last[:3]))
            steps = min(64, int(gap / max(self.radius / 2, navpaint.CELL)))
            points += [(*(a + (b - a) * i / (steps + 1) for a, b in zip(self.last[:3], point[:3])),
                        *point[3:]) for i in range(1, steps + 1)]
        self.last = point
        if self.brush == "ramp":
            return set()
        for p in points:
            for key in navpaint.columns_in(p[0], p[2], self.radius):
                self.before.setdefault(key, list(self.paint.cells.get(key, ())))
        if self.brush == "floor":
            flat = self.first[1] if self.flat else None
            done = navpaint.brush_floor(self.paint, [p[:3] for p in points], self.radius, self.surface,
                                        self.smooth, flat)
        elif self.brush == "erase":
            done = navpaint.brush_erase(self.paint, points, self.radius)
        elif self.brush == "area":
            done = navpaint.brush_area(self.paint, points, self.radius, self.area, self.surface)
        else:
            done = navpaint.brush_kind(self.paint, points, self.radius,
                                       navpaint.KIND_NAMES[self.brush], self.surface)
        self._note(done)
        return done

    def _note(self, done) -> None:
        self.changed |= done
        _drawn.touch(done)
        if done and walk_live.live is not None:
            walk_live.live.mark(done)

    def _ramp(self) -> None:
        if self.first is None or self.last is None:
            return
        trial = navpaint.Paint()
        keys = navpaint.ramp(trial, self.first[:3], self.last[:3], self.radius * 2)
        for key in keys:
            self.before.setdefault(key, list(self.paint.cells.get(key, ())))
        self._note(navpaint.ramp(self.paint, self.first[:3], self.last[:3], self.radius * 2))

    def finish(self) -> int:
        if self.brush == "ramp":
            self._ramp()
        if self.changed:
            write(self.scene, self.paint, drawn=True)
            _rebuild_live(self.paint)
        return len(self.changed)

    def cancel(self) -> None:
        for key, entries in self.before.items():
            if entries:
                self.paint.cells[key] = entries
            else:
                self.paint.cells.pop(key, None)
        self._note(set(self.before))
        _rebuild_live(self.paint)


def _rebuild_live(paint) -> None:
    live = walk_live.live
    if live is None:
        return
    if bpy.app.background:
        live.update_now(paint)
    else:
        live.update(paint)


# Drawing the paint -------------------------------------------------------------------------------

class _Drawn:
    """The painted cells as GPU batches, one per square of the grid."""

    def __init__(self):
        self.batches: dict = {}
        self.text = None
        self.dirty: set = set()

    def forget(self) -> None:
        self.text = None

    def touch(self, columns) -> None:
        self.dirty |= {(x // CHUNK, z // CHUNK) for x, z in columns}

    @staticmethod
    def geometry(paint, columns):
        """(corner positions, colours) of the cells in some columns, two triangles each."""
        positions, colours = [], []
        half = navpaint.CELL * 50
        for key in columns:
            x, z = navpaint.centre(key)
            for height, kind, area in paint.cells.get(key, ()):
                cx, cy, cz = walk_live.to_blender((x, height, z))
                cz += 3.0
                a, b, c, d = ((cx - half, cy - half, cz), (cx + half, cy - half, cz),
                              (cx + half, cy + half, cz), (cx - half, cy + half, cz))
                positions += (a, b, c, a, c, d)
                colours += [AREA_COLOUR if area else COLOURS[kind]] * 6
        return positions, colours

    def refresh(self, paint, text) -> None:
        if text != self.text:
            self.text = text
            self.batches = {}
            self.dirty = {(x // CHUNK, z // CHUNK) for x, z in paint.cells}
        if not self.dirty:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader
        shader = gpu.shader.from_builtin("FLAT_COLOR")
        for cx, cz in self.dirty:
            columns = [(x, z) for x in range(cx * CHUNK, (cx + 1) * CHUNK)
                       for z in range(cz * CHUNK, (cz + 1) * CHUNK) if (x, z) in paint.cells]
            positions, colours = self.geometry(paint, columns)
            if positions:
                self.batches[(cx, cz)] = batch_for_shader(shader, "TRIS",
                                                          {"pos": positions, "color": colours})
            else:
                self.batches.pop((cx, cz), None)
        self.dirty = set()

    def draw(self) -> None:
        import gpu
        shader = gpu.shader.from_builtin("FLAT_COLOR")
        gpu.state.depth_test_set("LESS_EQUAL")
        gpu.state.blend_set("ALPHA")
        for batch in self.batches.values():
            batch.draw(shader)
        gpu.state.blend_set("NONE")
        gpu.state.depth_test_set("NONE")


_drawn = _Drawn()
_handle = None
draw_error = ""


def tool_active(context) -> bool:
    if context.mode != "OBJECT":
        return False
    tool = context.workspace.tools.from_space_view3d_mode("OBJECT", create=False) \
        if context.workspace else None
    return tool is not None and tool.idname == TOOL


def _draw():
    global draw_error
    context = bpy.context
    scene = link.map_scene()
    if scene is None or context.scene is not scene or draw_error:
        return
    if not (tool_active(context) or scene.boz_walk.show):
        return
    try:
        paint = read(scene)
        _drawn.refresh(paint, scene.get(KEY, "") or "")
        _drawn.draw()
        if _stroke is not None and _stroke.brush == "ramp" and _stroke.first and _stroke.last:
            _draw_line(walk_live.to_blender(_stroke.first[:3]), walk_live.to_blender(_stroke.last[:3]))
    except Exception as exc:  # noqa: BLE001 - a draw callback must never break the viewport
        draw_error = f"{type(exc).__name__}: {exc}"
        print(f"BOZ Redux: walkable paint: {draw_error}")


def _draw_line(a, b) -> None:
    import gpu
    from gpu_extras.batch import batch_for_shader
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    batch = batch_for_shader(shader, "LINES", {"pos": [a, b]})
    shader.uniform_float("color", (0.1, 0.85, 0.9, 1.0))
    batch.draw(shader)


# The tool ----------------------------------------------------------------------------------------

def _redraw(self, context):
    global draw_error
    draw_error = ""
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def _bump_changed(self, context):
    scene = link.map_scene()
    paint = read(scene)
    if abs(paint.bump - self.bump) > 1e-4:
        paint.bump = round(self.bump, 3)
        if paint:
            write(scene, paint)
            if walk_live.live is not None:
                walk_live.live.mark([key for key, _h, kind, _a in paint.entries()
                                     if kind == navpaint.FLOOR])
                _rebuild_live(paint)


class WalkSettings(PropertyGroup):
    brush: EnumProperty(name="Brush", items=BRUSHES, default="walkable")
    radius: FloatProperty(name="Size", description="Brush radius in metres ([ and ])", default=0.6,
                          min=0.05, soft_max=4.0, max=20.0, precision=2)
    smooth: FloatProperty(name="Smoothing", description="Smooth floor takes the average height "
                          "within this many metres", default=0.6, min=0.0, max=3.0, precision=2)
    flat: BoolProperty(name="Flat", description="Smooth floor stays at the height the stroke starts "
                       "at", default=False)
    bump: FloatProperty(name="Bumps up to", description="Smooth floor covers bumps up to this many "
                        "metres; anything taller still blocks (for the whole map)",
                        default=navpaint.BUMP, min=0.0, max=1.4, precision=2, update=_bump_changed)
    area: StringProperty(name="Area", description="The named area the brush paints")
    show: BoolProperty(name="Show paint", description="Show the paint also while another tool is "
                       "active", default=False, update=_redraw)


class BOZ_OT_walk_stroke(Operator):
    bl_idname = "boz.walk_stroke"
    bl_label = "Paint walkable area"
    bl_description = "Paint with the chosen brush (Ctrl: erase)"
    bl_options = {"REGISTER", "UNDO", "BLOCKING"}

    erase: BoolProperty(options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D"

    def _hit(self, context, event):
        from bpy_extras import view3d_utils
        coord = (event.mouse_region_x, event.mouse_region_y)
        region, view = context.region, context.region_data
        if region is None or view is None:
            return None
        origin = view3d_utils.region_2d_to_origin_3d(region, view, coord)
        direction = view3d_utils.region_2d_to_vector_3d(region, view, coord).normalized()
        return self.surface.cast(origin, direction, 1e6)

    def invoke(self, context, event):
        global _stroke
        scene = link.map_scene()
        why = refused(scene)
        if why:
            self.report({"WARNING"}, why[0].upper() + why[1:])
            return {"CANCELLED"}
        settings = scene.boz_walk
        brush = "erase" if self.erase else settings.brush
        paint = read(scene)
        if brush == "area" and settings.area not in paint.areas:
            self.report({"WARNING"}, "Add a named area first (Walkable paint panel)")
            return {"CANCELLED"}
        self.surface = Surface(context, max(paint.bump, navpaint.BUMP))
        _stroke = Stroke(scene, brush, settings.radius, self.surface, settings.smooth, settings.flat,
                         settings.area)
        self._move(context, event)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _move(self, context, event):
        hit = self._hit(context, event)
        if hit is not None:
            lean = _stroke.brush in ("walkable", "blocked", "area", "erase")
            _stroke.add(point_of(hit[0], hit[1] if lean else None))
            if walk_live.live is not None:
                walk_live.live.update(_stroke.paint)
        context.area.tag_redraw()

    def modal(self, context, event):
        global _stroke
        if event.type in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            if event.type == "MOUSEMOVE":
                self._move(context, event)
            return {"RUNNING_MODAL"}
        if event.type in {"ESC", "RIGHTMOUSE"}:
            _stroke.cancel()
            _stroke = None
            context.area.tag_redraw()
            return {"CANCELLED"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            count = _stroke.finish()
            _stroke = None
            context.area.tag_redraw()
            return {"FINISHED"} if count else {"CANCELLED"}
        return {"RUNNING_MODAL"}


class BOZ_OT_walk_size(Operator):
    bl_idname = "boz.walk_size"
    bl_label = "Brush size"
    bl_options = {"INTERNAL"}

    factor: FloatProperty(default=1.2)

    def execute(self, context):
        settings = link.map_scene().boz_walk
        settings.radius = settings.radius * self.factor
        _redraw(self, context)
        return {"FINISHED"}


class BOZ_OT_walk_brush(Operator):
    bl_idname = "boz.walk_brush"
    bl_label = "Use this brush"
    bl_options = {"INTERNAL"}

    brush: EnumProperty(items=BRUSHES)

    @classmethod
    def description(cls, context, properties):
        return next(text for name, _label, text in BRUSHES if name == properties.brush)

    def execute(self, context):
        link.map_scene().boz_walk.brush = self.brush
        start_tool(context)
        return {"FINISHED"}


def start_tool(context) -> None:
    for area in (context.screen.areas if context.screen else []):
        if area.type == "VIEW_3D":
            region = next((r for r in area.regions if r.type == "WINDOW"), None)
            with context.temp_override(area=area, region=region):
                try:
                    bpy.ops.wm.tool_set_by_id(name=TOOL, space_type="VIEW_3D")
                except RuntimeError:
                    pass
            return


class BOZ_OT_walk_area_add(Operator):
    bl_idname = "boz.walk_area_add"
    bl_label = "Add a named area"
    bl_description = "An area scripts open and close with boz.walkable: name it, then paint it"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty(name="Name", default="area")
    open: BoolProperty(name="Starts open", default=True)

    def invoke(self, context, event):
        taken = read(link.map_scene()).areas
        number = 1
        while f"area_{number}" in taken:
            number += 1
        self.name = f"area_{number}"
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        scene = link.map_scene()
        paint = read(scene)
        if not navpaint.AREA_NAME_RE.fullmatch(self.name):
            self.report({"ERROR"}, "Use letters, digits and _, starting with a letter")
            return {"CANCELLED"}
        taken = {name.lower() for name in paint.areas} | {
            convert.object_name(obj).lower() for obj in scene.objects
            if obj.boz.role in ("model", "volume", "prefab") and not convert.is_helper(obj)}
        if self.name.lower() in taken:
            self.report({"ERROR"}, f"{self.name} is taken: areas and objects share names")
            return {"CANCELLED"}
        paint.areas[self.name] = self.open
        write(scene, paint)
        scene.boz_walk.area, scene.boz_walk.brush = self.name, "area"
        start_tool(context)
        return {"FINISHED"}


class BOZ_OT_walk_area_edit(Operator):
    bl_idname = "boz.walk_area_edit"
    bl_label = "Named area"
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty()
    action: EnumProperty(items=[("use", "Paint it", "Paint this area"),
                                ("toggle", "Starts open or closed", "Whether it starts open or closed"),
                                ("remove", "Remove", "Remove the area (its smooth floor and other "
                                 "paint stay)")])

    @classmethod
    def description(cls, context, properties):
        return {"use": "Paint this area", "toggle": "Whether it starts open or closed",
                "remove": "Remove the area (smooth floor and other paint stay)"}[properties.action]

    def execute(self, context):
        scene = link.map_scene()
        paint = read(scene)
        if self.name not in paint.areas:
            return {"CANCELLED"}
        if self.action == "use":
            scene.boz_walk.area, scene.boz_walk.brush = self.name, "area"
            start_tool(context)
            return {"FINISHED"}
        if self.action == "toggle":
            paint.areas[self.name] = not paint.areas[self.name]
        else:
            columns = [key for key, _h, _k, area in paint.entries() if area == self.name]
            paint.remove_area(self.name)
            if walk_live.live is not None:
                walk_live.live.mark(columns)
        write(scene, paint)
        _rebuild_live(paint)
        return {"FINISHED"}


class BOZ_OT_walk_stale(Operator):
    bl_idname = "boz.walk_stale"
    bl_label = "Paint without a surface"
    bl_options = {"REGISTER", "UNDO"}

    action: EnumProperty(items=[("drop", "Re-drop paint", ""), ("clear", "Clear stale paint", "")])

    @classmethod
    def description(cls, context, properties):
        return ("Put it on the surface nearest below or above it" if properties.action == "drop"
                else "Remove the paint that has no surface near it any more")

    def execute(self, context):
        scene = link.map_scene()
        paint = read(scene)
        surface = Surface(context, navpaint.LAYER * 2)
        cells = navpaint.stale(paint, near_surface(context))
        if self.action == "drop":
            done = navpaint.drop(paint, cells, surface)
        else:
            for key, height in cells:
                paint.erase(key, height)
            done = len(cells)
        write(scene, paint)
        if walk_live.live is not None:
            walk_live.live.mark([key for key, _height in cells])
        _rebuild_live(paint)
        self.report({"INFO"}, f"{done} of {len(cells)} painted cells "
                    + ("moved" if self.action == "drop" else "removed"))
        _redraw(self, context)
        return {"FINISHED"}


class BOZ_OT_walk_clear(Operator):
    bl_idname = "boz.walk_clear"
    bl_label = "Clear all paint"
    bl_description = "Remove all walkable paint of the map (named areas stay in the list)"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        scene = link.map_scene()
        paint = read(scene)
        columns = list(paint.cells)
        paint.cells = {}
        write(scene, paint)
        if walk_live.live is not None:
            walk_live.live.mark(columns)
        _rebuild_live(paint)
        _redraw(self, context)
        return {"FINISHED"}


def draw_brush(layout, scene, compact: bool = False) -> None:
    settings = scene.boz_walk
    if compact:
        layout.prop(settings, "brush", text="")
    layout.prop(settings, "radius")
    if settings.brush == "floor":
        layout.prop(settings, "flat")
        row = layout.row()
        row.active = not settings.flat
        row.prop(settings, "smooth")
    if settings.brush == "area" and compact:
        layout.label(text=settings.area or "(no area)")


class BOZ_WT_walk(WorkSpaceTool):
    bl_space_type = "VIEW_3D"
    bl_context_mode = "OBJECT"
    bl_idname = TOOL
    bl_label = "Walkable paint"
    bl_description = "Paint where players and zombies can walk. Drag to paint, Ctrl drag to erase"
    bl_icon = "ops.gpencil.draw"
    bl_keymap = (
        ("boz.walk_stroke", {"type": "LEFTMOUSE", "value": "PRESS"}, None),
        ("boz.walk_stroke", {"type": "LEFTMOUSE", "value": "PRESS", "ctrl": True},
         {"properties": [("erase", True)]}),
        ("boz.walk_size", {"type": "LEFT_BRACKET", "value": "PRESS"},
         {"properties": [("factor", 1 / 1.2)]}),
        ("boz.walk_size", {"type": "RIGHT_BRACKET", "value": "PRESS"},
         {"properties": [("factor", 1.2)]}),
    )

    def draw_settings(context, layout, tool):
        draw_brush(layout, link.map_scene(), compact=True)

    def draw_cursor(context, tool, xy):
        from bpy_extras import view3d_utils
        from gpu_extras.presets import draw_circle_2d
        region, view = context.region, context.region_data
        if region is None or view is None:
            return
        coord = (xy[0] - region.x, xy[1] - region.y)
        origin = view3d_utils.region_2d_to_origin_3d(region, view, coord)
        direction = view3d_utils.region_2d_to_vector_3d(region, view, coord).normalized()
        hit = Surface(context).cast(origin, direction, 1e6)
        if hit is None:
            return
        settings = link.map_scene().boz_walk
        side = view.view_rotation @ Vector((settings.radius * 100, 0.0, 0.0))
        edge = view3d_utils.location_3d_to_region_2d(region, view, hit[0] + side)
        if edge is not None:
            colour = {"walkable": (0.2, 0.9, 0.3, 1), "blocked": (1, 0.2, 0.1, 1),
                      "area": (0.75, 0.4, 1, 1), "erase": (1, 1, 1, 1)}.get(settings.brush,
                                                                          (0.1, 0.85, 0.9, 1))
            draw_circle_2d(xy, colour, (edge - Vector(coord)).length, segments=48)


class BOZ_PT_walk(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BOZ"
    bl_label = "Walkable paint"
    bl_order = 2
    bl_options = {"DEFAULT_CLOSED"}

    @classmethod
    def poll(cls, context):
        project = link.current_project()
        return project is not None and project.kind == "map"

    def draw(self, context):
        layout = self.layout
        scene = link.map_scene()
        why = refused(scene)
        if why:
            for line in ("Walkable paint is for new maps.", "This map keeps its game level's",
                         "own walkable area.") if scene.boz.inherit else (why,):
                layout.label(text=line)
            return
        settings = scene.boz_walk
        active = tool_active(context)
        grid = layout.grid_flow(columns=2, even_columns=True, align=True)
        for name, label, _text in BRUSHES:
            grid.operator(BOZ_OT_walk_brush.bl_idname, text=label,
                          depress=active and settings.brush == name).brush = name
        column = layout.column(align=True)
        draw_brush(column, scene)
        column.prop(settings, "bump")
        paint = read(scene)
        box = layout.box()
        row = box.row()
        row.label(text="Named areas")
        row.operator(BOZ_OT_walk_area_add.bl_idname, text="", icon="ADD")
        for name in paint.areas:
            row = box.row(align=True)
            use = row.operator(BOZ_OT_walk_area_edit.bl_idname, text=name,
                               depress=active and settings.brush == "area" and settings.area == name)
            use.name, use.action = name, "use"
            toggle = row.operator(BOZ_OT_walk_area_edit.bl_idname,
                                  text="Starts open" if paint.areas[name] else "Starts closed")
            toggle.name, toggle.action = name, "toggle"
            remove = row.operator(BOZ_OT_walk_area_edit.bl_idname, text="", icon="X")
            remove.name, remove.action = name, "remove"
        live = walk_live.live
        if live is None:
            layout.label(text="Turn on Walkable (Show) to see the result", icon="INFO")
        elif live.stale:
            layout.label(text="Models changed: Refresh to update", icon="ERROR")
        if walk_live.last_error:
            layout.label(text=walk_live.last_error, icon="ERROR")
        if draw_error:
            layout.label(text=f"Paint could not be drawn: {draw_error}", icon="ERROR")
        layout.prop(settings, "show")
        if paint:
            row = layout.row(align=True)
            row.operator(BOZ_OT_walk_stale.bl_idname, text="Re-drop paint").action = "drop"
            row.operator(BOZ_OT_walk_stale.bl_idname, text="Clear stale paint").action = "clear"
            layout.operator(BOZ_OT_walk_clear.bl_idname, icon="TRASH")


def warnings(scene) -> list[tuple[str, str]]:
    """(message, object name) for Check: paint with no surface, spawns off the floor or cut off."""
    out = []
    paint = read(scene)
    if paint and scene.boz.inherit:
        out.append(("walkable paint is for new maps: this map's is left out", ""))
    elif paint:
        cells = navpaint.stale(paint, near_surface(bpy.context))
        if cells:
            out.append((f"{len(cells)} painted cells have no surface near them any more (Walkable "
                        "paint: Re-drop paint or Clear stale paint)", ""))
    return out + walk_live.warnings(scene)


# Handlers ----------------------------------------------------------------------------------------

@persistent
def _on_undo(_scene, _depsgraph=None):
    scene = link.map_scene()
    if scene is None or (scene.get(KEY, "") or "") == (_cache["text"] or ""):
        return
    before = _cache["paint"]
    paint = read(scene)
    changed = {key for key in set(before.cells) | set(paint.cells)
               if sorted(before.cells.get(key, ())) != sorted(paint.cells.get(key, ()))}
    _drawn.forget()
    if walk_live.live is not None and changed:
        walk_live.live.mark(changed)
        _rebuild_live(paint)


@persistent
def _on_load(_dummy):
    walk_live.stop()
    _cache.update(text=None, paint=navpaint.Paint())
    _drawn.forget()
    scene = link.map_scene()
    if scene is not None and scene.get(KEY):
        scene.boz_walk.bump = read(scene).bump


@persistent
def _on_depsgraph(scene, depsgraph):
    live = walk_live.live
    if live is None or live.stale:
        return
    for update in depsgraph.updates:
        obj = update.id
        if isinstance(obj, bpy.types.Object) and (update.is_updated_transform
                                                  or update.is_updated_geometry) \
                and obj.original.boz.role in ("model", "prefab") and not convert.is_helper(obj.original):
            walk_live.geometry_changed()
            return


CLASSES = (WalkSettings, BOZ_OT_walk_stroke, BOZ_OT_walk_size, BOZ_OT_walk_brush, BOZ_OT_walk_area_add,
           BOZ_OT_walk_area_edit, BOZ_OT_walk_stale, BOZ_OT_walk_clear, BOZ_PT_walk)
HANDLERS = (("undo_post", _on_undo), ("redo_post", _on_undo), ("load_post", _on_load),
            ("depsgraph_update_post", _on_depsgraph))


def register():
    global _handle
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.boz_walk = PointerProperty(type=WalkSettings)
    bpy.utils.register_tool(BOZ_WT_walk, separator=True)
    for name, function in HANDLERS:
        getattr(bpy.app.handlers, name).append(function)
    if not bpy.app.background:
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), "WINDOW", "POST_VIEW")


def unregister():
    global _handle
    walk_live.stop()
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, "WINDOW")
        _handle = None
    for name, function in HANDLERS:
        handlers = getattr(bpy.app.handlers, name)
        if function in handlers:
            handlers.remove(function)
    bpy.utils.unregister_tool(BOZ_WT_walk)
    del bpy.types.Scene.boz_walk
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
