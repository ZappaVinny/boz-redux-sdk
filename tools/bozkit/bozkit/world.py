"""A map project's world source and the compiler that turns it into the game's groups.

The source lives in the project's ``source/`` folder, as files the editor writes and people can
read::

    source/world.json          what the world is made of (format 3, below)
    source/meshes/<n>.json     a mesh of the world's own: vertices (centimetres, Y up, the
                               model's own space), UVs, triangles, per triangle its texture
    source/textures/<n>.png    textures (power-of-two sides, 4 to 1024); <n>_<i>.png for the
                               second and later textures of a mesh
    source/prefabs/<n>.json    the prefab library (save_prefab / load_prefab)

``world.json`` lists **models** (a mesh you see and bump into), **volumes** (invisible boxes that
send script events) and **prefabs** (named groups of parts with a script, or the game's own
entities); see the Format 3 section. bozkit.world_compile lowers a world into a Layout (level
meshes, props, instances, entities) and turns that into the game's groups.
"""
from __future__ import annotations

import copy
import dataclasses
import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from . import levels, links, maps, navpaint, png, spec_fields
from .hashing import iw_hash

# What a model does in the game: walking (players and zombies both move on the navmesh) and
# bullets (collision only stops shots and ray casts). (walking, stops bullets) by kind:
COLLISION_PARTS = {'floor': ('walk', True), 'walk': ('walk', False),     # walk on top of it
                   'solid': ('block', True), 'block': ('block', False),  # nobody walks through
                   'bullets': ('none', True), 'none': ('none', False)}   # walk through it
COLLISION_KINDS = tuple(COLLISION_PARTS)


def collision_kind(walking: str, bullets: bool) -> str:
    """The collision kind for a walking setting ('walk', 'block', 'none') and stops bullets."""
    return next(kind for kind, parts in COLLISION_PARTS.items() if parts == (walking, bullets))


SHAPES = ('box', 'mesh')
NAME_RE = re.compile(r'^[a-z][a-z0-9_]{0,31}$')
SCRIPT_NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_.]{0,95}$')   # '.' joins prefab parts
# An object scripts can change ("script": {...}): its name in the game (CIsNamed, what
# boz.objects finds), and how it starts. Scripted meshes and props get a collision entity of their
# own (<name>_collision) and, when they block, a tagged walkable area instead of a hole, so
# boz.objects can switch both; boz.world applies the start state when the level starts.
SCRIPT_DEFAULTS = {'name': '', 'visible': True, 'collision': True, 'blocks': False,
                   'walk_through': False, 'switchable': False,
                   'dynamic': True}   # dynamic: scripts may switch it (own collision, tagged area)
MAX_TEXTURE = 1024
INGAME = 'ingame/ingame.group.bin'


class WorldError(ValueError):
    pass


@dataclass
class Texture:
    width: int
    height: int
    bgra: bytes
    sky: str = ''          # a sky slot: the sky's name (bozkit.sky), no pixels of its own

    def check(self, label: str) -> None:
        if self.sky:
            if not SKY_NAME_RE.fullmatch(self.sky):
                raise WorldError(f'{label}: sky name {self.sky!r}: use a-z, 0-9 and _')
            return
        for side in (self.width, self.height):
            if side < 4 or side > MAX_TEXTURE or side & (side - 1):
                raise WorldError(f'{label}: texture sides must be powers of two from 4 to '
                                 f'{MAX_TEXTURE} (it is {self.width} x {self.height})')
        if len(self.bgra) != self.width * self.height * 4:
            raise WorldError(f'{label}: texture data does not match its size')


@dataclass
class Mesh:
    """Level geometry (world space) or a prop (its own space)."""
    name: str
    vertices: list[tuple[int, int, int]]
    uvs: list[tuple[float, float]]
    triangles: list[tuple[int, int, int]]
    textures: list[Texture]
    collision: str = 'floor'
    double_sided: bool = False
    face_textures: list[int] = field(default_factory=list)  # per triangle; empty: all 0
    shape: str = 'mesh'
    script: dict = field(default_factory=dict)   # level meshes only (SCRIPT_DEFAULTS)
    # Baked lighting (optional): RGBA per vertex, multiplied with the texture; lightmaps read
    # with a second UV set, per triangle an index into lightmaps (-1: none) and per lightmap how
    # it combines (the material's texture stage 1 mode: 0 multiply, 5 multiply x2).
    colours: list[tuple[int, int, int, int]] = field(default_factory=list)
    uvs2: list[tuple[float, float]] = field(default_factory=list)
    lightmaps: list[Texture] = field(default_factory=list)
    face_lightmaps: list[int] = field(default_factory=list)
    lightmap_modes: list[int] = field(default_factory=list)

    def faces(self) -> list[int]:
        return self.face_textures or [0] * len(self.triangles)

    def model_triangles(self) -> tuple[list[tuple[int, int, int]], list[int]]:
        """Triangles and their texture slots as drawn (backs added when double-sided)."""
        triangles, faces = list(self.triangles), self.faces()
        if self.double_sided:
            return triangles + [(a, c, b) for a, b, c in triangles], faces + faces
        return triangles, list(faces)

    def lightmap_faces(self) -> list[int]:
        """Per drawn triangle (as model_triangles) its lightmap, -1 for none."""
        faces = self.face_lightmaps or [-1] * len(self.triangles)
        return faces + faces if self.double_sided else list(faces)


UNIT = (1.0, 1.0, 1.0)
BLOCK_MARGIN = 10.0   # centimetres between a blocking object and the player's body, by default
PLAYER_RADIUS = 0.4   # metres: the navmesh's agent radius in every shipped level (the walkable area
                      # is where the player's centre may go, so it always stops this far from walls)


def _yaw_quaternion(degrees: float) -> tuple[float, float, float, float]:
    import math
    half = math.radians(degrees) / 2
    return (0.0, math.sin(half), 0.0, math.cos(half))


@dataclass
class Instance:
    """A placed prop (``prop``) or game model (``model``: '<group path>#0x<hash>')."""
    position: tuple[float, float, float]
    yaw: float = 0.0
    prop: str = ''
    model: str = ''
    collision: str = 'solid'   # for game models; props have their own
    shape: str = 'box'
    rotation: tuple[float, float, float, float] | None = None   # x, y, z, w; None: from yaw
    scale: tuple[float, float, float] = UNIT
    script: dict = field(default_factory=dict)   # SCRIPT_DEFAULTS
    padding: float = 0.0      # centimetres a box collision reaches past the model's bounds
    block_margin: float = BLOCK_MARGIN   # centimetres between that and the player's body

    def model_ref(self) -> tuple[str, int]:
        path, _, value = self.model.partition('#')
        return path, int(value, 16)

    def quaternion(self) -> tuple[float, float, float, float]:
        return tuple(self.rotation) if self.rotation else _yaw_quaternion(self.yaw)


@dataclass
class Placement:
    source: str                              # entity name, or 0x hash
    position: tuple[float, float, float]
    yaw: float = 0.0
    group: str = ''                          # pack path of its group; empty: the base statics
    rotation: tuple[float, float, float, float] | None = None   # x, y, z, w; None: from yaw
    scale: tuple[float, float, float] = UNIT
    prop: str = ''                           # a project prop drawn instead of its own model
    model: str = ''                          # or a game model ('<group path>#0x<hash>')
    fields: dict = field(default_factory=dict)   # "Component.field": value overrides
    piece: str = ''                          # the toolkit piece it was placed as (bozkit.toolkit)
    settings: dict = field(default_factory=dict)  # the piece's settings as the editor shows them
    chalk_texture: Texture | None = field(default=None, compare=False, repr=False)  # boz.chalk image
    script: dict = field(default_factory=dict)   # SCRIPT_DEFAULTS; a copy's name is script name
    links: dict = field(default_factory=dict)    # bozkit.links: link name -> world names

    @property
    def hash(self) -> int:
        return int(self.source, 16) if self.source.startswith('0x') else iw_hash(self.source)

    def quaternion(self) -> tuple[float, float, float, float]:
        return tuple(self.rotation) if self.rotation else _yaw_quaternion(self.yaw)


