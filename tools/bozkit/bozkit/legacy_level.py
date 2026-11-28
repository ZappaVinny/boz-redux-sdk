"""Levels of the older IwGame packs (the World at War zombies maps): no ``_statics`` group; the
level is ``levels/<name>/<name>.group.bin`` (scripts) plus groups below it whose ``CIwEntSpec``
resources place the models. A unit is a quarter of the game's (the same perk machine, Pack-a-Punch
and mystery box measure four times the 1.0.11 ones).

A ``CIwEntSpec`` body: a flag byte, a count, the components (class hash and data; child entities
are components of class ``CIwEntSpec`` followed by their name hash and their own body), then the
transform: position (3 x int32), rotation, scale (3 x int32, 4096 = 1), the entity class and
frame class hashes and a flag byte. The rotation is int32 0x40000000 then a byte (one of 24
axis-aligned matrices, rows in 1/4096) or a quaternion w, x, y, z in 1/2**30. Children's
transforms are relative to their parent's. Component data is read only as far as the importer
needs: which models a node draws (the model hashes after each ``CIwRenderableModelSpec``)."""
from __future__ import annotations

import math
import re
import struct
from dataclasses import dataclass, field

from .levels import iw_hash

ENTITY_SPEC = iw_hash('CIwEntSpec')
RENDERABLE_MODEL = iw_hash('CIwRenderableModelSpec')
COLLIDER = iw_hash('CIwColliderSpec')
LOD_CONTROLLER = iw_hash('CIwLODControllerCameraVolumeSpec')
STATICS = '_statics.group.bin'
UNIT = 0.25           # to the game's units
ONE = 4096

_CHILD = struct.pack('<I', ENTITY_SPEC)
_RENDERABLE = struct.pack('<I', RENDERABLE_MODEL)
_UNIT_SCALE = struct.pack('<3i', ONE, ONE, ONE)
_AXIS_FLAG = 0x40000000

# The engine's 24 axis-aligned rotations (CIwEntSpec rotation byte), rows of a row-vector matrix.
_AXES = (
    ((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((1, 0, 0), (0, -1, 0), (0, 0, -1)),
    ((1, 0, 0), (0, 0, -1), (0, 1, 0)), ((1, 0, 0), (0, 0, 1), (0, -1, 0)),
    ((-1, 0, 0), (0, 1, 0), (0, 0, -1)), ((-1, 0, 0), (0, -1, 0), (0, 0, 1)),
    ((-1, 0, 0), (0, 0, -1), (0, -1, 0)), ((-1, 0, 0), (0, 0, 1), (0, 1, 0)),
    ((0, 1, 0), (0, 0, 1), (1, 0, 0)), ((0, 1, 0), (1, 0, 0), (0, 0, -1)),
    ((0, 1, 0), (0, 0, -1), (-1, 0, 0)), ((0, 1, 0), (-1, 0, 0), (0, 0, 1)),
    ((0, -1, 0), (0, 0, -1), (1, 0, 0)), ((0, -1, 0), (-1, 0, 0), (0, 0, -1)),
    ((0, -1, 0), (1, 0, 0), (0, 0, 1)), ((0, -1, 0), (0, 0, 1), (-1, 0, 0)),
    ((0, 0, 1), (0, 1, 0), (-1, 0, 0)), ((0, 0, 1), (0, -1, 0), (1, 0, 0)),
    ((0, 0, 1), (-1, 0, 0), (0, -1, 0)), ((0, 0, 1), (1, 0, 0), (0, 1, 0)),
    ((0, 0, -1), (0, 1, 0), (1, 0, 0)), ((0, 0, -1), (0, -1, 0), (-1, 0, 0)),
    ((0, 0, -1), (1, 0, 0), (0, -1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0)),
)


@dataclass
class Node:
    name_hash: int
    position: tuple            # the pack's units, relative to the parent
    rotation: tuple            # x, y, z, w, relative to the parent
    renderables: list = field(default_factory=list)  # per renderable, the model hashes it draws
    lod: bool = False          # its renderables are levels of detail (draw one)
    collider: bool = False
    children: list = field(default_factory=list)


def quat_from_rows(rows) -> tuple:
    """x, y, z, w of a row-vector rotation matrix (its transpose is the usual one)."""
    m = [[rows[c][r] for c in range(3)] for r in range(3)]
    trace = m[0][0] + m[1][1] + m[2][2]
    if trace > 0:
        s = math.sqrt(trace + 1.0) * 2
        q = ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, s / 4)
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        s = math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]) * 2
        q = (s / 4, (m[0][1] + m[1][0]) / s, (m[0][2] + m[2][0]) / s, (m[2][1] - m[1][2]) / s)
    elif m[1][1] > m[2][2]:
        s = math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]) * 2
        q = ((m[0][1] + m[1][0]) / s, s / 4, (m[1][2] + m[2][1]) / s, (m[0][2] - m[2][0]) / s)
    else:
        s = math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]) * 2
        q = ((m[0][2] + m[2][0]) / s, (m[1][2] + m[2][1]) / s, s / 4, (m[1][0] - m[0][1]) / s)
    return _normalised(q)


def _normalised(q) -> tuple:
    length = math.sqrt(sum(c * c for c in q)) or 1.0
    q = tuple(c / length for c in q)
    return tuple(-c for c in q) if q[3] < 0 else q


