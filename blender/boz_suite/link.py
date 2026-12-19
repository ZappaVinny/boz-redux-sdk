"""The editor's link to its project: open the project's world, write it back on save, show the
game's log and the problems that would stop a build, and Build & Run.

The launcher starts Blender with BOZ_PROJECT (the project folder). The project's ``map.blend``
is the working file; every save also writes ``source/`` (bozkit.world), which is what builds
read. A project without ``map.blend`` gets one made from its world source on first open.
"""
from __future__ import annotations

import os
from pathlib import Path

import bpy
from bpy.app.handlers import persistent
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import Operator, Panel, PropertyGroup

from ._bozkit import project as sdk_project, sdkhome, toolkit, world

from . import convert, tabs

# Stored kinds (world.COLLISION_PARTS); the panel shows them as Walking and Stops bullets.
# Saved files store an item's number: new kinds go at the end.
COLLISION_ITEMS = [
    ("floor", "Walk on it, stops bullets", ""), ("solid", "Blocks walking, stops bullets", ""),
    ("none", "Walk through", ""), ("walk", "Walk on it", ""), ("block", "Blocks walking", ""),
    ("bullets", "Stops bullets only", ""),
]
WALKING_ITEMS = [
    ("walk", "Walk on it", "A floor, ramp or stairs: players and zombies walk on top of it"),
    ("block", "Blocks", "A wall or crate: players and zombies cannot walk through it"),
    ("none", "Walk through", "Players and zombies walk straight through it"),
]
_WALKING = [key for key, _label, _help in WALKING_ITEMS]


def _get_walking(self):
    return _WALKING.index(world.COLLISION_PARTS[self.collision][0])


def _set_walking(self, index):
    self.collision = world.collision_kind(_WALKING[index], world.COLLISION_PARTS[self.collision][1])


def _get_bullets(self):
    return world.COLLISION_PARTS[self.collision][1]


def _set_bullets(self, value):
    self.collision = world.collision_kind(world.COLLISION_PARTS[self.collision][0], bool(value))
# Saved files store an item's number, so every item keeps its number for good.
ROLE_ITEMS = [("model", "Model", "A mesh you see and bump into: a game model or your own", 2),
              ("reference", "Base level", "Part of the inherited base level, shown read only", 4),
              ("volume", "Volume", "An invisible box that sends script events", 6),
              ("prefab", "Prefab", "One object made of parts, or one of the game's own "
               "(perk machine, wall buy, door, spawn, ...)", 7)]
VOLUME_ITEMS = [("trigger", "Trigger", "Sends \"enter\" and \"exit\" when players or zombies walk "
                 "in and out", 0),
                ("hit", "Hit", "Sends \"hit\" when it is shot", 1),
                ("use", "Use", "Sends \"use\" when a player presses use at it", 2),
                ("sector", "Sector", "A room: the game draws it only while the camera is in it or "
                 "sees it through a portal", 3),
                ("zone", "Zone", "An area: its zombie spawns wake when a door that opens it opens",
                 4),
                ("portal", "Portal", "A doorway between two sectors: the game sees through it", 5),
                ("lure", "Lure point", "Zombies go here while a script runs it "
                 "(boz.get(\"Name\"):start()), like a monkey bomb pulls them", 6),
                ("marker", "Marker", "An empty point that does nothing in the game: scripts read "
                 "where it is and which way it faces (boz.get(\"Name\"):position())", 7)]
LURE_ARRIVE_ITEMS = [("wait", "Gather and wait", "They stop near it and wait"),
                     ("attack", "Attack it", "They swing at it: scripts hear \"hit\" each time")]
WHO_ITEMS = [("players", "Players", ""), ("zombies", "Zombies", ""),
             ("anyone", "Anyone", "Players and zombies")]
SHAPE_ITEMS = [("box", "Box", "Collide with its bounds (fast)"),
               ("mesh", "Mesh", "Collide with its triangles (exact)")]
LOG_LINES = 3000


VIEW_SCENE = "BOZ Weapon View"   # the Weapons tab's own scene (weapons_tab): never the map
ASSET_SCENE = "BOZ Asset View"   # the Assets tab's own scene (assets_tab): never the map
VIEW_SCENES = (VIEW_SCENE, ASSET_SCENE)


def map_scene():
    """The map's scene: the current one, unless that is a tab's own view scene."""
    current = getattr(bpy.context, "scene", None)
    if current is not None and current.name not in VIEW_SCENES:
        return current
    return next((scene for scene in bpy.data.scenes if scene.name not in VIEW_SCENES), current)


def project_root() -> Path | None:
    value = os.environ.get("BOZ_PROJECT")
    return Path(value) if value else None


def source_dir() -> Path | None:
    """The open project's source folder, or None."""
    root = project_root()
    return root / "source" if root else None


def current_project():
    root = project_root()
    if root is None:
        return None
    try:
        return sdk_project.load_project(root)
    except sdk_project.ProjectError:
        return None


def _part_name_changed(self, context):
    obj = self.id_data
    if convert.is_part(obj) and self.part_name:
        wanted = obj.parent.name + convert.PART_SEPARATOR + self.part_name
        if obj.name != wanted:
            obj.name = wanted


def _volume_changed(self, context):
    if self.role == "volume":
        convert.colour_volume(self.id_data)