@dataclass
class MapBox:
    """A sector, zone or portal volume in the world (MAP_VOLUMES): an oriented box."""
    kind: str
    name: str
    position: tuple[float, float, float]
    rotation: tuple[float, float, float, float]
    size: tuple[float, float, float]
    zone: str = ''            # zones: the zone it is a box of
    starting: bool = False

    def corners(self) -> list[tuple[float, float, float]]:
        """Its eight corners in the world."""
        half = [c / 2 for c in self.size]
        out = []
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    turned = spec_fields.rotate(tuple(self.rotation),
                                                (sx * half[0], sy * half[1], sz * half[2]))
                    out.append(tuple(self.position[i] + turned[i] for i in range(3)))
        return out

    def contains(self, point, margin: float = 0.0) -> bool:
        """Whether a world point is inside it (grown by *margin* centimetres)."""
        inverse = (-self.rotation[0], -self.rotation[1], -self.rotation[2], self.rotation[3])
        local = spec_fields.rotate(inverse, tuple(point[i] - self.position[i] for i in range(3)))
        return all(abs(local[i]) <= self.size[i] / 2 + margin for i in range(3))


@dataclass
class Layout:
    """The compiler's input: level meshes, props and their instances, and game entities. Worlds
    lower into it (lower()); the templates are built as one (from_layout)."""
    base: str = 'kino'
    meshes: list[Mesh] = field(default_factory=list)
    entities: list[Placement] = field(default_factory=list)
    props: list[Mesh] = field(default_factory=list)
    instances: list[Instance] = field(default_factory=list)
    inherit: bool = False    # start from the whole base level (its rooms, entities, navmesh)
    removed: list[str] = field(default_factory=list)   # base level entities taken out (0x hashes)
    weapons: list = field(default_factory=list)   # bozkit.weapons.WeaponDef: the project's weapons
    boxes: list[MapBox] = field(default_factory=list)   # sectors, zones and portals
    paint: navpaint.Paint = field(default_factory=navpaint.Paint)   # over the generated navmesh
    # Zombie jumps: (name, From position, To position) in cm; a missing part's position is None.
    jumps: list = field(default_factory=list)
    # Dropdowns (Drop): the game's ledge drop for players, and zombies when ticked.
    drops: list = field(default_factory=list)


ZOMBIE_JUMP = 'zombie_jump'   # a prefab of yours with From and To markers: a one-way zombie drop
DROPDOWN = 'dropdown'         # a prefab of yours with Ledge and Landing boxes: the game's ledge drop


@dataclass
class Drop:
    """A Dropdown: its Ledge and Landing boxes as their 8 world corners (cm; None when the part
    is missing), and whether zombies jump down there too."""
    name: str
    ledge: list | None
    landing: list | None
    zombies: bool = True


def box_corners(transform, size) -> list[tuple]:
    """The 8 world corners (cm) of a box of *size* (cm) placed at *transform* (position,
    rotation, scale)."""
    position, rotation, scale = transform
    out = []
    for sx in (-0.5, 0.5):
        for sy in (-0.5, 0.5):
            for sz in (-0.5, 0.5):
                local = (sx * size[0] * scale[0], sy * size[1] * scale[1], sz * size[2] * scale[2])
                turned = spec_fields.rotate(tuple(rotation), local)
                out.append(tuple(position[i] + turned[i] for i in range(3)))
    return out


def bgra_to_rgba(bgra: bytes) -> bytes:
    out = bytearray(bgra)
    out[0::4], out[2::4] = bgra[2::4], bgra[0::4]
    return bytes(out)


def read_texture(path: Path) -> Texture:
    """A PNG as a texture (Pillow when available, else bozkit.png)."""
    try:
        from PIL import Image
    except ImportError:
        width, height, rgba = png.read_rgba(path.read_bytes())
        return Texture(width, height, bgra_to_rgba(rgba))  # the same swap both ways
    image = Image.open(path).convert('RGBA')
    return Texture(image.width, image.height, image.tobytes('raw', 'BGRA'))



def texture_key(texture: Texture) -> tuple:
    """Identifies a texture by its pixels: textures with the same key are the same picture."""
    return texture.width, texture.height, hashlib.sha1(texture.bgra).digest()


def write_texture(texture: Texture, path: Path) -> None:
    path.write_bytes(png.write_rgba(texture.width, texture.height, bgra_to_rgba(texture.bgra)))


SKY_PREFIX = 'sky:'           # a mesh's texture entry that is a sky, not a picture
SKY_NAME_RE = re.compile(r'^[a-z][a-z0-9_]{0,31}$')


def sky_texture(name: str) -> Texture:
    """A texture slot that shows the sky *name* (the sky material: bozkit.sky)."""
    return Texture(0, 0, b'', name)


def texture_files(name: str, count: int) -> list[str]:
    return [f'textures/{name}.png' if i == 0 else f'textures/{name}_{i}.png' for i in range(count)]


def _lightmap_file(name: str, index: int) -> str:
    return f'textures/{name}_lm{index}.png'


def texture_plan(meshes: list[Mesh]) -> dict:
    """Where save() puts each texture of these meshes: {texture_key: 'textures/<file>.png'},
    without writing anything (a texture several meshes use goes to the first one's file)."""
    plan: dict = {}
    for mesh in meshes:
        for texture, relative in zip(mesh.textures, texture_files(mesh.name, len(mesh.textures))):
            if not texture.sky:
                plan.setdefault(texture_key(texture), relative)
        for index, texture in enumerate(mesh.lightmaps):
            plan.setdefault(texture_key(texture), _lightmap_file(mesh.name, index))
    return plan


def _write_mesh(source: Path, folder: str, mesh: Mesh, written: dict | None = None) -> dict:
    """*written*: texture pixels already written in this save -> their file (shared textures
    are written once)."""
    data = {'vertices': [list(v) for v in mesh.vertices],
            'uvs': [[round(u, 6), round(v, 6)] for u, v in mesh.uvs],
            'triangles': [list(t) for t in mesh.triangles]}
    if any(mesh.face_textures):
        data['materials'] = list(mesh.face_textures)
    if mesh.colours:
        data['colours'] = [list(c) for c in mesh.colours]
    if mesh.uvs2:
        data['uvs2'] = [[round(u, 6), round(v, 6)] for u, v in mesh.uvs2]
    if mesh.lightmaps:
        data['lightmaps'] = list(mesh.face_lightmaps or [-1] * len(mesh.triangles))
    (source / folder / f'{mesh.name}.json').write_text(json.dumps(data, separators=(',', ':'))
                                                       + '\n', encoding='utf-8', newline='\n')

    def put(texture: Texture, relative: str) -> str:
        if written is None:
            write_texture(texture, source / relative)
            return relative
        key = texture_key(texture)
        if key not in written:
            write_texture(texture, source / relative)
            written[key] = relative
        return written[key]

    files = texture_files(mesh.name, len(mesh.textures))
    for index, (texture, relative) in enumerate(zip(mesh.textures, files)):
        files[index] = SKY_PREFIX + texture.sky if texture.sky else put(texture, relative)
    item = {'name': mesh.name, 'file': f'{folder}/{mesh.name}.json', 'textures': files,
            'collision': mesh.collision}
    if mesh.lightmaps:
        modes = mesh.lightmap_modes or [0] * len(mesh.lightmaps)
        item['lightmaps'] = [{'file': put(texture, _lightmap_file(mesh.name, index)),
                              'mode': int(modes[index])}
                             for index, texture in enumerate(mesh.lightmaps)]
    if folder == 'props':
        item['shape'] = mesh.shape
    item['double_sided'] = mesh.double_sided
    if mesh.script:
        item['script'] = _script_json(mesh.script)
    return item


def script_of(item) -> dict:
    """The script settings of a mesh, instance or entity with the defaults filled in ({} when
    scripts do not change it)."""
    if not item.script:
        return {}
    return {**SCRIPT_DEFAULTS, **item.script}


def _script_json(script: dict) -> dict:
    return {key: value for key, value in script.items()
            if key == 'name' or SCRIPT_DEFAULTS.get(key) != value}


def _lines(key: str, items: list[dict], last: bool = False) -> list[str]:
    lines = [f'  "{key}": [']
    lines += [f'    {json.dumps(item)}' + (',' if i < len(items) - 1 else '')
              for i, item in enumerate(items)]
    return lines + ['  ]' + ('' if last else ',')]


def _inside(source: Path, relative: str) -> Path:
    path = (source / relative).resolve()
    if source.resolve() not in path.parents:
        raise WorldError(f'{relative} is outside the source folder')
    return path


