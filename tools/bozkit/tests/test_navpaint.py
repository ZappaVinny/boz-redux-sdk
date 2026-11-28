"""Walkable paint: the cells, the brushes, the files, and what the builder makes of them."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bozkit import blender_scene, navbuild, navigation, navpaint  # noqa: E402
from bozkit.hashing import iw_hash  # noqa: E402

try:
    HELPER = navbuild.helper_path()
except FileNotFoundError:
    HELPER = None

TILE = 4.8


def template(bounds=None) -> bytes:
    """A CIsNavMesh with the shipped levels' settings and no tiles, 3 x 3 tiles."""
    bmin, bmax = bounds or ((0.03, -2.0, 0.07), (0.03 + 3 * TILE, 8.0, 0.07 + 3 * TILE))
    config = struct.pack('<6f2i2fi2fi3f3f', 0.1, 0.15, 1.5, 0.4, 0.4, 50.0, 8, 20, 12.0, 1.3, 6,
                         6.0, 1.0, 32, *bmin, *bmax)
    mesh = navigation.NavMesh(navigation.RecastConfig(0.1, 0.15, 1.5, 0.4, 0.4, 50.0, config), 1,
                              bmin, TILE, TILE, 256, 16384, [])
    return navigation.encode(mesh)


class Scene:
    def __init__(self):
        self.vertices, self.triangles, self.blocking = [], [], []

    def quad(self, *corners, blocking=0):
        base = len(self.vertices)
        self.vertices += corners
        self.triangles += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
        self.blocking += [blocking] * 2
        return self

    def floor(self, x0=1.0, z0=1.0, x1=13.0, z1=13.0, y=0.0):
        return self.quad((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1))

    def box(self, low, high, blocking=0):
        base = len(self.vertices)
        self.vertices += [tuple((high if corner >> i & 1 else low)[i] for i in range(3))
                          for corner in range(8)]
        faces = [(base + a, base + c, base + b) for a, b, c in blender_scene._BOX_FACES]
        self.triangles += faces
        self.blocking += [blocking] * len(faces)
        return self

    def builder(self, **more):
        return navbuild.Builder(template(), self.vertices, self.triangles,
                                blocking=self.blocking, **more)

    def body(self, paint=None, **more):
        return self.builder(**more).body(paint)


def decoded(body):
    return [navigation.decode_tile(tile.data) for tile in navigation.decode(body).tiles]


def polygon(body, x, z, y=0.0, reach=0.3):
    return navbuild._SurfaceIndex(decoded(body)).find((x, y, z), reach)


def walkable(body, x, z, y=0.0, reach=0.3):
    found = polygon(body, x, z, y, reach)
    return found is not None and found.flags != 0


def connected(body, a, b) -> bool:
    """Whether one can walk from a to b: through shared edges, and across tile borders."""
    tiles = decoded(body)
    from bozkit import navreach
    reach = navreach.Islands(navigation.decode(body))
    first, second = reach.at(a), reach.at(b)
    return first is not None and first == second and bool(tiles)


def paint_box(kind, x0, z0, x1, z1, y=0.0, area=''):
    paint = navpaint.Paint()
    lo, hi = navpaint.column(x0, z0), navpaint.column(x1 - 1e-4, z1 - 1e-4)
    for i in range(lo[0], hi[0] + 1):
        for j in range(lo[1], hi[1] + 1):
            if kind:
                paint.set_kind((i, j), y, kind)
            if area:
                paint.areas.setdefault(area, True)
                paint.set_area((i, j), y, area)
    return paint


