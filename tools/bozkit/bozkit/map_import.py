"""Turn a level from a BOZ map pack into a new map project: its own meshes, textures and game
prefabs, editable like any map made in the editor.

A source is a ``.dz`` pack, an ``.apk`` or ``.zip`` holding packs or group files, or a folder of
``.group.bin`` files (a built map mod's ``assets``). A level is found by its
``<name>_statics.group.bin``; every group in the same folder is read with it, and the game's
shared groups (ingame, fixed) supply what they reference.

What comes over:
- every model the level draws, as a mesh of the map's own (first texture of each material;
  baked lightmaps, vertex colours and blend modes are left out), placed where the level had it;
- entities the toolkit knows (player and zombie spawns, perk machines, Pack-a-Punch, the mystery
  box, the power switch, wall buys, traps, jump points, sound emitters) as game prefabs with the
  level's own settings;
- the models of other entities, as plain models where they stood.

Links between entities (doors to zones, windows to barricades, switches to traps) and scripts are
not carried over: the report lists what needs a look. The navmesh is generated again by Recast.
"""
from __future__ import annotations

import atexit
import contextlib
import math
import os
import re
import struct
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from . import blender_scene as scene
from . import (derbh, group, legacy_level, levels, native, navbuild, navigation,
               project as project_module, toolkit, world)

STATICS = '_statics.group.bin'
GEAR_PREFIXES = ('arms_', 'weapons_', 'weapon_projectiles_')
SHARED = ('ingame/ingame.group.bin', 'fixed/fixed.group.bin')
MAX_SIDE = world.MAX_TEXTURE
NAME_LIMIT = 32


class ImportError_(ValueError):
    pass


# --- sources -------------------------------------------------------------------------------

class _Folder:
    def __init__(self, root: Path) -> None:
        self.root = root

    def names(self) -> list[str]:
        return sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob('*')
                      if p.is_file())

    def read(self, path: str) -> bytes:
        try:
            return (self.root / path).read_bytes()
        except FileNotFoundError:
            raise KeyError(path) from None

    def close(self) -> None:
        pass


class _Zip:
    def __init__(self, path: Path) -> None:
        self.zip = zipfile.ZipFile(path)

    def names(self) -> list[str]:
        return [n for n in self.zip.namelist() if not n.endswith('/')]

    def read(self, path: str) -> bytes:
        try:
            return self.zip.read(path)
        except KeyError:
            raise KeyError(path) from None

    def close(self) -> None:
        self.zip.close()


class _Layered:
    """Several readers as one; inner ``.dz`` packs of a zip are opened too."""

    def __init__(self, readers) -> None:
        self.readers = readers

    def names(self) -> list[str]:
        out = []
        for reader in self.readers:
            out.extend(reader.names())
        return out

    def read(self, path: str) -> bytes:
        for reader in self.readers:
            try:
                return reader.read(path)
            except KeyError:
                continue
        raise KeyError(path)

    def close(self) -> None:
        for reader in self.readers:
            reader.close()


def open_source(path: str | Path):
    """A reader (``names()``, ``read(path)``, ``close()``) over a pack, an archive or a folder.
    Close it when done: on Windows an open archive can't be moved or deleted."""
    path = Path(path)
    if path.is_dir():
        return _Folder(path)
    if not path.is_file():
        raise ImportError_(f'{path} does not exist')
    with path.open('rb') as handle:
        magic = handle.read(4)
    if magic == b'PK\x03\x04':
        outer = _Zip(path)
        readers = [outer]
        for name in outer.names():
            if name.lower().endswith('.dz'):
                readers.append(_inner_pack(outer.read(name)))
        return _Layered(readers)
    try:
        return derbh.Pack(path)
    except ValueError:
        raise ImportError_(f'{path.name} is not a map pack, an archive or a folder') from None


_TEMP: list = []


@atexit.register
def _clean() -> None:
    for name in _TEMP:
        try:
            os.unlink(name)
        except OSError:
            pass


def _inner_pack(data: bytes):
    handle = tempfile.NamedTemporaryFile(suffix='.dz', delete=False)
    handle.write(data)
    handle.close()
    _TEMP.append(handle.name)
    return derbh.Pack(handle.name)


def find_levels(reader) -> dict[str, str]:
    """Level name -> the folder its groups are in ('' for the top), for every statics group
    and every level of the older packs (``legacy_level``)."""
    found = {}
    names = reader.names()
    for name in names:
        base = name.rsplit('/', 1)[-1]
        if base.endswith(STATICS) and not base.startswith(GEAR_PREFIXES):
            found.setdefault(base[:-len(STATICS)], name.rsplit('/', 1)[0] if '/' in name else '')
    for level, folder in legacy_level.find_levels(names).items():
        found.setdefault(level, folder)
    return dict(sorted(found.items()))


# --- import --------------------------------------------------------------------------------

@dataclass
class Report:
    level: str = ''
    meshes: int = 0
    triangles: int = 0
    textures: int = 0
    lit: int = 0        # meshes with baked lightmaps
    prefabs: dict = field(default_factory=dict)      # piece key -> count
    plain: dict = field(default_factory=dict)        # entity kind -> count, kept as models
    skipped: dict = field(default_factory=dict)      # what was left out -> count
    notes: list = field(default_factory=list)
    sky: tuple | None = None    # (sky name, {face: image} or None for Kino's) for the project's skies

    def lines(self) -> list[str]:
        out = [f'Level {self.level}: {self.meshes} meshes ({self.lit} with lightmaps), '
               f'{self.triangles} triangles, {self.textures} textures']
        if self.prefabs:
            out.append('Game prefabs: ' + ', '.join(f'{k} x{v}' for k, v in sorted(self.prefabs.items())))
        if self.plain:
            out.append('Kept as plain models: ' + ', '.join(f'{k} x{v}' for k, v in sorted(self.plain.items())))
        if self.skipped:
            out.append('Left out: ' + ', '.join(f'{k} x{v}' for k, v in sorted(self.skipped.items())))
        return out + self.notes