def _read_mesh(source: Path, item: dict, default_collision: str, cache: dict | None = None) -> Mesh:
    name = str(item.get('name', ''))
    cache = {} if cache is None else cache

    def cached(path: Path) -> Texture:   # meshes share texture files: read each once
        if path not in cache:
            cache[path] = read_texture(path)
        return cache[path]

    try:
        geometry = json.loads(_inside(source, item['file']).read_text(encoding='utf-8'))
        files = item.get('textures') or [item['texture']]
        textures = [sky_texture(relative[len(SKY_PREFIX):]) if relative.startswith(SKY_PREFIX)
                    else cached(_inside(source, relative)) for relative in files]
    except (KeyError, OSError, ValueError) as exc:
        raise WorldError(f'{name!r}: {exc}') from exc
    try:
        lightmaps = [cached(_inside(source, str(entry['file'])))
                     for entry in item.get('lightmaps', [])]
    except (KeyError, OSError, ValueError, TypeError) as exc:
        raise WorldError(f'{name!r}: lightmap: {exc}') from exc
    return Mesh(name, [tuple(int(round(c)) for c in v) for v in geometry['vertices']],
                [tuple(map(float, uv)) for uv in geometry['uvs']],
                [tuple(map(int, t)) for t in geometry['triangles']], textures,
                str(item.get('collision', default_collision)), bool(item.get('double_sided', False)),
                [int(i) for i in geometry.get('materials', [])], str(item.get('shape', 'mesh')),
                dict(item.get('script', {})),
                colours=[tuple(int(c) for c in colour) for colour in geometry.get('colours', [])],
                uvs2=[tuple(map(float, uv)) for uv in geometry.get('uvs2', [])],
                lightmaps=lightmaps,
                face_lightmaps=[int(i) for i in geometry.get('lightmaps', [])] if lightmaps else [],
                lightmap_modes=[int(entry.get('mode', 0)) for entry in item.get('lightmaps', [])])


def _check_mesh(mesh: Mesh, label: str, problems: list[str]) -> None:
    if not NAME_RE.fullmatch(mesh.name):
        problems.append(f'{label}: names use a-z, 0-9 and _ (at most 32, starting with a letter)')
    if mesh.collision not in COLLISION_KINDS:
        problems.append(f'{label}: collision must be floor, solid or none')
    if mesh.shape not in SHAPES:
        problems.append(f'{label}: shape must be box or mesh')
    if len(mesh.uvs) != len(mesh.vertices):
        problems.append(f'{label}: needs one UV per vertex')
    if len(mesh.vertices) > 0xFFFF:
        problems.append(f'{label}: more than 65535 vertices; split it')
    if any(not -32768 <= c <= 32767 for v in mesh.vertices for c in v):
        problems.append(f'{label}: vertices must stay within ±327 m of its origin')
    if any(not -8.0 <= c < 8.0 for uv in mesh.uvs for c in uv):
        problems.append(f'{label}: texture coordinates must stay between -8 and 8 (the texture '
                        'repeats at most 8 times across it); scale its UVs down')
    if any(i >= len(mesh.vertices) or i < 0 for t in mesh.triangles for i in t):
        problems.append(f'{label}: a triangle uses a vertex that does not exist')
    if not mesh.textures:
        problems.append(f'{label}: needs a texture')
    if mesh.colours and (len(mesh.colours) != len(mesh.vertices)
                         or any(len(c) != 4 or any(not 0 <= x <= 255 for x in c) for c in mesh.colours)):
        problems.append(f'{label}: needs one RGBA colour (0-255) per vertex')
    if mesh.uvs2 and len(mesh.uvs2) != len(mesh.vertices):
        problems.append(f'{label}: needs one lightmap UV per vertex')
    if any(not -8.0 <= c < 8.0 for uv in mesh.uvs2 for c in uv):
        problems.append(f'{label}: lightmap texture coordinates must stay between -8 and 8')
    if mesh.lightmaps and (len(mesh.face_lightmaps) != len(mesh.triangles)
                           or any(not -1 <= i < len(mesh.lightmaps) for i in mesh.face_lightmaps)):
        problems.append(f'{label}: a triangle uses a lightmap that does not exist')
    if mesh.lightmaps and len(mesh.lightmap_modes) not in (0, len(mesh.lightmaps)):
        problems.append(f'{label}: needs one mode per lightmap')
    for lightmap in mesh.lightmaps:
        try:
            lightmap.check(f'{label} lightmap')
        except WorldError as exc:
            problems.append(str(exc))
    if mesh.face_textures and (len(mesh.face_textures) != len(mesh.triangles)
                               or max(mesh.face_textures) >= len(mesh.textures)):
        problems.append(f'{label}: a triangle uses a texture that does not exist')
    for texture in mesh.textures:
        try:
            texture.check(label)
        except WorldError as exc:
            problems.append(str(exc))


def validate_layout(world: Layout) -> list[str]:
    """Problems that would stop a layout from compiling."""
    problems = []
    if world.base not in maps.SHIPPED:
        problems.append(f'base level {world.base!r} is not one of the game\'s levels')
    names = [mesh.name for mesh in world.meshes + world.props]
    for mesh in world.meshes:
        _check_mesh(mesh, f'mesh {mesh.name!r}', problems)
    for prop in world.props:
        _check_mesh(prop, f'prop {prop.name!r}', problems)
    for name in set(names):
        if names.count(name) > 1:
            problems.append(f'{name!r}: two meshes or props have this name')
    props = {prop.name for prop in world.props}
    for instance in world.instances:
        if instance.prop and instance.prop not in props:
            problems.append(f'an instance places prop {instance.prop!r}, which does not exist')
        elif not instance.prop:
            try:
                instance.model_ref()
            except ValueError:
                problems.append(f'instance model {instance.model!r} is not <group path>#0x<hash>')
            if instance.collision not in COLLISION_KINDS or instance.shape not in SHAPES:
                problems.append(f'instance of {instance.model!r}: bad collision or shape')
    for entity in world.entities:
        if entity.model:
            try:
                Instance((0.0, 0.0, 0.0), model=entity.model).model_ref()
            except ValueError:
                problems.append(f'entity {entity.source!r}: model {entity.model!r} is not '
                                '<group path>#0x<hash>')
        if entity.prop and entity.prop not in props:
            problems.append(f'entity {entity.source!r} draws prop {entity.prop!r}, which does not exist')
    script_names = []
    for item in world.meshes + world.instances + world.entities:
        name = script_of(item).get('name', '')
        if item.script and not SCRIPT_NAME_RE.fullmatch(name):
            problems.append(f'script name {name!r}: use letters, digits and _ (at most 48, '
                            'starting with a letter)')
        if name:
            script_names.append(name.lower())
    for name in set(script_names):
        if script_names.count(name) > 1 and name.startswith('spawn_player_'):
            problems.append(f'two player spawns are for player {name.rpartition("_")[2]}: pick '
                            'another Player in one\'s settings (World tab)')
        elif script_names.count(name) > 1:
            problems.append(f'{name!r}: two objects have this script name')
    if world.inherit:   # the base level brings its floors and spawns
        return sorted(set(problems), key=problems.index)
    if not any(entity.source.startswith('spawn_player_') for entity in world.entities):
        problems.append('the world needs a player spawn (spawn_player_1)')
    if not any(COLLISION_PARTS[mesh.collision][0] == 'walk'
               for mesh in world.meshes + world.props):
        problems.append('the world needs a floor mesh to walk on')
    return sorted(set(problems), key=problems.index)


def _quads(quads):
    """(vertices, uvs, triangles) for quads given as (four corners, v offset): each quad is
    textured once, using the half of the texture from v offset."""
    vertices, uvs, triangles = [], [], []
    for corners, v0 in quads:
        base = len(vertices)
        vertices.extend(corners)
        uvs.extend([(0.0, v0), (1.0, v0), (1.0, v0 + 0.5), (0.0, v0 + 0.5)])
        triangles.extend([(base, base + 1, base + 2), (base, base + 2, base + 3)])
    return vertices, uvs, triangles


def _floor_quads(half: int, cell: int):
    steps = range(-half, half, cell)
    return [(((x, 0, z), (x + cell, 0, z), (x + cell, 0, z + cell), (x, 0, z + cell)), 0.0)
            for x in steps for z in steps]


