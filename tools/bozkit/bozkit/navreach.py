"""Which parts of a navmesh connect: islands of polygons one can walk between.

Polygons of a tile connect through shared edges, tiles through border edges that overlap (as
Detour links them), and off-mesh links (window crossings, climbs) join what they start and end
on. Doors and named areas count as open: what they gate can be reached.
"""
from __future__ import annotations

import math

from . import navigation

BORDER = 0x8000
SIDES = {0: (1, 0), 2: (0, 1), 4: (-1, 0), 6: (0, -1)}   # Detour's +x, +z, -x, -z


class Islands:
    """*mesh*: a navigation.NavMesh, or its decoded tiles with *climb* given."""

    def __init__(self, mesh, climb: float | None = None):
        tiles = [navigation.decode_tile(tile.data) for tile in mesh.tiles] \
            if hasattr(mesh, 'tiles') else list(mesh)
        self.tiles = tiles
        self._parent: dict = {}
        by_tile = {(tile.x, tile.y): tile for tile in tiles}
        borders: dict = {}       # (tile, side) -> [(polygon, low end, high end)]
        for tile in tiles:
            for index, poly in enumerate(tile.polys):
                if poly.kind != 0 or not poly.flags:
                    continue
                me = (tile.x, tile.y, index)
                self._parent[me] = me
                for k, nei in enumerate(poly.neighbours[:len(poly.vertices)]):
                    if nei & BORDER:
                        side = nei & 0xf
                        a = tile.vertices[poly.vertices[k]]
                        b = tile.vertices[poly.vertices[(k + 1) % len(poly.vertices)]]
                        axis = 2 if side in (0, 4) else 0
                        borders.setdefault((tile.x, tile.y, side), []).append(
                            (me, *sorted((a, b), key=lambda p: p[axis]), axis))
        for tile in tiles:
            for index, poly in enumerate(tile.polys):
                if poly.kind == 0 and poly.flags:
                    for nei in poly.neighbours[:len(poly.vertices)]:
                        if nei and not nei & BORDER:
                            self._join((tile.x, tile.y, index), (tile.x, tile.y, nei - 1))
        for (x, y, side), edges in borders.items():
            dx, dy = SIDES.get(side, (0, 0))
            other = by_tile.get((x + dx, y + dy))
            if other is None or side not in (0, 2):
                continue
            reach = climb if climb is not None else other.walkable_climb
            for me, a0, a1, axis in edges:
                for you, b0, b1, _axis in borders.get((x + dx, y + dy, side + 4), ()):
                    lo, hi = max(a0[axis], b0[axis]), min(a1[axis], b1[axis])
                    if hi - lo <= 0.01:
                        continue
                    if self._gap(a0, a1, b0, b1, axis, lo, hi) <= reach * 2:
                        self._join(me, you)
        self._index: dict = {}
        for tile in tiles:
            for index, poly in enumerate(tile.polys):
                if poly.kind != 0 or not poly.flags:
                    continue
                points = [tile.vertices[v] for v in poly.vertices]
                me = (tile.x, tile.y, index)
                for gx in range(math.floor(min(p[0] for p in points)),
                                math.floor(max(p[0] for p in points)) + 1):
                    for gz in range(math.floor(min(p[2] for p in points)),
                                    math.floor(max(p[2] for p in points)) + 1):
                        self._index.setdefault((gx, gz), []).append((me, points))
        for tile in tiles:
            for start, end, *_rest in tile.off_mesh:
                a, b = self.polygon_at(start, 1.0, 1.0), self.polygon_at(end, 1.0, 1.0)
                if a is not None and b is not None:
                    self._join(a, b)

    @staticmethod
    def _gap(a0, a1, b0, b1, axis, lo, hi) -> float:
        def height(p, q, at):
            span = q[axis] - p[axis]
            t = (at - p[axis]) / span if span else 0.0
            return p[1] + (q[1] - p[1]) * t
        return min(abs(height(a0, a1, at) - height(b0, b1, at)) for at in (lo, (lo + hi) / 2, hi))

    def _find(self, key):
        root = key
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[key] != root:
            self._parent[key], key = root, self._parent[key]
        return root

    def _join(self, a, b) -> None:
        if a in self._parent and b in self._parent:
            self._parent[self._find(a)] = self._find(b)

    def polygon_at(self, point, up: float = 1.0, around: float = 0.0):
        """The polygon nearest a point in height (within *up*), up to *around* metres beside it."""
        best = None
        x, y, z = point
        reach = math.ceil(around)
        seen = set()
        for gx in range(math.floor(x) - reach, math.floor(x) + reach + 1):
            for gz in range(math.floor(z) - reach, math.floor(z) + reach + 1):
                for me, points in self._index.get((gx, gz), ()):
                    if me in seen:
                        continue
                    seen.add(me)
                    beside = _beside(points, x, z)
                    if beside > around + 1e-6:
                        continue
                    low, high = min(p[1] for p in points), max(p[1] for p in points)
                    gap = max(low - y, y - high, 0.0)
                    if gap <= up and (best is None or (gap + beside) < best[0]):
                        best = (gap + beside, me)
        return best[1] if best else None

    def at(self, point, up: float = 1.0, around: float = 0.0):
        """The island under a point (a key to compare), or None."""
        polygon = self.polygon_at(point, up, around)
        return self._find(polygon) if polygon is not None else None

    def of(self, tile_x: int, tile_y: int, index: int):
        key = (tile_x, tile_y, index)
        return self._find(key) if key in self._parent else None


def _beside(points, x, z) -> float:
    """How far an XZ point is outside a convex polygon (0 inside)."""
    inside, best = True, math.inf
    area = sum(p[0] * q[2] - q[0] * p[2] for p, q in zip(points, points[1:] + points[:1]))
    for p, q in zip(points, points[1:] + points[:1]):
        dx, dz = q[0] - p[0], q[2] - p[2]
        cross = dx * (z - p[2]) - dz * (x - p[0])
        if cross * area < 0:
            inside = False
        length = dx * dx + dz * dz
        t = max(0.0, min(1.0, ((x - p[0]) * dx + (z - p[2]) * dz) / length)) if length else 0.0
        best = min(best, math.hypot(x - p[0] - dx * t, z - p[2] - dz * t))
    return 0.0 if inside else best
