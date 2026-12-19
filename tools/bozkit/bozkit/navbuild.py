"""Rebuild a level's Detour navmesh from its collision with Recast.

The shipped navmeshes were built from the level's collision mesh (79% of their surfaces lie
within one cell height of it) with the 80-byte build settings stored in each ``CIsNavMesh``.
BOZ modified Detour: polygons are 40 bytes (u32 flags plus a u32 name hash) and off-mesh
connections 40 bytes (an extra float after the radius). The game tags polygons through those
fields: flag 0x2 with a door's name marks floor the door blocks, 0x4000 with a jump area's name
marks jump points, and other bits mark further area types. Off-mesh connections are the zombie
window crossings and climbs, named after their barricade or climb.

The rebuild runs Recast (the ``boz-navmesh`` helper in tools/navmesh) per tile on the tile grid
stored in the navmesh, converts the stock tiles to BOZ's layout, gives every new polygon the tags
of the shipped polygon under its centre, and keeps every off-mesh connection.
"""
from __future__ import annotations

import math
import os
import shutil
import struct
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import navcut, navigation, navpaint, navreach
from .schema import sdk_root

_STOCK_POLY = struct.Struct('<I6H6HHBB')
_STOCK_OFF_MESH = struct.Struct('<6ffHBBI')
_BOZ_POLY = navigation._POLY
_BOZ_OFF_MESH = navigation._OFF_MESH


def helper_path() -> Path:
    """The boz-navmesh executable: $BOZ_NAVMESH, next to this package (Blender add-on), or the
    SDK's tools/navmesh/build."""
    candidates = []
    if os.environ.get('BOZ_NAVMESH'):
        candidates.append(Path(os.environ['BOZ_NAVMESH']))
    here = Path(__file__).resolve().parent
    name = 'boz-navmesh.exe' if os.name == 'nt' else 'boz-navmesh'
    candidates += [here / name, sdk_root() / 'tools' / 'navmesh' / 'build' / name]
    for candidate in candidates:
        if candidate.is_file():
            if os.name != 'nt' and not os.access(candidate, os.X_OK):
                # Blender's add-on installer unpacks ZIPs without permission bits.
                candidate.chmod(candidate.stat().st_mode | 0o755)
            return candidate
    found = shutil.which('boz-navmesh')
    if found:
        return Path(found)
    raise FileNotFoundError('the navmesh builder (boz-navmesh) is missing from this SDK: update '
                            'or reinstall the SDK (a source checkout builds it in tools/navmesh, '
                            'see docs/map-internals.md, Navigation meshes)')


@dataclass
class Settings:
    """The build settings stored in the first 80 bytes of a CIsNavMesh."""

    cell_size: float
    cell_height: float
    agent_height: float
    agent_radius: float
    agent_max_climb: float
    agent_max_slope: float
    region_min_size: int
    region_merge_size: int
    edge_max_len: float
    edge_max_error: float
    verts_per_poly: int
    detail_sample_dist: float
    detail_sample_max_error: float
    tile_size: int
    bmin: tuple[float, float, float]
    bmax: tuple[float, float, float]

    @classmethod
    def from_raw(cls, raw: bytes) -> Settings:
        values = struct.unpack_from('<6f2i2fi2fi3f3f', raw)
        return cls(*values[:14], tuple(values[14:17]), tuple(values[17:20]))


def _tile_triangles(tile: navigation.TileData):
    for poly, triangle in tile.triangles():
        yield poly, triangle


SLOPED = math.cos(math.radians(12.0))   # steeper than this is a stair or ramp


def _sloped(a, b, c) -> bool:
    ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    return length > 0 and abs(ny) / length < SLOPED


class _SurfaceIndex:
    """Find the shipped polygon (flags, name hash) under a point, by XZ cell lookup."""

    def __init__(self, tiles: list[navigation.TileData], cell: float = 1.0):
        self.cell = cell
        self.cells: dict[tuple[int, int], list] = {}
        for tile in tiles:
            for poly, (a, b, c) in _tile_triangles(tile):
                xs, zs = (a[0], b[0], c[0]), (a[2], b[2], c[2])
                for gx in range(math.floor(min(xs) / cell), math.floor(max(xs) / cell) + 1):
                    for gz in range(math.floor(min(zs) / cell), math.floor(max(zs) / cell) + 1):
                        self.cells.setdefault((gx, gz), []).append((poly, a, b, c))

    def find(self, point, height_tolerance: float, sloped_tolerance: float | None = None):
        """The shipped polygon under *point* within *height_tolerance* vertically; under sloped
        shipped floor (stairs, ramps) within *sloped_tolerance* when given."""
        x, y, z = point
        best = None
        for poly, a, b, c in self.cells.get((math.floor(x / self.cell), math.floor(z / self.cell)), ()):
            d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / d
            l2 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / d
            l3 = 1 - l1 - l2
            if min(l1, l2, l3) < -1e-4:
                continue
            gap = abs(l1 * a[1] + l2 * b[1] + l3 * c[1] - y)
            allowed = height_tolerance
            if sloped_tolerance is not None and _sloped(a, b, c):
                allowed = max(allowed, sloped_tolerance)
            if gap <= allowed and (best is None or gap < best[0]):
                best = (gap, poly)
        return best[1] if best else None

    def floor(self, point, height_tolerance: float) -> float | None:
        """The height of the floor under *point* within *height_tolerance*, or None."""
        x, y, z = point
        best = None
        for _poly, a, b, c in self.cells.get((math.floor(x / self.cell), math.floor(z / self.cell)), ()):
            d = (b[2] - c[2]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[2] - c[2])
            if abs(d) < 1e-12:
                continue
            l1 = ((b[2] - c[2]) * (x - c[0]) + (c[0] - b[0]) * (z - c[2])) / d
            l2 = ((c[2] - a[2]) * (x - c[0]) + (a[0] - c[0]) * (z - c[2])) / d
            l3 = 1 - l1 - l2
            if min(l1, l2, l3) < -1e-4:
                continue
            height = l1 * a[1] + l2 * b[1] + l3 * c[1]
            if abs(height - y) <= height_tolerance and (best is None or abs(height - y) < abs(best - y)):
                best = height
        return best


