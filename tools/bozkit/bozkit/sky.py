"""Skies: the game's cube-map sky material, and your own skies made from ordinary images.

The game draws a sky with the shader technique ``skyboxQuad`` (ingame/shaders): a material that
reads a cube texture in the direction from the eye to each pixel, so any surface with it shows a
distant sky (Kino's window panes, a sky box round a map) and fades toward the fog colour as the
fog closes in (CIwFogManager sets ``fogCol``).

A cube texture is a CIwTexture whose image is the six faces stacked (width x 6 width), cooked as
ETC1: the 23-byte texture/image header (flags 0x20004314: 0x20000000 cube), a 72-byte summary
header, then per face a 72-byte header and the face's mip levels. Each header: u8 platform 0x27,
u8 0, u16 2, u32 block size (summary: everything after the image header; face: its header and
data), u32 mip count at +12, u32 width +16, u32 height +20, twelve u32 mip sizes at +24. One byte
closes the body. Kino's sky (levels/kino/kino_skyboxes_shared) is the template and a ready sky.

A sky image may be any common layout (``layout_of`` tells which from its shape): a horizontal or
vertical cross, a strip of six, a 3 x 2 grid, or a 2:1 panorama. Faces are named right, left, up,
down, front, back (+X, -X, +Y, -Y, +Z, -Z in the game: x right, y up, z forward).
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass

from .hashing import iw_hash

KINO_SKY_GROUP = 'levels/kino/kino_skyboxes_shared.group.bin'
SKY_TECHNIQUE = iw_hash('skyboxQuad')
FACES = ('right', 'left', 'up', 'down', 'front', 'back')
CUBE_FLAG = 0x20000000
MIN_FACE, MAX_FACE = 64, 1024
HEADER = 72                      # a summary or face header
IMAGE_HEADER = 23                # the texture and image fields before the summary header

# The cube texture stores its faces as a GL cube map (+X, -X, +Y, -Y, +Z, -Z). The game's axes are
# right-handed: facing +Z (front), the viewer's right is -X. A GL cube map seen from inside is
# mirrored, so each face is stored mirrored left to right, and the right face goes to -X. Found in
# game with a labelled test sky (2026-11-15). Index = stored face.
STORE_ORDER = ('left', 'right', 'up', 'down', 'front', 'back')
STORE_TURN = {face: 0 for face in FACES}          # quarter turns clockwise before storing
STORE_FLIP = {face: True for face in FACES}       # mirrored left to right before storing


class SkyError(ValueError):
    pass


# Layouts ----------------------------------------------------------------------------------------

# Cell (column, row) of each face in a grid layout, and the grid's size in faces.
LAYOUTS = {
    'cross': ((4, 3), {'up': (1, 0), 'left': (0, 1), 'front': (1, 1), 'right': (2, 1),
                       'back': (3, 1), 'down': (1, 2)}),
    'cross_vertical': ((3, 4), {'up': (1, 0), 'left': (0, 1), 'front': (1, 1), 'right': (2, 1),
                                'down': (1, 2), 'back': (1, 3)}),
    'strip': ((6, 1), {face: (i, 0) for i, face in enumerate(FACES)}),
    'strip_vertical': ((1, 6), {face: (0, i) for i, face in enumerate(FACES)}),
    'grid': ((3, 2), {'right': (0, 0), 'left': (1, 0), 'up': (2, 0), 'down': (0, 1),
                      'front': (1, 1), 'back': (2, 1)}),
    'grid_vertical': ((2, 3), {'right': (0, 0), 'left': (1, 0), 'up': (0, 1), 'down': (1, 1),
                               'front': (0, 2), 'back': (1, 2)}),
}
LAYOUT_LABELS = {
    'cross': 'Cross (4 x 3)', 'cross_vertical': 'Cross, standing (3 x 4)',
    'strip': 'Strip of six', 'strip_vertical': 'Strip of six, standing',
    'grid': 'Grid (3 x 2)', 'grid_vertical': 'Grid, standing (2 x 3)',
    'panorama': 'Panorama (2 x 1)', 'faces': 'Six pictures',
}


def layout_of(width: int, height: int) -> str:
    """The layout a sky image's shape says, or raise SkyError."""
    if not width or not height:
        raise SkyError('the image is empty')
    ratio = width / height
    for name, wanted in (('cross', 4 / 3), ('cross_vertical', 3 / 4), ('strip', 6.0),
                         ('strip_vertical', 1 / 6), ('grid', 3 / 2), ('grid_vertical', 2 / 3),
                         ('panorama', 2.0)):
        if abs(ratio - wanted) / wanted < 0.02:
            return name
    raise SkyError(f'a {width} x {height} image is not a sky layout: use a cross (4:3 or 3:4), a '
                   'strip of six (6:1 or 1:6), a grid (3:2 or 2:3), a panorama (2:1) or six pictures')