class BOZ_ObjectSettings(PropertyGroup):
    role: EnumProperty(name="Kind",
                       description="What this object is in the game",
                       items=ROLE_ITEMS, default="model")
    collision: EnumProperty(name="Collision", items=COLLISION_ITEMS, default="floor",
                            description="What it does in the game (shown as Walking and Stops "
                            "bullets)")
    walking: EnumProperty(name="Walking", items=WALKING_ITEMS, get=_get_walking, set=_set_walking,
                          description="How players and zombies move at it (both walk on the "
                          "same walkable area)")
    stops_bullets: BoolProperty(name="Stops bullets", get=_get_bullets, set=_set_bullets,
                                description="Shots hit it and leave marks. Off: bullets pass "
                                "through")
    # Older projects' "Scripts can switch it" (no longer shown: the build finds the objects
    # scripts name); kept so those projects build as before.
    switchable: BoolProperty(name="Scripts can switch it", default=False,
                             description="Older projects: kept changeable during play. New "
                             "projects need nothing: the build keeps every object a script names "
                             "changeable")
    blocks_walking: BoolProperty(name="Blocks walking", default=True,
                                 description="Players and zombies cannot walk through it. Off: "
                                 "they walk straight through")
    double_sided: BoolProperty(name="Double-sided", default=False,
                               description="Draw the back of every face too")
    source: StringProperty(name="Source", description="The game entity (a name or 0x hash) or "
                           "game model (group#0xhash) this places")
    group: StringProperty(name="Group", description="The game group holding the entity (empty: "
                          "the base level)")
    shape: EnumProperty(name="Shape",
                        description="How its collision is made", items=SHAPE_ITEMS, default="mesh")
    padding: FloatProperty(name="Box padding (cm)", default=0.0, min=0.0, max=500.0, step=100,
                           precision=1, description="How far the collision box (and the area it "
                           "blocks) reaches past the model on every side")
    block_margin: FloatProperty(name="Blocking margin (cm)", default=10.0, min=0.0, max=500.0,
                                step=100, precision=1,
                                description="The gap between it and a player who walks up to it: "
                                "0 lets their body touch its collision; more keeps them further "
                                "away (the player's own radius is added for you)")
    original: BoolProperty(name="From the original map", default=False,
                           description="One of the inherited base level's own entities")
    part_name: StringProperty(name="Part name", description="Its name inside its prefab "
                              "(scripts: self:part(\"<name>\")); copies keep it",
                              update=_part_name_changed)
    start_visible: BoolProperty(name="Visible", default=True,
                                description="In the game at all. Off: unseen, stops no bullets "
                                "and blocks no walking until a script shows it (show())")
    start_collision: BoolProperty(name="Stops bullets", default=True,
                                  description="Shots hit it and leave marks. Off: bullets pass "
                                  "through")
    blocks: BoolProperty(name="Blocks walking", default=False,
                         description="Saved start state: the walkable area under a scripted "
                         "object starts shut (set from Walking)")
    script: StringProperty(name="Script", description="Its Lua script, in the project's scripts "
                           "folder (prefabs/<Name>.lua)")
    volume: EnumProperty(name="Volume",
                         description="What it reacts to", items=VOLUME_ITEMS, default="trigger",
                         update=_volume_changed)
    who: EnumProperty(name="Set off by",
                      description="Who can set it off", items=WHO_ITEMS, default="players")
    once: BoolProperty(name="Only once", default=False,
                       description="Sends its event the first time only")
    prompt: StringProperty(name="Prompt", description="What players see when they can use it")
    cost: IntProperty(name="Cost", default=0, min=0, max=100000,
                      description="Points it takes to use (0: free)")
    zone: StringProperty(name="Zone", description="The zone this box is part of: boxes with the "
                         "same zone name are one zone (empty: the box's own name)")
    starting: BoolProperty(name="Starting zone", default=False,
                           description="Players start in this zone: its spawns work from the "
                           "start (one zone per map)")
    # A Lure point's settings (bozkit.world LURE_SETTINGS): what start() does without options.
    lure_zombies: IntProperty(name="Zombies", default=0, min=0, max=100,
                              description="How many it pulls, the nearest first (0: all)")
    lure_radius: FloatProperty(name="Reach (cm)", default=0.0, min=0.0, max=100000.0,
                               description="Only zombies this close come (0: any distance)")
    lure_arrive: EnumProperty(name="When they get there", items=LURE_ARRIVE_ITEMS, default="wait")
    lure_seconds: FloatProperty(name="Seconds", default=0.0, min=0.0, max=3600.0,
                                description="How long it pulls once started (0: until a script "
                                "stops it)")
    lure_enabled: BoolProperty(name="Switched on", default=True,
                               description="Off, start() does nothing until a script switches it "
                               "on (set_enabled)")


class BOZ_SceneSettings(PropertyGroup):
    base: StringProperty(name="Base level", default="kino",
                         description="Shipped level giving rounds, zombie types, sounds and cameras")
    inherit: BoolProperty(name="Inherit the whole base level", default=False,
                          description="Start from the whole base level (its rooms, entities and "
                          "navmesh) and add this map's contents to it")
    start_level: BoolProperty(name="Start the level", default=True,
                              description="Start the game straight into this map")
    unlimited_health: BoolProperty(name="Unlimited health",
                                   description="Build & Run starts you with unlimited health (testing only)",
                                   default=False)
    unlimited_points: BoolProperty(name="Unlimited points",
                                   description="Build & Run starts you with unlimited points (testing only)",
                                   default=False)
    starting_points: IntProperty(name="Starting points",
                                 description="The points Build & Run starts you with (testing only)",
                                 default=500, min=0, max=1000000)


