"""Writable native Marmalade resources used by BOZ 1.0.11.

The editors in this module deliberately retain the source body.  Known fields are
patched in place and every unknown byte remains untouched.  Constructors produce
small synthetic resources for tests and newly-authored content.
"""
from __future__ import annotations

import io
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Sequence

if TYPE_CHECKING:
    from PIL import Image

from .hashing import iw_hash

_TEXTURE_SCAN = range(4, 40)
# Raw CIwImage formats seen in BOZ, named as Marmalade names them (channels from the most
# significant bits of a little-endian word): 0x0e ABGR_8888 (bytes R, G, B, A), 0x0a BGR_888
# (bytes R, G, B) and 0x05 16-bit (red in the top nibble, alpha in the bottom: GL RGBA4444;
# hud_icons shows its grey weapon icons in game only read this way, 2026-10-16). Evidence:
# textures that are ETC1 in blackops_etc.dz and 0x0a in blackops_gles1.dz match pixel for pixel
# in R, G, B order; a texture written as B, G, R, A showed red and blue swapped in the game
# (2026-10-10); and the tutorial's graffiti sign, 0x0e in one level and 0x05 in another, has the
# same alpha-0 background in both (00 00 ff 00 and 0x0f00; transparent, so its colour proves
# nothing). Older bozkit read B, G, R, A.
_TEXTURE_FORMATS = {0x05: (2, 'RGBA4444'), 0x0E: (4, 'ABGR8888')}
_DECODE_ONLY_FORMATS = {0x0A: (3, 'BGR888')}
_VERTS = iw_hash('CIwModelBlockVerts')
# A model block's size is 16 bits (28 + 6 bytes a vertex): the most vertices one model holds.
MAX_MODEL_VERTICES = (0xFFFF - 28) // 6
_UVS = iw_hash('CIwModelBlockGLUVs')
# Second texture-coordinate set, used by texture stage 1 (baked lightmaps). Same layout as
# CIwModelBlockGLUVs: u16 count at +6, then count s16 pairs in 1/4096 units from +10.
_UVS2 = iw_hash('CIwModelBlockGLUVs2')
_TRIS = iw_hash('CIwModelBlockGLTriList')
_COLS = iw_hash('CIwModelBlockCols')


@dataclass(frozen=True)
class TextureLayout:
    """Where a raw texture's parts are. ``CIwTexture::Serialise`` writes the texture's own fields,
    then ``CIwImage::Serialise`` at *header_offset* (u8 format, u16 flags, u16 width, u16 height,
    u16 pitch, u32), the texels at *texel_offset* = *header_offset* + 13, and then the texture's
    trailer: u8 "has mipmaps" (0 in every shipped raw texture)."""
    header_offset: int
    texel_offset: int
    pixel_format: int
    width: int
    height: int
    pitch: int
    bytes_per_pixel: int
    trailer_offset: int = 0


@dataclass(frozen=True)
class DecodedTexture:
    width: int
    height: int
    rgba: bytes
    format: str


