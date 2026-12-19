"""Skies: layouts, the cube texture, the sky material and project skies (synthetic data only)."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from bozkit import native, sky  # noqa: E402

COLOURS = {'right': (220, 40, 40), 'left': (40, 200, 40), 'up': (40, 80, 230),
           'down': (230, 220, 40), 'front': (230, 40, 230), 'back': (40, 220, 220)}


def faces(side=64):
    """Six faces, each its colour with a black left half (to see mirroring)."""
    out = {}
    for name, colour in COLOURS.items():
        image = Image.new('RGB', (side, side), colour)
        image.paste((0, 0, 0), (0, 0, side // 2, side))
        out[name] = image
    return out


def template(side=64):
    """A cube texture laid out like Kino's (flags, sizes, headers; empty texels)."""
    layout = sky._mips(side)
    def header(block):
        out = bytearray(sky.HEADER)
        out[0:4] = bytes((0x27, 0, 2, 0))
        struct.pack_into('<I', out, 4, block)
        struct.pack_into('<III', out, 12, layout.mips, side, side)
        struct.pack_into('<12I', out, 24, *(layout.sizes + [0] * (12 - layout.mips)))
        return bytes(out)
    face_block = sky.HEADER + sum(layout.sizes)
    image = bytearray(sky.IMAGE_HEADER)
    struct.pack_into('<I', image, 0, 0x20004314)
    struct.pack_into('<HH', image, 13, side, side * 6)
    struct.pack_into('<I', image, 19, sky.HEADER + 6 * face_block)
    body = bytes(image) + header(sky.HEADER + 6 * face_block)
    for _ in range(6):
        body += header(face_block) + bytes(sum(layout.sizes))
    return body + b'\0'


def mean(image, box):
    import numpy
    return tuple(numpy.asarray(image.crop(box), dtype=float).reshape(-1, 3).mean(axis=0))


class LayoutTests(unittest.TestCase):
    def test_layout_from_shape(self):
        for size, layout in (((1024, 768), 'cross'), ((768, 1024), 'cross_vertical'),
                             ((1536, 256), 'strip'), ((256, 1536), 'strip_vertical'),
                             ((768, 512), 'grid'), ((512, 768), 'grid_vertical'),
                             ((2048, 1024), 'panorama')):
            self.assertEqual(sky.layout_of(*size), layout)
        with self.assertRaises(sky.SkyError):
            sky.layout_of(1000, 1000)

    def test_face_size(self):
        self.assertEqual(sky.face_size(300), 256)
        self.assertEqual(sky.face_size(4096), 1024)
        self.assertEqual(sky.face_size(10), 64)

    def test_every_grid_layout_cuts_the_right_cells(self):
        for layout, ((columns, rows), cells) in sky.LAYOUTS.items():
            image = Image.new('RGB', (columns * 64, rows * 64), (0, 0, 0))
            for face, (column, row) in cells.items():
                image.paste(COLOURS[face], (column * 64, row * 64, (column + 1) * 64, (row + 1) * 64))
            out = sky.faces_from(image)
            self.assertEqual(set(out), set(sky.FACES), layout)
            for face, picture in out.items():
                self.assertEqual(picture.size, (64, 64))
                self.assertEqual(picture.getpixel((32, 32)), COLOURS[face], (layout, face))

    def test_face_order_swaps_cells(self):
        image = Image.new('RGB', (6 * 64, 64))
        for i, face in enumerate(sky.FACES):
            image.paste(COLOURS[face], (i * 64, 0, (i + 1) * 64, 64))
        out = sky.faces_from(image, order={'front': 'back', 'back': 'front'})
        self.assertEqual(out['front'].getpixel((5, 5)), COLOURS['back'])
        self.assertEqual(out['back'].getpixel((5, 5)), COLOURS['front'])

    def test_panorama_faces_look_the_right_way(self):
        # A panorama: front in the middle, the right face a quarter to the right, the sky on top.
        width, height = 512, 256
        image = Image.new('RGB', (width, height), (128, 128, 128))
        image.paste(COLOURS['front'], (224, 112, 288, 144))           # straight ahead
        image.paste(COLOURS['right'], (352, 112, 416, 144))           # 90 degrees right
        image.paste(COLOURS['left'], (96, 112, 160, 144))             # 90 degrees left
        image.paste(COLOURS['up'], (0, 0, width, 16))                 # straight up
        out = sky.faces_from(image)
        self.assertEqual(out['front'].getpixel((64, 64)), COLOURS['front'])
        self.assertEqual(out['right'].getpixel((64, 64)), COLOURS['right'])
        self.assertEqual(out['left'].getpixel((64, 64)), COLOURS['left'])
        self.assertEqual(out['up'].getpixel((64, 64)), COLOURS['up'])
        # The front face's right edge turns into the right face (same grey there, no colours).
        self.assertEqual(out['front'].getpixel((127, 64)), (128, 128, 128))

    def test_six_pictures(self):
        out = sky.faces_from_files({face: Image.new('RGB', (100, 100), COLOURS[face])
                                    for face in sky.FACES})
        self.assertEqual(out['up'].size, (64, 64))
        with self.assertRaises(sky.SkyError):
            sky.faces_from_files({'up': Image.new('RGB', (64, 64))})


