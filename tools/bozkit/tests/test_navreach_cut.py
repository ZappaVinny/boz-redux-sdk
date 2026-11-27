import unittest

from bozkit import navbuild, navigation, navpaint, world, world_compile


def tile_with_two_squares() -> bytes:
    """A tile with two unconnected squares: polygon 0 at x 0..1, polygon 1 at x 3..4."""
    vertices = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 0.0, 1.0), (0.0, 0.0, 1.0),
                (3.0, 0.0, 0.0), (4.0, 0.0, 0.0), (4.0, 0.0, 1.0), (3.0, 0.0, 1.0)]
    polys = [navigation.NavPoly([0, 1, 2, 3], [0, 0, 0, 0], 1, 0, 0),
             navigation.NavPoly([4, 5, 6, 7], [0, 0, 0, 0], 1, 0, 0)]
    tile = navigation.TileData(0, 0, 0, 2.0, 0.5, 0.5, (0.0, 0.0, 0.0), (4.0, 1.0, 1.0), vertices,
                               polys, [(0, 0, 0, 2), (0, 2, 0, 2)], [],
                               [(0, 1, 2, 0), (0, 2, 3, 0)] * 2, 0, 0, 8, [])
    return navigation.encode_tile(tile)


class CutTests(unittest.TestCase):
    def test_keep_one_polygon(self):
        data = navbuild.keep_polygons(tile_with_two_squares(), [1])
        tile = navigation.decode_tile(data)
        self.assertEqual(len(tile.polys), 1)
        self.assertEqual([tile.vertices[v][0] for v in tile.polys[0].vertices], [3.0, 4.0, 4.0, 3.0])
        self.assertEqual(len(tile.detail_meshes), 1)

    def test_reachable_keeps_the_seeded_island(self):
        built = {(0, 0): tile_with_two_squares()}
        out = navbuild.reachable(built, [(0.5, 0.0, 0.5)], 0.5)
        tile = navigation.decode_tile(out[(0, 0)])
        self.assertEqual(len(tile.polys), 1)
        self.assertEqual(tile.vertices[tile.polys[0].vertices[0]][0], 0.0)
        self.assertIsNone(navbuild.reachable(built, [(50.0, 0.0, 50.0)], 0.5))

    def test_painted_floor_is_kept(self):
        built = {(0, 0): tile_with_two_squares()}
        paint = navpaint.Paint()
        paint.set_kind(navpaint.column(3.5, 0.5), 0.0, navpaint.WALKABLE)
        seeds = [(0.5, 0.0, 0.5)] + navbuild.paint_seeds(paint)
        tile = navigation.decode_tile(navbuild.reachable(built, seeds, 0.5)[(0, 0)])
        self.assertEqual(len(tile.polys), 2)
        blocked = navpaint.Paint()
        blocked.set_kind(navpaint.column(3.5, 0.5), 0.0, navpaint.BLOCKED)
        self.assertEqual(navbuild.paint_seeds(blocked), [])

    def test_seeds_are_spawns_and_teleporter_destinations(self):
        layout = world.Layout(entities=[
            world.Placement('spawn_player_1', (100, 0, 0)),
            world.Placement('dogs', (200, 0, 0), piece='dog_spawn'),
            world.Placement('box', (300, 0, 0), piece='mystery_box'),
            world.Placement('pad', (400, 0, 0), piece='teleporter', links={'destination': 'Roof'}),
            world.Placement('roof', (500, 100, 0)),
        ])
        self.assertEqual(world_compile.nav_seeds(layout),
                         [(1.0, 0.0, 0.0), (2.0, 0.0, 0.0), (5.0, 1.0, 0.0)])
        self.assertTrue(world_compile.is_spawn('zombie_window', 'w1'))
        self.assertFalse(world_compile.is_spawn('wall_buy', 'w2'))


if __name__ == '__main__':
    unittest.main()
