"""The Walkable view while painting: the tiles a stroke touches are rebuilt by themselves (with the
same builder as the whole map, from the geometry of the last Refresh). Floor the game does not
get (not connected to a spawn, a teleporter destination or painted floor) is tinted, so one can
see it and paint a way to it."""
from __future__ import annotations

import queue
import threading

import bpy

from ._bozkit import blender_scene, navbuild, navigation, navreach, world_compile
from . import convert, link

POLL = 0.03            # seconds between looks for finished tiles
SPAWN_REACH = navbuild.SPAWN_REACH   # metres from a spawn to the floor it stands on
UNREACHABLE = blender_scene.NAV_SLOTS.index("unreachable")

live = None            # the Live of the map's last Refresh (new maps), or None
last_error = ""


def to_blender(point):
    """Navmesh metres to the scene."""
    return blender_scene.to_blender(tuple(c * 100 for c in point))


def from_blender(location):
    """The scene to navmesh metres."""
    return tuple(c / 100 for c in blender_scene.from_blender(tuple(location)))


def spawns(scene, player: bool) -> list[tuple]:
    """(object, position in metres) of the player spawns, or of the zombie (dog, monkey) ones."""
    out = []
    for obj in scene.objects:
        if obj.boz.role != "prefab" or convert.is_helper(obj):
            continue
        piece, source = str(obj.get("boz_piece", "")), obj.boz.source
        is_player = source.startswith("spawn_player_") or piece == "player_spawn"
        # The compiler's own rule (world_compile.is_spawn): zombies, dogs and monkeys too.
        if is_player if player else world_compile.is_spawn(piece, source) and not is_player:
            out.append((obj, from_blender(convert.world_matrix(obj).translation)))
    return out


class Live:
    def __init__(self, builder):
        self.builder = builder
        self.tiles = {}            # (x, y) -> decoded tile
        for tile in getattr(builder, "all_tiles", None) or builder.mesh.tiles:
            decoded = navigation.decode_tile(tile.data)
            self.tiles[(decoded.x, decoded.y)] = decoded
        self.stale = False         # geometry changed since
        self.dirty: set = set()
        self.islands = None
        self.reachable: set | None = None
        self._busy = False
        self._results: queue.Queue = queue.Queue()

    # Rebuilding

    def mark(self, columns) -> None:
        """Painting changed these columns."""
        self.dirty |= self.builder.tiles_touching(columns)
        columns, rows = self._size()
        self.dirty = {(x, y) for x, y in self.dirty if 0 <= x < columns and 0 <= y < rows}

    def _size(self):
        mesh, settings = self.builder.mesh, self.builder.settings
        return (int((settings.bmax[0] - mesh.origin[0]) / mesh.tile_width) + 1,
                int((settings.bmax[2] - mesh.origin[2]) / mesh.tile_width) + 1)

    def _job(self, wanted, paint, starts):
        try:
            built = self.builder.tiles(wanted, paint)
            tiles = dict(self.tiles)
            for key in wanted:
                tiles.pop(key, None)
            tiles.update({key: navigation.decode_tile(data) for key, data in built.items()})
            return tiles, *reach(tiles, starts, self.builder.settings.agent_max_climb)
        except (ValueError, OSError) as exc:
            return str(exc)

    def _work(self, *job) -> None:
        self._results.put(self._job(*job))

    def _take(self, paint):
        wanted, self.dirty = self.dirty, set()
        return wanted, paint.part(self.builder.columns(wanted, paint)), starts_of(self.builder, paint)

    def update(self, paint) -> None:
        """Rebuild what painting touched, in the background."""
        if self._busy or not self.dirty:
            return
        self._busy = True
        threading.Thread(target=self._work, args=self._take(paint), daemon=True).start()

    def update_now(self, paint) -> None:
        """The same at once (tests, and when there is no event loop)."""
        if self.dirty:
            self._apply(self._job(*self._take(paint)))

    def _apply(self, result) -> None:
        global last_error
        if isinstance(result, str):
            if result != last_error:
                link.append_log(f"sdk   walkable: {result}")
            last_error = result
            return
        last_error = ""
        self.tiles, self.islands, self.reachable = result
        show(self)

    def poll(self, paint) -> None:
        try:
            result = self._results.get_nowait()
        except queue.Empty:
            return
        self._busy = False
        self._apply(result)
        if self.dirty:
            self.update(paint)