def append_log(lines) -> None:
    text = tabs.log_text()
    if isinstance(lines, str):
        lines = [lines]
    for line in lines:
        text.write(line.rstrip("\n") + "\n")
    if len(text.lines) > LOG_LINES:
        keep = text.as_string().splitlines()[-LOG_LINES:]
        text.clear()
        text.write("\n".join(keep) + "\n")
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "TEXT_EDITOR" and area.spaces.active.text == text:
                area.spaces.active.top = max(0, len(text.lines) - 20)
                area.tag_redraw()


_log_state = {"size": -1}


def _game_log() -> Path | None:
    client = os.environ.get("BOZ_CLIENT") or sdkhome.Settings.load().client
    return Path(client) / "boz-log.txt" if client else None


def poll_game_log():
    """Timer: copy new lines of the client's boz-log.txt into the log."""
    path = _game_log()
    try:
        size = path.stat().st_size if path else -1
    except OSError:
        size = -1
    previous = _log_state["size"]
    if size >= 0 and previous >= 0 and size != previous:
        start = previous if size > previous else 0
        with open(path, "rb") as stream:
            stream.seek(start)
            new = stream.read().decode("utf-8", "replace").splitlines()
        if new:
            append_log([f"game  {line}" for line in new])
    _log_state["size"] = size
    return 1.0


# Scene <-> world (convert.py)

mesh_name = convert.mesh_name
scene_to_world = convert.scene_to_world
world_to_scene = convert.world_to_scene


GAME_TAB = "Game tab"       # problems of the Game tab's rules (their button opens the tab)
EFFECTS_TAB = "Effects tab"  # problems of your own effects and projectiles
PROBLEM_TABS = {GAME_TAB: "Game", EFFECTS_TAB: "Effects"}


def game_problems() -> list:
    """game.check's problems with the map's rules, as (message, GAME_TAB)."""
    from ._bozkit import game
    project = current_project()
    if project is None:
        return []
    from ._bozkit import fx
    out = []
    try:
        out += [(m, GAME_TAB) for m in game.check(game.load(project.root / "source"))]
    except game.GameError as exc:
        out.append((str(exc), GAME_TAB))
    try:
        out += [(m, EFFECTS_TAB) for m in fx.check(fx.load(project.root / "source"), project.root)]
    except fx.FxError as exc:
        out.append((str(exc), EFFECTS_TAB))
    return out


_pending: dict = {}   # a save in progress: what before_save read, for on_save (write_source)


def write_source(scene, pending: dict | None = None) -> list:
    """Write the scene into the project's source folder; returns the problems found.
    *pending*: what before_save read of the scene (the same save), else it is read now."""
    project = current_project()
    if project is None or project.kind != "map":
        return []
    if not pending:
        convert.texture_cache(True)   # before_save turned it on for a pending save
    try:
        if pending:
            result, problems, moved = pending["result"], pending["problems"], pending["moved"]
        else:
            problems, moved = [], []
            result = scene_to_world(scene, problems)
        # map.blend is the working file and source/ is derived from it, so it is always rewritten.
        written = world.save(result, project.root / "source")
        convert.relink_images(project.root / "source", written, moved)   # files renamed or removed
    finally:
        convert.texture_cache(False)
    if result.removed:
        convert.tidy_removed(scene, result.removed)
    from . import prefab_links
    link_problems, warnings = prefab_links.check(scene)
    from . import sky_tab, walk_tab
    warnings = list(warnings) + walk_tab.warnings(scene)
    problems += link_problems + game_problems() + sky_tab.problems(scene)
    scene["boz_problems"] = [f"{message}\t{name}" for message, name in problems]
    scene["boz_warnings"] = [f"{message}\t{name}" for message, name in warnings]
    return problems


@persistent
def unlit_view(scene) -> None:
    """The game draws maps unlit (textures, baked lighting): no viewport shadows, which only cost
    time (Blender's shadow buffer fills up on a big map)."""
    eevee = getattr(scene, "eevee", None)
    if eevee is not None and hasattr(eevee, "use_shadows"):
        eevee.use_shadows = False


def on_load(_dummy):
    for workspace in bpy.data.workspaces:
        for screen in workspace.screens:
            tabs.setup_screen(screen, workspace.name)
    project = current_project()
    if project is None or project.kind != "map":
        return
    scene = map_scene()
    unlit_view(scene)
    if hasattr(scene, "boz_links_selected_only") and "boz_links_shown" not in scene:
        scene.boz_links_selected_only = False   # Links shows every link until narrowed
        scene["boz_links_shown"] = True
    if bpy.data.filepath:
        scene = map_scene()
        view = scene.view_settings
        view.view_transform, view.look = "Standard", "None"   # the game's colours
        merged = convert.share_materials()   # one viewport shader per look, not per mesh
        if merged:
            append_log(f"sdk   {merged} materials merged into shared ones (faster to draw)")
        convert.unwrap_single_prefabs(scene)
        convert.tidy_collections(scene)
        convert.use_angles(scene)
        convert.show_game_models(scene)
        if scene.boz.inherit and "boz_base_entities" not in scene:
            # Maps made before the base level's entities could be edited.
            count = convert.make_base_editable(scene, scene.boz.base)
            scene.boz_show_markers = True
            append_log(f"sdk   {count} of {scene.boz.base}'s entities can be edited now")
        from . import palette, prefab_library
        palette.show_palette()
        prefab_library.rebuild(project.root)   # My prefabs: this project's prefabs
        from . import assets_tab, weapons_tab
        weapons_tab.on_load()
        assets_tab.on_load()
        bpy.app.timers.register(_game_tab_refresh, first_interval=0.5)
        return
    blend = project.root / "map.blend"
    if blend.exists() or map_scene().objects:  # both startup handlers run; build once
        return
    # First open: build the scene from the world source, then save it as the project's map.blend.
    try:
        source_world = world.load(project.root / "source")
    except world.WorldError as exc:
        append_log(f"sdk   {exc}")
        return
    world_to_scene(source_world, project.root / "source", map_scene())
    bpy.app.timers.register(lambda: _first_save(blend), first_interval=0.2)