BUILD_OPTIONS = int(os.environ.get('BOZ_NAVMESH_OPTIONS', '0'))  # see tools/navmesh


def _pack_geometry(vertices, triangles) -> bytes:
    return (struct.pack('<I', len(vertices)) + b''.join(struct.pack('<3f', *v) for v in vertices)
            + struct.pack('<I', len(triangles))
            + b''.join(struct.pack('<3i', *t) for t in triangles))


def _pack_blocking(blocking, count: int) -> bytes:
    flags = [1 if flag else 0 for flag in (blocking or [])][:count]
    return bytes(flags + [0] * (count - len(flags)))


def _request(settings: Settings, mesh: navigation.NavMesh, vertices, triangles, tiles, links,
             blocking=None, volumes=(), paint=None, geometry: bytes | None = None,
             packed_blocking: bytes | None = None) -> bytes:
    """The helper's request. *blocking* flags triangles that block but are never walkable on
    top (version 3); triangles past its end are ordinary. *volumes*: (XZ polygon, min y, max y)
    marked as areas 1, 2, ... (version 4). *paint*: (cell size, bump limit, [(column x, column z,
    height, kind, area id)]) (version 5). *geometry* and *packed_blocking*: already packed."""
    version = 5 if paint else 4 if volumes else 3 if blocking or packed_blocking else 2
    if geometry is None:
        geometry = _pack_geometry(vertices, triangles)
        count = len(triangles)
    else:
        count = struct.unpack_from('<I', geometry, 4 + 12 * struct.unpack_from('<I', geometry)[0])[0]
    out = bytearray(b'BOZN' + struct.pack('<II', version, BUILD_OPTIONS))
    out += struct.pack('<6f2i2fi2ff', settings.cell_size, settings.cell_height,
                       settings.agent_height, settings.agent_radius, settings.agent_max_climb,
                       settings.agent_max_slope, settings.region_min_size,
                       settings.region_merge_size, settings.edge_max_len,
                       settings.edge_max_error, settings.verts_per_poly,
                       settings.detail_sample_dist, settings.detail_sample_max_error,
                       mesh.tile_width)
    out += struct.pack('<3f3f3f', *mesh.origin, *settings.bmin, *settings.bmax)
    out += geometry
    if version >= 3:
        out += packed_blocking if packed_blocking is not None else _pack_blocking(blocking, count)
    if version >= 4:
        out += struct.pack('<I', len(volumes))
        for number, (polygon, low, high) in enumerate(volumes, 1):
            out += struct.pack('<HI' if version >= 5 else '<BI', number, len(polygon))
            out += b''.join(struct.pack('<2f', x, z) for x, z in polygon)
            out += struct.pack('<2f', low, high)
    if version >= 5:
        size, bump, cells = paint
        out += struct.pack('<2fI', size, bump, len(cells))
        pack = struct.Struct('<iifBH').pack
        out += b''.join(pack(*cell) for cell in cells)
    out += struct.pack('<I', len(tiles)) + b''.join(struct.pack('<2i', *t) for t in tiles)
    out += struct.pack('<I', len(links))
    for start, end, radius, bidirectional, user in links:
        out += struct.pack('<3f3ffBI', *start, *end, radius, int(bidirectional), user)
    return bytes(out)


def _read_reply(data: bytes) -> list[tuple[int, int, bytes]]:
    if not data.startswith(b'BOZT'):
        raise ValueError('boz-navmesh wrote no tiles')
    count = struct.unpack_from('<I', data, 4)[0]
    p, tiles = 8, []
    for _ in range(count):
        x, y, size = struct.unpack_from('<iiI', data, p)
        p += 12
        tiles.append((x, y, data[p:p + size]))
        p += size
    return tiles


