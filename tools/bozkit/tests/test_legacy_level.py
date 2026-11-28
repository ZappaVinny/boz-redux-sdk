import math
import struct
import unittest

from bozkit import legacy_level, map_import, native
from bozkit.levels import iw_hash

MODEL_A, MODEL_B = 0x11111111, 0x22222222
BOX = iw_hash('CIwVolumeAABox')


def tail(position, rotation) -> bytes:
    """A CIwEntSpec transform: *rotation* is an axis index or a quaternion (w, x, y, z)."""
    out = struct.pack('<3i', *position)
    if isinstance(rotation, int):
        out += struct.pack('<IB', 0x40000000, rotation)
    else:
        out += struct.pack('<4i', *(round(c * 2 ** 30) for c in rotation))
    return out + struct.pack('<3i', 4096, 4096, 4096) + struct.pack('<IIB', 0, 0, 0)


def renderable(*models) -> bytes:
    out = struct.pack('<I', legacy_level.RENDERABLE_MODEL) + struct.pack('<I', BOX) + bytes(28)
    for model in models:
        out += b'\x01' + struct.pack('<I', model)
    return out


def entity(components: bytes, count: int, position, rotation) -> bytes:
    return b'\x00' + struct.pack('<I', count) + components + tail(position, rotation)


class EntityTests(unittest.TestCase):
    def test_plain_marker(self):
        body = b'\x01' + struct.pack('<II', 1, 0xABCDEF01) + tail((10, 20, 30), 0)
        node = legacy_level.parse_entity(body, 0xABCDEF01, {MODEL_A})
        self.assertEqual(node.position, (10, 20, 30))
        self.assertEqual(node.rotation, (0.0, 0.0, 0.0, 1.0))
        self.assertEqual(node.renderables, [])

    def test_child_is_relative_to_its_parent(self):
        child = entity(renderable(MODEL_B), 1, (1000, 0, 0), 0)
        components = (renderable(MODEL_A, MODEL_B) + struct.pack('<I', legacy_level.ENTITY_SPEC)
                      + struct.pack('<I', 0x5555) + child + b'\x00')
        half = math.sqrt(0.5)
        # The parent turns 90 degrees about y (w, x, y, z).
        body = entity(components, 2, (0, 0, 5000), (half, 0.0, half, 0.0))
        root = legacy_level.parse_entity(body, 0x4444, {MODEL_A, MODEL_B})
        self.assertEqual(root.renderables, [[MODEL_A, MODEL_B]])
        self.assertEqual(len(root.children), 1)
        self.assertEqual(root.children[0].name_hash, 0x5555)
        self.assertEqual(root.children[0].renderables, [[MODEL_B]])
        nodes = {node.name_hash: (position, rotation)
                 for node, position, rotation in legacy_level.world_nodes(root)}
        position, rotation = nodes[0x5555]
        # x of the child turns into -z of the world.
        self.assertTrue(all(math.isclose(a, b, abs_tol=1e-6)
                            for a, b in zip(position, (0.0, 0.0, 4000.0))))
        self.assertTrue(math.isclose(abs(rotation[1]), half, abs_tol=1e-6))

    def test_unknown_layout_is_refused(self):
        with self.assertRaises(ValueError):
            legacy_level.parse_entity(b'\x00' + bytes(40), 1, set())

    def test_axis_rotations_are_proper_rotations(self):
        for rows in legacy_level._AXES:
            q = legacy_level.quat_from_rows(rows)
            self.assertTrue(math.isclose(sum(c * c for c in q), 1.0, abs_tol=1e-9))
            # The row-vector matrix maps x to its first row.
            x = legacy_level.rotate(q, (1.0, 0.0, 0.0))
            self.assertTrue(all(math.isclose(a, b, abs_tol=1e-9) for a, b in zip(x, rows[0])))


class FindTests(unittest.TestCase):
    def test_older_levels_are_found_beside_statics_levels(self):
        names = ['levels/old/old.group.bin', 'levels/old/environment/environment.group.bin',
                 'levels/old/sound/old_sfx.group.bin',
                 'levels/new/new.group.bin', 'levels/new/new_statics.group.bin',
                 'levels/new/rooms/a.group.bin', 'levels/bare/bare.group.bin']
        self.assertEqual(legacy_level.find_levels(names), {'old': 'levels/old'})

        class Reader:
            def names(self):
                return names
        self.assertEqual(map_import.find_levels(Reader()), {'new': 'levels/new', 'old': 'levels/old'})

    def test_flat_models_are_boards(self):
        from bozkit import blender_scene as scene

        def mesh(*corner):
            return scene.SceneMesh('model', 0, 0, 0, '', '', '', [(0, 0, 0), corner], [])
        self.assertTrue(map_import._flat(mesh(800, 840, 35)))
        self.assertFalse(map_import._flat(mesh(500, 1045, 320)))

    def test_game_pieces_are_left_out(self):
        for name in ('BuyPerkJugga', 'MysteryBox_lab', 'PaP_Static', 'garageZombieSpawn2',
                     'Trap_lab', 'Link_sC_oGC_Trigger', 'mainframe_door', 'TeleporterMapA'):
            self.assertTrue(map_import._legacy_left_out(name), name)
        for name in ('lanternGlow3', 'courtyard', 'bridge', 'testSpawn'):
            self.assertFalse(map_import._legacy_left_out(name), name)


class TextureTests(unittest.TestCase):
    def test_opaque_unless_see_through_and_halved_to_the_cap(self):
        from bozkit import blender_scene as scene
        rgba = bytes((10, 20, 30, 0)) * (8 * 8)
        item = scene.SceneTexture(1, 8, 8, rgba, 'test', 0)
        opaque = map_import._texture(item, max_side=4)
        self.assertEqual((opaque.width, opaque.height), (4, 4))
        self.assertEqual(set(opaque.bgra[3::4]), {255})
        clear = map_import._texture(item, max_side=8, alpha=True)
        self.assertEqual(set(clear.bgra[3::4]), {0})


class PvrtcTests(unittest.TestCase):
    def test_solid_blocks(self):
        # Every block: both colours opaque red (5 bits), weight 0 everywhere.
        red = (0x8000 | (31 << 10)) | ((0x8000 | (31 << 10)) << 16)
        data = struct.pack('<II', 0, red) * 4
        rgba = native.decode_pvrtc4(data, 8, 8)
        self.assertEqual(len(rgba), 8 * 8 * 4)
        self.assertEqual(rgba[:4], bytes((255, 0, 0, 255)))
        self.assertEqual(set(rgba[0::4]), {255})

    def test_block_order(self):
        # On a 16 x 8 texture (4 x 2 blocks) the blocks go y bit, x bit, then the rest of x.
        order = native._pvrtc_index(__import__('numpy').array([0, 1, 0, 2, 3]),
                                    __import__('numpy').array([0, 0, 1, 0, 1]), 4, 2)
        self.assertEqual(list(order), [0, 2, 1, 4, 7])


if __name__ == '__main__':
    unittest.main()