def _unpack_rgb565(value):
    return ((value >> 11) * 255 // 31, ((value >> 5) & 63) * 255 // 63,
            (value & 31) * 255 // 31)


def decode_dxt1(data: bytes, width: int, height: int) -> bytes:
    out = bytearray(width * height * 4)
    p = 0
    for by in range(0, height, 4):
        for bx in range(0, width, 4):
            c0, c1, bits = struct.unpack_from('<HHI', data, p)
            p += 8
            a, b = _unpack_rgb565(c0), _unpack_rgb565(c1)
            if c0 > c1:
                palette = [a, b, tuple((2 * a[i] + b[i]) // 3 for i in range(3)),
                           tuple((a[i] + 2 * b[i]) // 3 for i in range(3))]
                alpha = [255] * 4
            else:
                palette = [a, b, tuple((a[i] + b[i]) // 2 for i in range(3)), (0, 0, 0)]
                alpha = [255, 255, 255, 0]
            for y in range(4):
                for x in range(4):
                    if bx + x >= width or by + y >= height:
                        continue
                    index = (bits >> (2 * (y * 4 + x))) & 3
                    target = ((by + y) * width + bx + x) * 4
                    out[target:target + 4] = bytes((*palette[index], alpha[index]))
    return bytes(out)


_ETC_MODIFIERS = ((2, 8, -2, -8), (5, 17, -5, -17), (9, 29, -9, -29),
                  (13, 42, -13, -42), (18, 60, -18, -60), (24, 80, -24, -80),
                  (33, 106, -33, -106), (47, 183, -47, -183))


def _expand4(value):
    return value * 17


def _expand5(value):
    return (value << 3) | (value >> 2)


def _signed3(value):
    return value - 8 if value & 4 else value


def decode_etc1(data: bytes, width: int, height: int) -> bytes:
    out = bytearray(width * height * 4)
    p = 0
    for by in range(0, height, 4):
        for bx in range(0, width, 4):
            block = int.from_bytes(data[p:p + 8], 'big')
            p += 8
            high, low = block >> 32, block & 0xffffffff
            if high & 2:
                r1, g1, b1 = (high >> 27) & 31, (high >> 19) & 31, (high >> 11) & 31
                r2 = max(0, min(31, r1 + _signed3((high >> 24) & 7)))
                g2 = max(0, min(31, g1 + _signed3((high >> 16) & 7)))
                b2 = max(0, min(31, b1 + _signed3((high >> 8) & 7)))
                colours = ((_expand5(r1), _expand5(g1), _expand5(b1)),
                           (_expand5(r2), _expand5(g2), _expand5(b2)))
            else:
                colours = (((_expand4((high >> 28) & 15)), _expand4((high >> 20) & 15),
                            _expand4((high >> 12) & 15)),
                           (_expand4((high >> 24) & 15), _expand4((high >> 16) & 15),
                            _expand4((high >> 8) & 15)))
            tables = ((high >> 5) & 7, (high >> 2) & 7)
            flip = high & 1
            for y in range(4):
                for x in range(4):
                    if bx + x >= width or by + y >= height:
                        continue
                    sub = int(y >= 2) if flip else int(x >= 2)
                    bit = x * 4 + y
                    index = ((low >> bit) & 1) | (((low >> (bit + 16)) & 1) << 1)
                    modifier = _ETC_MODIFIERS[tables[sub]][index]
                    rgb = tuple(max(0, min(255, channel + modifier)) for channel in colours[sub])
                    target = ((by + y) * width + bx + x) * 4
                    out[target:target + 4] = bytes((*rgb, 255))
    return bytes(out)


PVRTC_4BPP = (0x8C00, 0x8C02)   # GL_COMPRESSED_RGB(A)_PVRTC_4BPPV1_IMG


def _pvrtc_index(bx, by, blocks_x: int, blocks_y: int):
    """Where block (bx, by) sits: y and x bits interleaved (y first) up to the smaller side,
    then the rest of the longer side's bits."""
    smaller = min(blocks_x, blocks_y)
    index = bx * 0
    bit, shift = 1, 0
    while bit < smaller:
        index = index | ((by & bit) << shift) | ((bx & bit) << (shift + 1))
        bit <<= 1
        shift += 1
    rest = (by if blocks_x < blocks_y else bx) >> shift
    return index | (rest << (2 * shift))


def decode_pvrtc4(data: bytes, width: int, height: int) -> bytes:
    """PVRTC 4 bits a texel (the iOS packs): per 4 x 4 block two colours, blended from the four
    nearest blocks, and a 2-bit weight between them per texel. Needs numpy."""
    import numpy
    blocks_x, blocks_y = max(2, width // 4), max(2, height // 4)
    words = numpy.frombuffer(data, dtype='<u4', count=blocks_x * blocks_y * 2).reshape(-1, 2)
    by, bx = numpy.mgrid[0:blocks_y, 0:blocks_x]
    order = _pvrtc_index(bx, by, blocks_x, blocks_y)
    modulation = words[order, 0].astype(numpy.int64)
    colour = words[order, 1].astype(numpy.int64)

    def channels(opaque, solid, clear):
        out = numpy.where(opaque[..., None], numpy.stack(solid, -1), numpy.stack(clear, -1))
        return out.astype(numpy.float64) * numpy.array([255 / 31, 255 / 31, 255 / 31, 255 / 15])

    c = colour
    first = channels(c & 0x8000 != 0,
                     ((c & 0x7C00) >> 10, (c & 0x3E0) >> 5, (c & 0x1E) | ((c & 0x1E) >> 4), c * 0 + 15),
                     (((c & 0xF00) >> 7) | ((c & 0xF00) >> 11), ((c & 0xF0) >> 3) | ((c & 0xF0) >> 7),
                      ((c & 0xE) << 1) | ((c & 0xE) >> 2), (c & 0x7000) >> 11))
    second = channels(c & 0x80000000 != 0,
                      ((c & 0x7C000000) >> 26, (c & 0x3E00000) >> 21, (c & 0x1F0000) >> 16, c * 0 + 15),
                      (((c & 0xF000000) >> 23) | ((c & 0xF000000) >> 27),
                       ((c & 0xF00000) >> 19) | ((c & 0xF00000) >> 23),
                       ((c & 0xF0000) >> 15) | ((c & 0xF0000) >> 19), (c & 0x70000000) >> 27))

    def upscale(image):
        # Each block's colour sits at its centre; texels between centres blend (wrapping).
        def axis(size, count):
            position = (numpy.arange(size) - 2) / 4.0
            low = numpy.floor(position).astype(int)
            return low % count, (low + 1) % count, position - low
        x0, x1, tx = axis(width, blocks_x)
        y0, y1, ty = axis(height, blocks_y)
        tx, ty = tx[None, :, None], ty[:, None, None]
        top = image[y0][:, x0] * (1 - tx) + image[y0][:, x1] * tx
        bottom = image[y1][:, x0] * (1 - tx) + image[y1][:, x1] * tx
        return top * (1 - ty) + bottom * ty

    a, b = upscale(first), upscale(second)
    ys, xs = numpy.mgrid[0:height, 0:width]
    own = (ys // 4 % blocks_y, xs // 4 % blocks_x)
    value = (modulation[own] >> (2 * ((ys % 4) * 4 + xs % 4))) & 3
    punch = (colour[own] & 1) != 0
    weight = numpy.where(punch, numpy.array([0, 4, 4, 8])[value], numpy.array([0, 3, 5, 8])[value]) / 8.0
    out = a + (b - a) * weight[..., None]
    out[..., 3] = numpy.where(punch & (value == 2), 0, out[..., 3])
    return numpy.clip(numpy.rint(out), 0, 255).astype(numpy.uint8).tobytes()


def _etc1_halves(flip: int):
    """(y, x) of the 8 texels of each half of a block: left/right, or top/bottom when flipped."""
    if flip:
        return [[(y, x) for y in range(half * 2, half * 2 + 2) for x in range(4)] for half in range(2)]
    return [[(y, x) for y in range(4) for x in range(half * 2, half * 2 + 2)] for half in range(2)]


def _etc1_fit(texels, colours, modifiers):
    """For texels (k, 8, 3) and candidate base colours (k, C, 3, already 8-bit): the error
    (k, C), best table (k, C) and texel indices (k, C, 8) of each candidate."""
    import numpy
    tried = numpy.clip(colours[:, :, None, None, :] + modifiers[None, None, :, :, None], 0, 255)
    error = ((texels[:, None, :, None, None, :] - tried[:, :, None, :, :, :]) ** 2).sum(axis=-1)
    index = error.argmin(axis=-1)                       # (k, C, 8, tables)
    total = error.min(axis=-1).sum(axis=2)              # (k, C, tables)
    table = total.argmin(axis=-1)                       # (k, C)
    best = numpy.take_along_axis(total, table[..., None], axis=-1)[..., 0]
    chosen = numpy.take_along_axis(index, table[:, :, None, None], axis=3)[..., 0]
    return best, table, chosen


def encode_etc1(rgb, width: int, height: int) -> bytes:
    """ETC1 blocks for RGB texels (bytes, width x height x 3; sides multiples of 4), the way
    decode_etc1 reads them. Each block takes the best of four ways: halves side by side or one
    above the other, each with two 4-bit colours (individual) or a 5-bit colour and a 3-bit
    difference (differential, finer steps for smooth pictures such as skies); each half's colour
    is searched round its mean, then its modifier table and texel indices. Needs numpy."""
    import numpy
    pixels = numpy.frombuffer(bytes(rgb), dtype=numpy.uint8).reshape(height, width, 3).astype(numpy.int32)
    blocks = pixels.reshape(height // 4, 4, width // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(-1, 4, 4, 3)
    modifiers = numpy.array(_ETC_MODIFIERS, dtype=numpy.int32)
    # The mean's colour and its neighbours along each axis and the diagonals that keep the hue
    # (as good as all 27 neighbours on skies and textures, in half the time).
    steps = numpy.array([(0, 0, 0), (1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1),
                         (0, 0, -1), (1, 1, 1), (-1, -1, -1), (1, 1, 0), (-1, -1, 0), (0, 1, 1),
                         (0, -1, -1), (1, 0, 1), (-1, 0, -1)], dtype=numpy.int32)
    count = len(blocks)
    best_error = numpy.full(count, numpy.iinfo(numpy.int64).max, dtype=numpy.int64)
    best_high = numpy.zeros(count, dtype=numpy.uint64)
    best_low = numpy.zeros(count, dtype=numpy.uint64)
    chunk = 256
    for flip in (0, 1):
        places = _etc1_halves(flip)
        ys = numpy.array([[y for y, _x in half] for half in places])
        xs = numpy.array([[x for _y, x in half] for half in places])
        bits = (xs * 4 + ys).astype(numpy.uint64)                                # (2, 8)
        for start in range(0, count, chunk):
            part = blocks[start:start + chunk]
            k = len(part)
            texels = part[:, ys, xs, :]                                          # (k, 2, 8, 3)
            mean = texels.mean(axis=2)                                           # (k, 2, 3)
            results = []
            # Individual: two 4-bit colours, each half on its own.
            fits = []
            for half in range(2):
                base = numpy.clip(numpy.rint(mean[:, half] / 17.0).astype(numpy.int32)[:, None, :]
                                  + steps[None], 0, 15)                            # (k, 27, 3)
                error, table, chosen = _etc1_fit(texels[:, half], base * 17, modifiers)
                pick = error.argmin(axis=1)
                rows = numpy.arange(k)
                fits.append((error[rows, pick], table[rows, pick], chosen[rows, pick], base[rows, pick]))
            (e1, t1, c1, b1), (e2, t2, c2, b2) = fits
            high = ((b1[:, 0].astype(numpy.uint64) << 28) | (b2[:, 0].astype(numpy.uint64) << 24) |
                    (b1[:, 1].astype(numpy.uint64) << 20) | (b2[:, 1].astype(numpy.uint64) << 16) |
                    (b1[:, 2].astype(numpy.uint64) << 12) | (b2[:, 2].astype(numpy.uint64) << 8))
            results.append((e1 + e2, high, t1, t2, c1, c2))
            # Differential: a 5-bit colour and the second within -4..3 of it.
            def expand(c5):
                return (c5 << 3) | (c5 >> 2)
            base = numpy.clip(numpy.rint(mean[:, 0] * 31 / 255.0).astype(numpy.int32)[:, None, :]
                              + steps[None], 0, 31)
            error, table, chosen = _etc1_fit(texels[:, 0], expand(base), modifiers)
            pick = error.argmin(axis=1)
            rows = numpy.arange(k)
            e1, t1, c1, b1 = error[rows, pick], table[rows, pick], chosen[rows, pick], base[rows, pick]
            wanted = numpy.rint(mean[:, 1] * 31 / 255.0).astype(numpy.int32)[:, None, :] + steps[None]
            second = numpy.clip(b1[:, None, :] + numpy.clip(wanted - b1[:, None, :], -4, 3), 0, 31)
            error, table, chosen = _etc1_fit(texels[:, 1], expand(second), modifiers)
            pick = error.argmin(axis=1)
            e2, t2, c2, b2 = error[rows, pick], table[rows, pick], chosen[rows, pick], second[rows, pick]
            delta = (b2 - b1) & 7
            high = ((b1[:, 0].astype(numpy.uint64) << 27) | (delta[:, 0].astype(numpy.uint64) << 24) |
                    (b1[:, 1].astype(numpy.uint64) << 19) | (delta[:, 1].astype(numpy.uint64) << 16) |
                    (b1[:, 2].astype(numpy.uint64) << 11) | (delta[:, 2].astype(numpy.uint64) << 8) |
                    numpy.uint64(2))
            results.append((e1 + e2, high, t1, t2, c1, c2))
            for error, high, t1, t2, c1, c2 in results:
                high = high | (t1.astype(numpy.uint64) << 5) | (t2.astype(numpy.uint64) << 2) | \
                    numpy.uint64(flip)
                low = numpy.zeros(k, dtype=numpy.uint64)
                for half, chosen in enumerate((c1, c2)):
                    chosen = chosen.astype(numpy.uint64)
                    for n in range(8):
                        bit = bits[half, n]
                        low |= (chosen[:, n] & numpy.uint64(1)) << bit
                        low |= ((chosen[:, n] >> numpy.uint64(1)) & numpy.uint64(1)) << (bit + numpy.uint64(16))
                where = slice(start, start + k)
                better = error < best_error[where]
                best_error[where] = numpy.where(better, error, best_error[where])
                best_high[where] = numpy.where(better, high, best_high[where])
                best_low[where] = numpy.where(better, low, best_low[where])
    words = (best_high << numpy.uint64(32)) | best_low
    return words.astype('>u8').tobytes()


def replace_cooked_etc1(body: bytes, image) -> bytes:
    """A cooked ETC1 CIwTexture (one level of detail) with its picture replaced by *image* (PIL,
    resized to the texture's size); the header and trailer stay byte for byte."""
    mip_count, width, height = struct.unpack_from('<III', body, 35)
    if body[23] != 0x27 or mip_count != 1:
        raise ValueError('not a single-level cooked ETC1 texture')
    size = struct.unpack_from('<I', body, 47)[0]
    data_offset = 23 + 0x48
    rgb = image.convert('RGB').resize((width, height)).tobytes()
    blocks = encode_etc1(rgb, width, height)
    if len(blocks) != size:
        raise ValueError('ETC1 size mismatch')
    return body[:data_offset] + blocks + body[data_offset + size:]


def decode_texture_rgba(body: bytes) -> DecodedTexture:
    """Decode raw, DXT1, or ETC1 texture data without a third-party image library."""
    try:
        layout = texture_layout(body)
    except ValueError:
        layout = None
    if layout is not None:
        raw = body[layout.texel_offset:layout.texel_offset + layout.pitch * layout.height]
        if layout.pixel_format == 0x0a:
            rgba = bytearray()
            for red, green, blue in struct.iter_unpack('3B', raw):
                rgba += bytes((red, green, blue, 255))
            return DecodedTexture(layout.width, layout.height, bytes(rgba), 'BGR888')
        if layout.pixel_format == 0x0e:
            return DecodedTexture(layout.width, layout.height, bytes(raw), 'ABGR8888')
        # 16-bit texels upload as GL RGBA4444: red in the top nibble, alpha in the bottom (checked
        # against the HUD: hud_icons shows its grey icons only this way round).
        rgba = bytearray()
        for (value,) in struct.iter_unpack('<H', raw):
            rgba += bytes(((value >> 12) * 17, (value >> 8 & 15) * 17, (value >> 4 & 15) * 17,
                           (value & 15) * 17))
        return DecodedTexture(layout.width, layout.height, bytes(rgba), 'RGBA4444')
    if len(body) < 95:
        raise ValueError('unsupported CIwTexture layout')
    mip_count, width, height = struct.unpack_from('<III', body, 35)
    # Native constructor 0x4a24c7b4 allocates a fixed 0x48-byte platform
    # header, with twelve size slots at +0x18 and data at +0x48.
    # That header starts at body+23, so blocks start at 95, not 79.
    if not 1 <= mip_count <= 12:
        raise ValueError('invalid cooked CIwTexture mip table')
    mip_sizes = struct.unpack_from(f'<{mip_count}I', body, 47)
    data_offset = 23 + 0x48
    if body[23] == 0x21 and struct.unpack_from('<I', body, 31)[0] in PVRTC_4BPP:
        # Cooked for iOS: PVRTC, 4 bits a texel, at least 8 x 8.
        size = max(width, 8) * max(height, 8) // 2
        if mip_sizes[0] != size or data_offset + sum(mip_sizes) > len(body):
            raise ValueError('invalid cooked PVRTC CIwTexture dimensions')
        rgba = decode_pvrtc4(body[data_offset:data_offset + size], width, height)
        # PVRTC is square: a smaller picture was tiled to fill it; keep the picture's own size.
        source_w, source_h = struct.unpack_from('<HH', body, 13)
        if 0 < source_w <= width and 0 < source_h <= height and (source_w, source_h) != (width, height):
            rows = [rgba[y * width * 4:(y * width + source_w) * 4] for y in range(source_h)]
            return DecodedTexture(source_w, source_h, b''.join(rows), 'PVRTC4')
        return DecodedTexture(width, height, rgba, 'PVRTC4')
    size = ((width + 3) // 4) * ((height + 3) // 4) * 8
    if (not width or not height or mip_sizes[0] != size
            or data_offset + sum(mip_sizes) > len(body)):
        raise ValueError('invalid cooked CIwTexture dimensions')
    payload = body[data_offset:data_offset + size]
    if body[23] == 0x34:
        return DecodedTexture(width, height, decode_dxt1(payload, width, height), 'DXT1')
    if body[23] == 0x27:
        return DecodedTexture(width, height, decode_etc1(payload, width, height), 'ETC1')
    raise ValueError('unsupported cooked CIwTexture platform')


def texture_layout(body: bytes) -> TextureLayout:
    """Locate the image header, texels and trailer of a serialized raw ``CIwTexture``."""
    for off in _TEXTURE_SCAN:
        if off + 13 > len(body):
            break
        width, height, pitch = struct.unpack_from('<HHH', body, off + 3)
        if not width or not height or pitch % width:
            continue
        bpp = pitch // width
        texel_offset = off + 13
        trailer_offset = texel_offset + pitch * height
        pixel_format = body[off]
        known = _TEXTURE_FORMATS.get(pixel_format) or _DECODE_ONLY_FORMATS.get(pixel_format)
        flags = struct.unpack_from('<H', body, off + 1)[0]
        if known is not None and known[0] == bpp and not flags & 6 and \
                trailer_offset + 1 == len(body):
            return TextureLayout(off, texel_offset, pixel_format, width, height, pitch, bpp,
                                 trailer_offset)
    raise ValueError('unsupported CIwTexture layout')


def decode_texture(body: bytes) -> Image.Image:
    """Decode the writable raw texture layouts used by BOZ."""
    from PIL import Image

    layout = texture_layout(body)
    raw = body[layout.texel_offset:layout.trailer_offset]
    if layout.pixel_format in (0x05, 0x0A):
        decoded = decode_texture_rgba(body)
        return Image.frombytes('RGBA', (decoded.width, decoded.height), decoded.rgba)
    if layout.pixel_format == 0x0E:
        return Image.frombytes('RGBA', (layout.width, layout.height), raw, 'raw', 'RGBA',
                               layout.pitch, 1)
    raise ValueError(f'unsupported CIwImage pixel format {layout.pixel_format:#04x}')


def _rgba4444(image: Image.Image) -> bytes:
    out = bytearray()
    raw = image.convert('RGBA').tobytes()
    for index in range(0, len(raw), 4):
        red, green, blue, alpha = ((channel * 15 + 127) // 255 for channel in raw[index:index + 4])
        out += struct.pack('<H', (red << 12) | (green << 8) | (blue << 4) | alpha)
    return bytes(out)


def encode_texture(image: Image.Image, source: bytes | None = None,
                   bytes_per_pixel: int | None = None) -> bytes:
    """Encode an image, optionally retaining an existing texture's unknown header bytes.

    When *source* is supplied its pixel format is retained unless *bytes_per_pixel* is
    explicit.  Dimensions, pitch, and the texel tail are updated; all other header
    fields remain byte-identical.
    """
    layout = texture_layout(source) if source is not None else None
    bpp = bytes_per_pixel or (layout.bytes_per_pixel if layout else 4)
    if bpp not in (2, 4):
        raise ValueError('texture bytes_per_pixel must be 2 (RGBA4444) or 4 (ABGR8888)')
    width, height = image.size
    if not 0 < width <= 8192 or not 0 < height <= 8192:
        raise ValueError('texture dimensions must be between 1 and 8192')
    if bpp == 2:
        texels = _rgba4444(image)
    else:
        texels = image.convert('RGBA').tobytes()
    if source is None:
        off = 4
        header = bytearray(off + 13)
        trailer = b'\0'  # no mipmaps
    else:
        header = bytearray(source[:layout.texel_offset])
        off = layout.header_offset
        trailer = source[layout.trailer_offset:]
    header[off] = 0x05 if bpp == 2 else 0x0E
    struct.pack_into('<HHH', header, off + 3, width, height, width * bpp)
    return bytes(header) + texels + trailer


def encode_texture_png(png: str | Path | bytes, source: bytes | None = None,
                       bytes_per_pixel: int | None = None) -> bytes:
    """Import a PNG file or PNG bytes into a ``CIwTexture`` body."""
    from PIL import Image

    if isinstance(png, (str, Path)):
        with Image.open(png) as image:
            return encode_texture(image, source, bytes_per_pixel)
    with Image.open(io.BytesIO(png)) as image:
        return encode_texture(image, source, bytes_per_pixel)


@dataclass
class Material:
    same_as_default: bool
    flags: int
    unknown: bytes = b'\0\0\0\0'
    colours: list[tuple[int, int, int, int]] = field(default_factory=list)
    textures: list[int] = field(default_factory=list)
    trailer: bytes = b''


def decode_material(body: bytes) -> Material:
    """Decode a material while retaining unrecognized header and trailer bytes."""
    if len(body) < 5:
        raise ValueError('truncated CIwMaterial')
    same = bool(body[0])
    flags = struct.unpack_from('<I', body, 1)[0]
    if same:
        if len(body) < 9:
            raise ValueError('truncated compact CIwMaterial texture reference')
        # Serialise initializes its reference destination to this+0x2c (texture 0).
        # Only the full-record branch changes it to this+0x54 (shader technique).
        return Material(same, flags, textures=[struct.unpack_from('<I', body, 5)[0]],
                        trailer=bytes(body[9:]))
    if len(body) < 29:
        raise ValueError('truncated CIwMaterial')
    unknown = bytes(body[5:9])
    colours = [tuple(body[p:p + 4]) for p in range(9, 25, 4)]
    count = struct.unpack_from('<I', body, 25)[0]
    end = 29 + count * 4
    if end > len(body):
        raise ValueError('truncated CIwMaterial texture list')
    textures = list(struct.unpack_from(f'<{count}I', body, 29)) if count else []
    return Material(False, flags, unknown, colours, textures, bytes(body[end:]))


def encode_material(material: Material) -> bytes:
    """Encode a material including all retained unknown data."""
    out = bytearray([int(material.same_as_default)])
    out += struct.pack('<I', material.flags)
    if material.same_as_default:
        if len(material.textures) != 1:
            raise ValueError('compact material requires exactly one texture reference')
        return bytes(out) + struct.pack('<I', material.textures[0]) + material.trailer
    if len(material.unknown) != 4 or len(material.colours) != 4:
        raise ValueError('material requires four unknown header bytes and four RGBA colours')
    out += material.unknown
    for colour in material.colours:
        if len(colour) != 4 or any(not 0 <= channel <= 255 for channel in colour):
            raise ValueError('material colours must be four 8-bit RGBA tuples')
        out += bytes(colour)
    out += struct.pack('<I', len(material.textures))
    out += b''.join(struct.pack('<I', value) for value in material.textures)
    return bytes(out) + material.trailer


@dataclass
class Model:
    vertices: list[tuple[int, int, int]]
    triangles: list[tuple[int, int, int]]
    uvs: list[tuple[float, float]] = field(default_factory=list)
    raw_triangles: list[tuple[int, int, int]] = field(default_factory=list, repr=False,
                                                               compare=False)
    position_remap: list[int] = field(default_factory=list, repr=False, compare=False)
    face_materials: list[int] = field(default_factory=list, compare=False)
    vertex_colours: list[tuple[int, int, int, int]] = field(default_factory=list,
                                                                  compare=False)
    uvs2: list[tuple[float, float]] = field(default_factory=list, compare=False)


def _block(body: bytes, block_hash: int) -> int:
    signature = struct.pack('<I', block_hash)
    offset = body.find(signature)
    if offset < 0:
        raise ValueError(f'model is missing block {block_hash:#010x}')
    # Shipped models wrap each serialized block with an outer type hash, so the
    # same hash occurs twice. The inner hash begins the layout described below.
    # Synthetic/new blocks may contain only the inner form.
    if body[offset + 4:offset + 8] == signature:
        offset += 4
    return offset


def _blocks(body: bytes, block_hash: int) -> list[int]:
    signature = struct.pack('<I', block_hash)
    result, start = [], 0
    while (offset := body.find(signature, start)) >= 0:
        if body[offset + 4:offset + 8] == signature:
            result.append(offset + 4)
            start = offset + 8
        else:
            result.append(offset)
            start = offset + 4
    return result


def decode_model(body: bytes) -> Model:
    """Decode positions, UVs, and triangle indices from a ``CIwModel`` (a model without
    triangles, such as a sector's shell, has none)."""
    verts = _block(body, _VERTS)
    tri_blocks = _blocks(body, _TRIS)
    render_count = struct.unpack_from('<H', body, verts + 6)[0]
    unique_count = struct.unpack_from('<H', body, verts + 10)[0]
    centre = struct.unpack_from('<h', body, verts + 12)[0]
    component_offset = verts + 14
    components = [struct.unpack_from(f'<{unique_count}h', body,
                                     component_offset + axis * unique_count * 2)
                  for axis in range(3)]
    unique = [tuple(components[axis][index] + centre for axis in range(3))
              for index in range(unique_count)]

    # CIwModelBlockVerts stores each position once, followed by one u16
    # source-position index for every duplicated render vertex.  The
    # normal, UV, colour, and triangle blocks address the expanded render array.
    remap_offset = component_offset + unique_count * 6
    duplicate_count = render_count - unique_count
    if duplicate_count < 0:
        raise ValueError('model render vertex count is smaller than its position count')
    remap = list(range(unique_count))
    if duplicate_count:
        duplicate_remap = struct.unpack_from(f'<{duplicate_count}H', body, remap_offset)
        if any(index >= unique_count for index in duplicate_remap):
            raise ValueError('model position remap is outside the unique-position array')
        remap.extend(duplicate_remap)
        vertices = [unique[index] for index in remap]
    else:
        vertices = unique
    uvs = _decode_uvs(body, _UVS, render_count)
    uvs2 = _decode_uvs(body, _UVS2, render_count)
    colours = []
    colour_blocks = _blocks(body, _COLS)
    if colour_blocks:
        colours_offset = colour_blocks[0]
        colour_count = struct.unpack_from('<H', body, colours_offset + 6)[0]
        if colour_count == render_count:
            # The block's 28 bytes of non-colour data are split between an 11-byte inner
            # header and a 13-byte trailer (plus the 4-byte outer type wrapper).
            grayscale = bool(body[colours_offset + 10])
            stored_count = colour_count if grayscale else colour_count * 4
            raw_colours = body[colours_offset + 11:colours_offset + 11 + stored_count]
            if len(raw_colours) == stored_count:
                if grayscale:
                    # CIwModelBlockCols::Serialise writes only the first byte when every colour
                    # is opaque grayscale, then expands it to RGB with alpha 255 on load.
                    colours = [(value, value, value, 255) for value in raw_colours]
                else:
                    # IwSerialiseStructArray descriptor 0x0104 stores four byte components as
                    # separate planes rather than interleaved RGBA.
                    colours = [tuple(raw_colours[axis * colour_count + index]
                                     for axis in range(4))
                               for index in range(colour_count)]
    raw_triangles, triangles, face_materials = [], [], []
    for tris in tri_blocks:
        index_count = struct.unpack_from('<H', body, tris + 6)[0]
        # CIwModelBlockGLPrimBase::Serialise stores the index into CIwModel's
        # material-reference array immediately before the index data.  Blocks
        # are commonly ordered by material in shipped files, but that ordering
        # is not part of the format and repeated/out-of-order indices are valid.
        material_index = struct.unpack_from('<I', body, tris + 10)[0]
        indices = [struct.unpack_from('<H', body, tris + 14 + index * 2)[0]
                   for index in range(index_count - index_count % 3)]
        block_triangles = [tuple(indices[index:index + 3])
                           for index in range(0, len(indices), 3)]
        raw_triangles.extend(block_triangles)
        valid = [triangle for triangle in block_triangles
                 if len(set(triangle)) == 3 and all(value < render_count for value in triangle)]
        triangles.extend(valid)
        face_materials.extend([material_index] * len(valid))
    return Model(vertices, triangles, uvs, raw_triangles=raw_triangles,
                 position_remap=remap, face_materials=face_materials,
                 vertex_colours=colours, uvs2=uvs2)


def _decode_uvs(body: bytes, block_hash: int, render_count: int) -> list[tuple[float, float]]:
    try:
        offset = _block(body, block_hash)
    except ValueError:
        return []
    if struct.unpack_from('<H', body, offset + 6)[0] != render_count:
        return []
    return [(u / 4096.0, v / 4096.0) for u, v in
            (struct.unpack_from('<hh', body, offset + 10 + index * 4)
             for index in range(render_count))]


def _patch_uvs(out: bytearray, source: bytes, block_hash: int, uvs) -> None:
    offset = _block(source, block_hash)
    for index, (u, v) in enumerate(uvs):
        raw = (round(u * 4096), round(v * 4096))
        if any(not -32768 <= value <= 32767 for value in raw):
            raise ValueError('model UV exceeds the native 1/4096 fixed-point range')
        struct.pack_into('<hh', out, offset + 10 + index * 4, *raw)


def encode_model(model: Model, source: bytes | None = None) -> bytes:
    """Encode a model or patch same-sized geometry into a source body losslessly."""
    if any(len(vertex) != 3 or any(not -32768 <= value <= 32767 for value in vertex)
           for vertex in model.vertices):
        raise ValueError('model vertices must be signed 16-bit XYZ triples')
    if any(len(triangle) != 3 or any(not 0 <= value <= 65535 for value in triangle)
           for triangle in model.triangles):
        raise ValueError('model triangle indices must be unsigned 16-bit triples')
    if source is None and any(value >= len(model.vertices)
                              for triangle in model.triangles for value in triangle):
        raise ValueError('model triangle index is outside the vertex array')
    if model.uvs and len(model.uvs) != len(model.vertices):
        raise ValueError('model UV count must match its vertex count')
    if source is None:
        count = len(model.vertices)
        centre = 0
        planar = b''.join(struct.pack(f'<{count}h', *(vertex[axis] - centre
                                                     for vertex in model.vertices))
                          for axis in range(3))
        verts = (struct.pack('<IHHHHh', _VERTS, 14 + len(planar), count, 0, count, centre) +
                 planar)
        uvs = b''
        if model.uvs:
            raw_uvs = [(round(u * 4096), round(v * 4096)) for u, v in model.uvs]
            uv_data = b''.join(struct.pack('<hh', *value) for value in raw_uvs)
            uvs = struct.pack('<IHHH', _UVS, 10 + len(uv_data), len(raw_uvs), 0) + uv_data
        if model.uvs2:
            if len(model.uvs2) != count:
                raise ValueError('model second UV count must match its vertex count')
            raw_uvs2 = [(round(u * 4096), round(v * 4096)) for u, v in model.uvs2]
            uv2_data = b''.join(struct.pack('<hh', *value) for value in raw_uvs2)
            uvs += struct.pack('<IHHH', _UVS2, 10 + len(uv2_data), len(raw_uvs2), 0) + uv2_data
        indices = [value for triangle in model.triangles for value in triangle]
        tri = bytearray(struct.pack('<IHHHI', _TRIS, 14 + len(indices) * 2, len(indices), 0, 0))
        tri += b''.join(struct.pack('<H', value) for value in indices)
        return verts + uvs + bytes(tri)
    old = decode_model(source)
    if (len(old.vertices), len(old.triangles), bool(old.uvs)) != \
            (len(model.vertices), len(model.triangles), bool(model.uvs)):
        raise ValueError('lossless source patch requires unchanged vertex, triangle, and UV counts')
    if model.uvs2 and len(model.uvs2) != len(old.uvs2):
        raise ValueError('lossless source patch requires an unchanged second UV set')
    out = bytearray(source)
    verts = _block(source, _VERTS)
    render_count = struct.unpack_from('<H', source, verts + 6)[0]
    unique_count = struct.unpack_from('<H', source, verts + 10)[0]
    centre = struct.unpack_from('<h', source, verts + 12)[0]
    remap_offset = verts + 14 + unique_count * 6
    remap = list(range(unique_count))
    if render_count > unique_count:
        remap.extend(struct.unpack_from(f'<{render_count - unique_count}H', source, remap_offset))
    unique_values = list(model.vertices[:unique_count])
    for render_index, unique_index in enumerate(remap):
        if model.vertices[render_index] != unique_values[unique_index]:
            raise ValueError('duplicated render vertices must retain one shared position')
    for axis in range(3):
        for index, value in enumerate(unique_values):
            delta = value[axis] - centre
            if not -32768 <= delta <= 32767:
                raise ValueError('model position exceeds the source block encoding range')
            struct.pack_into('<h', out, verts + 14 + axis * unique_count * 2 + index * 2, delta)
    if model.uvs and model.uvs != old.uvs:
        _patch_uvs(out, source, _UVS, model.uvs)
    if model.uvs2 and model.uvs2 != old.uvs2:
        _patch_uvs(out, source, _UVS2, model.uvs2)
    if model.face_materials and model.face_materials != old.face_materials:
        raise ValueError('model material reassignment is not supported yet')
    triangle_index = 0
    for tris in _blocks(source, _TRIS):
        index_count = struct.unpack_from('<H', source, tris + 6)[0]
        raw = [struct.unpack_from('<HHH', source, tris + 14 + slot * 6)
               for slot in range(index_count // 3)]
        slots = [slot for slot, triangle in enumerate(raw)
                 if len(set(triangle)) == 3 and all(value < len(old.vertices) for value in triangle)]
        for slot in slots:
            struct.pack_into('<HHH', out, tris + 14 + slot * 6,
                             *model.triangles[triangle_index])
            triangle_index += 1
    return bytes(out)


def build_model(vertices, uvs, triangles, materials: Sequence[int],
                face_materials: Sequence[int] | None = None, flags: int = 0x20000,
                scale: float = 1.0, uvs2=None, colours=None) -> bytes:
    """A complete ``CIwModel`` body from scratch (``CIwModel::Serialise`` layout)::

        u32 flags, u16 render vertex count, u16 position count,
        bounding sphere (i32 x, y, z, u32 radius),
        u32 block count, then per block: u32 class hash + the block's own serialisation
            (u32 class hash, u16 in-memory size, u16 element count, u16 flags, data),
        u32 second block list count (0), u32 material count, u32 material hashes

    One ``CIwModelBlockVerts``, one ``CIwModelBlockGLUVs`` and one ``CIwModelBlockGLTriList``
    per material. Every vertex is its own position (no shared-position remap). Positions are
    signed 16-bit model units (centimetres); UVs follow GL (v = 0 is the texture's first row).
    *scale*: the largest scale the model is placed at (its bounding sphere covers that).
    *uvs2*: a second UV set (``CIwModelBlockGLUVs2``, texture stage 1: baked lightmaps).
    *colours*: RGBA per vertex (``CIwModelBlockCols``: a grayscale flag byte, then the colours,
    one byte each when every colour is opaque grey, else as four planes R, G, B, A).
    """
    count = len(vertices)
    if not 0 < count <= MAX_MODEL_VERTICES or len(uvs) != count:
        raise ValueError(f'a model needs 1-{MAX_MODEL_VERTICES} vertices and one UV per vertex')
    if any(len(v) != 3 or any(not -32768 <= c <= 32767 for c in v) for v in vertices):
        raise ValueError('model vertices must be signed 16-bit XYZ triples')
    if any(not 0 <= i < count for t in triangles for i in t):
        raise ValueError('model triangle index is outside the vertex array')
    face_materials = list(face_materials) if face_materials is not None else [0] * len(triangles)
    if len(face_materials) != len(triangles) or \
            any(not 0 <= m < len(materials) for m in face_materials):
        raise ValueError('every triangle needs a material index into the material list')

    lows = [min(v[axis] for v in vertices) for axis in range(3)]
    highs = [max(v[axis] for v in vertices) for axis in range(3)]
    centre = [(lo + hi) // 2 for lo, hi in zip(lows, highs)]
    # The game rounds either way; rounding up never culls a visible model.
    radius = math.ceil(max(sum((v[axis] - centre[axis]) ** 2 for axis in range(3))
                           for v in vertices) ** 0.5)
    if scale > 1.0:
        # The game culls by this sphere without the entity's scale: one that covers the model at
        # the largest scale it is placed at (a floor scaled up vanished once players walked off
        # its unscaled sphere).
        offset = sum(c * c for c in centre) ** 0.5
        radius = math.ceil(radius * scale + offset * (scale - 1.0))

    def block(class_hash, element_count, block_flags, data, memory):
        inner = struct.pack('<IHHH', class_hash, 28 + memory, element_count, block_flags)
        return struct.pack('<I', class_hash) + inner + data

    planar = b''.join(struct.pack(f'<{count}h', *(v[axis] for v in vertices))
                      for axis in range(3))
    blocks = [block(_VERTS, count, 0, struct.pack('<Hh', count, 0) + planar, count * 6)]
    raw_uvs = [(round(u * 4096), round(v * 4096)) for u, v in uvs]
    if any(not -32768 <= c <= 32767 for uv in raw_uvs for c in uv):
        raise ValueError('model UVs must stay within -8..8 (1/4096 fixed point)')
    blocks.append(block(_UVS, count, 0, b''.join(struct.pack('<hh', *uv) for uv in raw_uvs),
                        count * 4))
    if uvs2:
        if len(uvs2) != count:
            raise ValueError('a second UV set needs one UV per vertex')
        raw = [(round(u * 4096), round(v * 4096)) for u, v in uvs2]
        if any(not -32768 <= c <= 32767 for uv in raw for c in uv):
            raise ValueError('model UVs must stay within -8..8 (1/4096 fixed point)')
        blocks.append(block(_UVS2, count, 0, b''.join(struct.pack('<hh', *uv) for uv in raw),
                            count * 4))
    if colours:
        if len(colours) != count:
            raise ValueError('vertex colours need one colour per vertex')
        grey = all(c[0] == c[1] == c[2] and c[3] == 255 for c in colours)
        data = bytes([1]) + bytes(c[0] for c in colours) if grey else \
            bytes([0]) + b''.join(bytes(c[axis] for c in colours) for axis in range(4))
        blocks.append(block(_COLS, count, 0, data, count * 4))
    for material in range(len(materials)):
        indices = [i for t, m in zip(triangles, face_materials) if m == material for i in t]
        if not indices:
            continue
        if len(indices) > 65535:
            raise ValueError('too many triangles for one material (split the model)')
        data = struct.pack('<I', material) + struct.pack(f'<{len(indices)}H', *indices)
        data += struct.pack('<HH', 0, count)
        blocks.append(block(_TRIS, len(indices), 2, data, len(indices) * 2))
    out = struct.pack('<IHH3iI', flags, count, count, *centre, radius)
    out += struct.pack('<I', len(blocks)) + b''.join(blocks)
    out += struct.pack('<II', 0, len(materials)) + b''.join(struct.pack('<I', m) for m in materials)
    return out


def build_texture(width: int, height: int, bgra: bytes, template: bytes) -> bytes:
    """A raw ABGR_8888 (0x0e, bytes R, G, B, A) ``CIwTexture`` from *bgra* texels (B, G, R, A, as bozkit.world
    keeps them), keeping a shipped raw texture's other header bytes (*template* must be a raw
    0x05 or 0x0e texture). No image library needed."""
    layout = texture_layout(template)
    if len(bgra) != width * height * 4:
        raise ValueError('texture data must be width x height BGRA texels')
    if not 0 < width <= 8192 or not 0 < height <= 8192:
        raise ValueError('texture dimensions must be between 1 and 8192')
    header = bytearray(template[:layout.texel_offset])
    header[layout.header_offset] = 0x0E
    struct.pack_into('<HHH', header, layout.header_offset + 3, width, height, width * 4)
    rgba = bytearray(bgra)
    rgba[0::4], rgba[2::4] = bgra[2::4], bgra[0::4]
    return bytes(header) + bytes(rgba) + template[layout.trailer_offset:]