def _game_tab_refresh():
    """The Game tab's forms from the project (after the editor is up: needs the asset library)."""
    from . import game_tab
    try:
        game_tab.refresh(bpy.context)
    except Exception as exc:  # the tab still offers its refresh button
        print(f"boz_suite: game tab: {exc}")
    return None


def _first_save(blend: Path):
    try:
        bpy.ops.wm.save_as_mainfile(filepath=str(blend), relative_remap=True)
        append_log(f"sdk   made {blend.name} from the project's world")
    except RuntimeError as exc:
        append_log(f"sdk   could not save {blend}: {exc}")
    return None


_syncing = {"busy": False}


@persistent
def on_depsgraph(scene, _depsgraph=None):
    """Keep prefab parts named '<Prefab> › <Part>' as prefabs and parts are renamed."""
    if _syncing["busy"]:
        return
    _syncing["busy"] = True
    try:
        convert.sync_part_names(scene)
    finally:
        _syncing["busy"] = False


@persistent
def before_save(_dummy):
    """Before map.blend is written: read the scene once and point its images at the files this
    save puts their pixels in, so map.blend keeps the right paths (on_save writes source/ after
    map.blend, renaming and removing texture files)."""
    _pending.clear()
    project = current_project()
    if project is None or project.kind != "map":
        return
    from . import objects
    objects.save_scripts()                 # scripts edited in the Scripts tab go to their files
    scene = map_scene()
    objects.sync_all(scene)   # script properties follow edits to the scripts
    convert.texture_cache(True)
    try:
        problems = []
        result = scene_to_world(scene, problems)
        moved = convert.point_images(project.root / "source", world.texture_plan(result.meshes))
        _pending.update(result=result, problems=problems, moved=moved)
    except Exception:
        convert.texture_cache(False)   # on_save reads the scene again
        _pending.clear()
        raise


@persistent
def on_save(_dummy):
    pending = dict(_pending)
    _pending.clear()
    if not pending:   # before_save did not run (or failed): do it all now
        from . import objects
        objects.save_scripts()
        objects.sync_all(map_scene())
    problems = write_source(map_scene(), pending)
    if problems:
        append_log([f"check {message}" for message, _ in problems])


def problems_of(scene, key: str = "boz_problems") -> list[tuple[str, str]]:
    """(message, object name) entries: boz_problems stop the build; boz_warnings (Check) and
    boz_build_warnings (the last build) do not."""
    return [tuple((entry.split("\t") + [""])[:2]) for entry in scene.get(key, [])]


class BOZ_OT_build_and_run(Operator):
    bl_idname = "boz.suite_build_and_run"
    bl_label = "Build & Run"
    bl_description = ("Save, compile the map into a mod, install it with the Developer mod and "
                      "start the game in it")

    def execute(self, context):
        project = current_project()
        if project is None:
            self.report({"ERROR"}, "Open this map from the SDK launcher to build it")
            return {"CANCELLED"}
        if not bpy.data.filepath:
            bpy.ops.wm.save_as_mainfile(filepath=str(project.root / "map.blend"))
        else:
            bpy.ops.wm.save_mainfile()
        problems = problems_of(map_scene())
        if problems:
            append_log([f"check {message}" for message, _ in problems])
            self.report({"ERROR"}, f"{len(problems)} problems stop the build (see Problems)")
            return {"CANCELLED"}
        settings = map_scene().boz
        start_vars = {}
        if settings.unlimited_health:
            start_vars["UnlimitedHealth"] = "true"
        if settings.unlimited_points:
            start_vars["UnlimitedScore"] = "true"
        if settings.starting_points != 500:
            start_vars["StartingScore"] = str(settings.starting_points)
        client = os.environ.get("BOZ_CLIENT") or sdkhome.Settings.load().client
        if _build_state.get("thread") is not None:
            self.report({"WARNING"}, "Still building: the game starts when the build is done")
            return {"CANCELLED"}
        # Compiling, installing and starting the game take a while: they run beside the editor
        # (no Blender data is touched), so the window keeps answering; a timer reports back.
        import threading

        def work():
            try:
                _build_state["result"] = ("done", sdkhome.run_in_game(project, client, start_vars))
            except (OSError, ValueError, sdk_project.ProjectError) as exc:
                _build_state["result"] = ("error", str(exc))
            except Exception as exc:  # noqa: BLE001 - a bug: keep its traceback for the log
                import traceback
                print(traceback.format_exc())
                _build_state["result"] = ("error", f"{type(exc).__name__}: {exc} (details in the console)")

        _build_state.update(result=None, client=client, mod=project.mod.id,
                            thread=threading.Thread(target=work, daemon=True))
        _build_state["thread"].start()
        append_log("build building the map (the game starts when it is done)")
        bpy.app.timers.register(_build_finished, first_interval=0.5)
        self.report({"INFO"}, "Building… the game starts when the build is done")
        return {"FINISHED"}