def starts_of(builder, paint) -> list[tuple]:
    """What the compiler kept floor around (navbuild.Builder.body): its seeds from the last
    Refresh and the paint as it is now. None when it kept everything."""
    seeds = list(getattr(builder, "seeds", None) or [])
    return seeds + navbuild.paint_seeds(paint) if seeds else []


def reach(tiles, starts, climb=None):
    """(islands, the ones a seed stands on) of decoded tiles, connected as the compiler sees it."""
    islands = navreach.Islands(list(tiles.values()), climb)
    found = {islands.at(p, navbuild.SPAWN_REACH, navbuild.SPAWN_REACH) for p in starts} - {None}
    return islands, found


def start(builder) -> None:
    """After a Refresh: *builder* is the new map's navbuild.Builder (None: an inherited map)."""
    global live, last_error
    last_error = ""
    live = None
    if builder is None:
        return
    live = Live(builder)
    from . import walk_tab
    live.islands, live.reachable = reach(live.tiles, starts_of(builder, walk_tab.painting()),
                                         builder.settings.agent_max_climb)
    show(live)
    if not bpy.app.background and not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=POLL)


def stop() -> None:
    global live
    live = None
    if bpy.app.timers.is_registered(_tick):
        bpy.app.timers.unregister(_tick)


def _tick():
    if live is None:
        return None
    from . import walk_tab
    try:
        live.poll(walk_tab.painting())
    except Exception as exc:  # noqa: BLE001 - a timer that raises is never called again
        print(f"BOZ Redux: walkable view: {type(exc).__name__}: {exc}")
    return POLL


def overlay():
    """The Walkable overlay object, or None."""
    from . import preview
    collection = bpy.data.collections.get(preview.COLLECTIONS["navmesh"])
    return next((obj for obj in collection.objects if obj.get("boz_kind") == "navmesh"), None) \
        if collection else None


def show(view: Live) -> None:
    """Draw the tiles in the Walkable overlay."""
    obj = overlay()
    if obj is None:
        return
    vertices, faces, materials, edges = [], [], [], []
    for (x, y), tile in view.tiles.items():
        slots = {}
        for index, poly in enumerate(tile.polys):
            island = view.islands.of(x, y, index) if view.islands else None
            cut_off = bool(view.reachable) and island not in view.reachable
            slots[id(poly)] = UNREACHABLE if cut_off else 1 if poly.flags & 0x2 else \
                2 if poly.flags & 0x4000 else 3 if poly.extra or poly.flags & ~0x1 else 0
        for poly, triangle in tile.triangles():
            if not poly.flags:
                continue
            at = len(vertices)
            vertices += [to_blender(corner) for corner in triangle]
            faces.append((at, at + 1, at + 2))
            materials.append(slots[id(poly)])
        for start_point, end_point, *_rest in tile.off_mesh:
            edges.append((len(vertices), len(vertices) + 1))
            vertices += [to_blender(start_point), to_blender(end_point)]
    data = obj.data
    data.clear_geometry()
    data.from_pydata(vertices, edges, faces)
    if faces:
        data.polygons.foreach_set("material_index", materials)
    data.update(calc_edges=True)


def geometry_changed() -> None:
    if live is not None:
        live.stale = True


def warnings(scene) -> list[tuple[str, str]]:
    """(message, object name): spawns off the floor, and zombie spawns cut off from the players."""
    if live is None or live.islands is None or live.stale:
        return []
    out, player_islands = [], set()
    for obj, position in spawns(scene, True):
        island = live.islands.at(position, SPAWN_REACH, SPAWN_REACH)
        if island is None:
            out.append((f"{obj.name} is not on walkable floor", obj.name))
        else:
            player_islands.add(island)
    if len(player_islands) > 1:
        out.append(("the player spawns are on floors that do not connect", ""))
    for obj, position in spawns(scene, False):
        island = live.islands.at(position, SPAWN_REACH, SPAWN_REACH)
        if island is None:
            out.append((f"{obj.name} is not on walkable floor", obj.name))
        elif player_islands and island not in player_islands:
            out.append((f"{obj.name}: zombies cannot walk from it to the players", obj.name))
    return out