class CellTests(unittest.TestCase):
    def test_floors_above_each_other_stay_apart(self):
        paint = navpaint.Paint()
        paint.set_kind((3, 4), 0.0, navpaint.BLOCKED)
        paint.set_kind((3, 4), 3.0, navpaint.WALKABLE)
        paint.set_kind((3, 4), 0.2, navpaint.FLOOR)      # the same floor: replaced
        self.assertEqual([(h, k) for _c, h, k, _a in paint.entries()],
                         [(0.2, navpaint.FLOOR), (3.0, navpaint.WALKABLE)])
        paint.erase((3, 4), 3.1)
        self.assertEqual(len(paint), 1)

    def test_area_and_kind_are_independent(self):
        paint = navpaint.Paint(areas={'gate': False})
        paint.set_kind((0, 0), 1.0, navpaint.FLOOR)
        paint.set_area((0, 0), 1.2, 'gate')
        self.assertEqual(paint.at((0, 0), 1.0), (1.0, navpaint.FLOOR, 'gate'))
        paint.rename_area('gate', 'door')
        self.assertEqual(paint.used_areas(), ['door'])
        paint.remove_area('door')
        self.assertEqual(paint.at((0, 0), 1.0), (1.0, navpaint.FLOOR, ''))

    def test_files_round_trip(self):
        paint = paint_box(navpaint.BLOCKED, -2, -1, 1, 1, 0.5)
        for i in range(-7, 9):
            paint.set_kind((i, 40), i * 0.05, navpaint.FLOOR)
            paint.set_kind((i, 40), 4 + i * 0.05, navpaint.WALKABLE)
        paint.areas['gate'] = False
        paint.set_area((2, 40), 0.1, 'gate')
        paint.bump = 0.45
        with tempfile.TemporaryDirectory() as folder:
            navpaint.save(paint, folder)
            text = (Path(folder) / navpaint.FILE).read_text(encoding='utf-8')
            again = navpaint.load(folder)
            self.assertEqual(list(again.entries()), list(paint.entries()))
            self.assertEqual((again.areas, again.bump), (paint.areas, paint.bump))
            navpaint.save(again, folder)
            self.assertEqual((Path(folder) / navpaint.FILE).read_text(encoding='utf-8'), text)
            navpaint.save(navpaint.Paint(), folder)      # nothing painted: no file
            self.assertFalse((Path(folder) / navpaint.FILE).exists())
            self.assertFalse(navpaint.load(folder))

    def test_bad_files_are_errors(self):
        for data in ({'format': 9}, {'format': 1}, {'format': 1, 'rows': [[0, 0, 7, 0, [1]]]},
                     {'format': 1, 'rows': [[0, 0, 1, 3, [1]]]}):
            with self.assertRaises(navpaint.PaintError):
                navpaint.from_json(data)

    def test_check_names(self):
        paint = navpaint.Paint(areas={'gate': True, 'Gate': True, '1x': True, 'box': True})
        self.assertEqual(len(navpaint.check(paint, ['Box'])), 4)


class BrushTests(unittest.TestCase):
    @staticmethod
    def lumps(x, z, near):
        return 0.3 if int(x * 10) % 4 == 0 else 0.0

    def test_stroke_paints_and_erases(self):
        paint = navpaint.Paint()
        points = [(x / 10, 0.0, 2.0) for x in range(0, 30, 2)]
        changed = navpaint.brush_kind(paint, points, 0.5, navpaint.WALKABLE, lambda x, z, y: 0.0)
        self.assertEqual(changed, set(paint.cells))
        self.assertGreater(len(changed), 300)
        navpaint.brush_erase(paint, points, 0.6)
        self.assertFalse(paint)

    def test_smooth_floor_averages_lumps(self):
        paint = navpaint.Paint()
        navpaint.brush_floor(paint, [(5.0, 0.0, 5.0)], 1.0, self.lumps, smooth=0.6)
        heights = [h for _c, h, _k, _a in paint.entries()]
        self.assertTrue(heights and max(heights) - min(heights) < 0.06, (min(heights), max(heights)))

    def test_smooth_floor_stops_at_walls(self):
        paint = navpaint.Paint()
        navpaint.brush_floor(paint, [(5.0, 0.0, 5.0)], 1.0,
                             lambda x, z, y: 3.0 if x > 5.5 else 0.0)
        self.assertTrue(paint.cells)
        self.assertTrue(all(navpaint.centre(key)[0] <= 5.5 for key in paint.cells))
        self.assertTrue(all(h == 0.0 for _c, h, _k, _a in paint.entries()))

    def test_flat_and_ramp(self):
        paint = navpaint.Paint()
        navpaint.brush_floor(paint, [(1.0, 0.2, 1.0)], 0.3, self.lumps, flat=0.2)
        self.assertEqual({h for _c, h, _k, _a in paint.entries()}, {0.2})
        ramp = navpaint.Paint()
        navpaint.ramp(ramp, (0.0, 0.0, 0.0), (4.0, 2.0, 0.0), 1.0)
        self.assertAlmostEqual(ramp.at(navpaint.column(2.0, 0.0), 1.0)[0], 1.0, delta=0.06)

    def test_stale_and_drop(self):
        paint = navpaint.Paint()
        paint.set_kind((0, 0), 0.0, navpaint.WALKABLE)
        paint.set_kind((5, 0), 0.0, navpaint.FLOOR)
        moved = navpaint.stale(paint, lambda x, z, y: 2.0)
        self.assertEqual(moved, [((0, 0), 0.0)])
        self.assertEqual(navpaint.drop(paint, moved, lambda x, z, y: 2.0), 1)
        self.assertEqual(paint.at((0, 0), 2.0), (2.0, navpaint.WALKABLE, ''))


