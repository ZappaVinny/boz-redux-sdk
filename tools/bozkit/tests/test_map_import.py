import contextlib
import tempfile
import unittest
import zipfile
from pathlib import Path

from bozkit import blender_scene as scene
from bozkit import map_import


class SourceTests(unittest.TestCase):
    def test_levels_in_a_folder_and_a_zip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'mymap').mkdir()
            for name in ('mymap_statics.group.bin', 'mymap.group.bin', 'weapons_mymap.group.bin'):
                (root / 'mymap' / name).write_bytes(b'x')
            self.assertEqual(map_import.find_levels(map_import.open_source(root)), {'mymap': 'mymap'})
            archive = root / 'pack.zip'
            with zipfile.ZipFile(archive, 'w') as out:
                out.writestr('assets/other_statics.group.bin', b'x')
                out.writestr('assets/arms_other_statics.group.bin', b'x')
            with contextlib.closing(map_import.open_source(archive)) as reader:
                self.assertEqual(map_import.find_levels(reader), {'other': 'assets'})
                self.assertEqual(reader.read('assets/other_statics.group.bin'), b'x')
                with self.assertRaises(KeyError):
                    reader.read('missing')

    def test_not_a_pack(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'notes.txt'
            path.write_text('hello', encoding='utf-8')
            with self.assertRaises(map_import.ImportError_):
                map_import.open_source(path)
            with self.assertRaises(map_import.ImportError_):
                map_import.open_source(Path(temp) / 'missing.dz')


class GeometryTests(unittest.TestCase):
    def test_uvs_move_by_whole_repeats(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0)]
        uvs = [(20.0, -30.5), (21.0, -30.0), (20.5, -29.0)]
        v, (out, _uv2, _c), t = map_import._fit_uvs(vertices, [uvs, [], []], [(0, 1, 2)])
        self.assertEqual((v, t), (vertices, [(0, 1, 2)]))
        for (u0, v0), (u1, v1) in zip(uvs, out):
            self.assertEqual((u0 - u1) % 1, 0)
            self.assertEqual((v0 - v1) % 1, 0)
        self.assertTrue(map_import._fits(out))

    def test_wide_uvs_split_per_triangle(self):
        vertices = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (1, 1, 0)]
        uvs = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (30.0, 1.0)]
        colours = [(i, i, i, 255) for i in range(4)]
        v, (out, uv2, c), t = map_import._fit_uvs(vertices, [uvs, list(uvs), colours],
                                                   [(0, 1, 2), (1, 3, 2)])
        self.assertEqual(len(v), 6)
        self.assertEqual(c, [colours[i] for i in (0, 1, 2, 1, 3, 2)])
        self.assertEqual(uv2, out)
        self.assertEqual(t, [(0, 1, 2), (3, 4, 5)])
        self.assertTrue(map_import._fits(out))
        shift = (uvs[0][0] - out[0][0], uvs[0][1] - out[0][1])
        self.assertEqual(out[:3], [(u - shift[0], v - shift[1]) for u, v in uvs[:3]])
        self.assertEqual((shift[0] % 1, shift[1] % 1), (0, 0))

    def test_textures_become_powers_of_two(self):
        rgba = bytes((10, 20, 30, 255)) * (6 * 3)
        texture = map_import._texture(scene.SceneTexture(1, 6, 3, rgba, 'rgba'))
        self.assertEqual((texture.width, texture.height), (8, 4))
        self.assertEqual(texture.bgra[:4], bytes((30, 20, 10, 255)))
        texture.check('test')

    def test_names_are_unique_and_valid(self):
        names = map_import._Names()
        first, second = names.mesh('Lobby Floor!'), names.mesh('lobby floor')
        self.assertEqual(first, 'lobby_floor')
        self.assertNotEqual(first, second)
        self.assertEqual(names.mesh('123'), 'm_123')
        self.assertEqual(names.object('Spawn.Player'), 'Spawn_Player')


if __name__ == '__main__':
    unittest.main()