_build_state: dict = {"thread": None, "result": None}


def _build_finished():
    """Timer: report a Build & Run that finished (None: stop polling)."""
    thread = _build_state.get("thread")
    if thread is not None and thread.is_alive():
        return 0.5
    _build_state["thread"] = None
    kind, message = _build_state.get("result") or ("error", "the build stopped")
    if kind == "error":
        append_log(f"build {message}")
        _tell(f"Build & Run failed: {message}", "ERROR")
        return None
    _log_state["size"] = 0  # the game rewrites boz-log.txt
    append_log(f"build {message}")
    warnings = sdkhome.build_warnings(_build_state["client"], _build_state["mod"])
    map_scene()["boz_build_warnings"] = [f"{w}\t" for w in warnings]
    if warnings:
        append_log([f"warning {w}" for w in warnings])
    return None


def _tell(message: str, icon: str = "INFO") -> None:
    """A message box from a timer (no operator to report through)."""
    if bpy.app.background:
        return
    try:
        bpy.context.window_manager.popup_menu(
            lambda menu, _context: menu.layout.label(text=message), title="BOZ Redux", icon=icon)
    except (AttributeError, RuntimeError):
        pass


class BOZ_OT_build_settings(Operator):
    bl_idname = "boz.suite_build_settings"
    bl_label = "Build & Run settings"
    bl_description = "How Build & Run starts the game"

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self, width=340)

    def draw(self, context):
        layout = self.layout
        settings = map_scene().boz
        layout.label(text="When the game starts:")
        layout.prop(settings, "unlimited_health")
        layout.prop(settings, "unlimited_points")
        layout.prop(settings, "starting_points")
        row = layout.row()
        row.enabled = False
        row.label(text="Starting round: coming later", icon="TIME")
        layout.separator()
        layout.prop(settings, "base")
        layout.label(text="The Developer mod (console: ` or F1) is always on.", icon="INFO")

    def execute(self, context):
        return {"FINISHED"}


class BOZ_OT_select_problem(Operator):
    bl_idname = "boz.select_problem"
    bl_label = "Select"
    bl_options = {"INTERNAL", "UNDO"}

    name: StringProperty()

    def execute(self, context):
        if self.name in PROBLEM_TABS:
            workspace = bpy.data.workspaces.get(PROBLEM_TABS[self.name])
            if workspace is not None:
                context.window.workspace = workspace
            return {"FINISHED"}
        obj = map_scene().objects.get(self.name)
        if obj is None:
            return {"CANCELLED"}
        for other in context.selected_objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


class BOZ_OT_check(Operator):
    bl_idname = "boz.check_world"
    bl_label = "Check"
    bl_description = "Look for problems that would stop the build"

    def execute(self, context):
        from . import prefab_links
        problems = []
        scene = map_scene()
        scene_to_world(scene, problems)
        link_problems, warnings = prefab_links.check(scene)
        from . import sky_tab, walk_tab
        warnings = list(warnings) + walk_tab.warnings(scene)
        problems += link_problems + game_problems() + sky_tab.problems(scene)
        scene["boz_problems"] = [f"{m}\t{n}" for m, n in problems]
        scene["boz_warnings"] = [f"{m}\t{n}" for m, n in warnings]
        self.report({"INFO"} if not problems else {"WARNING"},
                    "No problems" if not problems else f"{len(problems)} problems")
        return {"FINISHED"}


class BOZ_OT_make_editable(Operator):
    bl_idname = "boz.make_editable"
    bl_label = "Make editable"
    bl_description = ("Give it its own editable mesh and textures: a game model becomes a model of "
                      "your own; a game prefab keeps working as before and draws your mesh")
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty(name="Mesh name", description="The name of the new mesh")

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and obj.type == "MESH" and not convert.is_marker(obj) and (
            obj.boz.role == "model" and obj.boz.source or obj.boz.role == "prefab" and obj.boz.source
            and not obj.get("boz_custom_model"))

    def invoke(self, context, event):
        self.name = convert.game_name(context.object.name)
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        obj = context.object
        try:
            convert.make_editable(obj, self.name or obj.name)
        except ValueError as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{obj.name} has its own mesh now; edit it freely (Alt+D makes "
                              "copies that share it)")
        return {"FINISHED"}


class BOZ_OT_game_model(Operator):
    bl_idname = "boz.use_game_model"
    bl_label = "Use the game's model"
    bl_description = "Draw it with the game's own model again (drops your mesh or chosen model)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and (obj.get("boz_custom_model") or obj.get("boz_game_model"))

    def execute(self, context):
        from . import game
        obj = context.object
        placement = world.Placement(obj.boz.source, (0.0, 0.0, 0.0), group=obj.boz.group)
        data = game.entity_mesh(map_scene().boz.base, placement.hash, obj.boz.group)
        for key in ("boz_custom_model", "boz_game_model"):
            if key in obj:
                del obj[key]
        if data is not None:
            convert.show_mesh(obj, data)
        else:   # it draws nothing of its own: back to its marker
            convert.colour_marker(obj, convert.entity_category(
                map_scene().boz.base, placement.hash, obj.boz.group))
        return {"FINISHED"}