def _transforms(body: bytes) -> list[tuple[int, int, tuple, tuple]]:
    """(start, end, position, rotation) of every transform in *body*, in order. Found by the
    unit scale every one of them carries, checked against the rotation before it."""
    found = []
    at = body.find(_UNIT_SCALE)
    while at >= 0:
        end = at + 12 + 9
        if end <= len(body):
            if at >= 17 and struct.unpack_from('<I', body, at - 5)[0] == _AXIS_FLAG and body[at - 1] < 24:
                start = at - 17
                rotation = quat_from_rows(_AXES[body[at - 1]])
                found.append((start, end, struct.unpack_from('<3i', body, start), rotation))
            elif at >= 28:
                w, x, y, z = (v / 2 ** 30 for v in struct.unpack_from('<4i', body, at - 16))
                if abs(w * w + x * x + y * y + z * z - 1) < 0.01:
                    start = at - 28
                    found.append((start, end, struct.unpack_from('<3i', body, start),
                                  _normalised((x, y, z, w))))
        at = body.find(_UNIT_SCALE, at + 1)
    return found


def parse_entity(body: bytes, name_hash: int, models) -> Node:
    """The node tree of one ``CIwEntSpec`` body. *models*: the model hashes that exist (what a
    renderable may point at)."""
    transforms = _transforms(body)
    children = [m.start() for m in re.finditer(re.escape(_CHILD), body)]
    if not transforms or transforms[-1][1] != len(body) or len(transforms) != len(children) + 1:
        raise ValueError('CIwEntSpec layout not understood')
    # Pair each child's start with its transform: the innermost open child closes first.
    events = sorted([(at, 0, i) for i, at in enumerate(children)] +
                    [(t[0], 1, i) for i, t in enumerate(transforms)])
    open_children, spans = [], {}
    for _at, kind, index in events:
        if kind == 0:
            open_children.append(index)
        elif open_children:
            spans[open_children.pop()] = index
    if open_children or len(spans) != len(children):
        raise ValueError('CIwEntSpec children not understood')

    def node(start: int, transform: int, own_name: int) -> Node:
        t_start, t_end, position, rotation = transforms[transform]
        result = Node(own_name, position, rotation)
        inner = [(children[c], transforms[spans[c]][1], c) for c in range(len(children))
                 if start < children[c] < t_start]
        direct = [item for item in inner
                  if not any(o[0] < item[0] and item[1] <= o[1] for o in inner if o is not item)]
        skip = [(a, b) for a, b, _ in direct]
        own = bytearray(body[start:t_start])
        for a, b in skip:
            own[a - start:b - start] = bytes(b - a)
        starts = [m.start() for m in re.finditer(re.escape(_RENDERABLE), own)]
        for a, b in zip(starts, starts[1:] + [len(own)]):
            drawn = []
            for p in range(a + 4, b - 3):
                value = struct.unpack_from('<I', own, p)[0]
                if value in models and value not in drawn:
                    drawn.append(value)
            if drawn:
                result.renderables.append(drawn)
        result.lod = struct.pack('<I', LOD_CONTROLLER) in own
        result.collider = struct.pack('<I', COLLIDER) in own
        for a, _b, c in direct:
            result.children.append(node(a + 8, spans[c], struct.unpack_from('<I', body, a + 4)[0]))
        return result

    return node(0, len(transforms) - 1, name_hash)


def is_legacy_level(names: set, folder: str, level: str) -> bool:
    """``levels/<name>/<name>.group.bin`` with groups below it and no statics group."""
    return (f'{folder}/{level}.group.bin' in names and f'{folder}/{level}{STATICS}' not in names
            and any(n.startswith(folder + '/') and n.count('/') > folder.count('/') + 1
                    and '/sound/' not in n for n in names))


def find_levels(names) -> dict[str, str]:
    names = set(names)
    found = {}
    for name in names:
        parts = name.split('/')
        if len(parts) >= 3 and parts[-1] == f'{parts[-2]}.group.bin':
            folder = '/'.join(parts[:-1])
            if is_legacy_level(names, folder, parts[-2]):
                found.setdefault(parts[-2], folder)
    return found


def quat_mul(a, b) -> tuple:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def rotate(q, v) -> tuple:
    x, y, z, w = q
    vx, vy, vz = v
    ix = w * vx + y * vz - z * vy
    iy = w * vy + z * vx - x * vz
    iz = w * vz + x * vy - y * vx
    iw = -x * vx - y * vy - z * vz
    return (ix * w + iw * -x + iy * -z - iz * -y,
            iy * w + iw * -y + iz * -x - ix * -z,
            iz * w + iw * -z + ix * -y - iy * -x)


def world_nodes(root: Node):
    """(node, world position in the pack's units, world rotation) for the whole tree."""
    stack = [(root, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))]
    while stack:
        node, parent_position, parent_rotation = stack.pop()
        offset = rotate(parent_rotation, node.position)
        position = tuple(parent_position[i] + offset[i] for i in range(3))
        rotation = _normalised(quat_mul(parent_rotation, node.rotation))
        yield node, position, rotation
        stack.extend((child, position, rotation) for child in node.children)


def script_names(blobs) -> dict[int, str]:
    """Name hash -> name, for every word in the level's scripts (names are hashed lower case)."""
    out = {}
    for blob in blobs:
        for match in re.findall(rb'[A-Za-z_][A-Za-z0-9_]{2,}', blob):
            text = match.decode('ascii')
            out.setdefault(iw_hash(text), text)
    return out