def _wall_quads(half: int, cell: int, top: int):
    quads = []
    for s in range(-half, half, cell):
        for y in range(0, top, cell):
            y2 = min(y + cell, top)
            quads += [(((s, y, -half), (s + cell, y, -half), (s + cell, y2, -half), (s, y2, -half)), 0.5),
                      (((s, y, half), (s + cell, y, half), (s + cell, y2, half), (s, y2, half)), 0.5),
                      (((-half, y, s), (-half, y, s + cell), (-half, y2, s + cell), (-half, y2, s)), 0.5),
                      (((half, y, s), (half, y, s + cell), (half, y2, s + cell), (half, y2, s)), 0.5)]
    return quads


def _arena_texture() -> Texture:
    return Texture(128, 128, levels.arena_texture(128))


def _player_spawns(spread: int = 100) -> list[Placement]:
    return [Placement(f'spawn_player_{number}', (float(x), 5.0, float(z)))
            for number, (x, z) in enumerate(((-spread, -spread), (spread, -spread),
                                             (-spread, spread), (spread, spread)), 1)]


def _empty_layout(base: str = 'kino') -> Layout:
    """A 6 m floor tile and the four player spawns: nothing else to start from."""
    vertices, uvs, triangles = _quads(_floor_quads(300, 200))
    floor = Mesh('floor', vertices, uvs, triangles, [_arena_texture()], 'floor', True)
    return Layout(base, [floor], _player_spawns())


def template_world(template: str, pack=None) -> 'World':
    """The starting world of a map template: 'new' (a floor, the player spawns and the Colt:
    a new map on the compiled level core) or one of the game's levels to remix, inherited whole
    (a fresh copy every time)."""
    if template == 'new':
        return from_layout(_empty_layout())
    if template in maps.SHIPPED:
        if pack is None:
            raise WorldError(f'the {template} template needs the game data (build the asset library)')
        return World(template, inherit=True)
    raise WorldError(f'unknown map template {template!r}')


def empty_world(base: str = 'kino') -> 'World':
    """A 6 m floor tile and the four player spawns: nothing else to start from."""
    return from_layout(_empty_layout(base))


# Format 3: models, volumes and prefabs
#
# Everything placed in a map is one of three kinds, each with a name scripts find it by:
#
# - Model: one mesh you see and bump into, either a game model ('<group path>#0x<hash>') or one
#   of the world's own meshes (source/meshes, in the model's own space). Collision floor /
#   solid / none, shape box / mesh, and a start state (visible, collision, blocks the walkable
#   area).
# - Volume: an invisible box that sends events to scripts: trigger (enter / exit), hit (shot),
#   use (the player presses use).
# - Prefab: one object made of parts (models, volumes, prefabs), with an optional script and
#   its property values; or a game prefab: one of the game's entities (a perk machine, wall buy,
#   door, spawn, ...) with its settings, by toolkit piece, entity name or 0x hash. In an
#   inherited map, the base level's own entities are game prefabs with ``base`` set.
#
# Prefab parts are flattened when compiled: a part is an entity named '<Prefab>.<Part>'.

FORMAT = 3
OBJECT_NAME_RE = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,47}$')
VOLUME_KINDS = ('trigger', 'hit', 'use', 'sector', 'zone', 'portal', 'lure', 'marker')
# Volumes that shape the map rather than send events: a sector (a room the game draws only when
# it can see it), a zone (an area whose zombie spawns wake when a door opens it) and a portal (a
# doorway between two sectors). They compile to the level's sectors and areas, not entities.
MAP_VOLUMES = ('sector', 'zone', 'portal')
VOLUME_WHO = ('players', 'zombies', 'anyone')
# How an object starts. visible is the master: hidden, it stops nothing and blocks nothing until
# a script shows it. walk_through: a game prefab players and zombies walk through. switchable:
# scripts may switch it although it has no script of its own (another object's script does).
START_DEFAULTS = {'visible': True, 'collision': True, 'blocks': False, 'walk_through': False,
                  'switchable': False}


@dataclass
class Model:
    name: str
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    scale: tuple[float, float, float] = UNIT
    mesh: str = ''            # one of World.meshes (your own geometry)
    game: str = ''            # or a game model: '<group path>#0x<hash>'
    asset: str = ''           # or a project asset (bozkit.assets; attach() sets mesh and scale)
    collision: str = 'solid'
    shape: str = 'mesh'
    padding: float = 0.0      # centimetres a box collision reaches past the model on every side
    block_margin: float = BLOCK_MARGIN   # centimetres between its collision and the player's body
    start: dict = field(default_factory=dict)      # START_DEFAULTS keys that differ
    script: str = ''          # scripts/<path>.lua, e.g. 'prefabs/Wall.lua'
    properties: dict = field(default_factory=dict)

    kind = 'model'

    def quaternion(self) -> tuple[float, float, float, float]:
        return tuple(self.rotation)


@dataclass
class Volume:
    name: str
    kind_of: str = 'trigger'  # VOLUME_KINDS
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    size: tuple[float, float, float] = (100.0, 100.0, 100.0)   # centimetres
    who: str = 'players'      # VOLUME_WHO
    once: bool = False
    prompt: str = ''          # use volumes: the text players see
    cost: int = 0             # use volumes: points it takes
    zone: str = ''            # zone volumes: the zone it is a box of ('' is its own name)
    starting: bool = False    # zone volumes: the zone players start in
    script: str = ''
    properties: dict = field(default_factory=dict)

    kind = 'volume'

    def quaternion(self) -> tuple[float, float, float, float]:
        return tuple(self.rotation)

    def zone_name(self) -> str:
        return self.zone or self.name


@dataclass
class Prefab:
    name: str
    position: tuple[float, float, float] = (0.0, 0.0, 0.0)
    rotation: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 1.0)
    scale: tuple[float, float, float] = UNIT
    parts: list = field(default_factory=list)      # Model / Volume / Prefab, in the prefab's space
    script: str = ''
    properties: dict = field(default_factory=dict)
    start: dict = field(default_factory=dict)
    library: str = ''         # the library prefab it was placed from (information only)
    # A game prefab: one of the game's entities.
    source: str = ''          # entity name or 0x hash
    group: str = ''           # its group; empty: the base level
    piece: str = ''           # bozkit.toolkit piece
    settings: dict = field(default_factory=dict)   # the piece's settings as the editor shows them
    fields: dict = field(default_factory=dict)     # "Component.field" overrides
    mesh: str = ''            # draws one of the world's meshes instead of its own model
    game: str = ''            # or a game model
    base: bool = False        # the inherited base level's own entity (moved / edited)
    links: dict = field(default_factory=dict)      # bozkit.links set by the user: name -> names
    chalk_texture: Texture | None = field(default=None, compare=False, repr=False)

    kind = 'prefab'

    @property
    def is_game(self) -> bool:
        return bool(self.source)

    @property
    def hash(self) -> int:
        return int(self.source, 16) if self.source.startswith('0x') else iw_hash(self.source)

    def quaternion(self) -> tuple[float, float, float, float]:
        return tuple(self.rotation)


@dataclass
class World:
    base: str = 'kino'
    inherit: bool = False     # start from the whole base level (its rooms, entities, navmesh)
    removed: list[str] = field(default_factory=list)   # base level entities taken out (0x hashes)
    meshes: list[Mesh] = field(default_factory=list)   # geometry the models and prefabs use
    models: list[Model] = field(default_factory=list)
    volumes: list[Volume] = field(default_factory=list)
    prefabs: list[Prefab] = field(default_factory=list)
    paint: navpaint.Paint = field(default_factory=navpaint.Paint)   # over the generated navmesh

    def objects(self):
        return [*self.models, *self.volumes, *self.prefabs]

    def has_piece(self, piece: str) -> bool:
        """Whether a prefab of this toolkit *piece* is placed anywhere, in prefabs too."""
        stack = list(self.prefabs)
        while stack:
            item = stack.pop()
            if item.piece == piece:
                return True
            stack += [part for part in item.parts if isinstance(part, Prefab)]
        return False


def walk(items, prefix: str = ''):
    """(full name, object) of every object and prefab part, depth first ('<Prefab>.<Part>')."""
    for item in items:
        full = f'{prefix}{item.name}'
        yield full, item
        if isinstance(item, Prefab):
            yield from walk(item.parts, full + '.')


# Format 3 files

def _vec(values, digits=4):
    return [round(float(c), digits) for c in values]


def _place_json(item) -> dict:
    out = {'position': _vec(item.position, 3), 'rotation': _vec(item.rotation, 6)}
    scale = getattr(item, 'scale', UNIT)
    if tuple(scale) != UNIT:
        out['scale'] = _vec(scale, 5)
    return out