def _game_textures(self, context):
    """Every game texture with a preview, for the From game search (built once)."""
    from . import game
    cache = _game_textures.__dict__.setdefault("items", [])
    if not cache:
        try:
            built = game.library.Library()
        except game.library.LibraryError:
            return [("", "Build the asset library first", "")]
        for asset in built.search(kind="texture", limit=100000):
            cache.append((f"{asset.groups[0]}#0x{asset.hash:08x}",
                          f"{asset.title} ({asset.width}x{asset.height})", asset.label or ""))
        built.close()
    return cache


def _weapons(self, context):
    from . import game, weapons_tab
    if project_root() is not None and weapons_tab.level_weapons(weapons_tab.base_level(context)):
        return weapons_tab.weapon_items(context, include_none=False, listed_only=True) or \
            [("", "No weapons in the project's list (Weapons tab)", "")]
    cache = _weapons.__dict__.setdefault("by_base", {})
    base = map_scene().boz.base
    if base not in cache:
        cache[base] = [(name, name, "") for name in game.weapon_names(base)] or \
            [("", "No weapons found (build the asset library)", "")]
    return cache[base]


def _set_texture(material, image) -> None:
    """Put *image* in a material's main texture slot (game material or project material)."""
    nodes = material.node_tree.nodes if material.use_nodes else None
    if nodes is None:
        return
    node = nodes.get("BOZ Primary")
    if node is None or node.type != "TEX_IMAGE":
        node = next((n for n in nodes if n.type == "TEX_IMAGE" and n.name != "BOZ Lightmap"), None)
    if node is None:
        node = nodes.new("ShaderNodeTexImage")
        node.name = "BOZ Primary"
        shader = nodes.get("Principled BSDF") or nodes.get("Emission")
        if shader is not None:
            material.node_tree.links.new(node.outputs["Color"], shader.inputs[0])
    node.image = image


def _slot_image_name(material) -> str:
    nodes = material.node_tree.nodes if material is not None and material.use_nodes else ()
    node = next((n for n in nodes if n.type == "TEX_IMAGE" and n.name != "BOZ Lightmap" and n.image), None)
    return node.image.name if node is not None else ""


class BOZ_OT_texture_file(Operator):
    bl_idname = "boz.texture_file"
    bl_label = "Replace texture"
    bl_description = ("Use an image file (PNG or JPG; power-of-two sides up to 1024) as this texture; "
                      "pick several to fill the slots whose texture or material has the file's name "
                      "(the rest fill the slots from this one on)")
    bl_options = {"REGISTER", "UNDO"}

    slot: IntProperty()
    filepath: StringProperty(subtype="FILE_PATH")
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement, options={"HIDDEN", "SKIP_SAVE"})
    directory: StringProperty(subtype="DIR_PATH", options={"HIDDEN", "SKIP_SAVE"})
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        obj = context.object
        if self.files and len([f for f in self.files if f.name]) > 1:
            folder = Path(self.directory or Path(self.filepath).parent)
            paths = [folder / f.name for f in self.files if f.name]
        else:
            paths = [Path(self.filepath)]
        slots = list(range(len(obj.material_slots))) if obj is not None else []
        if not slots or self.slot >= len(slots) or obj.material_slots[self.slot].material is None:
            self.report({"ERROR"}, "This slot has no material")
            return {"CANCELLED"}
        if len(paths) == 1:
            _set_texture(convert.own_material(obj, self.slot), bpy.data.images.load(str(paths[0]), check_existing=True))
            return {"FINISHED"}
        free = [i for i in slots if obj.material_slots[i].material is not None]
        placed, left = 0, []
        for path in paths:
            stem = path.stem.lower()
            match = next((i for i in free if stem in obj.material_slots[i].material.name.lower()
                          or stem in Path(_slot_image_name(obj.material_slots[i].material)).stem.lower()), None)
            if match is None:
                left.append(path)
                continue
            free.remove(match)
            _set_texture(convert.own_material(obj, match), bpy.data.images.load(str(path), check_existing=True))
            placed += 1
        for path in left:
            later = [i for i in free if i >= self.slot]
            if not later:
                break
            free.remove(later[0])
            _set_texture(convert.own_material(obj, later[0]), bpy.data.images.load(str(path), check_existing=True))
            placed += 1
        skipped = len(paths) - placed
        self.report({"WARNING" if skipped else "INFO"},
                    f"{placed} textures replaced" + (f"; {skipped} had no slot left" if skipped else ""))
        return {"FINISHED"}


class BOZ_OT_texture_game(Operator):
    bl_idname = "boz.texture_game"
    bl_label = "Texture from the game"
    bl_description = "Use one of the game's textures here"
    bl_options = {"REGISTER", "UNDO"}
    bl_property = "texture"

    slot: IntProperty()
    texture: EnumProperty(items=_game_textures)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        from . import game
        obj = context.object
        path, _, value = self.texture.partition("#")
        built = game.texture_material(path, int(value, 16)) if value else None
        if built is None:
            self.report({"ERROR"}, "That texture could not be loaded")
            return {"CANCELLED"}
        if self.slot < len(obj.material_slots):
            obj.material_slots[self.slot].material = built
        else:
            obj.data.materials.append(built)
        game.ensure_colour(obj.data)
        return {"FINISHED"}