class DomeTests(unittest.TestCase):
    def test_dome_seen_from_its_centre(self):
        """A dome whose picture's top is the zenith and whose rim sits above the horizon, its
        left half red and right half green round the sky: up reads the top, a ray under the rim
        the rim's colour that way round."""
        import math
        from PIL import Image
        picture = Image.new('RGB', (64, 32))
        for x in range(64):
            for y in range(32):
                picture.putpixel((x, y), (200, 0, 0) if x < 32 else (0, 200, 0))
        for x in range(64):
            for y in range(4):
                picture.putpixel((x, y), (0, 0, 200))   # round the zenith
        vertices, uvs, triangles = [(0.0, 100.0, 0.0)], [(0.5, 0.0)], []
        steps = 16
        for i in range(steps + 1):                       # a ring 20 degrees up, u round the sky
            angle = i / steps * 2 * math.pi
            vertices.append((100 * math.sin(angle), 36.0, 100 * math.cos(angle)))
            uvs.append((i / steps, 0.9))
        for i in range(steps):
            triangles.append((0, 1 + i, 2 + i))
        faces = sky.dome_faces(vertices, triangles, uvs, picture, 32)
        self.assertGreater(faces['up'].getpixel((16, 16))[2], 100)
        # Forward (+z) is u 0, to the left (+x) u 0.25: the red half; back and right green.
        self.assertGreater(faces['left'].getpixel((16, 28))[0], 150)
        self.assertGreater(faces['right'].getpixel((16, 28))[1], 150)
        # Under the rim: the rim's colour the same way round.
        self.assertGreater(faces['left'].getpixel((16, 31))[0], 150)
        self.assertGreater(faces['right'].getpixel((16, 31))[1], 150)


class Etc1Tests(unittest.TestCase):
    def test_smooth_dark_sky_keeps_its_colour(self):
        """A dark teal gradient (a night sky) comes back close, without the 4-bit colours'
        purple and teal blocks: the encoder uses the 5-bit differential mode there."""
        import numpy
        from bozkit import native
        side = 32
        y, x = numpy.mgrid[0:side, 0:side]
        rgb = numpy.stack([20 + x * 0.6, 40 + y * 0.8, 42 + (x + y) * 0.4], axis=-1)
        rgb = numpy.clip(numpy.rint(rgb), 0, 255).astype(numpy.uint8)
        data = native.encode_etc1(rgb.tobytes(), side, side)
        self.assertEqual(len(data), side * side // 2)
        back = numpy.frombuffer(native.decode_etc1(data, side, side), numpy.uint8).reshape(side, side, 4)
        error = numpy.sqrt(((back[..., :3].astype(float) - rgb) ** 2).mean())
        self.assertLess(error, 2.0)
        high = numpy.frombuffer(data, '>u8') >> numpy.uint64(32)
        self.assertTrue(((high & numpy.uint64(2)) != 0).any(), 'differential blocks are used')


class PanoramaTests(unittest.TestCase):
    def test_blender_panorama_points_the_right_way(self):
        side = 32
        pictures = {face: Image.new('RGB', (side, side), COLOURS[face]) for face in sky.FACES}
        pano = sky.blender_panorama(pictures, 64)
        # Game +Z (front) is Blender -Y: u = 0.75. Game -X (right) is Blender -X: u = 0.5.
        self.assertEqual(tuple(pano[32, 96]), COLOURS['front'])
        self.assertEqual(tuple(pano[32, 64]), COLOURS['right'])
        self.assertEqual(tuple(pano[32, 0]), COLOURS['left'])
        self.assertEqual(tuple(pano[0, 10]), COLOURS['up'])
        self.assertEqual(tuple(pano[63, 10]), COLOURS['down'])


class CubeTests(unittest.TestCase):
    def test_template_layout(self):
        layout = sky.cube_layout(template(128))
        self.assertEqual((layout.side, layout.mips), (128, 8))
        self.assertEqual(layout.sizes, [8192, 2048, 512, 128, 32, 8, 8, 8])
        with self.assertRaises(sky.SkyError):
            sky.cube_layout(bytes(200))

    def test_round_trip_keeps_faces_and_orientation(self):
        body = sky.encode_cube(faces(64), template(128))
        layout = sky.cube_layout(body)
        self.assertEqual((layout.side, layout.mips), (64, 7))
        self.assertEqual(struct.unpack_from('<HH', body, 13), (64, 384))
        self.assertEqual(len(body), sky.IMAGE_HEADER + struct.unpack_from('<I', body, 19)[0] + 1)
        out = sky.decode_cube(body)
        for face, colour in COLOURS.items():
            left, right = mean(out[face], (4, 4, 28, 60)), mean(out[face], (36, 4, 60, 60))
            self.assertTrue(all(c < 30 for c in left), (face, left))     # black stays left
            self.assertTrue(all(abs(a - b) < 30 for a, b in zip(right, colour)), (face, right))

    def test_stored_as_gl_cube_map(self):
        body = sky.encode_cube(faces(64), template(64))
        # Stored order: +X is the viewer's left, every face mirrored (black half on the right).
        layout = sky.cube_layout(body)
        offset = sky.IMAGE_HEADER + sky.HEADER
        rgba = native.decode_etc1(body[offset + sky.HEADER:offset + sky.HEADER + layout.sizes[0]],
                                  64, 64)
        first = Image.frombytes('RGBA', (64, 64), rgba).convert('RGB')
        self.assertTrue(all(abs(a - b) < 30 for a, b in zip(mean(first, (4, 4, 28, 60)),
                                                             COLOURS['left'])))
        self.assertTrue(all(c < 30 for c in mean(first, (36, 4, 60, 60))))

    def test_bad_face_size(self):
        with self.assertRaises(sky.SkyError):
            sky.encode_cube(faces(48), template())


class MaterialAndBoxTests(unittest.TestCase):
    def test_sky_material_points_at_the_cube(self):
        source = struct.pack('<BII', 1, 0x50000, 0x1111) + struct.pack('<I', sky.SKY_TECHNIQUE)
        body = sky.sky_material(source, 0x2222)
        self.assertEqual(native.decode_material(body).textures[0], 0x2222)
        with self.assertRaises(sky.SkyError):
            sky.sky_material(struct.pack('<BII', 1, 0x50000, 0x1111) + b'none', 0x2222)

    def test_sky_box_faces_inward(self):
        vertices, triangles = sky.sky_box((-100, 0, -100), (100, 200, 100), margin=50)
        self.assertEqual(len(vertices), 8)
        self.assertEqual(len(triangles), 12)
        xs = sorted({v[0] for v in vertices})
        self.assertEqual(xs, [-150, 150])
        centre = (0, 100, 0)
        for a, b, c in triangles:
            pa, pb, pc = vertices[a], vertices[b], vertices[c]
            e1 = [pb[i] - pa[i] for i in range(3)]
            e2 = [pc[i] - pa[i] for i in range(3)]
            normal = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2],
                      e1[0] * e2[1] - e1[1] * e2[0])
            to_centre = [centre[i] - pa[i] for i in range(3)]
            self.assertGreater(sum(n * t for n, t in zip(normal, to_centre)), 0)