def _common_json(item, out: dict) -> dict:
    start = {k: v for k, v in getattr(item, 'start', {}).items() if START_DEFAULTS.get(k) != v}
    if start:
        out['start'] = start
    if item.script:
        out['script'] = item.script
    if item.properties:
        out['properties'] = item.properties
    return out


def object_json(item) -> dict:
    if isinstance(item, Model):
        out = {'name': item.name}
        if item.asset:
            out['asset'] = item.asset
        else:
            out.update({'mesh': item.mesh} if item.mesh else {'game': item.game})
        out.update({'collision': item.collision, 'shape': item.shape})
        if item.padding:
            out['padding'] = round(float(item.padding), 2)
        if item.block_margin != BLOCK_MARGIN:
            out['block_margin'] = round(float(item.block_margin), 2)
        out.update(_place_json(item))
        return _common_json(item, out)
    if isinstance(item, Volume):
        out = {'name': item.name, 'volume': item.kind_of, 'position': _vec(item.position, 3),
               'rotation': _vec(item.rotation, 6), 'size': _vec(item.size, 3), 'who': item.who}
        if item.once:
            out['once'] = True
        if item.prompt:
            out['prompt'] = item.prompt
        if item.cost:
            out['cost'] = item.cost
        if item.zone:
            out['zone'] = item.zone
        if item.starting:
            out['starting'] = True
        return _common_json(item, out)
    out = {'name': item.name}
    if item.source:
        out['source'] = item.source
        for key in ('group', 'piece', 'mesh', 'game'):
            if getattr(item, key):
                out[key] = getattr(item, key)
        if item.base:
            out['base'] = True
        if item.settings:
            out['settings'] = item.settings
        if item.fields:
            out['fields'] = item.fields
        if item.links:
            out['links'] = item.links
    else:
        out['parts'] = [object_json(part) for part in item.parts]
        if item.library:
            out['library'] = item.library
        if item.piece:
            out['piece'] = item.piece   # a prefab of yours with a class of its own (debris)
        if item.links:
            out['links'] = item.links
    out.update(_place_json(item))
    return _common_json(item, out)


def _floats(values, default):
    return tuple(float(c) for c in values) if values is not None else default


def object_from_json(item: dict):
    common = {'script': str(item.get('script', '')), 'properties': dict(item.get('properties', {}))}
    place = {'position': _floats(item.get('position'), (0.0, 0.0, 0.0)),
             'rotation': _floats(item.get('rotation'), (0.0, 0.0, 0.0, 1.0))}
    if 'volume' in item:
        return Volume(str(item['name']), str(item['volume']), size=_floats(item.get('size'),
                      (100.0, 100.0, 100.0)), who=str(item.get('who', 'players')),
                      once=bool(item.get('once', False)), prompt=str(item.get('prompt', '')),
                      cost=int(item.get('cost', 0)), zone=str(item.get('zone', '')),
                      starting=bool(item.get('starting', False)), **place, **common)
    place['scale'] = _floats(item.get('scale'), UNIT)
    start = dict(item.get('start', {}))
    if any(key in item for key in ('mesh', 'game', 'asset')) and 'source' not in item:
        return Model(str(item['name']), mesh=str(item.get('mesh', '')),
                     game=str(item.get('game', '')), asset=str(item.get('asset', '')),
                     collision=str(item.get('collision', 'solid')),
                     shape=str(item.get('shape', 'mesh')), padding=float(item.get('padding', 0.0)),
                     block_margin=float(item.get('block_margin', BLOCK_MARGIN)),
                     start=start, **place, **common)
    return Prefab(str(item['name']), parts=[object_from_json(p) for p in item.get('parts', [])],
                  start=start, library=str(item.get('library', '')),
                  source=str(item.get('source', '')), group=str(item.get('group', '')),
                  piece=str(item.get('piece', '')), settings=dict(item.get('settings', {})),
                  fields=dict(item.get('fields', {})), mesh=str(item.get('mesh', '')),
                  game=str(item.get('game', '')), base=bool(item.get('base', False)),
                  links=links.clean(item.get('links', {})), **place, **common)


def _write_meshes(source: Path, meshes: list[Mesh], written: dict | None = None) \
        -> tuple[list[dict], set]:
    (source / 'meshes').mkdir(parents=True, exist_ok=True)
    (source / 'textures').mkdir(parents=True, exist_ok=True)
    items, wanted = [], set()
    written = {} if written is None else written
    for mesh in meshes:
        item = _write_mesh(source, 'meshes', mesh, written)
        item.pop('collision', None)
        item.pop('shape', None)
        items.append(item)
        wanted.add(item['file'])
        wanted.update(item['textures'])
        wanted.update(entry['file'] for entry in item.get('lightmaps', []))
    return items, wanted


def _read_meshes(source: Path, data: dict) -> list[Mesh]:
    cache: dict = {}
    return [_read_mesh(source, item, 'solid', cache) for item in data.get('meshes', [])]


def save(world: World, source: str | Path) -> dict:
    """Write *world* into a project's source folder (format 3), removing files it no longer
    uses (prefab library files in source/prefabs are left alone). Returns where each texture
    went: {texture_key: 'textures/<file>.png'} (the editor points its images there)."""
    source = Path(source)
    written: dict = {}
    meshes, wanted = _write_meshes(source, world.meshes, written)
    for folder in ('meshes', 'props', 'textures'):
        if (source / folder).is_dir():
            for old in (source / folder).iterdir():
                if old.suffix in ('.json', '.png') and f'{folder}/{old.name}' not in wanted:
                    old.unlink()
    lines = ['{', f'  "format": {FORMAT},', f'  "base": {json.dumps(world.base)},']
    if world.inherit:
        lines.append('  "inherit": true,')
    if world.removed:
        lines.append(f'  "removed": {json.dumps(sorted(world.removed))},')
    lines += _lines('meshes', meshes) + _lines('models', [object_json(m) for m in world.models])
    lines += _lines('volumes', [object_json(v) for v in world.volumes])
    lines += _lines('prefabs', [object_json(p) for p in world.prefabs], last=True) + ['}']
    (source / 'world.json').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='\n')
    navpaint.save(world.paint, source)
    return written


