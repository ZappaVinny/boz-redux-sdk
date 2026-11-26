"""What a modder paints over a map's generated walkable area (navmesh).

Recast generates the walkable area first; paint then turns surfaces on or off, lays smooth floor
over lumpy ones and names areas scripts open and close (see the boz-navmesh helper for how each is
applied). Paint is kept as cells of a 10 cm grid fixed in the world, each with a height, so floors
above each other stay apart and erasing gives back exactly what was generated. Metres, the game's
axes (Y up).

    source/walkable.json   {"format": 1, "bump": 0.6, "areas": [{"name", "open"}], "rows": [...]}
        a row is a run of cells along X: [z, x, kind, area, heights], x and z in cells, heights in
        centimetres (one number when the whole run is level: [z, x, kind, area, height, count]);
        area is 0 or its place in "areas" from 1
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

CELL = 0.1            # metres
BUMP = 0.6            # metres smooth floor swallows; anything taller still blocks
LAYER = 1.0           # metres: cells of one column closer than this are the same floor
REACH = 0.4           # metres from the painted height to the surface it means (the helper's)
FILE = 'walkable.json'
FORMAT = 1
MAX_AREAS = 255

NONE, WALKABLE, BLOCKED, FLOOR = range(4)
KIND_NAMES = {'none': NONE, 'walkable': WALKABLE, 'blocked': BLOCKED, 'floor': FLOOR}
AREA_NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,47}$')


class PaintError(ValueError):
    pass


def column(x: float, z: float) -> tuple[int, int]:
    """The column of cells a point is in."""
    return math.floor(x / CELL + 1e-6), math.floor(z / CELL + 1e-6)


def centre(key: tuple[int, int]) -> tuple[float, float]:
    return (key[0] + 0.5) * CELL, (key[1] + 0.5) * CELL


def columns_in(x: float, z: float, radius: float) -> list[tuple[int, int]]:
    """The columns whose centre a round brush covers (always the one under its centre)."""
    low, high = column(x - radius, z - radius), column(x + radius, z + radius)
    out = [(i, j) for i in range(low[0], high[0] + 1) for j in range(low[1], high[1] + 1)
           if math.hypot((i + 0.5) * CELL - x, (j + 0.5) * CELL - z) <= radius]
    return out or [column(x, z)]


@dataclass
class Paint:
    cells: dict = field(default_factory=dict)    # column -> [(height, kind, area name), ...]
    areas: dict = field(default_factory=dict)    # area name -> whether it starts open
    bump: float = BUMP

    def __bool__(self) -> bool:
        return bool(self.cells)

    def __len__(self) -> int:
        return sum(len(entries) for entries in self.cells.values())

    def copy(self) -> Paint:
        return Paint({key: list(entries) for key, entries in self.cells.items()},
                     dict(self.areas), self.bump)

    def part(self, columns) -> Paint:
        """Only these columns (for building a few tiles)."""
        return Paint({key: list(self.cells[key]) for key in columns if key in self.cells},
                     dict(self.areas), self.bump)

    def entries(self):
        """(column, height, kind, area name) of every cell, in a stable order."""
        for key in sorted(self.cells, key=lambda k: (k[1], k[0])):
            for height, kind, area in sorted(self.cells[key]):
                yield key, height, kind, area

    def at(self, key, height: float):
        """The cell of a column at about a height, or None."""
        near = [e for e in self.cells.get(key, ()) if abs(e[0] - height) < LAYER]
        return min(near, key=lambda e: abs(e[0] - height)) if near else None

    def _put(self, key, height: float, kind: int, area: str) -> None:
        rest = [e for e in self.cells.get(key, ()) if abs(e[0] - height) >= LAYER]
        if kind != NONE or area:
            rest.append((round(height, 2), kind, area))
        if rest:
            self.cells[key] = rest
        else:
            self.cells.pop(key, None)

    def set_kind(self, key, height: float, kind: int) -> None:
        old = self.at(key, height)
        self._put(key, height, kind, old[2] if old else '')

    def set_area(self, key, height: float, area: str) -> None:
        old = self.at(key, height)
        self._put(key, old[0] if old else height, old[1] if old else NONE, area)

    def erase(self, key, height: float) -> None:
        self._put(key, height, NONE, '')

    def remove_area(self, name: str) -> None:
        self.areas.pop(name, None)
        for key in list(self.cells):
            for height, kind, area in list(self.cells[key]):
                if area == name:
                    self._put(key, height, kind, '')

    def rename_area(self, old: str, new: str) -> None:
        self.areas = {new if name == old else name: value for name, value in self.areas.items()}
        for key, entries in self.cells.items():
            self.cells[key] = [(h, k, new if a == old else a) for h, k, a in entries]

    def used_areas(self) -> list[str]:
        used = {area for entries in self.cells.values() for _h, _k, area in entries if area}
        return [name for name in self.areas if name in used]

    def area_bounds(self, name: str):
        """bounds() of a named area alone."""
        return Paint({key: [e for e in entries if e[2] == name] for key, entries in self.cells.items()
                      if any(e[2] == name for e in entries)}).bounds()

    def bounds(self):
        """(min x, min y, min z, max x, max y, max z) in metres, or None."""
        if not self.cells:
            return None
        xs, zs = [k[0] for k in self.cells], [k[1] for k in self.cells]
        ys = [e[0] for entries in self.cells.values() for e in entries]
        return (min(xs) * CELL, min(ys), min(zs) * CELL,
                (max(xs) + 1) * CELL, max(ys), (max(zs) + 1) * CELL)


# Brushes. *points* are (x, y, z), or with how the surface leans there (x, y, z, rise per metre of x,
# rise per metre of z). *surface(x, z, height)* is the height of what is there near a height, or None.

def stroke_cells(points, radius: float) -> dict:
    """The columns a stroke's points cover, each with the nearest point's height."""
    out: dict = {}
    for x, y, z, *lean in points:
        rise_x, rise_z = lean or (0.0, 0.0)
        for key in columns_in(x, z, radius):
            cx, cz = centre(key)
            gap = math.hypot(cx - x, cz - z)
            if key not in out or gap < out[key][0]:
                out[key] = (gap, y + rise_x * (cx - x) + rise_z * (cz - z))
    return {key: y for key, (_gap, y) in out.items()}


def brush_kind(paint: Paint, points, radius: float, kind: int, surface) -> set:
    """Walkable or blocked: the surfaces under the brush. Returns the columns changed."""
    changed = set()
    for key, near in stroke_cells(points, radius).items():
        height = surface(*centre(key), near)
        if height is not None:
            paint.set_kind(key, height, kind)
            changed.add(key)
    return changed


def brush_area(paint: Paint, points, radius: float, area: str, surface) -> set:
    changed = set()
    for key, near in stroke_cells(points, radius).items():
        old = paint.at(key, near)
        height = old[0] if old and old[1] == FLOOR else surface(*centre(key), near)
        if height is not None:
            paint.set_area(key, height, area)
            changed.add(key)
    return changed


def brush_erase(paint: Paint, points, radius: float) -> set:
    changed = set()
    for key, near in stroke_cells(points, radius).items():
        if paint.at(key, near) is not None:
            paint.erase(key, near)
            changed.add(key)
    return changed


def brush_floor(paint: Paint, points, radius: float, surface, smooth: float = 0.6,
                flat: float | None = None) -> set:
    """Smooth floor: the average height of the surfaces within *smooth* metres of each cell, or a
    *flat* height. Where the surface rises more than the bump limit above that (a wall) nothing is
    painted."""
    cells = stroke_cells(points, radius)
    heights: dict = {}

    def height_of(key, near):
        if key not in heights:
            heights[key] = surface(*centre(key), near)
        return heights[key]

    reach = max(0, math.ceil(smooth / CELL))
    kernel = [(i, j, math.exp(-2.0 * (i * i + j * j) / (reach * reach)))
              for i in range(-reach, reach + 1) for j in range(-reach, reach + 1)
              if reach and i * i + j * j <= reach * reach] or [(0, 0, 1.0)]
    changed = set()
    for key, near in cells.items():
        own = height_of(key, near)
        if flat is not None:
            floor = flat
        else:
            total = weight = 0.0
            for i, j, w in kernel:
                height = height_of((key[0] + i, key[1] + j), near)
                # Walls beside the floor and drops past its edge are not part of it.
                if height is None or abs(height - near) > paint.bump:
                    continue
                total += height * w
                weight += w
            if not weight:
                continue
            floor = total / weight
        if own is not None and own - floor > paint.bump:
            continue
        paint.set_kind(key, floor, FLOOR)
        changed.add(key)
    return changed


def ramp(paint: Paint, start, end, width: float) -> set:
    """Smooth floor from one point straight to another."""
    dx, dz = end[0] - start[0], end[2] - start[2]
    length = math.hypot(dx, dz)
    if length < CELL:
        return set()
    changed = set()
    half = width / 2
    for key in columns_in((start[0] + end[0]) / 2, (start[2] + end[2]) / 2,
                          math.hypot(length / 2, half) + CELL):
        x, z = centre(key)
        along = ((x - start[0]) * dx + (z - start[2]) * dz) / length
        side = abs((x - start[0]) * dz - (z - start[2]) * dx) / length
        if -CELL / 2 <= along <= length + CELL / 2 and side <= half:
            t = min(1.0, max(0.0, along / length))
            paint.set_kind(key, start[1] + (end[1] - start[1]) * t, FLOOR)
            changed.add(key)
    return changed


def stale(paint: Paint, surface) -> list[tuple]:
    """(column, height) of walkable, blocked and named cells with no surface near their height
    any more (the geometry moved). Smooth floor stands on its own."""
    out = []
    for key, height, kind, _area in paint.entries():
        if kind == FLOOR:
            continue
        found = surface(*centre(key), height)
        if found is None or abs(found - height) > REACH:
            out.append((key, height))
    return out


def drop(paint: Paint, cells, surface) -> int:
    """Put stale cells on the surface nearest below or above them; returns how many moved."""
    moved = 0
    for key, height in cells:
        entry = paint.at(key, height)
        found = surface(*centre(key), height)
        if entry is None or found is None:
            continue
        paint.erase(key, height)
        paint._put(key, found, entry[1], entry[2])
        moved += 1
    return moved


def check(paint: Paint, names=()) -> list[str]:
    """Problems: *names* are the object names of the map (areas share the game's names)."""
    out = []
    taken = {name.lower() for name in names}
    lower = [name.lower() for name in paint.areas]
    for name in paint.areas:
        if not AREA_NAME_RE.fullmatch(name):
            out.append(f'walkable area {name!r}: use letters, digits and _ (at most 48, starting '
                       'with a letter)')
        elif name.lower() in taken:
            out.append(f'walkable area {name}: an object of the map has this name')
        elif lower.count(name.lower()) > 1:
            out.append(f'walkable area {name}: two areas have this name')
    if len(paint.areas) > MAX_AREAS:
        out.append(f'{len(paint.areas)} walkable areas (at most {MAX_AREAS})')
    return out


# Files

def to_json(paint: Paint) -> dict:
    names = list(paint.areas)
    number = {name: i for i, name in enumerate(names, 1)}
    rows: list = []
    runs: dict = {}      # where a run goes on: (z, next x, kind, area) -> [run, last height]
    for (x, z), height, kind, area in paint.entries():
        cm = int(round(height * 100))
        tail = (z, x, kind, number.get(area, 0))
        run = runs.pop(tail, None)
        if run is not None and abs(cm - run[4][-1]) >= LAYER * 100:
            runs[tail], run = run, None
        if run is None:
            run = [z, x, kind, tail[3], []]
            rows.append(run)
        run[4].append(cm)
        runs[(z, x + 1, kind, tail[3])] = run
    for row in rows:
        if len(set(row[4])) == 1:
            row[4:] = [row[4][0], len(row[4])]
    return {'format': FORMAT, 'bump': round(paint.bump, 3),
            'areas': [{'name': name, 'open': bool(paint.areas[name])} for name in names],
            'rows': rows}


def from_json(data: dict) -> Paint:
    if data.get('format') != FORMAT:
        raise PaintError(f'{FILE} format {data.get("format")!r} is not supported')
    try:
        names = [str(item['name']) for item in data.get('areas', [])]
        paint = Paint({}, {str(i['name']): bool(i.get('open', True)) for i in data.get('areas', [])},
                      float(data.get('bump', BUMP)))
        for z, x, kind, area, heights, *count in data['rows']:
            if kind not in KIND_NAMES.values() or area < 0:
                raise PaintError(f'{FILE}: unknown kind {kind!r} or area {area!r}')
            name = names[area - 1] if area else ''
            for i, cm in enumerate([heights] * count[0] if count else heights):
                paint.cells.setdefault((int(x) + i, int(z)), []).append((cm / 100, kind, name))
    except PaintError:
        raise
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise PaintError(f'{FILE}: {exc}') from exc
    return paint


def save(paint: Paint, source: str | Path) -> None:
    """Write source/walkable.json; no file when nothing is painted and no area is defined."""
    path = Path(source) / FILE
    if not paint and not paint.areas:
        path.unlink(missing_ok=True)
        return
    data = to_json(paint)
    rows = [json.dumps(row, separators=(',', ':')) for row in data['rows']]
    head = {key: value for key, value in data.items() if key != 'rows'}
    path.write_text(json.dumps(head)[:-1] + ', "rows": [\n' + ',\n'.join(rows) + '\n]}\n',
                    encoding='utf-8', newline='\n')


def load(source: str | Path) -> Paint:
    path = Path(source) / FILE
    try:
        return from_json(json.loads(path.read_text(encoding='utf-8')))
    except FileNotFoundError:
        return Paint()
    except PaintError:
        raise
    except (OSError, ValueError) as exc:
        raise PaintError(f'cannot read {FILE}: {exc}') from exc