class BOZ_OT_choose_weapon(Operator):
    bl_idname = "boz.choose_weapon"
    bl_label = "Choose weapon"
    bl_description = "The weapon this wall buy sells (the project's weapons: Weapons tab)"
    bl_options = {"REGISTER", "UNDO"}
    bl_property = "weapon"

    weapon: EnumProperty(items=_weapons)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        from . import game
        obj = context.object
        obj[convert.FIELD_PREFIX + toolkit.WEAPON_FIELD] = self.weapon
        if not obj.get("boz_custom_model"):
            from . import weapons_tab
            placement = world.Placement(obj.boz.source, (0.0, 0.0, 0.0), group=obj.boz.group)
            override, own = weapons_tab.wall_display(context, self.weapon, map_scene().boz.base)
            data = game.entity_mesh(map_scene().boz.base, placement.hash, obj.boz.group,
                                    override, own)
            if data is not None and obj.type == "MESH":
                convert.show_mesh(obj, data)
                for child in obj.children:
                    if child.boz.role == "reference" and child.get("boz_kind") == "placed_model":
                        child.hide_set(True)   # the base level's own weapon model
        convert.refresh_chalk(obj, map_scene().boz.base)
        return {"FINISHED"}


def _effects(self, context):
    from . import effects_tab
    items = [(u.name, u.name, f"{u.level or 'every map'}") for u in effects_tab.used()
             if u.kind == "effect"]
    return items or [("", "No effects in the project (Effects tab: add one first)", "")]


class BOZ_OT_choose_effect(Operator):
    bl_idname = "boz.choose_effect"
    bl_label = "Choose effect"
    bl_description = "The effect this emitter plays (the project's effects: Effects tab)"
    bl_options = {"REGISTER", "UNDO"}
    bl_property = "effect"

    effect: EnumProperty(items=_effects)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not self.effect:
            return {"CANCELLED"}
        context.object[convert.FIELD_PREFIX + toolkit.EFFECT_FIELD] = self.effect
        return {"FINISHED"}


class BOZ_OT_chalk(Operator):
    bl_idname = "boz.chalk"
    bl_label = "Chalk"
    bl_description = "Automatic: the weapon's own chalk, or one drawn from its model. None: no chalk"
    bl_options = {"REGISTER", "UNDO"}

    mode: StringProperty()

    def execute(self, context):
        obj = context.object
        obj[convert.FIELD_PREFIX + world.CHALK_FIELD] = self.mode
        convert.refresh_chalk(obj, map_scene().boz.base)
        return {"FINISHED"}


class BOZ_OT_chalk_image(Operator):
    bl_idname = "boz.chalk_image"
    bl_label = "Chalk image"
    bl_description = ("Use your own chalk drawing (white on black, 128 x 64 like the game's, or any "
                      "power-of-two size); it is copied into the project")
    bl_options = {"REGISTER", "UNDO"}

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        import shutil
        root = project_root()
        if root is None:
            self.report({"ERROR"}, "Open this map from the SDK launcher first")
            return {"CANCELLED"}
        obj = context.object
        name = f"chalk/{convert.game_name(obj.name)}.png"
        target = root / "source" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.filepath, target)
        bpy.data.meshes.get(f"BOZ game chalk {name}") and bpy.data.meshes.remove(
            bpy.data.meshes[f"BOZ game chalk {name}"])
        obj[convert.FIELD_PREFIX + world.CHALK_FIELD] = name
        convert.refresh_chalk(obj, map_scene().boz.base)
        return {"FINISHED"}


class BOZ_OT_texture_remove(Operator):
    bl_idname = "boz.texture_remove"
    bl_label = "Remove texture"
    bl_description = "Take this texture off: the slot shows the default grid texture"
    bl_options = {"REGISTER", "UNDO"}

    slot: IntProperty()

    def execute(self, context):
        from . import shapes
        obj = context.object
        if self.slot < len(obj.material_slots):
            obj.material_slots[self.slot].material = shapes.default_material()
        return {"FINISHED"}


class BOZ_PT_textures(Panel):
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "material"
    bl_label = "Textures"
    bl_order = 0

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == "MESH"

    def draw(self, context):
        layout = self.layout
        obj = context.object
        editable = (obj.boz.role == "model" and not obj.boz.source) or obj.get("boz_custom_model")
        if not editable:
            layout.label(text="The game's own textures: Make editable to change them", icon="INFO")
            layout.operator(BOZ_OT_make_editable.bl_idname, icon="MESH_DATA")
        if not obj.material_slots:
            layout.operator(BOZ_OT_texture_game.bl_idname, text="Texture from the game",
                            icon="TEXTURE").slot = 0
            return
        for index, slot in enumerate(obj.material_slots):
            box = layout.box()
            image = convert.image_of(slot.material)
            row = box.row()
            if image is not None:
                row.template_icon(icon_value=image.preview_ensure().icon_id, scale=4.0)
            column = row.column()
            column.label(text=image.name if image else "(no texture)")
            if image is not None:
                column.label(text=f"{image.size[0]} x {image.size[1]}")
            buttons = column.row(align=True)
            buttons.enabled = bool(editable)
            buttons.operator(BOZ_OT_texture_file.bl_idname, text="Replace…",
                             icon="FILEBROWSER").slot = index
            buttons.operator(BOZ_OT_texture_game.bl_idname, text="From game…",
                             icon="TEXTURE").slot = index
            buttons.operator(BOZ_OT_texture_remove.bl_idname, text="", icon="X").slot = index
            shared = slot.material.users if slot.material is not None and \
                convert.SHARED_KEY in slot.material else 0
            if shared > 1:
                row = column.row(align=True)
                row.label(text=f"Shared by {shared} meshes", icon="LINKED")
                own = row.operator(BOZ_OT_material_own.bl_idname, text="Make own")
                own.slot = index