def base_of(source: str | Path) -> str:
    """The base level of a project's world, read without loading its meshes and textures."""
    try:
        data = json.loads((Path(source) / 'world.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return 'kino'
    return str(data.get('base', 'kino')) if isinstance(data, dict) else 'kino'


def load(source: str | Path) -> World:
    """A project's world (world.json, format 3)."""
    source = Path(source)
    try:
        data = json.loads((source / 'world.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise WorldError(f'{source / "world.json"} not found: this map has no world yet') from None
    except (OSError, ValueError) as exc:
        raise WorldError(f'cannot read world.json: {exc}') from exc
    if data.get('format') != FORMAT:
        raise WorldError(f'world.json format {data.get("format")!r} is not supported')
    world = World(str(data.get('base', 'kino')), inherit=bool(data.get('inherit', False)),
                  removed=[str(item) for item in data.get('removed', [])],
                  meshes=_read_meshes(source, data))
    try:
        for key, target in (('models', world.models), ('volumes', world.volumes),
                            ('prefabs', world.prefabs)):
            target.extend(object_from_json(item) for item in data.get(key, []))
    except (KeyError, TypeError, ValueError) as exc:
        raise WorldError(f'world.json: {exc}') from exc
    _load_chalk_images(source, world.prefabs)
    try:
        world.paint = navpaint.load(source)
    except navpaint.PaintError as exc:
        raise WorldError(str(exc)) from exc
    return world


def _load_chalk_images(source: Path, prefabs) -> None:
    for _full, item in walk(prefabs):
        if not isinstance(item, Prefab):
            continue
        image = item.settings.get(CHALK_FIELD, '')
        if isinstance(image, str) and image not in ('', 'none'):
            try:
                item.chalk_texture = read_texture(_inside(source, image))
            except (OSError, ValueError) as exc:
                raise WorldError(f'{item.name}: chalk image {image}: {exc}') from exc


# The prefab library: source/prefabs/<Name>.json (+ <Name>/meshes, <Name>/textures)

def library_names(source: str | Path) -> list[str]:
    folder = Path(source) / 'prefabs'
    return sorted(p.stem for p in folder.glob('*.json')) if folder.is_dir() else []


def save_prefab(source: str | Path, prefab: Prefab, meshes: list[Mesh]) -> Path:
    """Store *prefab* (placed at the origin) and the meshes its parts use in the library."""
    if not OBJECT_NAME_RE.fullmatch(prefab.name):
        raise WorldError(f'prefab name {prefab.name!r}: use letters, digits and _')
    folder = Path(source) / 'prefabs'
    own = folder / prefab.name
    if own.is_dir():
        shutil.rmtree(own)
    own.mkdir(parents=True)
    used = meshes_used([prefab])
    items, _wanted = _write_meshes(own, [m for m in meshes if m.name in used])
    stored = copy.deepcopy(prefab)
    stored.position, stored.rotation, stored.scale = (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), UNIT
    stored.library = ''
    path = folder / f'{prefab.name}.json'
    path.write_text(json.dumps({'format': FORMAT, 'meshes': items, 'prefab': object_json(stored)},
                               indent=1) + '\n', encoding='utf-8', newline='\n')
    return path


def load_prefab(source: str | Path, name: str) -> tuple[Prefab, list[Mesh]]:
    """A library prefab and the meshes it uses (to add to a world under their names)."""
    path = Path(source) / 'prefabs' / f'{name}.json'
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        prefab = object_from_json(data['prefab'])
        meshes = _read_meshes(path.parent / name, data)
    except (OSError, ValueError, KeyError) as exc:
        raise WorldError(f'prefab {name}: {exc}') from exc
    prefab.library = name
    return prefab, meshes


def meshes_used(items) -> set[str]:
    return {item.mesh for _full, item in walk(items) if getattr(item, 'mesh', '')}


# Format 3 checks

def validate(world: World) -> list[str]:
    """Problems that would stop the world from compiling."""
    problems = []
    if world.base not in maps.SHIPPED:
        problems.append(f'base level {world.base!r} is not one of the game\'s levels')
    problems += navpaint.check(world.paint, object_names(world))
    meshes = {mesh.name for mesh in world.meshes}
    for mesh in world.meshes:
        _check_mesh(mesh, f'mesh {mesh.name!r}', problems)
    names: dict[str, str] = {}
    for full, item in walk(world.objects()):
        label = f'{item.kind} {full!r}'
        if not OBJECT_NAME_RE.fullmatch(item.name):
            problems.append(f'{label}: names use letters, digits and _ (at most 48, starting '
                            'with a letter)')
        key = full.lower()
        if key in names:
            problems.append(f'{full!r}: two objects have this name')
        names[key] = full
        if isinstance(item, Model):
            if bool(item.mesh or item.asset) == bool(item.game):
                problems.append(f'{label}: needs either its own mesh, an asset or a game model')
            elif item.asset and not item.mesh:
                pass    # bozkit.assets.attach() resolves it when the map builds
            elif item.mesh and item.mesh not in meshes:
                problems.append(f'{label}: mesh {item.mesh!r} does not exist')
            elif item.game:
                try:
                    Instance((0, 0, 0), model=item.game).model_ref()
                except ValueError:
                    problems.append(f'{label}: game model {item.game!r} is not <group path>#0x<hash>')
                if '/weapons/' in item.game.replace('\\', '/'):
                    # A weapon's own model placed as a level model crashes the level as it loads
                    # (and is drawn far too big): seen 2026-12-10 with the Wunderwaffe and the
                    # Monkey Bomb.
                    problems.append(f'{label}: weapon models cannot be placed as models yet (the '
                                    'game crashes loading the level): remove it')
            if item.collision not in COLLISION_KINDS or item.shape not in SHAPES:
                problems.append(f'{label}: collision must be floor, solid or none and shape box or mesh')
            if not 0.0 <= item.padding <= 500.0:
                problems.append(f'{label}: box padding must be between 0 and 500 cm')
            if not 0.0 <= item.block_margin <= 500.0:
                problems.append(f'{label}: blocking margin must be between 0 and 500 cm')
        elif isinstance(item, Volume):
            if item.kind_of not in VOLUME_KINDS:
                problems.append(f'{label}: kind must be trigger, hit, use, sector, zone or portal')
            if item.kind_of == 'zone' and item.zone and not OBJECT_NAME_RE.fullmatch(item.zone):
                problems.append(f'{label}: zone names use letters, digits and _ (at most 48, '
                                'starting with a letter)')
            if item.who not in VOLUME_WHO:
                problems.append(f'{label}: who must be players, zombies or anyone')
            if min(item.size) <= 0:
                problems.append(f'{label}: size must be above zero')
        else:
            if item.is_game and item.parts:
                problems.append(f'{label}: a game prefab has no parts')
            if item.mesh and item.mesh not in meshes:
                problems.append(f'{label}: mesh {item.mesh!r} does not exist')
            if item.base and '.' in full:
                problems.append(f'{label}: the base level\'s entities cannot be prefab parts')
    map_volumes = [(full, item) for full, item in walk(world.objects())
                   if isinstance(item, Volume) and item.kind_of in MAP_VOLUMES]
    if world.inherit:   # the base level brings its floors, spawns, sectors and zones
        if map_volumes:
            problems.append(f'{map_volumes[0][0]!r}: sectors, zones and portals are for new maps '
                            '(a remix keeps the base level\'s own)')
        return sorted(set(problems), key=problems.index)
    zones: dict[str, list] = {}
    for full, item in map_volumes:
        if item.kind_of == 'zone':
            zones.setdefault(item.zone_name().lower(), []).append((full, item))
    for key, boxes in zones.items():
        others = [n for n in names if n == key and n not in {f.lower() for f, _i in boxes}]
        if others:
            problems.append(f'zone {boxes[0][1].zone_name()!r}: another object has this name')
    starting = {key for key, boxes in zones.items() if any(item.starting for _f, item in boxes)}
    if zones and len(starting) != 1:
        problems.append('one zone must be the starting zone (zone volumes: Starting zone)'
                        if not starting else
                        f'only one zone can be the starting zone, not {len(starting)}')
    flat = [item for _full, item in walk(world.objects())]
    if not any(isinstance(i, Prefab) and (i.piece == 'player_spawn' or
                                          i.source.startswith('spawn_player_')) for i in flat):
        problems.append('the world needs a player spawn')
    if not any(isinstance(i, Model) and COLLISION_PARTS.get(i.collision, ('',))[0] == 'walk'
               for i in flat):
        problems.append('the world needs a walkable model to stand on')
    return sorted(set(problems), key=problems.index)


# Format 1 and 2 -> 3

def _unique(name: str, taken: set) -> str:
    text = ''.join(c if c.isalnum() and c.isascii() else '_' for c in name).strip('_') or 'object'
    if not text[0].isalpha():
        text = 'obj_' + text
    text = text[:44]
    candidate, number = text, 1
    while candidate.lower() in taken:
        number += 1
        candidate = f'{text}_{number}'
    taken.add(candidate.lower())
    return candidate


def _start_of(script: dict) -> dict:
    full = {**SCRIPT_DEFAULTS, **script} if script else {}
    return {key: full[key] for key in START_DEFAULTS if full and full[key] != START_DEFAULTS[key]}


def from_layout(layout: Layout) -> World:
    """A world from a layout (how the templates are built): level meshes and props become models
    (sharing their mesh), placed game models become models, entities become game prefabs."""
    world = World(layout.base, inherit=layout.inherit, removed=list(layout.removed))
    taken: set = set()
    for mesh in layout.meshes + layout.props:
        world.meshes.append(dataclasses.replace(mesh, script={}))
    for mesh in layout.meshes:
        world.models.append(Model(_unique(script_of(mesh).get('name') or mesh.name, taken),
                                  mesh=mesh.name, collision=mesh.collision, shape='mesh',
                                  start=_start_of(mesh.script)))
    props = {prop.name: prop for prop in layout.props}
    for number, instance in enumerate(layout.instances):
        name = script_of(instance).get('name') or (instance.prop or f'model_{number}')
        place = {'position': tuple(instance.position), 'rotation': instance.quaternion(),
                 'scale': tuple(instance.scale), 'start': _start_of(instance.script)}
        if instance.prop:
            prop = props.get(instance.prop)
            world.models.append(Model(_unique(name, taken), mesh=instance.prop,
                                      collision=prop.collision if prop else 'solid',
                                      shape=prop.shape if prop else 'box', **place))
        else:
            world.models.append(Model(_unique(name, taken), game=instance.model,
                                      collision=instance.collision, shape=instance.shape, **place))
    for entity in layout.entities:
        base = layout.inherit and not entity.piece and not entity.group and \
            entity.source.startswith('0x')
        name = script_of(entity).get('name') or (
            f'base_{entity.source[2:]}' if base else entity.source)
        world.prefabs.append(Prefab(
            _unique(name, taken), position=tuple(entity.position), rotation=entity.quaternion(),
            scale=tuple(entity.scale), start=_start_of(entity.script), source=entity.source,
            group=entity.group, piece=entity.piece, settings=dict(entity.settings),
            fields=dict(entity.fields), mesh=entity.prop, game=entity.model, base=base,
            links=dict(entity.links),
            chalk_texture=entity.chalk_texture))
    return world


# Format 3 -> the compiler's layout

def _compose(parent, child):
    """(position, rotation, scale) of *child* (in *parent*'s space) in the world."""

    p_pos, p_rot, p_scale = parent
    c_pos, c_rot, c_scale = child
    scaled = tuple(c_pos[i] * p_scale[i] for i in range(3))
    turned = spec_fields.rotate(tuple(p_rot), scaled)
    return (tuple(p_pos[i] + turned[i] for i in range(3)), spec_fields.quat_mul(tuple(p_rot), tuple(c_rot)),
            tuple(p_scale[i] * c_scale[i] for i in range(3)))


@dataclass
class ScriptRefs:
    """The object names a map's scripts may reach: string literals ("Front_Door", "Vault.Lid")
    and the prefixes of names a script puts together ("Light_" .. i)."""
    exact: set = field(default_factory=set)
    prefixes: set = field(default_factory=set)

    def reaches(self, full: str) -> bool:
        key = full.lower()
        if key in self.exact:
            return True
        # A prefab's name reaches its parts (hide() and friends act on every part).
        parts = key.split('.')
        if any('.'.join(parts[:i]) in self.exact for i in range(1, len(parts))):
            return True
        return any(key.startswith(prefix) for prefix in self.prefixes)


_LITERAL = re.compile(r'"([A-Za-z][A-Za-z0-9_.]{0,96})"(\s*\.\.)?|\'([A-Za-z][A-Za-z0-9_.]{0,96})\'(\s*\.\.)?')


def script_references(texts) -> ScriptRefs:
    """The object names in Lua sources (texts: strings). Only objects a script can name need to
    stay changeable during play; the build bakes the rest, which keeps large maps light."""
    refs = ScriptRefs()
    for text in texts:
        for match in _LITERAL.finditer(text):
            word = (match.group(1) or match.group(3)).lower()
            joined = match.group(2) or match.group(4)
            (refs.prefixes if joined else refs.exact).add(word)
    return refs


def project_script_texts(scripts) -> list[str]:
    """A project's own Lua (not its copy of the standard library)."""
    folder = Path(scripts) if scripts else None
    if not folder or not folder.is_dir():
        return []
    return [file.read_text(encoding='utf-8', errors='replace') for file in sorted(folder.rglob('*.lua'))
            if file.relative_to(folder).parts[:1] != ('boz',)]


def world_references(world: World, texts=()) -> ScriptRefs:
    """What scripts can reach in *world*: names in its scripts (texts), in object settings (a
    setting may hold an object's name) and the targets of links."""
    values = list(texts)
    for _full, item in walk(world.objects()):
        values += [f'"{v}"' for v in getattr(item, 'properties', {}).values() if isinstance(v, str)]
        for targets in (getattr(item, 'links', None) or {}).values():
            for target in (targets if isinstance(targets, (list, tuple)) else [targets]):
                if isinstance(target, str):
                    values.append(f'"{target}"')
    return script_references(values)


def lower(world: World, refs: ScriptRefs | None = None) -> Layout:
    """The compiler's layout for a format 3 world: prefabs flattened into their parts (named
    '<Prefab>.<Part>'), every object named, and objects scripts may change marked dynamic (own
    collision, tagged walkable area): ones with a script or a class, ones a script names (refs)
    and ones marked switchable in older projects. The rest is baked into the level."""
    refs = refs or ScriptRefs()
    layout = Layout(world.base, inherit=world.inherit, removed=list(world.removed), paint=world.paint)
    meshes = {mesh.name: mesh for mesh in world.meshes}
    variants: dict[tuple, str] = {}
    used_prop_names: set = set()

    def prop_for(mesh_name: str, collision: str, shape: str) -> str:
        key = (mesh_name, collision, shape)
        if key not in variants:
            name = mesh_name
            if name in used_prop_names:
                name = f'{mesh_name[:24]}_{iw_hash(f"{collision}{shape}{mesh_name}") & 0xffff:04x}'
            used_prop_names.add(name)
            layout.props.append(dataclasses.replace(meshes[mesh_name], name=name,
                                                    collision=collision, shape=shape, script={}))
            variants[key] = name
        return variants[key]

    def script_for(full: str, item, dynamic: bool) -> dict:
        start = {**START_DEFAULTS, **getattr(item, 'start', {})}
        named = dynamic and not item.script and not any(
            start[k] != START_DEFAULTS[k] for k in START_DEFAULTS)
        dynamic = dynamic or bool(item.script) or any(
            start[k] != START_DEFAULTS[k] for k in START_DEFAULTS)
        if named and not start['blocks']:
            # Changeable only because a script names it: something that blocks walking keeps a
            # tagged walkable area (as the editor sets for scripted objects), so
            # set_blocks_walking and hide() can open it.
            if isinstance(item, Model):
                start['blocks'] = item.collision in ('block', 'solid')
            elif getattr(item, 'is_game', False):
                start['blocks'] = not start['walk_through'] and not getattr(item, 'base', False)
        return {'name': full, **start, 'dynamic': dynamic}

    def emit(item, transform, prefix: str, scripted_owner: bool) -> None:
        full = f'{prefix}{item.name}'
        position, rotation, scale = _compose(transform, (item.position, item.rotation,
                                                         getattr(item, 'scale', UNIT)))
        if isinstance(item, Model):
            script = script_for(full, item, scripted_owner or refs.reaches(full))
            if item.mesh:
                layout.instances.append(Instance(position, prop=prop_for(
                    item.mesh, item.collision, item.shape), rotation=rotation, scale=scale,
                    script=script, padding=item.padding,
                    block_margin=item.block_margin))
            else:
                layout.instances.append(Instance(position, model=item.game, collision=item.collision,
                                                 shape=item.shape, rotation=rotation, scale=scale,
                                                 script=script, padding=item.padding,
                    block_margin=item.block_margin))
        elif isinstance(item, Volume) and item.kind_of in MAP_VOLUMES:
            size = tuple(abs(item.size[i] * scale[i]) for i in range(3))
            layout.boxes.append(MapBox(item.kind_of, full, position, rotation, size,
                                       zone=item.zone_name() if item.kind_of == 'zone' else '',
                                       starting=item.starting))
        elif isinstance(item, Volume):
            size = tuple(item.size[i] * scale[i] for i in range(3))
            layout.entities.append(Placement(VOLUME_SOURCES[item.kind_of], position, rotation=rotation,
                                             scale=tuple(c / TRIGGER_SIZE for c in size),
                                             script={'name': full,
                                                     'dynamic': scripted_owner or refs.reaches(full)}))
        elif item.is_game:
            # Player spawns are found by their own names (spawn_player_1..4); everything else is
            # called what the world calls it (a base entity's name is its own already).
            name = item.source if item.piece == 'player_spawn' else full
            layout.entities.append(Placement(
                item.source, position, group=item.group, rotation=rotation, scale=scale,
                prop=prop_for(item.mesh, 'none', 'box') if item.mesh else '', model=item.game,
                fields=dict(item.fields), piece=item.piece, settings=dict(item.settings),
                chalk_texture=item.chalk_texture, links=dict(item.links),
                script=script_for(name, item, scripted_owner or refs.reaches(name))))
        elif item.piece == ZOMBIE_JUMP:
            # Only its two ends matter: they become a navmesh link (bozkit.world_compile).
            ends = {}
            for part in item.parts:
                if part.name.lower() in ('from', 'to'):
                    ends[part.name.lower()] = _compose((position, rotation, scale),
                                                       (part.position, part.rotation, UNIT))[0]
            layout.jumps.append((full, ends.get('from'), ends.get('to')))
        elif item.piece == DROPDOWN:
            # Its boxes tag the navmesh (bozkit.world_compile); its parts are built as usual,
            # so the Landing trigger tells boz.Dropdown a player came down.
            boxes = {}
            for part in item.parts:
                if isinstance(part, Volume) and part.name.lower() in ('ledge', 'landing'):
                    placed = _compose((position, rotation, scale), (part.position, part.rotation, UNIT))
                    boxes[part.name.lower()] = box_corners(placed, part.size)
            layout.drops.append(Drop(full, boxes.get('ledge'), boxes.get('landing'),
                                     bool(item.properties.get('zombies', True))))
            for part in item.parts:
                emit(part, (position, rotation, scale), full + '.', True)
        else:
            for part in item.parts:
                # Parts of a prefab scripts drive (its script, its class, a script naming it, or
                # Scripts can switch it in older projects) are switchable: own collision, a
                # tagged walkable area.
                driven = (bool(item.script) or bool(item.piece) or bool(item.start.get('switchable'))
                          or refs.reaches(full))
                emit(part, (position, rotation, scale), full + '.', scripted_owner or driven)

    origin = ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), UNIT)
    for item in world.objects():
        emit(item, origin, '', False)
    for number in range(1, LURE_POOL + 1):
        layout.entities.append(Placement(LURE_SOURCE, (0.0, -100000.0, 0.0),
                                         script={'name': LURE_POOL_NAME.format(number), 'dynamic': True}))
    return layout


OWN_CLASSES = {'debris': 'Debris', 'teleporter': 'Teleporter', 'dropdown': 'Dropdown'}   # prefabs of yours with a boz class, by piece


def describe(world: World) -> list[dict]:
    """What the Lua runtime (boz.get) needs for every object it can hand out: game prefabs,
    your prefabs, volumes and scripted models, each with its class, settings (the panel's and
    its script's), script module and, for your prefabs, parts."""
    from . import toolkit

    out = []

    def entry_of(full: str, item, owner: str) -> dict:
        entry = {'name': full, 'kind': item.kind, 'script': _module(item.script),
                 'owner': owner or ''}
        settings: dict = {}
        if isinstance(item, Volume) and item.kind_of == 'sector':
            entry.update({'class': 'Sector', 'kind': 'sector'})
        elif isinstance(item, Volume) and item.kind_of == 'lure':
            entry.update({'class': 'Lure', 'kind': 'lure'})
            settings = {key: {'value': item.properties.get(key, value)}
                        for key, value in LURE_SETTINGS.items()}
        elif isinstance(item, Volume) and item.kind_of == 'marker':
            entry.update({'class': 'Object', 'kind': 'marker'})
        elif isinstance(item, Volume):
            entry['class'] = 'Volume'
            entry.update({'volume': item.kind_of, 'who': item.who, 'once': item.once,
                          'prompt': item.prompt, 'cost': item.cost})
        elif isinstance(item, Prefab) and item.is_game:
            entry['class'] = toolkit.class_of(item.piece) if item.piece else 'Prefab'
            entry['game'] = True
            settings = toolkit.native_settings(item.piece, item.settings) if item.piece else {}
        elif isinstance(item, Prefab):
            entry['class'] = OWN_CLASSES.get(item.piece, 'Prefab')
            from .scripts import PIECE_SETTINGS   # its class's own settings, at their defaults
            settings = {prop.name: {'value': prop.default}
                        for prop in PIECE_SETTINGS.get(item.piece, ())}
            entry['parts'] = [{'name': f'{full}.{part.name}', 'part': part.name, 'kind': part.kind}
                              for part in item.parts]
            # Every entity under it (nested prefabs flattened): what hide() and friends reach.
            entry['members'] = [name for name, member in walk(item.parts, full + '.')
                                if not (isinstance(member, Prefab) and not member.is_game)]
        else:
            entry['class'] = 'Object'
        settings.update({name: {'value': value} for name, value in item.properties.items()})
        if settings:
            entry['settings'] = settings
        return entry

    zones: dict[str, dict] = {}

    def visit(items, prefix: str, owner: str, transform):
        for item in items:
            full = f'{prefix}{item.name}'
            placed = _compose(transform, (item.position, item.rotation, getattr(item, 'scale', UNIT)))
            if isinstance(item, Volume) and item.kind_of == 'zone':
                # One object per zone, whatever number of boxes it has (their places: the
                # compiler's boxes). Zone names are the map's, even for a box in a prefab.
                name = item.zone_name()
                entry = zones.get(name.lower())
                if entry is None:
                    entry = {'name': name, 'kind': 'zone', 'class': 'Zone', 'script': '',
                             'owner': owner or '', 'starting': False}
                    zones[name.lower()] = entry
                    out.append(entry)
                entry['starting'] = entry['starting'] or item.starting
                if item.script and not entry['script']:
                    entry['script'] = _module(item.script)
                if item.properties:
                    entry.setdefault('settings', {}).update(
                        {key: {'value': value} for key, value in item.properties.items()})
                continue
            if isinstance(item, Volume) and item.kind_of == 'portal':
                continue
            if isinstance(item, (Prefab, Volume)) or item.script:
                name = item.source if getattr(item, 'piece', '') == 'player_spawn' else full
                out.append(entry_of(name, item, owner))
                if isinstance(item, Volume) and item.kind_of == 'use':
                    # The game's reach is round: scripts check the box (scaled as built).
                    out[-1]['size'] = [round(abs(item.size[i] * placed[2][i]), 2) for i in range(3)]
                if isinstance(item, Prefab) and not item.is_game:
                    # It has no entity of its own: where it stands and faces, for teleports.
                    out[-1]['place'] = {'position': [round(v, 2) for v in placed[0]],
                                        'rotation': [round(v, 6) for v in placed[1]]}
            if isinstance(item, Prefab) and not item.is_game and item.piece != ZOMBIE_JUMP:
                # Its parts' events go to the nearest prefab with a script or a class of its
                # own (debris), else to this one (map scripts listen on any prefab).
                driven = bool(item.script) or bool(item.piece)
                visit(item.parts, full + '.', full if driven else (owner or full), placed)

    visit(world.objects(), '', '', ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), UNIT))
    return out