def _run(request: bytes, helper: Path | None = None) -> list[tuple[int, int, bytes]]:
    """Run the helper on a request."""
    with tempfile.TemporaryDirectory(prefix='boz-navmesh-') as directory:
        request_path = Path(directory) / 'request.bin'
        reply_path = Path(directory) / 'tiles.bin'
        request_path.write_bytes(request)
        done = subprocess.run([str(helper or helper_path()), str(request_path), str(reply_path)],
                              capture_output=True, text=True, encoding='utf-8', errors='replace',
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if done.returncode:
            version = struct.unpack_from('<I', request, 4)[0]
            if version >= 5 and 'cannot read request' in done.stderr:
                raise OutdatedHelper('the navmesh builder (boz-navmesh) is too old for walkable '
                                     'paint: update the SDK (a source checkout builds it in '
                                     'tools/navmesh)')
            raise ValueError(f'boz-navmesh failed: {done.stderr.strip() or done.returncode}')
        return _read_reply(reply_path.read_bytes())


def _align(value: int) -> int:
    return (value + 3) & ~3


def _door_tag(flags: int, tags) -> tuple[int, int]:
    """(flags, name hash) of a freshly built polygon: volumes and named areas come back as
    1 | id << 8, or 0x8000 | id with version 5 requests. *tags*: the name hash of each id, or
    (name hash, polygon flags) for a volume flagged otherwise than a door's (1 | DOOR_FLAG)."""
    number = flags & 0x7fff if flags & 0x8000 else flags >> 8
    if number and number <= len(tags):
        tag = tags[number - 1]
        return (tag[1], tag[0]) if isinstance(tag, tuple) else (1 | DOOR_FLAG, tag)
    return 1, 0


def _volume_tag(door) -> int | tuple:
    """A door volume's tag for _door_tag: (name hash, flags) when it carries its own flags."""
    return (door[0], door[4]) if len(door) > 4 else door[0]


def to_boz_tile(stock: bytes, tag, link_extras, link_flags=None) -> bytes:
    """Re-pack a stock Detour tile into BOZ's layout.

    *tag(poly_index, centre)* returns (flags, name hash) for a ground polygon; *link_extras*
    maps an off-mesh userId to the BOZ float stored after the radius; *link_flags* maps it to
    its polygon's flags (the helper gives every link 1, walking: a window crossing is 128).
    """
    header = bytearray(stock[:navigation._TILE_HEADER.size])
    fields = navigation._TILE_HEADER.unpack_from(stock)
    poly_count, vert_count, max_links = fields[6], fields[7], fields[8]
    detail_count, detail_verts, detail_tris = fields[9], fields[10], fields[11]
    bv_count, off_mesh_count = fields[12], fields[13]
    p = len(header)
    verts_size = _align(vert_count * 12)
    vertices = [struct.unpack_from('<3f', stock, p + i * 12) for i in range(vert_count)]
    out = bytearray(header) + stock[p:p + verts_size]
    p += verts_size
    polys = [_STOCK_POLY.unpack_from(stock, p + i * 32) for i in range(poly_count)]
    p += _align(poly_count * 32)
    rest_size = (_align(max_links * 12) + _align(detail_count * 12) + _align(detail_verts * 12)
                 + _align(detail_tris * 4) + _align(bv_count * 16))
    links_at = p + rest_size
    link_users = {}   # off-mesh polygon index -> its link's userId
    for index in range(off_mesh_count):
        values = _STOCK_OFF_MESH.unpack_from(stock, links_at + index * 36)
        link_users[values[7]] = values[10]
    for index, (first_link, *rest) in enumerate(polys):
        verts, neis = rest[:6], rest[6:12]
        flags, count, area_type = rest[12:15]
        extra = 0
        if area_type >> 6 == 0 and count:
            centre = tuple(sum(vertices[v][axis] for v in verts[:count]) / count for axis in range(3))
            try:
                flags, extra = tag(index, centre, flags)
            except TypeError:
                flags, extra = tag(index, centre)
        elif index in link_users and link_flags:
            flags = link_flags.get(link_users[index], flags)
        out += _BOZ_POLY.pack(first_link, *verts, *neis, flags, extra, count, area_type)
    out += stock[p:p + rest_size]
    p += rest_size
    for index in range(off_mesh_count):
        values = _STOCK_OFF_MESH.unpack_from(stock, p + index * 36)
        pos, radius, poly, flags, side, user = values[:6], values[6], values[7], values[8], values[9], values[10]
        out += _BOZ_OFF_MESH.pack(*pos, radius, link_extras.get(user, 0.9), poly, flags, side, user)
    return bytes(out)


@dataclass
class RebuildReport:
    tiles: int          # tiles rebuilt
    polys: int          # polygons in rebuilt tiles
    tagged: int         # rebuilt polygons that took a shipped tag
    links: int          # off-mesh links in the level
    links_placed: int   # links inside rebuilt tiles
    reachable: int = 0  # tiles kept as shipped because a rebuild would drop their links


def _key(point):
    return tuple(round(value, 3) for value in point)


POLY_STRIDE = 40


def _inside(point, boxes, margin=0.0) -> bool:
    return any(box[0] - margin <= point[0] <= box[2] + margin and
               box[1] - margin <= point[2] <= box[3] + margin for box in boxes)


def _facing_up(vertices, triangles) -> list:
    """Each triangle wound so Recast sees its face pointing up. The game's collision is mostly
    wound the opposite way to Recast's, but not all of it (some of Kino's stairs are the other way
    round): flipping every triangle turned those floors upside down and Recast dropped them.
    Walls are unaffected; floor this adds on top of a ceiling is filtered out of rebuilt tiles
    with the rest of the floor the shipped navmesh does not have."""
    out = []
    for a, b, c in triangles:
        pa, pb, pc = vertices[a], vertices[b], vertices[c]
        up = (pb[2] - pa[2]) * (pc[0] - pa[0]) - (pb[0] - pa[0]) * (pc[2] - pa[2])
        out.append((a, b, c) if up > 0 else (a, c, b))
    return out


def rebuild(body: bytes, vertices_m, triangles, *, dirty=None, helper: Path | None = None,
            blocking=None, doors=()) -> tuple[bytes, RebuildReport]:
    """Rebuild the tiles of a CIsNavMesh that edits touched.

    *vertices_m*/*triangles* are the level's navmesh input (collision, metres, the game's Y-up
    axes; any winding: each triangle is turned to face up for Recast). *dirty* lists XZ boxes (min x, min z,
    max x, max z in metres) around changed geometry, old and new positions; ``None`` rebuilds
    every tile (used to validate the pipeline against shipped data).

    Untouched tiles stay byte-identical. In a rebuilt tile a polygon is kept where the shipped
    navmesh had walkable floor (so exclusions the designers painted survive) or inside a dirty
    box (where edits can create floor); other polygons get flags 0, which the game's query
    filter skips. Polygons take the flags and name hash of the shipped polygon under them. A tile
    whose rebuild would drop one of its off-mesh links (window crossings, climbs) keeps its
    shipped data.
    """
    triangles = _facing_up(vertices_m, triangles)
    mesh = navigation.decode(body)
    settings = Settings.from_raw(mesh.config.raw)
    old_by_xy = {}
    for tile in mesh.tiles:
        decoded = navigation.decode_tile(tile.data)
        old_by_xy[(decoded.x, decoded.y)] = (tile, decoded)
    old_tiles = [decoded for _, decoded in old_by_xy.values()]
    surfaces = _SurfaceIndex(old_tiles)
    links, link_extras, link_flags = [], {}, {}
    for tile in old_tiles:
        for start, end, radius, extra_float, poly, flags, side, user in tile.off_mesh:
            links.append((start, end, radius, bool(flags & 1), user))
            link_extras[user] = extra_float
            if poly < len(tile.polys):
                link_flags[user] = tile.polys[poly].flags
    columns = math.ceil((settings.bmax[0] - mesh.origin[0]) / mesh.tile_width)
    rows = math.ceil((settings.bmax[2] - mesh.origin[2]) / mesh.tile_width)
    margin = settings.agent_radius + settings.cell_size * 4
    if dirty is None:
        grid = [(x, y) for y in range(rows) for x in range(columns)]
    else:
        grid = []
        for y in range(rows):
            for x in range(columns):
                x0 = mesh.origin[0] + x * mesh.tile_width
                z0 = mesh.origin[2] + y * mesh.tile_width
                if any(box[0] - margin <= x0 + mesh.tile_width and box[2] + margin >= x0 and
                       box[1] - margin <= z0 + mesh.tile_width and box[3] + margin >= z0
                       for box in dirty):
                    grid.append((x, y))
    if not grid:
        return body, RebuildReport(len(mesh.tiles), 0, 0, len(links), len(links))
    vertices_m, triangles = list(vertices_m), list(triangles)
    # Shipped floor outside the edits is extra walkable input: some shipped floor has no geometry
    # under it (the original tool had more input than the current collision), and keeping it
    # keeps rebuilt tiles faithful away from the edit and anchors window crossings and climbs.
    wanted = {(x + dx, y + dy) for x, y in grid for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    for (x, y), (_, decoded) in old_by_xy.items():
        if (x, y) not in wanted:
            continue
        for poly, (a, b, c) in decoded.triangles():
            centre = tuple((a[i] + b[i] + c[i]) / 3 for i in range(3))
            if not poly.flags or _inside(centre, dirty or [], margin):
                continue
            # Shipped floor is already eroded by the agent radius; inflate it so Recast's erosion
            # brings it back to its shipped extent instead of shrinking it twice.
            grown = []
            for corner in (a, b, c):
                dx, dz = corner[0] - centre[0], corner[2] - centre[2]
                length = math.hypot(dx, dz) or 1.0
                grow = (settings.agent_radius + settings.cell_size) * 2.0
                grown.append((corner[0] + dx / length * grow, corner[1], corner[2] + dz / length * grow))
            a, b, c = grown
            base = len(vertices_m)
            vertices_m += [a, b, c]
            up = (b[2] - a[2]) * (c[0] - a[0]) - (b[0] - a[0]) * (c[2] - a[2])
            triangles.append((base, base + 1, base + 2) if up > 0 else (base, base + 2, base + 1))
    doors = list(doors)[:62]
    request = _request(settings, mesh, vertices_m, triangles, grid, links, blocking,
                       [(door[1], door[2] - 0.5, door[3]) for door in doors])
    built = {(x, y): data for x, y, data in _run(request, helper)}
    tolerance = settings.agent_max_climb
    # The designers' stairs are a ramp under the steps (Kino's are up to 0.8 m below the step
    # tops): a rebuilt polygon on the steps still stands on that shipped floor.
    sloped_tolerance = settings.agent_height * 2 / 3
    boxes = dirty or []
    report = RebuildReport(0, 0, 0, len(links), 0)

    def tag(index, centre, flags=1):
        if flags >> 8 and flags >> 8 <= len(doors):   # an added door's volume (see build)
            return _door_tag(flags, [_volume_tag(door) for door in doors])
        old = surfaces.find(centre, tolerance, sloped_tolerance)
        if old is None:
            return (1, 0) if _inside(centre, boxes, settings.agent_radius) else (0, 0)
        if old.flags != 1 or old.extra:
            report.tagged += 1
        return old.flags, old.extra

    tile_bits = max(1, math.ceil(math.log2(mesh.max_tiles)))
    poly_bits = max(1, math.ceil(math.log2(mesh.max_polygons)))
    tiles = {xy: tile for xy, (tile, _) in old_by_xy.items()}
    used = {(tile.reference >> poly_bits) & ((1 << tile_bits) - 1) for tile in mesh.tiles}
    kept_for_links = 0
    for xy in grid:
        old = old_by_xy.get(xy)
        stock = built.get(xy)
        data = to_boz_tile(stock, tag, link_extras, link_flags) if stock is not None else None
        decoded = navigation.decode_tile(data) if data is not None else None
        old_links = old[1].off_mesh_count if old else 0
        if old_links and (decoded is None or decoded.off_mesh_count < old_links):
            kept_for_links += 1
            continue
        if decoded is not None and len(decoded.polys) > mesh.max_polygons:
            raise ValueError(f'tile {xy} has more polygons than the level allows')
        if decoded is None or not any(poly.flags for poly in decoded.polys):
            tiles.pop(xy, None)
            continue
        if old is not None:
            reference = old[0].reference
        else:
            free = next(index for index in range(mesh.max_tiles) if index not in used)
            used.add(free)
            reference = (1 << (tile_bits + poly_bits)) | (free << poly_bits)
        tiles[xy] = navigation.NavTile(reference, data)
        report.polys += len(decoded.polys)
        report.links_placed += decoded.off_mesh_count
    if len(tiles) > mesh.max_tiles:
        raise ValueError(f'navmesh needs {len(tiles)} tiles; the level allows {mesh.max_tiles}')
    order = {tile.reference: index for index, tile in enumerate(mesh.tiles)}
    mesh.tiles = sorted(tiles.values(), key=lambda tile: order.get(tile.reference, len(order)
                                                                    + tile.reference))
    report.tiles = len(grid) - kept_for_links
    report.reachable = kept_for_links
    return navigation.encode(mesh), report


class OutdatedHelper(ValueError):
    pass


class Builder:
    """Builds a new map's navmesh, whole or tile by tile (the editor's live view). Input as for
    :func:`build`; the geometry is packed once. *doors*, *links* and the paint's named areas are
    numbered the same for any tile, so a tile built alone equals the one in the whole navmesh."""

    def __init__(self, body: bytes, vertices_m, triangles, *, helper: Path | None = None,
                 blocking=None, doors=(), links=()):
        if not vertices_m:
            raise ValueError('a navmesh needs walkable geometry')
        self.helper = helper
        self.mesh = navigation.decode(body)
        self.settings = settings = Settings.from_raw(self.mesh.config.raw)
        xs = [v[0] for v in vertices_m]
        zs = [v[2] for v in vertices_m]
        self._bounds = (min(xs), min(zs), max(xs), max(zs))
        ys = [v[1] for v in vertices_m]
        self._grow((min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs)))
        self.doors = list(doors)
        # Recast puts floor up to a cell above the geometry and Detour drops a link whose end lies
        # below the tile's floor: links start half a cell up (Detour still finds the floor under).
        lift = settings.cell_height / 2
        self.link_flags = {link[4]: link[5] for link in links if len(link) > 5}
        self.links = [((start[0], start[1] + lift, start[2]), (end[0], end[1] + lift, end[2]),
                       radius, both, user) for start, end, radius, both, user, *_flags in links]
        self._volumes = [(door[1], door[2] - 0.5, door[3]) for door in self.doors]
        self._geometry = _pack_geometry(vertices_m, _facing_up(vertices_m, triangles))
        self._blocking = _pack_blocking(blocking, len(triangles)) if blocking else None

    def _grow(self, low, high) -> None:
        """Widen the template's navmesh box to hold the geometry (the game reads only the tiles,
        CIsNavMesh::Serialise). Whole tiles are added, so the template's tiles keep their place."""
        mesh, settings = self.mesh, self.settings
        width, margin = mesh.tile_width, 1.0
        extra = [max(0, math.ceil((settings.bmin[a] - (low[a] - margin)) / width)) for a in (0, 2)]
        origin = (mesh.origin[0] - extra[0] * width, mesh.origin[1], mesh.origin[2] - extra[1] * width)
        bmin = (min(settings.bmin[0], origin[0]), min(settings.bmin[1], low[1] - margin),
                min(settings.bmin[2], origin[2]))
        bmax = (max(settings.bmax[0], high[0] + margin),
                max(settings.bmax[1], high[1] + settings.agent_height + margin),
                max(settings.bmax[2], high[2] + margin))
        if (origin, bmin, bmax) == (mesh.origin, settings.bmin, settings.bmax):
            return
        mesh.origin, settings.bmin, settings.bmax = origin, bmin, bmax
        raw = bytearray(mesh.config.raw)
        struct.pack_into('<3f3f', raw, 56, *bmin, *bmax)
        mesh.config.raw = bytes(raw)

    def grid(self, paint=None) -> list[tuple[int, int]]:
        """Every tile the geometry or smooth floor may reach."""
        mesh, settings, box = self.mesh, self.settings, self._bounds
        painted = paint.bounds() if paint else None
        if painted:
            # Paint past the geometry's box (grown in _grow) has nothing to stand on: left out.
            box = (max(settings.bmin[0], min(box[0], painted[0])),
                   max(settings.bmin[2], min(box[1], painted[2])),
                   min(settings.bmax[0], max(box[2], painted[3])),
                   min(settings.bmax[2], max(box[3], painted[5])))
        columns = math.ceil((settings.bmax[0] - mesh.origin[0]) / mesh.tile_width)
        rows = math.ceil((settings.bmax[2] - mesh.origin[2]) / mesh.tile_width)
        first_x = max(0, math.floor((box[0] - mesh.origin[0]) / mesh.tile_width) - 1)
        last_x = min(columns - 1, math.floor((box[2] - mesh.origin[0]) / mesh.tile_width) + 1)
        first_y = max(0, math.floor((box[1] - mesh.origin[2]) / mesh.tile_width) - 1)
        last_y = min(rows - 1, math.floor((box[3] - mesh.origin[2]) / mesh.tile_width) + 1)
        return [(x, y) for y in range(first_y, last_y + 1) for x in range(first_x, last_x + 1)]

    @property
    def border(self) -> float:
        """How far around a tile what it holds reaches (metres)."""
        settings = self.settings
        return (math.ceil(settings.agent_radius / settings.cell_size) + 4) * settings.cell_size

    def tiles_touching(self, columns) -> set[tuple[int, int]]:
        """The tiles that painting these columns can change."""

        mesh, border, out = self.mesh, self.border, set()
        for key in columns:
            x, z = navpaint.centre(key)
            for dx in (-border, border):
                for dz in (-border, border):
                    out.add((math.floor((x + dx - mesh.origin[0]) / mesh.tile_width),
                             math.floor((z + dz - mesh.origin[2]) / mesh.tile_width)))
        return out

    def columns(self, tiles, paint) -> set[tuple[int, int]]:
        """The painted columns that building these tiles needs."""

        mesh, border, out = self.mesh, self.border, set()
        for tx, ty in tiles:
            x, z = mesh.origin[0] + tx * mesh.tile_width, mesh.origin[2] + ty * mesh.tile_width
            low = navpaint.column(x - border, z - border)
            high = navpaint.column(x + mesh.tile_width + border, z + mesh.tile_width + border)
            if (high[0] - low[0] + 1) * (high[1] - low[1] + 1) < len(paint.cells):
                out.update((i, j) for i in range(low[0], high[0] + 1)
                           for j in range(low[1], high[1] + 1) if (i, j) in paint.cells)
            else:
                out.update(key for key in paint.cells if low[0] <= key[0] <= high[0] and
                           low[1] <= key[1] <= high[1])
        return out

    def _areas(self, paint) -> list[str]:
        return paint.used_areas() if paint else []

    def request(self, tiles, paint=None) -> bytes:

        areas = self._areas(paint)
        number = {name: len(self.doors) + i for i, name in enumerate(areas, 1)}
        cells = []
        if paint:
            cells = [(*key, height, kind, number.get(area, 0))
                     for key, height, kind, area in paint.part(self.columns(tiles, paint)).entries()]
        packed = None
        if cells or len(self._volumes) > 62:
            packed = (navpaint.CELL, paint.bump if paint else navpaint.BUMP, cells)
        return _request(self.settings, self.mesh, None, None, tiles, self.links, None,
                        self._volumes, packed, self._geometry, self._blocking)

    def tiles(self, tiles, paint=None) -> dict[tuple[int, int], bytes]:
        """The tiles with walkable floor among *tiles*, in the game's layout."""
        from .hashing import iw_hash

        tags = [_volume_tag(door) for door in self.doors] + [iw_hash(name) for name in self._areas(paint)]
        built = _run(self.request(sorted(tiles, key=lambda t: (t[1], t[0])), paint), self.helper)
        out = {}
        for x, y, stock in built:
            data = to_boz_tile(stock, lambda index, centre, flags=1: _door_tag(flags, tags), {},
                               self.link_flags)
            decoded = navigation.decode_tile(data)
            if not decoded.polys:
                continue
            if len(decoded.polys) > self.mesh.max_polygons:
                raise ValueError(f'tile {(x, y)} has more polygons than the level allows')
            out[(x, y)] = data
        return out

    def body(self, paint=None, seeds=None) -> bytes:
        """The whole navmesh. *seeds*: points (metres) where players or zombies start or arrive
        (spawns, teleporter destinations): only floor connected to them, or painted walkable, is
        kept (roofs, wall tops and scenery nobody can get to are left out). None, or no seed on
        any floor: all of it. Afterwards ``all_tiles`` holds every tile, cut or not (the
        editor's Walkable view tints the floor that was left out), and ``seeds`` the given seeds."""
        mesh = self.mesh
        everything = self.tiles(self.grid(paint), paint)
        built = everything
        self.seeds = list(seeds or [])
        if self.seeds and built:
            built = reachable(built, self.seeds + paint_seeds(paint),
                              self.settings.agent_max_climb) or built
        if not built:
            raise ValueError('Recast found no walkable floor in the geometry')
        if len(built) > mesh.max_tiles:
            raise ValueError(f'the navmesh needs more than {mesh.max_tiles} tiles')
        self.all_tiles = self._numbered(everything)
        mesh.tiles = self._numbered(built)
        return navigation.encode(mesh)

    def _numbered(self, built: dict) -> list:
        mesh = self.mesh
        tile_bits = max(1, math.ceil(math.log2(mesh.max_tiles)))
        poly_bits = max(1, math.ceil(math.log2(mesh.max_polygons)))
        return [navigation.NavTile((1 << (tile_bits + poly_bits)) | (index << poly_bits), built[key])
                for index, key in enumerate(sorted(built, key=lambda t: (t[1], t[0])))]


SPAWN_REACH = 1.0    # metres from a spawn to the floor it stands on (as the editor's Walkable view)
SEED_STEP = 10       # paint cells between the seeds painted floor gives (1 m)


def paint_seeds(paint) -> list[tuple]:
    """Points (metres) on painted floor (Walkable, Smooth floor, named areas): the modder wants
    it, so it is kept even when no spawn connects to it. One point per 1 m square and floor."""
    out, seen = [], set()
    for key, height, kind, area in (paint.entries() if paint else ()):
        if kind not in (navpaint.WALKABLE, navpaint.FLOOR) and not area:
            continue
        square = (key[0] // SEED_STEP, key[1] // SEED_STEP, round(height))
        if square not in seen:
            seen.add(square)
            x, z = navpaint.centre(key)
            out.append((x, height, z))
    return out


def keep_polygons(data: bytes, keep) -> bytes:
    """*data* (a BOZ tile) with only the ground polygons in *keep* (indices) and every off-mesh
    connection: edges to dropped polygons become walls, detail surfaces and the BV tree follow."""
    tile = navigation.decode_tile(data)
    kept = sorted(i for i in keep if tile.polys[i].kind == 0)
    remap = {old: new for new, old in enumerate(kept)}
    polys, meshes, detail_vertices, detail_triangles = [], [], [], []
    for old in kept:
        poly = tile.polys[old]
        neighbours = [n if (not n or n & 0x8000) else (remap[n - 1] + 1 if n - 1 in remap else 0)
                      for n in poly.neighbours]
        polys.append(navigation.NavPoly(list(poly.vertices), neighbours, poly.flags, poly.area,
                                        poly.kind, poly.extra))
        base, tri_base, count, tri_count = tile.detail_meshes[old]
        meshes.append((len(detail_vertices), len(detail_triangles), count, tri_count))
        detail_vertices += tile.detail_vertices[base:base + count]
        detail_triangles += tile.detail_triangles[tri_base:tri_base + tri_count]
    ground = len(polys)
    for poly in tile.polys:
        if poly.kind != 0:
            polys.append(poly)
            if len(tile.detail_meshes) == len(tile.polys):
                meshes.append((0, 0, 0, 0))
    off_mesh = [(start, end, radius, extra, ground + k, flags, side, user)
                for k, (start, end, radius, extra, _poly, flags, side, user) in enumerate(tile.off_mesh)]
    edges = sum(len(poly.vertices) for poly in polys[:ground])
    portals = sum(1 for poly in polys[:ground] for n in poly.neighbours if n & 0x8000)
    out = navigation.TileData(
        tile.x, tile.y, tile.layer, tile.walkable_height, tile.walkable_radius, tile.walkable_climb,
        tile.bmin, tile.bmax, tile.vertices, polys, meshes, detail_vertices, detail_triangles, 0,
        len(off_mesh), max(edges + portals * 2 + len(off_mesh) * 4, 1), off_mesh)
    _old_nodes, quant = navigation.decode_bv_nodes(data)
    nodes = navcut.bv_tree(out, quant) if tile.bv_node_count and ground else []
    if nodes:
        nodes += [((0, 0, 0), (0, 0, 0), 0)] * (ground * 2 - len(nodes))
    return navigation.encode_tile(out, struct.unpack_from('<I', data, 20)[0], nodes, quant)


def reachable(built: dict, seeds, climb: float) -> dict | None:
    """The tiles of *built* ({key: data}) cut down to the floor connected to *seeds* (points in
    metres: spawns), or None when no seed stands on floor."""
    decoded = {key: navigation.decode_tile(data) for key, data in built.items()}
    islands = navreach.Islands(list(decoded.values()), climb)
    wanted = {islands.at(point, SPAWN_REACH, SPAWN_REACH) for point in seeds} - {None}
    if not wanted:
        return None
    out = {}
    for key, tile in decoded.items():
        ground = [i for i, poly in enumerate(tile.polys) if poly.kind == 0]
        keep = [i for i in ground if islands.of(tile.x, tile.y, i) in wanted]
        if not keep and not tile.off_mesh:
            continue
        out[key] = built[key] if len(keep) == len(ground) else keep_polygons(built[key], keep)
    return out


def build(body: bytes, vertices_m, triangles, *, helper: Path | None = None,
          blocking=None, doors=(), links=(), paint=None) -> bytes:
    """A new navmesh for new geometry, on *body*'s settings and tile grid (a shipped navmesh as
    template). Every tile the geometry touches is built; all floor is plain walkable (flags 1, no
    name). Input as for :func:`rebuild`; *blocking* flags obstacle triangles that are never
    walkable on top. *doors*: (name hash, XZ polygon, min y, max y[, polygon flags]): floor under each is cut out
    as its own polygons, tagged as the game tags doors (flags | 2, the door's name), so it opens
    only when the door is bought. *links*: off-mesh links (start, end in metres, radius,
    bidirectional, user[, polygon flags]), as shipped levels have for window crossings (user:
    the barricade's name; flags 128, which makes zombies stop and tear the boards down; default
    1, a plain walk). *paint*: a navpaint.Paint over what Recast finds."""
    return Builder(body, vertices_m, triangles, helper=helper, blocking=blocking, doors=doors,
                   links=links).body(paint)


def open_border_edges(body: bytes, tags) -> bytes:
    """*body* with the tile-border edges of polygons tagged one of *tags* opened where nothing is
    across the border: Detour marks every edge on a tile's border as a link to the next tile
    (0x8000 | side) even when no floor is there, and the game's ledge drop only takes edges whose
    neighbour is 0 (the floor's real edge). A ledge on a tile border would never drop."""
    tags = set(tags)
    mesh = navigation.decode(body)
    decoded = [navigation.decode_tile(tile.data) for tile in mesh.tiles]
    by_xy = {(tile.x, tile.y): tile for tile in decoded}

    def border_edges(tile, side):
        for poly in tile.polys:
            if poly.kind != 0:
                continue
            for k, nei in enumerate(poly.neighbours[:len(poly.vertices)]):
                if nei & navreach.BORDER and nei & 0xf == side:
                    yield (tile.vertices[poly.vertices[k]],
                           tile.vertices[poly.vertices[(k + 1) % len(poly.vertices)]])

    changed = set()
    for index, tile in enumerate(decoded):
        for poly in tile.polys:
            if poly.kind != 0 or poly.extra not in tags:
                continue
            for k, nei in enumerate(poly.neighbours[:len(poly.vertices)]):
                if not nei & navreach.BORDER:
                    continue
                side = nei & 0xf
                dx, dy = navreach.SIDES.get(side, (0, 0))
                other = by_xy.get((tile.x + dx, tile.y + dy))
                a = tile.vertices[poly.vertices[k]]
                b = tile.vertices[poly.vertices[(k + 1) % len(poly.vertices)]]
                axis = 2 if side in (0, 4) else 0
                a0, a1 = sorted((a, b), key=lambda point: point[axis])
                across = False
                for c, d in (border_edges(other, (side + 4) % 8) if other else ()):
                    b0, b1 = sorted((c, d), key=lambda point: point[axis])
                    lo, hi = max(a0[axis], b0[axis]), min(a1[axis], b1[axis])
                    if hi - lo > 0.01 and navreach.Islands._gap(a0, a1, b0, b1, axis, lo, hi) \
                            <= other.walkable_climb * 2:
                        across = True
                        break
                if not across:
                    poly.neighbours[k] = 0
                    changed.add(index)
    if not changed:
        return body
    for index in changed:
        data = mesh.tiles[index].data
        nodes, quant = navigation.decode_bv_nodes(data)
        mesh.tiles[index] = navigation.NavTile(mesh.tiles[index].reference, navigation.encode_tile(
            decoded[index], struct.unpack_from('<I', data, 20)[0], nodes, quant))
    return navigation.encode(mesh)


def coverage(a_tiles, b_tiles, tolerance: float = 0.3) -> float:
    """Fraction of walkable area of *a* (by triangle centres) that *b* also covers."""
    index = _SurfaceIndex(b_tiles)
    total = covered = 0.0
    for tile in a_tiles:
        for _, (p, q, r) in _tile_triangles(tile):
            area = abs((q[0] - p[0]) * (r[2] - p[2]) - (q[2] - p[2]) * (r[0] - p[0])) / 2
            centre = tuple((p[i] + q[i] + r[i]) / 3 for i in range(3))
            total += area
            if index.find(centre, tolerance) is not None:
                covered += area
    return covered / total if total else 1.0


DOOR_FLAG = 2   # navmesh polygons under a door: the game shuts them until the door is bought


def _in_polygon(point, polygon) -> bool:
    """Whether an XZ point is inside a convex XZ polygon (either winding)."""
    sign = 0
    for (ax, az), (bx, bz) in zip(polygon, polygon[1:] + polygon[:1]):
        cross = (bx - ax) * (point[1] - az) - (bz - az) * (point[0] - ax)
        if abs(cross) < 1e-9:
            continue
        side = 1 if cross > 0 else -1
        if sign and side != sign:
            return False
        sign = side
    return True