def _extract(reader, names, folder: Path) -> list[Path]:
    paths = []
    for name in names:
        target = folder / name.replace('/', '__')
        target.write_bytes(reader.read(name))
        paths.append(target)
    return paths


SEE_THROUGH = (1, 4)   # blend modes drawn with the texture's alpha (2, 3: glows, left out)


def _texture(item: scene.SceneTexture, max_side: int = MAX_SIDE, alpha: bool = False) -> world.Texture:
    """The world texture of a decoded game texture. *alpha*: keep its transparency (a
    see-through material); otherwise it is made opaque, as the game drew it."""
    width, height, rgba = item.width, item.height, item.rgba
    if not alpha:
        opaque = bytearray(rgba)
        opaque[3::4] = b'\xff' * (len(opaque) // 4)
        rgba = bytes(opaque)
    # The world takes power-of-two sides up to max_side: resample anything else (box filter
    # when shrinking by whole halves, else nearest).
    new_w, new_h = (min(max_side, 1 << max(2, math.ceil(math.log2(max(side, 1)))))
                    for side in (width, height))
    while width and height and width >= 2 * new_w and height >= 2 * new_h and \
            width % 2 == 0 and height % 2 == 0:
        rgba, width, height = _halve(rgba, width, height), width // 2, height // 2
    if (new_w, new_h) != (width, height) and width and height:
        out = bytearray(new_w * new_h * 4)
        for y in range(new_h):
            sy = min(height - 1, y * height // new_h)
            for x in range(new_w):
                sx = min(width - 1, x * width // new_w)
                s = (sy * width + sx) * 4
                d = (y * new_w + x) * 4
                out[d:d + 4] = rgba[s:s + 4]
        width, height, rgba = new_w, new_h, bytes(out)
    return world.Texture(width, height, world.bgra_to_rgba(rgba))


def _halve(rgba: bytes, width: int, height: int) -> bytes:
    """Each 2 x 2 block of texels averaged into one."""
    import numpy
    pixels = numpy.frombuffer(rgba, dtype=numpy.uint8).reshape(height // 2, 2, width // 2, 2, 4)
    return pixels.mean(axis=(1, 3)).round().astype(numpy.uint8).tobytes()


def _grey() -> world.Texture:
    return world.Texture(4, 4, bytes((160, 160, 160, 255)) * 16)


class _Names:
    def __init__(self) -> None:
        self.taken: set = set()

    def mesh(self, text: str) -> str:
        base = ''.join(c if c.isalnum() else '_' for c in text.lower()).strip('_') or 'mesh'
        if not base[0].isalpha():
            base = 'm_' + base
        base = base[:NAME_LIMIT - 5]
        return self._free(base)

    def object(self, text: str) -> str:
        base = ''.join(c if c.isalnum() or c == '_' else '_' for c in text).strip('_') or 'Object'
        if not base[0].isalpha():
            base = 'O_' + base
        return self._free(base[:40])

    def _free(self, base: str) -> str:
        name, n = base, 1
        while name.lower() in self.taken:
            n += 1
            name = f'{base}_{n}'
        self.taken.add(name.lower())
        return name


def _mesh_of(item: scene.SceneMesh, result: scene.SceneImport, textures: dict, name: str,
             report: Report, centred: bool = True, max_side: int = MAX_SIDE,
             lift: float | None = None, leave=frozenset()):
    """A world mesh (vertices around their centre) and that centre, or None."""
    if not item.vertices or not item.faces:
        return None
    native = [scene.from_blender(v) for v in item.vertices]
    centre = tuple(round((min(v[i] for v in native) + max(v[i] for v in native)) / 2)
                   for i in range(3)) if centred else (0, 0, 0)
    vertices = [tuple(int(round(v[i] - centre[i])) for i in range(3)) for v in native]
    if any(not -32768 <= c <= 32767 for v in vertices for c in v):
        report.skipped['meshes larger than 327 m'] = report.skipped.get('meshes larger than 327 m', 0) + 1
        return None
    count = len(item.vertices)
    uvs = list(item.uvs) if len(item.uvs) == count else [(0.0, 0.0)] * count
    colours = [tuple(c) for c in item.vertex_colours] if len(item.vertex_colours) == count else []
    uvs2 = list(item.uvs2) if len(item.uvs2) == count else []
    materials = item.material_hashes or [0]
    triangles, texture_of, lightmap_of = [], [], []
    dropped = 0
    for face, index in zip(item.faces, item.face_materials or [0] * len(item.faces)):
        material_hash = materials[index] if 0 <= index < len(materials) else 0
        material = result.materials.get(material_hash)
        if material_hash in leave:
            report.skipped['animated effect triangles'] = report.skipped.get('animated effect triangles', 0) + 1
            continue
        if material is not None and material.blend_mode in (2, 3):
            dropped += 1    # glows (added light, inverted): the world draws plain or alpha only
            continue
        triangles.append(tuple(face))
        texture_of.append((material.texture_hashes[0] if material and material.texture_hashes else 0,
                           material is not None and material.blend_mode in SEE_THROUGH))
        lightmap = material.lightmap if material is not None else 0
        lightmap_of.append((lightmap, material.stage1_mode) if lightmap in result.textures else None)
    if dropped:
        report.skipped['glow triangles (added light)'] = \
            report.skipped.get('glow triangles (added light)', 0) + dropped
    if not triangles:
        return None
    lit = any(lightmap_of)
    if lit and not uvs2:
        uvs2 = list(uvs)    # a few lightmapped models have no second set: the game reads the first
    if not lit:
        uvs2 = []
    vertices, (uvs, uvs2, colours), triangles = _fit_uvs(vertices, [uvs, uvs2, colours], triangles)
    see_through = [alpha for _hash, alpha in texture_of]
    vertices, (uvs, uvs2, colours), triangles = _lift_decals(
        vertices, [uvs, uvs2, colours], triangles, see_through,
        DECAL_LIFT if lift is None else lift)
    # See-through surfaces (fences, grates) are seen from both sides: a back face each.
    back = [tuple(reversed(t)) for t, clear in zip(triangles, see_through) if clear]
    if back:
        triangles = triangles + back
        texture_of = texture_of + [key for key, clear in zip(texture_of, see_through) if clear]
        lightmap_of = lightmap_of + [entry for entry, clear in zip(lightmap_of, see_through) if clear]
    if len(vertices) > 0xFFFF:
        report.skipped['meshes over 65535 vertices'] = report.skipped.get('meshes over 65535 vertices', 0) + 1
        return None
    slots: dict[int, int] = {}
    mesh_textures: list[world.Texture] = []
    faces = []
    for key in texture_of:
        if key not in slots:
            slots[key] = len(mesh_textures)
            texture_hash, alpha = key
            source = result.textures.get(texture_hash)
            if key not in textures:
                textures[key] = _texture(source, max_side, alpha) if source else _grey()
            mesh_textures.append(textures[key])
        faces.append(slots[key])
    lightmaps, modes, face_lightmaps, lightmap_slots = [], [], [], {}
    for entry in lightmap_of:
        if entry is None:
            face_lightmaps.append(-1)
            continue
        if entry not in lightmap_slots:
            lightmap_slots[entry] = len(lightmaps)
            if (entry[0], 'lightmap') not in textures:
                textures[(entry[0], 'lightmap')] = _texture(result.textures[entry[0]], max_side)
            lightmaps.append(textures[(entry[0], 'lightmap')])
            modes.append(entry[1])
        face_lightmaps.append(lightmap_slots[entry])
    mesh = world.Mesh(name, vertices, uvs, triangles, mesh_textures,
                      collision='floor', face_textures=faces if len(mesh_textures) > 1 else [],
                      colours=colours, uvs2=uvs2, lightmaps=lightmaps,
                      face_lightmaps=face_lightmaps if lightmaps else [],
                      lightmap_modes=modes)
    if lightmaps:
        report.lit += 1
    report.meshes += 1
    report.triangles += len(triangles)
    return mesh, centre


UV_LIMIT = 7.99


DECAL_LIFT = 2.0   # units see-through triangles stand off their surface (the old engine biased them)


def _lift_decals(vertices, layers, triangles, see_through, lift: float = DECAL_LIFT):
    """See-through triangles (decals, grime, puddles lying on walls and floors) on vertices of
    their own, moved DECAL_LIFT along their normal so they do not fight the surface under them."""
    if not any(see_through):
        return vertices, layers, triangles
    vertices = list(vertices)
    layers = [list(layer) for layer in layers]
    out = []
    for triangle, lift in zip(triangles, see_through):
        if not lift:
            out.append(triangle)
            continue
        a, b, c = (vertices[i] for i in triangle)
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        normal = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        length = math.sqrt(sum(n * n for n in normal))
        if not length:
            out.append(triangle)
            continue
        offset = tuple(int(round(n / length * lift)) for n in normal)
        moved = []
        for index in triangle:
            moved.append(len(vertices))
            vertices.append(tuple(vertices[index][i] + offset[i] for i in range(3)))
            for layer in layers:
                if layer:
                    layer.append(layer[index])
        out.append(tuple(moved))
    return vertices, layers, out


def _shift(values) -> float:
    """Whole repeats to move *values* by so they sit around 0."""
    return float(math.floor((min(values) + max(values)) / 2 + 0.5))


def _fits(uvs) -> bool:
    return all(-UV_LIMIT <= c <= UV_LIMIT for uv in uvs for c in uv)


def _fit_uvs(vertices, layers, triangles):
    """UVs within -8..8 (the game's range). *layers*: per-vertex lists carried along: the UVs,
    the second UVs and the colours (empty lists stay empty). Each UV set moves by whole repeats
    if that is enough, else each triangle gets vertices of its own, moved on its own (a triangle
    wider than 16 repeats is clamped)."""
    uv_layers = [i for i in (0, 1) if layers[i]]
    moved = list(layers)
    for i in uv_layers:
        shift = tuple(_shift([uv[k] for uv in layers[i]]) for k in range(2))
        moved[i] = [(u - shift[0], v - shift[1]) for u, v in layers[i]]
    if all(_fits(moved[i]) for i in uv_layers):
        return vertices, moved, triangles
    out_v, out_t = [], []
    out_layers = [[] for _ in layers]
    for triangle in triangles:
        base = len(out_v)
        local = {i: tuple(_shift([layers[i][v][k] for v in triangle]) for k in range(2))
                 for i in uv_layers}
        for v in triangle:
            out_v.append(vertices[v])
            for i, layer in enumerate(layers):
                if not layer:
                    continue
                if i in local:
                    u, w = layer[v][0] - local[i][0], layer[v][1] - local[i][1]
                    out_layers[i].append((max(-UV_LIMIT, min(UV_LIMIT, u)),
                                          max(-UV_LIMIT, min(UV_LIMIT, w))))
                else:
                    out_layers[i].append(layer[v])
        out_t.append((base, base + 1, base + 2))
    return out_v, out_layers, out_t


def _rotation(item: scene.SceneMesh) -> tuple:
    return tuple(round(c, 6) for c in scene.rotation_from_blender(item.rotation))


def _location(item: scene.SceneMesh) -> tuple:
    return tuple(round(c, 3) for c in scene.from_blender(item.location))


def import_level(reader, level: str, game, report: Report | None = None) -> world.World:
    """The level *level* of *reader* as a new map's world (on Kino's base level, whose game
    prefabs it places). *game* reads the game's groups (``library.open_game``)."""
    report = report or Report()
    report.level = level
    levels_found = find_levels(reader)
    if level not in levels_found:
        raise ImportError_(f'no level {level!r} in the source (found: {", ".join(levels_found) or "none"})')
    folder = levels_found[level]
    if legacy_level.is_legacy_level(set(reader.names()), folder, level):
        return _import_legacy(reader, level, folder, game, report)
    prefix = f'{folder}/' if folder else ''
    own = [n for n in reader.names()
           if n.startswith(prefix) and '/' not in n[len(prefix):] and n.endswith('.group.bin')
           and not n[len(prefix):].startswith(GEAR_PREFIXES)]
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        editable = _extract(reader, own, temp)
        shared = []
        for name in SHARED:
            for source in (reader, game):
                try:
                    data = source.read(name)
                except KeyError:
                    continue
                target = temp / ('shared__' + name.replace('/', '__'))
                target.write_bytes(data)
                shared.append(target)
                break
        result = scene.import_groups(editable, shared, include_models=True,
                                     include_navigation=False, include_portals=False)
        specs = {}
        for path in editable:
            for item, spec, category, own_name in toolkit._entities(_Folder(temp), path.name):
                specs[(str(path.resolve()), item.in_group_hash)] = (spec, category, own_name)
    out = world.World(base='kino')
    meshes_by_name: dict[str, world.Mesh] = {}
    names = _Names()
    textures: dict[int, world.Texture] = {}
    mesh_by_resource: dict[tuple, str] = {}
    entity_keys = {m.key if m.kind == 'entity' else m.parent_key for m in result.meshes
                   if m.kind in ('entity', 'badge')}
    placed_under_piece: set = set()

    # Entities first: those the toolkit knows become game prefabs.
    resolved_cache: dict[str, toolkit.Resolved | None] = {}
    overrides: list = []     # (prefab, entity key): doors drawn with the level's own model
    spawn_number = 0
    for item in result.meshes:
        if item.kind not in ('entity', 'badge'):
            continue
        found = specs.get((item.source_group, item.resource_hash))
        if not found:
            continue
        spec, category, own_name = found
        component_names = scene.component_names(spec)
        try:
            label, _details = scene.describe(spec, category)
        except (ValueError, KeyError, TypeError, struct.error):
            label = ''
        text = f'{label} {own_name}'.lower()
        if 'spawn_player' in text:
            key = 'player_spawn'
        else:
            key = next((p.key for p in toolkit.PIECES
                        if p.key != 'player_spawn' and toolkit._matches(p, spec, component_names, label, own_name)),
                       '')
        mesh_override = False
        if not key and category in toolkit.VARIANTS:
            key, mesh_override = _variant_key(game, category, spec, item.resource_hash)
        if not key:
            continue
        if key == 'player_spawn':
            spawn_number += 1
        prefab = _game_prefab(game, key, own_name, _location(item), _rotation(item), names,
                              resolved_cache, report, spawn_number, spec)
        if prefab is None:
            continue
        out.prefabs.append(prefab)
        if mesh_override:
            overrides.append((prefab, item.key if item.kind == 'entity' else item.parent_key))
        placed_under_piece.add(item.key if item.kind == 'entity' else item.parent_key)

    # Then everything drawn: level geometry and other entities' models.
    for item in result.meshes:
        if item.kind not in ('model', 'placed_model'):
            continue
        if item.source_group in [str(p) for p in shared]:
            continue
        owner = next((prefab for prefab, entity in overrides
                      if item.kind == 'placed_model' and entity in (item.key, item.parent_key)), None)
        if owner is None and item.kind == 'placed_model' and (
                item.key in placed_under_piece or item.parent_key in placed_under_piece):
            continue    # the game prefab draws its own model
        if item.kind == 'model' and (_runtime_only(item) or _is_template(item, result)):
            continue    # spawned while playing, or only placed through an entity
        key = (item.resource_hash, item.resource_index, owner is None)
        if key not in mesh_by_resource:
            made = _mesh_of(item, result, textures, names.mesh(item.display_name.split(':')[-1]),
                            report, centred=owner is None)
            if made is None:
                mesh_by_resource[key] = ''
                continue
            mesh, centre = made
            out.meshes.append(mesh)
            meshes_by_name[mesh.name] = mesh
            mesh_by_resource[key] = (mesh.name, centre)
        entry = mesh_by_resource[key]
        if not entry:
            continue
        mesh_name, centre = entry
        if owner is not None:
            owner.mesh = owner.mesh or mesh_name
            continue
        if item.kind == 'model':
            out.models.append(world.Model(names.object(mesh_name), tuple(float(c) for c in centre),
                                          mesh=mesh_name, collision='floor'))
        else:
            rotation = _rotation(item)
            scale = tuple(round(abs(c), 5) for c in scene.scale_from_blender(item.scale))
            offset = _rotate(rotation, tuple(centre[i] * scale[i] for i in range(3)))
            position = tuple(_location(item)[i] + offset[i] for i in range(3))
            prop = item.key in entity_keys or item.parent_key in entity_keys
            out.models.append(world.Model(names.object(mesh_name), position, rotation, scale,
                                          mesh=mesh_name,
                                          collision='solid' if prop else 'floor'))
            if prop:
                kind = item.category or 'prop'
                report.plain[kind] = report.plain.get(kind, 0) + 1
    report.textures = len(textures)
    if not any(p.piece == 'player_spawn' for p in out.prefabs):
        report.notes.append('No player spawn was found: place one before playing.')
    report.notes.append('Not carried over: links (doors, windows, trap switches) and scripts. '
                        'Check the map in the editor and link what needs it.')
    return out


def _game_prefab(game, key: str, own_name: str, position, rotation, names: _Names,
                 resolved_cache: dict, report: Report, spawn_number: int = 0, spec=None):
    """A game prefab of piece *key* with the level's settings (from *spec* when there is one),
    or None when the piece cannot be placed (counted in the report)."""
    if key == 'player_spawn' and spawn_number > 4:
        report.skipped['player spawns past four'] = report.skipped.get('player spawns past four', 0) + 1
        return None
    if key not in resolved_cache:
        resolved_cache[key] = toolkit.resolve(game, 'kino', key, scene._names())
    resolved = resolved_cache[key]
    if resolved is None:
        report.skipped[f'{key} (not available in the game)'] = \
            report.skipped.get(f'{key} (not available in the game)', 0) + 1
        return None
    piece = toolkit.variant_piece(key) if ':' in key else toolkit.piece(key)
    settings = dict(resolved.defaults)
    if spec is not None:
        settings.update(toolkit._defaults(piece, spec, scene._names()))
    settings_by_key = {s.key: s for s in piece.settings}
    fields = {}
    for setting_key, value in settings.items():
        setting = settings_by_key.get(setting_key)
        if setting is None:
            continue
        try:
            fields.update(toolkit.fields_for(setting, value))
        except (ValueError, TypeError):
            continue
    source = f'spawn_player_{spawn_number}' if key == 'player_spawn' else resolved.name
    report.prefabs[key] = report.prefabs.get(key, 0) + 1
    return world.Prefab(
        names.object(own_name or piece.label.replace(' ', '_')), position, rotation,
        source=source, group=resolved.group, piece=key, settings=settings, fields=fields)


# Older packs: the import brings the level's geometry only; the game's pieces are placed in the
# editor. These named entities are such pieces (their models are left out too), testSpawn the
# developers' start, which becomes the one player spawn.
LEGACY_LEFT_OUT = (r'^buyperk', r'^packapunch$', r'^pap_', r'^mystery(box|map)_', r'^generatorswitch$',
                   r'^buyweapon', r'zombiespawn', r'^trap_', r'^teleporter', r'^flytrap',
                   r'^link_.*trigger$', r'door')
# Effects the old engine animated (glows, sparks, fire, steam, beams): as still pictures they are
# planes in the air, so they are left out with the pieces.
LEGACY_EFFECTS = r'(glow|godray|lightbeam|^tesla|electric|flame|steam|^fire|wormhole|spark|smoke|_fxspawn$)'
LEGACY_START = r'^(player_?spawn|playerstart|testspawn)'
WINDOW_USES = 4           # a flat moving model placed this often is a window's boards
LEGACY_MAX_SIDE = 512     # texture sides: the pack's 1024s would make the level four times larger


def _legacy_left_out(name: str) -> bool:
    lower = name.lower()
    return any(re.search(pattern, lower) for pattern in LEGACY_LEFT_OUT)


def _flat(item: scene.SceneMesh) -> bool:
    """A model much thinner one way than the others (boards, a door leaf)."""
    if not item.vertices:
        return False
    sides = sorted(max(v[i] for v in item.vertices) - min(v[i] for v in item.vertices) for i in range(3))
    return sides[0] <= 0.15 * sides[1]


SKY_BOX = 'Sky_box'   # the editor's "Sky box" as a world name


def _legacy_sky(out: world.World, strip, level: str, report: Report, domes=()) -> None:
    """The level's sky on a box round the map: the old sky dome (*domes*: (SceneMesh, rotation),
    drawn round the eye) seen from its centre, its picture *strip* read through the dome's own
    UVs (sky.dome_faces); a level without a sky dome (*strip* None) gets Kino's sky."""
    from PIL import Image
    from . import sky
    if strip is None:
        name = 'kino'
        report.sky = (name, None)
    else:
        name = re.sub(r'[^a-z0-9_]', '_', level.lower()).strip('_')[:28] or 'imported'
        if not name[0].isalpha():
            name = 's_' + name
        picture = Image.frombytes('RGBA', (strip.width, strip.height), strip.rgba).convert('RGB')
        side = max(sky.MIN_FACE, min(sky.MAX_FACE, sky.face_size(strip.width // 4)))
        vertices, triangles, uvs = [], [], []
        for mesh, rotation in domes:
            if len(mesh.uvs) != len(mesh.vertices):
                continue
            start = len(vertices)
            vertices += [_rotate(rotation, scene.from_blender(v)) for v in mesh.vertices]
            triangles += [tuple(start + i for i in face) for face in mesh.faces]
            uvs += list(mesh.uvs)
        if triangles:
            report.sky = (name, sky.dome_faces(vertices, triangles, uvs, picture, side))
        else:   # no dome to read: the strip from the top down to the horizon
            width = strip.width
            panorama = Image.new('RGB', (width, width // 2))
            panorama.paste(picture.resize((width, width // 4)), (0, 0))
            horizon = strip.height - 1 - max(1, strip.height // 16)   # PVRTC blends the last rows
            panorama.paste(picture.crop((0, horizon, strip.width, horizon + 1)).resize(
                (width, width // 4)), (0, width // 4))
            report.sky = (name, sky.panorama_faces(panorama, side))
    low, high = [0.0] * 3, [0.0] * 3
    first = True
    for model in out.models:
        mesh = next(m for m in out.meshes if m.name == model.mesh)
        for v in mesh.vertices[::max(1, len(mesh.vertices) // 32)]:
            turned = _rotate(model.rotation, tuple(c * model.scale[0] for c in v))
            point = [model.position[i] + turned[i] for i in range(3)]
            low = point if first else [min(low[i], point[i]) for i in range(3)]
            high = point if first else [max(high[i], point[i]) for i in range(3)]
            first = False
    vertices, triangles = sky.sky_box(low, high, margin=1000.0)
    out.meshes.append(world.Mesh('sky_box', vertices, [(0.0, 0.0)] * len(vertices), triangles,
                                 [world.sky_texture(name)], collision='none'))
    out.models.append(world.Model(SKY_BOX, mesh='sky_box', collision='none'))


COPY_SHARE = 0.85   # a model with this much of its vertices on a bigger one's is a copy of it
SAME_AREA_SHARE = 0.4   # the same, for models named after the same area (a room and its LODs)
# Named as a view of an area (seen from another, its empty shell, without its stairs): a copy
# once half its vertices are on a kept model.
VIEW_NAME = r'_(from[a-z]+|empty|nostairs)(_\d+)?$'
VIEW_SHARE = 0.5


def _without_copies(placed: list, report: Report) -> list:
    """*placed* (model, mesh) without the copies: the old engine kept each area several times
    (the whole room, and parts of it as seen from each neighbouring area, an empty shell) and
    drew one at a time; drawn together they fight (light and dark flicker). A model whose
    vertices nearly all lie on a bigger model's is left out."""
    def points(model, mesh):
        scale = model.scale[0]
        out = set()
        for v in mesh.vertices:
            turned = _rotate(model.rotation, tuple(c * scale for c in v))
            out.add(tuple(round(model.position[i] + turned[i]) for i in range(3)))
        return out

    def area(name: str) -> str:
        base = re.sub(r'(_\d+)+$', '', name.lower())
        base = re.sub(r'(lod\d*|_low|_empty|_nostairs|_from[a-z]+)$', '', base)
        return base.rstrip('0123456789_')

    sets = [points(model, mesh) for model, mesh in placed]
    # By the entity's name and the model's: a room's views carry either (balconyNWalkway,
    # balconynwalkway_dstairs).
    areas = [{area(model.name), area(mesh.name)} - {''} for model, mesh in placed]
    order = sorted(range(len(placed)), key=lambda i: -len(sets[i]))
    kept = []
    for i in order:
        mine = sets[i]
        general = COPY_SHARE if not re.search(VIEW_NAME, placed[i][1].name) else VIEW_SHARE
        if len(mine) >= 3 and any(
                len(mine & sets[j]) >= (SAME_AREA_SHARE if areas[i] & areas[j]
                                        else general) * len(mine) for j in kept):
            report.skipped['copies of areas (the old engine drew one at a time)'] = \
                report.skipped.get('copies of areas (the old engine drew one at a time)', 0) + 1
            continue
        kept.append(i)
    keep = set(kept)
    return [item for i, item in enumerate(placed) if i in keep]


def _import_legacy(reader, level: str, folder: str, game, report: Report) -> world.World:
    """A level of the older packs (``legacy_level``): the models its entities place, at the
    game's scale (a quarter), moved onto the base level's walkable area, and one player spawn.
    Machines, doors, windows, traps and spawns are left for the editor."""
    names_in = [n for n in reader.names() if n.startswith(folder + '/') and n.endswith('.group.bin')
                and '/sound/' not in n]
    with tempfile.TemporaryDirectory() as temp:
        temp = Path(temp)
        paths = _extract(reader, names_in, temp)
        result = scene.import_groups(paths, include_models=True, include_collision=False,
                                     include_portals=False, include_navigation=False)
        by_hash = {}
        for item in result.meshes:
            if item.kind == 'model':
                by_hash.setdefault(item.resource_hash, item)
        dynamic = {item.resource_hash for item in result.meshes
                   if item.kind == 'model' and _runtime_only(item)}
        hashes = set(by_hash)
        trees, failed = [], 0
        script_blobs = []
        animated = set()    # materials the old engine animates (texture frames): effects
        for path, name in zip(paths, names_in):
            parsed = group.parse(path.read_bytes())
            script_blobs.append(path.read_bytes())
            for resource_type in parsed.types():
                if resource_type.class_hash == levels.MATERIAL:
                    for resource in resource_type.resources:
                        try:
                            trailer = native.decode_material(resource.body).trailer
                        except (ValueError, struct.error):
                            continue
                        if trailer[:1] == b'\x01':
                            animated.add(resource.in_group_hash)
            if any(word in name.rsplit('/', 1)[-1].lower() for word in ('dynamics', 'effects')):
                continue    # spawned while playing
            for resource_type in parsed.types():
                if resource_type.class_hash != legacy_level.ENTITY_SPEC:
                    continue
                for resource in resource_type.resources:
                    try:
                        trees.append(legacy_level.parse_entity(resource.body, resource.in_group_hash, hashes))
                    except (ValueError, struct.error):
                        failed += 1
    entity_names = legacy_level.script_names(script_blobs)
    if failed:
        report.skipped['entities not understood'] = failed
    report.level = level

    out = world.World(base='kino')
    names = _Names()
    textures: dict = {}
    meshes: dict = {}                   # model hash -> (mesh, centre) or None
    placed: list = []                   # (model, mesh)
    start = None
    mesh_names: set = set()
    # The sky dome (drawn round the eye in the old engine): the model with a wide panorama.
    panoramas = {h for h, t in result.textures.items() if t.width >= 512 and t.width >= 4 * t.height}
    sky_texture = None
    domes: list = []                    # (mesh, rotation) of the sky dome's models
    # Window boards: a flat moving model many entities place.
    uses: dict[int, int] = {}
    for tree in trees:
        for model_hash in {h for node, _p, _r in legacy_level.world_nodes(tree)
                           for models in node.renderables for h in models if h in dynamic}:
            uses[model_hash] = uses.get(model_hash, 0) + 1
    boards = {h for h, count in uses.items() if count >= WINDOW_USES and _flat(by_hash[h])}

    def leave_out(what: str) -> None:
        report.skipped[what] = report.skipped.get(what, 0) + 1

    for tree in trees:
        root_name = entity_names.get(tree.name_hash, '')
        if root_name and re.search(LEGACY_EFFECTS, root_name.lower()):
            leave_out('effects (glows, sparks, fire, steam, beams)')
            continue
        if root_name and _legacy_left_out(root_name):
            leave_out('game pieces (machines, box, doors, traps, spawns: place them in the editor)')
            continue
        for node, position, rotation in legacy_level.world_nodes(tree):
            own_name = entity_names.get(node.name_hash, '')
            scaled = tuple(c * legacy_level.UNIT for c in position)
            if own_name and re.search(LEGACY_START, own_name.lower()) and start is None:
                start = _game_prefab(game, 'player_spawn', own_name, scaled, rotation, names,
                                     {}, report, 1)
                continue
            if own_name and _legacy_left_out(own_name):
                continue
            if not node.renderables:
                continue
            if node.lod:    # levels of detail: the most detailed one is drawn
                drawn = max(node.renderables, key=lambda models: sum(len(by_hash[h].faces) for h in models))
            else:
                drawn = [h for models in node.renderables for h in models]
            for model_hash in dict.fromkeys(drawn):
                if model_hash in dynamic:
                    leave_out('moving parts (doors, debris, boards, traps: rig them in the editor)')
                    continue
                textures_used = {t for mh in by_hash[model_hash].material_hashes
                                 for t in (result.materials[mh].texture_hashes[:1] if mh in result.materials else [])}
                if textures_used & panoramas:
                    texture = next(iter(textures_used & panoramas))
                    sky_texture = sky_texture or texture
                    if texture == sky_texture:
                        domes.append((by_hash[model_hash], rotation))
                    continue    # becomes the map's sky (below)
                if model_hash in boards:
                    leave_out('window boards (place barricades in the editor)')
                    continue
                if model_hash not in meshes:
                    # The pack's own vertices (exact: meshes still meet where they met, and
                    # surfaces that lay on each other still do), the model scaled to the game's.
                    label = entity_names.get(model_hash) or own_name or f'model_{model_hash:08x}'
                    meshes[model_hash] = _mesh_of(by_hash[model_hash], result, textures,
                                                  names.mesh(label), report,
                                                  max_side=LEGACY_MAX_SIDE,
                                                  lift=DECAL_LIFT / legacy_level.UNIT,
                                                  leave=animated)
                made = meshes[model_hash]
                if made is None:
                    continue
                mesh, centre = made
                if mesh.name not in mesh_names:
                    mesh_names.add(mesh.name)
                    out.meshes.append(mesh)
                offset = _rotate(rotation, tuple(c * legacy_level.UNIT for c in centre))
                placed.append((world.Model(names.object(own_name or mesh.name),
                                           tuple(scaled[i] + offset[i] for i in range(3)),
                                           tuple(round(c, 6) for c in rotation),
                                           (legacy_level.UNIT,) * 3, mesh=mesh.name,
                                           collision='floor'), mesh))

    placed = _without_copies(placed, report)

    # Centre the level on the base level's walkable area (the navmesh grows to fit what sticks out).
    bounds = _nav_bounds(game)
    shift = (0.0, 0.0, 0.0)
    if bounds is not None and placed:
        xs, zs = [], []
        for model, mesh in placed:
            for v in mesh.vertices[::max(1, len(mesh.vertices) // 64)]:
                x, _y, z = _rotate(model.rotation, tuple(c * model.scale[0] for c in v))
                xs.append(model.position[0] + x)
                zs.append(model.position[2] + z)
        shift = ((bounds[0] + bounds[2]) / 2 - (min(xs) + max(xs)) / 2, 0.0,
                 (bounds[1] + bounds[3]) / 2 - (min(zs) + max(zs)) / 2)
    for model, mesh in placed:
        model.position = tuple(round(model.position[i] + shift[i], 3) for i in range(3))
        out.models.append(model)
    if start is not None:
        start.position = tuple(round(start.position[i] + shift[i], 3) for i in range(3))
        out.prefabs.append(start)
    if out.models:
        _legacy_sky(out, result.textures.get(sky_texture) if sky_texture is not None else None,
                    level, report, domes)
    report.textures = len(textures)
    report.notes.append('Older pack (World at War engine): geometry only, scaled to a quarter (its '
                        'units), the level centred on the base level.')
    if start is None:
        report.notes.append('No player spawn was found: place one before playing.')
    return out


def _nav_bounds(game, base: str = 'kino'):
    """The base level's navmesh bounds in game units (x0, z0, x1, z1)."""
    parsed = group.parse(game.read(f'levels/{base}/{base}_statics.group.bin'))
    for resource_type in parsed.types():
        if resource_type.class_hash == levels.NAVMESH and resource_type.resources:
            mesh = navigation.decode(resource_type.resources[0].body)
            settings = navbuild.Settings.from_raw(mesh.config.raw)
            return (settings.bmin[0] * 100, settings.bmin[2] * 100,
                    settings.bmax[0] * 100, settings.bmax[2] * 100)
    return None


_VARIANTS: dict = {}


def _variant_key(game, category: str, spec, entity_hash: int) -> tuple[str, bool]:
    """The door or barricade design for an entity: the shipped one itself, one with the same
    model, or the first design (doors then draw the level's own model)."""
    _init_variants(game)
    known = _VARIANTS.get(category, [])
    if entity_hash in known:
        return f'{category}:0x{entity_hash:08x}', False
    model = toolkit.spec_fields.model_reference(spec)
    same = next((h for h in known if model and _VARIANTS['models'].get(h) == model), None)
    if same is not None:
        return f'{category}:0x{same:08x}', False
    if not known:
        return '', False
    return f'{category}:0x{known[0]:08x}', category == 'door'


def _init_variants(game) -> None:
    if not _VARIANTS:
        for piece in toolkit.all_pieces(game):
            if ':' not in piece.key:
                continue
            kind, _, value = piece.key.partition(':')
            _VARIANTS.setdefault(kind, []).append(int(value, 16))
        _VARIANTS['models'] = {}
        for base in toolkit.maps.SHIPPED:
            for item, other, kind, _own in toolkit._entities(game, f'levels/{base}/{base}_statics.group.bin'):
                if kind in toolkit.VARIANTS:
                    _VARIANTS['models'].setdefault(item.in_group_hash, toolkit.spec_fields.model_reference(other))


def _runtime_only(item: scene.SceneMesh) -> bool:
    """A model in a group of things the level spawns while it runs (dynamics, effects)."""
    name = Path(item.source_group).name.lower()
    return 'dynamics' in name or 'effects' in name


def _is_template(item: scene.SceneMesh, result: scene.SceneImport) -> bool:
    """A model resource some entity places (drawn there, not where the resource sits)."""
    return any(other.kind == 'placed_model' and other.instance_resource_hash == item.resource_hash
               for other in result.meshes)


def _rotate(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    ix = w * vx + y * vz - z * vy
    iy = w * vy + z * vx - x * vz
    iz = w * vz + x * vy - y * vx
    iw = -x * vx - y * vy - z * vz
    return (ix * w + iw * -x + iy * -z - iz * -y,
            iy * w + iw * -y + iz * -x - ix * -z,
            iz * w + iw * -z + ix * -y - iy * -x)


def create_project(source: str | Path, folder: str | Path, mod_id: str, name: str, author: str,
                   level: str = '', game=None, version: str = '0.1.0',
                   description: str = '') -> tuple[project_module.Project, Report]:
    """A new map project at *folder* holding *level* of *source* (the only level when empty)."""
    with contextlib.closing(open_source(source)) as reader:
        return _create_project(reader, source, folder, mod_id, name, author, level, game, version,
                               description)


def _create_project(reader, source, folder, mod_id, name, author, level, game, version,
                    description) -> tuple[project_module.Project, Report]:
    found = find_levels(reader)
    if not level:
        if len(found) != 1:
            raise ImportError_('choose a level: ' + (', '.join(found) or 'the source has none'))
        level = next(iter(found))
    if game is None:
        raise ImportError_('importing needs the game data: build the asset library or install '
                           'the game files in the client')
    report = Report()
    imported = import_level(reader, level, game, report)
    try:
        created = project_module.create_project(folder, mod_id, name, author, version, description,
                                                kind='map', game=game)
    except project_module.ProjectError as exc:
        raise ImportError_(str(exc)) from None
    if report.sky is not None:
        from . import sky
        sky_name, faces = report.sky
        if faces is None:
            sky.add_sky(created.root / 'source', sky_name, game='kino')
        else:
            sky.add_sky(created.root / 'source', sky_name, faces)
    world.save(imported, created.root / 'source')
    (created.root / 'source' / 'import.txt').write_text(
        f'Imported from {Path(source).name}\n' + '\n'.join(report.lines()) + '\n',
        encoding='utf-8', newline='\n')
    return created, report