def object_names(world: World) -> list[str]:
    """Every object's name in the game, so game events can name the map's objects
    (door_opened says which door)."""
    names = {item.source if getattr(item, 'piece', '') == 'player_spawn' else full
             for full, item in walk(world.objects())}
    names |= {item.zone_name() for _full, item in walk(world.objects())
              if isinstance(item, Volume) and item.kind_of == 'zone'}
    return sorted(name for name in names if name)


def _module(script: str) -> str:
    """'prefabs/Vault.lua' -> 'prefabs.Vault' (what require() takes)."""
    if not script:
        return ''
    text = script[:-4] if script.endswith('.lua') else script
    return text.replace('/', '.').replace('\\', '.')


# Volumes compile to entities made from shipped templates (bozkit.world_compile).
TRIGGER_SOURCE = 'boz:trigger_volume'
HIT_SOURCE = 'boz:hit_volume'
USE_SOURCE = 'boz:use_volume'
LURE_SOURCE = 'boz:lure_point'
MARKER_SOURCE = 'boz:marker'   # an empty point scripts read (position, rotation): nothing in game
VOLUME_SOURCES = {'trigger': TRIGGER_SOURCE, 'hit': HIT_SOURCE, 'use': USE_SOURCE, 'lure': LURE_SOURCE,
                  'marker': MARKER_SOURCE}
# Lures scripts point anywhere (boz.lure): every map built with the SDK has these, out of sight.
LURE_POOL = 4
LURE_POOL_NAME = 'boz_lure_{}'
# A Lure point's settings (the editor's, and boz.Lure's defaults): which zombies (0 all, else the
# nearest that many), from how far (cm, 0 anywhere), what they do there ('wait' or 'attack'),
# for how long (seconds, 0 until stopped), and whether it starts switched on.
LURE_SETTINGS = {'zombies': 0, 'radius': 0.0, 'arrive': 'wait', 'seconds': 0.0, 'enabled': True}
TRIGGER_SIZE = 100.0   # centimetres: a volume's size at scale 1
WEAPON_FIELD = 'boz.weapon'   # a wall buy's weapon (Placement.fields)
CHALK_FIELD = 'boz.chalk'     # a wall buy's chalk (Placement.settings): '' auto, 'none', an image