class BOZ_OT_material_own(Operator):
    bl_idname = "boz.material_own"
    bl_label = "Make own"
    bl_description = ("Meshes with the same texture share one material, so a change to it shows "
                      "on all of them: give this mesh a copy of its own to change by itself")
    bl_options = {"REGISTER", "UNDO"}

    slot: IntProperty()

    def execute(self, context):
        obj = context.object
        if obj is None or self.slot >= len(obj.material_slots):
            return {"CANCELLED"}
        convert.own_material(obj, self.slot)
        self.report({"INFO"}, "This mesh has its own material now")
        return {"FINISHED"}


class BOZ_OT_show_game_models(Operator):
    bl_idname = "boz.show_game_models"
    bl_label = "Show game models"
    bl_description = "Show the game's models for placed entities and game models (from the asset library)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        changed = convert.show_game_models(map_scene())
        self.report({"INFO"}, f"{changed} objects now show their game model")
        return {"FINISHED"}


class BOZ_OT_clear_log(Operator):
    bl_idname = "boz.clear_log"
    bl_label = "Clear log"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        tabs.log_text().clear()
        return {"FINISHED"}


class BOZ_OT_open_project_folder(Operator):
    bl_idname = "boz.open_project_folder"
    bl_label = "Open project folder"

    def execute(self, context):
        root = project_root()
        if root is None:
            return {"CANCELLED"}
        sdkhome.open_path(root)
        return {"FINISHED"}


class BOZ_OT_back_to_launcher(Operator):
    bl_idname = "boz.back_to_launcher"
    bl_label = "Save and close"
    bl_description = "Save the map and close the editor (the launcher stays open)"

    def execute(self, context):
        if bpy.data.filepath:
            bpy.ops.wm.save_mainfile()
        bpy.ops.wm.quit_blender()
        return {"FINISHED"}


class BOZ_OT_reset_base(Operator):
    bl_idname = "boz.reset_base"
    bl_label = "Put back as the level has it"
    bl_description = "Move this entity back to where the base level has it, with its own settings"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.boz.original

    def execute(self, context):
        convert.reset_base(context.object)
        return {"FINISHED"}


class BOZ_PT_problems(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Problems"
    bl_label = "Problems"

    def draw(self, context):
        layout = self.layout
        layout.operator(BOZ_OT_check.bl_idname, icon="CHECKMARK")
        scene = map_scene()
        problems = problems_of(scene)
        if not problems:
            layout.label(text="Nothing stops the build", icon="CHECKMARK")
        for title, key, icon in ((None, "boz_problems", "ERROR"),
                                 ("Warnings", "boz_warnings", "INFO"),
                                 ("Last build", "boz_build_warnings", "INFO")):
            entries = problems_of(scene, key)
            if title and entries:
                layout.label(text=title)
            for message, name in entries:
                row = layout.row()
                row.label(text=message, icon=icon)
                if name:
                    row.operator(BOZ_OT_select_problem.bl_idname, text="",
                                 icon="RESTRICT_SELECT_OFF").name = name


class BOZ_PT_project(Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "BOZ"
    bl_label = "Project"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        project = current_project()
        if project is None:
            layout.label(text="Not opened from the SDK launcher", icon="ERROR")
            return
        layout.label(text=project.mod.name, icon="FILE_FOLDER")
        layout.label(text=f"Level: {project.map_name or '-'}")
        layout.prop(map_scene().boz, "base")


CLASSES = [BOZ_ObjectSettings, BOZ_SceneSettings, BOZ_OT_build_and_run, BOZ_OT_build_settings,
           BOZ_OT_select_problem, BOZ_OT_check, BOZ_OT_make_editable, BOZ_OT_game_model,
           BOZ_OT_texture_file, BOZ_OT_texture_game, BOZ_OT_choose_weapon, BOZ_OT_choose_effect, BOZ_OT_chalk,
           BOZ_OT_chalk_image, BOZ_OT_material_own, BOZ_PT_textures,
           BOZ_OT_show_game_models,
           BOZ_OT_clear_log, BOZ_OT_open_project_folder,
           BOZ_OT_back_to_launcher, BOZ_OT_reset_base, BOZ_OT_texture_remove, BOZ_PT_problems, BOZ_PT_project]


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Object.boz = PointerProperty(type=BOZ_ObjectSettings)
    bpy.types.Scene.boz = PointerProperty(type=BOZ_SceneSettings)
    bpy.app.handlers.load_post.append(on_load)
    bpy.app.handlers.load_factory_startup_post.append(on_load)
    bpy.app.handlers.save_pre.append(before_save)
    bpy.app.handlers.save_post.append(on_save)
    bpy.app.handlers.depsgraph_update_post.append(on_depsgraph)
    if not bpy.app.background:
        bpy.app.timers.register(poll_game_log, first_interval=1.0, persistent=True)
        bpy.app.timers.register(tabs.refresh_windows, first_interval=0.5, persistent=True)


def unregister():
    for timer in (poll_game_log, tabs.refresh_windows):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    for handlers, function in ((bpy.app.handlers.load_post, on_load),
                               (bpy.app.handlers.load_factory_startup_post, on_load),
                               (bpy.app.handlers.save_pre, before_save),
                               (bpy.app.handlers.save_post, on_save),
                               (bpy.app.handlers.depsgraph_update_post, on_depsgraph)):
        if function in handlers:
            handlers.remove(function)
    del bpy.types.Scene.boz
    del bpy.types.Object.boz
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