def face_size(size: int) -> int:
    """The power of two (64-1024) closest to *size*, not above it unless it is smaller than 64."""
    side = MIN_FACE
    while side * 2 <= min(size, MAX_FACE):
        side *= 2
    return side


def faces_from(image, layout: str | None = None, size: int | None = None,
               order: dict | None = None) -> dict:
    """The six faces (PIL RGB images, square, a power of two) of a sky image. *layout*: None to
    tell it from the shape; *order*: {face: cell face} to swap cells of a grid layout."""
    image = image.convert('RGB')
    layout = layout or layout_of(*image.size)
    if layout == 'panorama':
        side = face_size(size or image.size[1] // 2)
        return panorama_faces(image, side)
    if layout not in LAYOUTS:
        raise SkyError(f'unknown sky layout {layout!r}')
    (columns, rows), cells = LAYOUTS[layout]
    cell_w, cell_h = image.size[0] // columns, image.size[1] // rows
    side = face_size(size or min(cell_w, cell_h))
    out = {}
    for face in FACES:
        column, row = cells[(order or {}).get(face, face)]
        crop = image.crop((column * cell_w, row * cell_h, (column + 1) * cell_w, (row + 1) * cell_h))
        if layout == 'cross_vertical' and face == 'back':
            crop = crop.rotate(180)            # a standing cross keeps the back face upside down
        out[face] = crop.resize((side, side))
    return out


def faces_from_files(images: dict, size: int | None = None) -> dict:
    """Six separate face pictures ({face: PIL image}) made square and the same power of two."""
    missing = [face for face in FACES if face not in images]
    if missing:
        raise SkyError('missing faces: ' + ', '.join(missing))
    side = face_size(size or min(min(img.size) for img in images.values()))
    return {face: images[face].convert('RGB').resize((side, side)) for face in FACES}


# Directions of each face's pixels: (forward axis, right axis, up axis) of the face seen from
# inside the cube, in the game's axes (y up, z forward, so -x is to the right). The up face's
# bottom edge and the down face's top edge meet the front face.
_FACE_AXES = {
    'front': ((0, 0, 1), (-1, 0, 0), (0, 1, 0)),
    'back': ((0, 0, -1), (1, 0, 0), (0, 1, 0)),
    'right': ((-1, 0, 0), (0, 0, -1), (0, 1, 0)),
    'left': ((1, 0, 0), (0, 0, 1), (0, 1, 0)),
    'up': ((0, 1, 0), (-1, 0, 0), (0, 0, -1)),
    'down': ((0, -1, 0), (-1, 0, 0), (0, 0, 1)),
}


def panorama_faces(image, side: int) -> dict:
    """The six faces of an equirectangular panorama (the middle of the image looks forward)."""
    import numpy
    from PIL import Image
    pano = numpy.asarray(image.convert('RGB'), dtype=numpy.uint8)
    height, width = pano.shape[:2]
    grid = (numpy.arange(side) + 0.5) / side * 2 - 1
    u, v = numpy.meshgrid(grid, -grid)            # u right, v up
    out = {}
    for face, (forward, right, up) in _FACE_AXES.items():
        f, r, t = (numpy.array(axis, dtype=numpy.float64) for axis in (forward, right, up))
        direction = f[None, None, :] + u[..., None] * r + v[..., None] * t
        x, y, z = direction[..., 0], direction[..., 1], direction[..., 2]
        longitude = numpy.arctan2(-x, z)                     # 0 forward, + to the right
        latitude = numpy.arctan2(y, numpy.hypot(x, z))       # + up
        px = ((longitude / (2 * math.pi) + 0.5) * width).astype(int) % width
        py = numpy.clip(((0.5 - latitude / math.pi) * height).astype(int), 0, height - 1)
        out[face] = Image.fromarray(pano[py, px], 'RGB')
    return out


def _face_directions(side: int):
    """{face: unit view directions (side x side x 3, game axes)} of a cube's faces."""
    import numpy
    grid = (numpy.arange(side) + 0.5) / side * 2 - 1
    u, v = numpy.meshgrid(grid, -grid)            # u right, v up
    out = {}
    for face, (forward, right, up) in _FACE_AXES.items():
        f, r, t = (numpy.array(axis, dtype=numpy.float64) for axis in (forward, right, up))
        direction = f[None, None, :] + u[..., None] * r + v[..., None] * t
        out[face] = direction / numpy.linalg.norm(direction, axis=-1, keepdims=True)
    return out


def dome_faces(vertices, triangles, uvs, image, side: int) -> dict:
    """The six faces of a sky dome mesh seen from its centre (the old engine drew it round the
    eye): each pixel's ray picks the dome triangle it meets and reads *image* at that point's UV
    (u wraps, v from the top). *vertices*: game axes, round the eye. Below the dome's rim the
    rim's colour carries on down, as the old engine's horizon did."""
    import numpy
    from PIL import Image
    picture = numpy.asarray(image.convert('RGB'), dtype=numpy.float64)
    height, width = picture.shape[:2]
    points = numpy.asarray(vertices, dtype=numpy.float64)
    corners = numpy.asarray(triangles, dtype=numpy.int64)
    texcoords = numpy.asarray(uvs, dtype=numpy.float64)
    lengths = numpy.linalg.norm(points, axis=1)
    rim = numpy.arcsin(numpy.clip(points[:, 1] / numpy.maximum(lengths, 1e-9), -1, 1)).min()
    lift = math.tan(min(rim + math.radians(1.0), math.radians(89.0)))
    EDGE = 1e-3                                   # rays along a shared edge hit one side

    def trace(rays):
        """(hit, u, v) of each ray against the dome (Moller-Trumbore, nearest hit)."""
        count = len(rays)
        best = numpy.full(count, numpy.inf)
        out_u, out_v = numpy.zeros(count), numpy.zeros(count)
        for a, b, c in corners:
            p0, e1, e2 = points[a], points[b] - points[a], points[c] - points[a]
            h = numpy.cross(rays, e2)
            det = h @ e1
            ok = numpy.abs(det) > 1e-9
            inv = numpy.where(ok, 1.0 / numpy.where(ok, det, 1.0), 0.0)
            s = -p0                               # the rays start at the eye (origin)
            bu = (h @ s) * inv
            q = numpy.cross(s, e1)
            bv = (rays @ q) * inv
            t = (e2 @ q) * inv
            hit = ok & (bu >= -EDGE) & (bv >= -EDGE) & (bu + bv <= 1 + EDGE) & (t > 0) & (t < best)
            if not hit.any():
                continue
            best[hit] = t[hit]
            w0 = 1 - bu[hit] - bv[hit]
            uv = (w0[:, None] * texcoords[a] + bu[hit][:, None] * texcoords[b]
                  + bv[hit][:, None] * texcoords[c])
            # A triangle across the strip's seam: bring its u values together first.
            us = texcoords[[a, b, c], 0]
            if us.max() - us.min() > 0.5:
                wrapped = numpy.where(us < 0.5, us + 1.0, us)
                uv[:, 0] = (w0 * wrapped[0] + bu[hit] * wrapped[1] + bv[hit] * wrapped[2])
            out_u[hit], out_v[hit] = uv[:, 0], uv[:, 1]
        return numpy.isfinite(best), out_u, out_v

    def sample(u, v):
        """Bilinear colours of the picture at u (wrapping) and v (clamped)."""
        x = (u % 1.0) * width - 0.5
        y = numpy.clip(v * height - 0.5, 0, height - 1)
        x0, y0 = numpy.floor(x).astype(int), numpy.floor(y).astype(int)
        fx, fy = (x - x0)[:, None], (y - y0)[:, None]
        x1, y1 = (x0 + 1) % width, numpy.minimum(y0 + 1, height - 1)
        x0 %= width
        top = picture[y0, x0] * (1 - fx) + picture[y0, x1] * fx
        bottom = picture[y1, x0] * (1 - fx) + picture[y1, x1] * fx
        return top * (1 - fy) + bottom * fy

    # Under the rim: the colour just above the rim, the same way round (a ring of samples,
    # smoothed so the dome's edges do not show as lines).
    ring_count = 2048
    angles = (numpy.arange(ring_count) + 0.5) / ring_count * 2 * math.pi
    ring_rays = numpy.stack([numpy.sin(angles), numpy.full(ring_count, lift), numpy.cos(angles)], axis=1)
    ring_hit, ring_u, ring_v = trace(ring_rays)
    ring = sample(ring_u, ring_v)
    ring[~ring_hit] = picture[-1].mean(axis=0)
    window = 48                                   # about 8 degrees each way: the old picture's
    padded = numpy.concatenate([ring[-window:], ring, ring[:window]])   # blocks do not show
    ring = numpy.median(numpy.stack([padded[i:i + ring_count] for i in range(2 * window + 1)]), axis=0)
    padded = numpy.concatenate([ring[-window:], ring, ring[:window]])
    ring = numpy.stack([padded[i:i + ring_count] for i in range(2 * window + 1)]).mean(axis=0)
    out = {}
    for face, directions in _face_directions(side).items():
        rays = directions.reshape(-1, 3)
        flat = numpy.hypot(rays[:, 0], rays[:, 2])
        above = rays[:, 1] >= flat * lift
        colours = numpy.empty((len(rays), 3))
        hit, u, v = trace(rays[above])
        part = sample(u, v)
        part[~hit] = picture[-1].mean(axis=0)
        colours[above] = part
        low = rays[~above]
        index = (numpy.arctan2(low[:, 0], low[:, 2]) % (2 * math.pi)) / (2 * math.pi) * ring_count
        colours[~above] = ring[numpy.clip(index.astype(int), 0, ring_count - 1)]
        out[face] = Image.fromarray(numpy.clip(colours, 0, 255).astype(numpy.uint8)
                                    .reshape(side, side, 3), 'RGB')
    return out


def sample_faces(faces: dict, directions):
    """Colours (N x 3 uint8) of the sky in game *directions* (N x 3), from its six faces."""
    import numpy
    directions = numpy.asarray(directions, dtype=numpy.float64)
    arrays = {face: numpy.asarray(image.convert('RGB'), dtype=numpy.uint8) for face, image in faces.items()}
    out = numpy.zeros((len(directions), 3), dtype=numpy.uint8)
    best = numpy.full(len(directions), -numpy.inf)
    which = numpy.full(len(directions), -1)
    for index, (face, (forward, _right, _up)) in enumerate(_FACE_AXES.items()):
        along = directions @ numpy.array(forward, dtype=numpy.float64)
        better = along > best
        best[better], which[better] = along[better], index
    for index, (face, (forward, right, up)) in enumerate(_FACE_AXES.items()):
        mask = which == index
        if not mask.any():
            continue
        picked = directions[mask]
        along = picked @ numpy.array(forward, dtype=numpy.float64)
        u = picked @ numpy.array(right, dtype=numpy.float64) / along
        v = picked @ numpy.array(up, dtype=numpy.float64) / along
        pixels = arrays[face]
        side = pixels.shape[0]
        column = numpy.clip(((u + 1) / 2 * side).astype(int), 0, side - 1)
        row = numpy.clip(((1 - v) / 2 * side).astype(int), 0, side - 1)
        out[mask] = pixels[row, column]
    return out


def blender_panorama(faces: dict, height: int = 256):
    """The sky as an equirectangular image (rows top first, H x 2H x 3 uint8) the way Blender's
    Environment Texture reads a direction in Blender's axes: the editor's sky material."""
    import numpy
    width = height * 2
    u = (numpy.arange(width) + 0.5) / width
    v = 1 - (numpy.arange(height) + 0.5) / height              # rows top first: v = 1 at the top
    uu, vv = numpy.meshgrid(u, v)
    theta = (0.5 - uu) * 2 * math.pi                            # Blender: u = 0.5 - atan2(y, -x) / 2pi
    latitude = (vv - 0.5) * math.pi
    bx, by, bz = -numpy.cos(theta) * numpy.cos(latitude), numpy.sin(theta) * numpy.cos(latitude), \
        numpy.sin(latitude)
    game_dirs = numpy.stack([bx, bz, -by], axis=-1).reshape(-1, 3)   # blender_scene.from_blender
    return sample_faces(faces, game_dirs).reshape(height, width, 3)


# The cube texture -------------------------------------------------------------------------------

@dataclass
class CubeLayout:
    side: int
    mips: int
    sizes: list[int]


def _mips(side: int) -> CubeLayout:
    sizes, level = [], side
    while level >= 1 and len(sizes) < 12:
        blocks = max(1, level // 4)
        sizes.append(blocks * blocks * 8)
        level //= 2
    return CubeLayout(side, len(sizes), sizes)


def cube_layout(body: bytes) -> CubeLayout:
    """The face size and mip levels of a cube texture body (raises SkyError)."""
    if len(body) < IMAGE_HEADER + HEADER * 2 or not struct.unpack_from('<I', body)[0] & CUBE_FLAG:
        raise SkyError('not a cube texture')
    mips, width, height = struct.unpack_from('<III', body, IMAGE_HEADER + 12)
    if width != height or not 1 <= mips <= 12:
        raise SkyError('unsupported cube texture header')
    return CubeLayout(width, mips, list(struct.unpack_from(f'<{mips}I', body, IMAGE_HEADER + 24)))


def _prepare(face, face_name: str, side: int):
    from PIL import Image
    image = face.convert('RGB').resize((side, side))
    if STORE_FLIP[face_name]:
        image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    for _ in range(STORE_TURN[face_name] % 4):
        image = image.transpose(Image.Transpose.ROTATE_270)
    return image


def _face_data(image, layout: CubeLayout) -> bytes:
    from . import native
    out = bytearray()
    level = image
    for index, size in enumerate(layout.sizes):
        side = max(4, layout.side >> index)
        if level.size[0] != side:
            level = image.resize((side, side))
        out += native.encode_etc1(level.tobytes(), side, side)[:size]
    return bytes(out)


def encode_cube(faces: dict, template: bytes) -> bytes:
    """A cube texture body for *faces* ({face: PIL image}, square, all one power-of-two size),
    laid out like *template* (Kino's sky texture: its header bytes are kept)."""
    cube_layout(template)              # it must be a cube texture
    side = next(iter(faces.values())).size[0]
    if side & (side - 1) or not MIN_FACE <= side <= MAX_FACE:
        raise SkyError(f'sky faces must be a power of two from {MIN_FACE} to {MAX_FACE} pixels')
    layout = _mips(side)
    face_header = template[IMAGE_HEADER + HEADER:IMAGE_HEADER + HEADER * 2]

    def header(base: bytes, block: int) -> bytes:
        out = bytearray(base)
        struct.pack_into('<I', out, 4, block)
        struct.pack_into('<III', out, 12, layout.mips, side, side)
        struct.pack_into('<12I', out, 24, *(layout.sizes + [0] * (12 - layout.mips)))
        return bytes(out)

    blocks = []
    for face in STORE_ORDER:
        data = _face_data(_prepare(faces[face], face, side), layout)
        blocks.append(header(face_header, HEADER + len(data)) + data)
    payload = b''.join(blocks)
    image_header = bytearray(template[:IMAGE_HEADER])
    struct.pack_into('<HH', image_header, 13, side, side * 6)
    total = HEADER + len(payload)
    struct.pack_into('<I', image_header, 19, total)
    summary = header(template[IMAGE_HEADER:IMAGE_HEADER + HEADER], total)
    return bytes(image_header) + summary + payload + template[-1:]


def decode_cube(body: bytes) -> dict:
    """The six faces of a cube texture (PIL RGB images, the full-size level) as seen from inside,
    like the faces encode_cube takes."""
    from PIL import Image
    from . import native
    layout = cube_layout(body)
    out, offset = {}, IMAGE_HEADER + HEADER
    for face in STORE_ORDER:
        block = struct.unpack_from('<I', body, offset + 4)[0]
        data = body[offset + HEADER:offset + HEADER + layout.sizes[0]]
        rgba = native.decode_etc1(data, layout.side, layout.side)
        image = Image.frombytes('RGBA', (layout.side, layout.side), rgba).convert('RGB')
        for _ in range(STORE_TURN[face] % 4):
            image = image.transpose(Image.Transpose.ROTATE_90)
        if STORE_FLIP[face]:
            image = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        out[face] = image
        offset += block
    return out


# The game's sky ---------------------------------------------------------------------------------

def kino_sky(read) -> tuple[bytes, bytes]:
    """Kino's sky: (cube texture body, sky material body) from the game's files."""
    from . import group, levels
    parsed = group.parse(read(KINO_SKY_GROUP))
    texture = material = None
    for resource_type in parsed.types():
        if resource_type.class_hash == levels.TEXTURE and texture is None:
            texture = resource_type.resources[0].body
        if resource_type.class_hash == levels.MATERIAL and material is None:
            material = resource_type.resources[0].body
    if texture is None or material is None:
        raise SkyError("the game's Kino sky is missing")
    return texture, material


def sky_material(template: bytes, cube_hash: int) -> bytes:
    """A sky material (Kino's sky material, shader skyboxQuad) showing the cube *cube_hash*."""
    from . import native
    material = native.decode_material(template)
    if struct.pack('<I', SKY_TECHNIQUE) not in material.trailer:
        raise SkyError('the template is not a sky material')
    material.textures = [cube_hash] + list(material.textures[1:])
    return native.encode_material(material)


def texture_name(sky: str) -> str:
    return f'boz_sky_{sky}'


def material_name(sky: str) -> str:
    return f'boz_sky_{sky}_mat'


MESH_REACH = 32767            # centimetres a mesh vertex can be from its origin


# Sky box ----------------------------------------------------------------------------------------

def sky_box(low, high, margin: float = 500.0):
    """(vertices, triangles) of a box round low..high (centimetres, game axes) grown by *margin*,
    its faces turned inward so they are seen from inside. It stays within the ±327 m a mesh can
    reach (the game draws the sky that far: checked in game at 200 m)."""
    x0, y0, z0 = (max(c - margin, -MESH_REACH) for c in low)
    x1, y1, z1 = (min(c + margin, MESH_REACH) for c in high)
    corners = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
    # Outward quads (corner indices: x*4 + y*2 + z), wound counter-clockwise from outside; the
    # inward box reverses them.
    quads = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    triangles = []
    for a, b, c, d in quads:
        triangles += [(a, c, b), (a, d, c)]
    return [tuple(int(round(v)) for v in corner) for corner in corners], triangles


# A project's skies: source/skies.json and source/skies/<name>/<face>.png ------------------------

SKIES_FILE = 'skies.json'
GAME_SKIES = {'kino': "Kino's sky"}


def load_skies(source) -> list[dict]:
    """The project's skies: [{"name", "game"} or {"name", "faces": "skies/<name>", "size"}]."""
    import json
    from pathlib import Path
    path = Path(source) / SKIES_FILE
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise SkyError(f'{SKIES_FILE}: {exc}') from None
    return [dict(item) for item in data.get('skies', []) if isinstance(item, dict)]


def save_skies(source, skies: list[dict]) -> None:
    import json
    from pathlib import Path
    path = Path(source) / SKIES_FILE
    if not skies:
        path.unlink(missing_ok=True)
        return
    path.write_text(json.dumps({'skies': skies}, indent=1, sort_keys=True) + '\n',
                    encoding='utf-8', newline='\n')


def add_sky(source, name: str, faces: dict | None = None, game: str = '') -> dict:
    """Store a sky (its faces as PNG files, or one of the game's) and list it. Replaces a sky of
    the same name. Returns its entry."""
    from pathlib import Path
    from . import world
    if not world.SKY_NAME_RE.fullmatch(name):
        raise SkyError(f'sky name {name!r}: use a-z, 0-9 and _ (starting with a letter)')
    skies = [s for s in load_skies(source) if s.get('name') != name]
    if game:
        if game not in GAME_SKIES:
            raise SkyError(f'the game has no sky {game!r}')
        entry = {'name': name, 'game': game}
    else:
        if faces is None:
            raise SkyError('a sky needs its faces or a game sky')
        folder = Path(source) / 'skies' / name
        folder.mkdir(parents=True, exist_ok=True)
        side = next(iter(faces.values())).size[0]
        for face in FACES:
            faces[face].convert('RGB').save(folder / f'{face}.png')
        entry = {'name': name, 'faces': f'skies/{name}', 'size': side}
    skies.append(entry)
    skies.sort(key=lambda s: s['name'])
    save_skies(source, skies)
    return entry


def remove_sky(source, name: str) -> None:
    import shutil
    from pathlib import Path
    save_skies(source, [s for s in load_skies(source) if s.get('name') != name])
    folder = Path(source) / 'skies' / name
    if folder.is_dir():
        shutil.rmtree(folder)


def sky_faces(source, entry: dict) -> dict:
    """The faces of one of the project's own skies ({face: PIL image})."""
    from pathlib import Path
    from PIL import Image
    folder = Path(source) / entry['faces']
    faces = {}
    for face in FACES:
        path = folder / f'{face}.png'
        if not path.is_file():
            raise SkyError(f'sky {entry["name"]}: {face}.png is missing')
        faces[face] = Image.open(path).convert('RGB')
    return faces


def faces_of(source, entry: dict, read=None) -> dict:
    """The faces of any sky of the project: its own pictures, or the game's (needs *read*)."""
    if entry.get('game'):
        if read is None:
            raise SkyError("showing the game's sky needs the game files")
        return decode_cube(kino_sky(read)[0])
    return sky_faces(source, entry)


def attach(layout, source, read) -> dict:
    """Give a world every sky of its project (scripts may switch between them); returns what the
    map's runtime data says about them. Raises SkyError."""
    used = {t.sky for m in layout.meshes for t in m.textures if t.sky}
    problems = check_skies(source, used)
    if problems:
        raise SkyError('; '.join(problems))
    names = [s['name'] for s in load_skies(source)]
    layout.skies = cubes_for(source, read, names)
    return {'names': names, 'used': sorted(used)}


def check_skies(source, used: set[str]) -> list[str]:
    """Problems: skies the map uses that are not defined, and broken sky folders."""
    problems = []
    try:
        skies = {s.get('name'): s for s in load_skies(source)}
    except SkyError as exc:
        return [str(exc)]
    for name in sorted(used):
        entry = skies.get(name)
        if entry is None:
            problems.append(f'sky {name}: not one of the map\'s skies (World tab, Sky)')
        elif not entry.get('game'):
            try:
                faces = sky_faces(source, entry)
            except SkyError as exc:
                problems.append(str(exc))
                continue
            sizes = {img.size for img in faces.values()}
            side = next(iter(sizes))[0]
            if len(sizes) != 1 or side != next(iter(sizes))[1] or side & (side - 1) \
                    or not MIN_FACE <= side <= MAX_FACE:
                problems.append(f'sky {name}: its faces must be square, one power-of-two size from '
                                f'{MIN_FACE} to {MAX_FACE}')
    return problems


def cubes_for(source, read, names) -> dict:
    """{sky name: cube texture body} for the skies *names* (the build's: every listed sky, so
    scripts can switch to any of them)."""
    template, _material = kino_sky(read)
    skies = {s.get('name'): s for s in load_skies(source)}
    out = {}
    for name in names:
        entry = skies.get(name)
        if entry is None:
            raise SkyError(f'sky {name}: not one of the map\'s skies')
        out[name] = template if entry.get('game') == 'kino' else \
            cached_cube(sky_faces(source, entry), template)
    return out


CUBE_CACHE_VERSION = 2   # raise when encode_cube or the ETC1 encoder changes


def cached_cube(faces: dict, template: bytes) -> bytes:
    """encode_cube, kept in the user's cache (~/.cache/bozkit/skies) by the faces' pixels: the
    careful ETC1 encoding takes seconds a face, and a sky rarely changes between builds."""
    import hashlib
    import os
    from pathlib import Path
    digest = hashlib.sha256(f'{CUBE_CACHE_VERSION}'.encode())
    digest.update(hashlib.sha256(template).digest())
    for face in FACES:
        image = faces[face].convert('RGB')
        digest.update(f'{face}{image.size}'.encode())
        digest.update(image.tobytes())
    folder = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'bozkit' / 'skies'
    path = folder / f'{digest.hexdigest()}.bin'
    try:
        body = path.read_bytes()
        try:
            os.utime(path)   # in use: newest, so pruning keeps it
        except OSError:
            pass
        return body
    except OSError:
        pass
    body = encode_cube(faces, template)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix('.tmp')
        temp.write_bytes(body)
        temp.replace(path)
        _prune_cache(folder)
    except OSError:
        pass   # no cache: the next build encodes again
    return body


CUBE_CACHE_KEEP = 32   # cached skies kept (the newest); each edit of a sky adds one


def _prune_cache(folder) -> None:
    """Deletes all but the CUBE_CACHE_KEEP newest cached skies."""
    entries = []
    for path in folder.glob('*.bin'):
        try:
            entries.append((path.stat().st_mtime, path))
        except OSError:
            pass
    for _when, path in sorted(entries, reverse=True)[CUBE_CACHE_KEEP:]:
        try:
            path.unlink()
        except OSError:
            pass