class SkyBoxReachTests(unittest.TestCase):
    def test_sky_box_stays_within_mesh_reach(self):
        vertices, _ = sky.sky_box((-40000, 0, 0), (100, 100, 100), margin=500)
        self.assertEqual(min(v[0] for v in vertices), -sky.MESH_REACH)


class ProjectSkyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.source = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_add_list_remove(self):
        sky.add_sky(self.source, 'dusk', faces(64))
        sky.add_sky(self.source, 'kino', game='kino')
        self.assertEqual([s['name'] for s in sky.load_skies(self.source)], ['dusk', 'kino'])
        self.assertTrue((self.source / 'skies' / 'dusk' / 'up.png').is_file())
        self.assertEqual(sky.check_skies(self.source, {'dusk', 'kino'}), [])
        self.assertIn('not one of', sky.check_skies(self.source, {'night'})[0])
        sky.remove_sky(self.source, 'dusk')
        self.assertFalse((self.source / 'skies' / 'dusk').exists())
        self.assertEqual([s['name'] for s in sky.load_skies(self.source)], ['kino'])

    def test_bad_names_and_faces(self):
        with self.assertRaises(sky.SkyError):
            sky.add_sky(self.source, 'Bad Name', faces(64))
        with self.assertRaises(sky.SkyError):
            sky.add_sky(self.source, 'x', game='nuketown')
        sky.add_sky(self.source, 'odd', faces(64))
        Image.new('RGB', (100, 100)).save(self.source / 'skies' / 'odd' / 'up.png')
        self.assertIn('power-of-two', sky.check_skies(self.source, {'odd'})[0])
        (self.source / 'skies' / 'odd' / 'down.png').unlink()
        self.assertIn('down.png is missing', sky.check_skies(self.source, {'odd'})[0])

    def test_cubes_for_encodes_own_and_keeps_game_skies(self):
        sky.add_sky(self.source, 'dusk', faces(64))
        sky.add_sky(self.source, 'kino', game='kino')
        kino = template(128)
        material = struct.pack('<BII', 1, 0x50000, 1) + struct.pack('<I', sky.SKY_TECHNIQUE)
        original = sky.kino_sky
        sky.kino_sky = lambda read: (kino, material)
        try:
            cubes = sky.cubes_for(self.source, None, ['dusk', 'kino'])
        finally:
            sky.kino_sky = original
        self.assertIs(cubes['kino'], kino)
        self.assertEqual(sky.cube_layout(cubes['dusk']).side, 64)


if __name__ == '__main__':
    unittest.main()