@unittest.skipIf(HELPER is None, 'tools/navmesh is not built')
class BuildTests(unittest.TestCase):
    def test_empty_and_erased_paint_change_nothing(self):
        scene = Scene().floor().box((5, 0, 5), (6, 2, 6))
        plain = scene.body()
        self.assertEqual(scene.body(navpaint.Paint()), plain)
        paint = paint_box(navpaint.BLOCKED, 2, 2, 4, 4)
        self.assertNotEqual(scene.body(paint), plain)
        for key in list(paint.cells):
            paint.erase(key, 0.0)
        self.assertEqual(scene.body(paint), plain)

    def test_blocked_edges_are_where_painted(self):
        body = Scene().floor().body(paint_box(navpaint.BLOCKED, 5, 5, 9, 9))
        for d in (0.0, 1.0, 3.0):
            for inside, outside in (((5.15, 6 + d / 2), (4.85, 6 + d / 2)),
                                    ((8.85, 6 + d / 2), (9.15, 6 + d / 2))):
                self.assertFalse(walkable(body, *inside), inside)
                self.assertTrue(walkable(body, *outside), outside)

    def test_walkable_to_a_wall_and_through_a_tight_gap(self):
        # Two walls 0.5 m apart: an agent 0.8 m wide does not fit until painted.
        scene = Scene().floor().box((7.0, 0, 1), (7.3, 3, 6.75)).box((7.0, 0, 7.25), (7.3, 3, 13))
        before = scene.body()
        self.assertFalse(connected(before, (5, 0, 7), (10, 0, 7)))
        paint = paint_box(navpaint.WALKABLE, 6.4, 6.5, 7.9, 7.5)
        after = scene.body(paint)
        self.assertTrue(connected(after, (5, 0, 7), (10, 0, 7)))
        self.assertFalse(walkable(after, 7.15, 6.0))       # the wall itself stays closed
        self.assertTrue(walkable(after, 6.85, 6.6))        # right up to it

    def test_walkable_on_a_steep_slope_and_on_blockers(self):
        scene = Scene().floor(1, 1, 5, 13)
        scene.quad((5, 0, 1), (6.5, 2.4, 1), (6.5, 2.4, 13), (5, 0, 13))   # 58 degrees
        scene.floor(6.5, 1, 13, 13, 2.4)
        self.assertFalse(connected(scene.body(), (3, 0, 7), (10, 2.4, 7)))
        paint = navpaint.Paint()
        for key in paint_box(navpaint.WALKABLE, 4.4, 6, 7.2, 8).cells:
            x = navpaint.centre(key)[0]
            paint.set_kind(key, min(2.4, max(0.0, (x - 5) * 1.6)), navpaint.WALKABLE)
        self.assertTrue(connected(scene.body(paint), (3, 0, 7), (10, 2.4, 7)))
        slab = Scene().floor().box((5, 0, 5), (9, 1.0, 9), blocking=1)
        self.assertFalse(walkable(slab.body(), 7, 7, 1.0))
        self.assertTrue(walkable(slab.body(paint_box(navpaint.WALKABLE, 5, 5, 9, 9, 1.0)), 7, 7, 1.0))

    def test_smooth_floor_replaces_lumps(self):
        scene = Scene().floor()
        for i in range(6):
            for j in range(6):
                if (i + j) % 2:
                    scene.box((5 + i * .6, 0, 5 + j * .6), (5.3 + i * .6, 0.55, 5.3 + j * .6))
        self.assertFalse(walkable(scene.body(), 6.5, 6.5))
        body = scene.body(paint_box(navpaint.FLOOR, 4.5, 4.5, 9, 9, 0.15))
        self.assertTrue(connected(body, (2, 0, 2), (6.5, 0.15, 6.5)))
        heights = [p[1] for tile in decoded(body) for p in tile.vertices]
        self.assertLess(max(heights), 0.5)      # nobody stands on the lumps

    def test_walls_still_block_smooth_floor(self):
        wall = Scene().floor().box((7.0, 0, 0.5), (7.3, 2, 13.5))
        body = wall.body(paint_box(navpaint.FLOOR, 4, 4, 10, 10, 0.1))
        self.assertFalse(connected(body, (2, 0, 7), (12, 0, 7)))
        beam = Scene().floor().box((7.0, 1.0, 0.5), (7.6, 1.3, 13.5))   # no headroom under it
        body = beam.body(paint_box(navpaint.FLOOR, 4, 4, 10, 10, 0.1))
        self.assertFalse(connected(body, (2, 0, 7), (12, 0, 7)))
        ceiling = Scene().floor().box((5, 2.0, 5), (9, 2.4, 9))
        self.assertTrue(walkable(ceiling.body(paint_box(navpaint.FLOOR, 4, 4, 10, 10, 0.1)), 7, 7))

    def test_smooth_floor_over_nothing_bridges_a_hole(self):
        scene = Scene().floor(1, 1, 5, 13).floor(9, 1, 13, 13)
        self.assertFalse(connected(scene.body(), (3, 0, 7), (11, 0, 7)))
        body = scene.body(paint_box(navpaint.FLOOR, 4.2, 6, 9.8, 8))
        self.assertTrue(connected(body, (3, 0, 7), (11, 0, 7)))     # over two tile borders

    def test_ramp_climbs(self):
        scene = Scene().floor(1, 1, 6, 13).floor(8, 1, 13, 13, 1.5)
        paint = navpaint.Paint()
        navpaint.ramp(paint, (5.0, 0.0, 7.0), (9.0, 1.5, 7.0), 2.0)
        self.assertFalse(connected(scene.body(), (3, 0, 7), (11, 1.5, 7)))
        self.assertTrue(connected(scene.body(paint), (3, 0, 7), (11, 1.5, 7)))

    def test_two_storeys(self):
        scene = Scene().floor().floor(2, 2, 12, 12, 3.0)
        body = scene.body(paint_box(navpaint.BLOCKED, 5, 5, 9, 9, 3.0))
        self.assertTrue(walkable(body, 7, 7, 0.0))
        self.assertFalse(walkable(body, 7, 7, 3.0))

    def test_named_areas_are_tagged(self):
        paint = paint_box(navpaint.NONE, 5, 5, 9, 9, area='gate')
        body = Scene().floor().body(paint)
        found = polygon(body, 7, 7)
        self.assertEqual((found.flags, found.extra), (1 | navbuild.DOOR_FLAG, iw_hash('gate')))
        self.assertEqual(polygon(body, 3, 3).extra, 0)
        self.assertTrue(connected(body, (2, 0, 2), (7, 0, 7)))
        # A door's own floor stays the door's.
        door = (0xd00d, [(6, 4), (8, 4), (8, 10), (6, 10)], -0.5, 2.0)
        body = Scene().floor().body(paint, doors=[door])
        self.assertEqual(polygon(body, 7, 7).extra, 0xd00d)
        self.assertEqual(polygon(body, 5.4, 7).extra, iw_hash('gate'))

    def test_more_than_62_doors(self):
        doors = [(0x1000 + i, [(1.5 + (i % 10) * 1.15, 1.5 + (i // 10) * 1.6),
                               (2.1 + (i % 10) * 1.15, 1.5 + (i // 10) * 1.6),
                               (2.1 + (i % 10) * 1.15, 2.3 + (i // 10) * 1.6),
                               (1.5 + (i % 10) * 1.15, 2.3 + (i // 10) * 1.6)], -0.5, 2.0)
                 for i in range(70)]
        tags = {poly.extra for tile in decoded(Scene().floor().body(doors=doors))
                for poly in tile.polys}
        self.assertGreaterEqual(tags, {door[0] for door in doors})

    def test_a_tile_built_alone_equals_the_whole(self):
        scene = Scene().floor().box((5, 0, 5), (6, 2, 6))
        paint = paint_box(navpaint.FLOOR, 4, 4, 7, 11, 0.1)
        paint.areas['b'] = paint.areas['a'] = True
        for key in paint_box(navpaint.NONE, 8, 8, 10, 10, area='a').cells:
            paint.set_area(key, 0.0, 'a')
        builder = scene.builder(doors=[(7, [(2, 2), (3, 2), (3, 3), (2, 3)], -1.0, 2.0)])
        whole = builder.tiles(builder.grid(paint), paint)
        self.assertGreater(len(whole), 5)
        for key, data in whole.items():
            self.assertEqual(builder.tiles([key], paint).get(key), data, key)

    def test_touched_tiles_are_all_that_change(self):
        builder = Scene().floor().builder()
        paint = paint_box(navpaint.BLOCKED, 4.0, 6.0, 5.2, 7.0)
        before = builder.tiles(builder.grid())
        after = builder.tiles(builder.grid(paint), paint)
        changed = {key for key in before if before[key] != after.get(key)}
        self.assertTrue(changed)
        self.assertLessEqual(changed, builder.tiles_touching(paint.cells))

    @unittest.skipIf(os.name == 'nt', 'the stand-in helper is a shell script')
    def test_old_helper_says_so(self):
        old = navbuild._run
        with tempfile.TemporaryDirectory() as folder:
            fake = Path(folder) / 'helper'
            fake.write_text('#!/bin/sh\necho "boz-navmesh: cannot read request x" >&2\nexit 1\n', encoding='utf-8')
            fake.chmod(0o755)
            with self.assertRaises(navbuild.OutdatedHelper):
                Scene().floor().body(paint_box(navpaint.BLOCKED, 2, 2, 3, 3), helper=fake)
        self.assertIs(old, navbuild._run)

    def test_paint_outside_the_bounds_is_left_out(self):
        self.assertEqual(Scene().floor().body(paint_box(navpaint.FLOOR, 30, 30, 31, 31)),
                         Scene().floor().body())



class WorldTests(unittest.TestCase):
    def test_world_files_carry_paint(self):
        from bozkit import world
        with tempfile.TemporaryDirectory() as folder:
            made = world.empty_world()
            world.save(made, folder)
            self.assertFalse((Path(folder) / navpaint.FILE).exists())
            made.paint = paint_box(navpaint.BLOCKED, 0, 0, 1, 1)
            made.paint.areas['gate'] = False
            world.save(made, folder)
            again = world.load(folder)
            self.assertEqual(list(again.paint.entries()), list(made.paint.entries()))
            self.assertIs(world.lower(again).paint, again.paint)
            self.assertEqual(world.validate(again), world.validate(world.empty_world()))
            again.paint.areas['bad name'] = True
            self.assertIn('bad name', ' '.join(world.validate(again)))
            (Path(folder) / navpaint.FILE).write_text('{', encoding='utf-8')
            with self.assertRaises(world.WorldError):
                world.load(folder)


if __name__ == '__main__':
    unittest.main()
