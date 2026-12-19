"""Incremental navmesh rebuild on synthetic geometry (needs tools/navmesh built)."""
import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bozkit import blender_scene, navbuild, navigation, world, world_compile  # noqa: E402

try:
    HELPER = navbuild.helper_path()
except FileNotFoundError:
    HELPER = None

TILE = 6.4


def empty_navmesh() -> bytes:
    """A CIsNavMesh with the tutorial's settings, a 2 x 1 tile grid and no tiles."""
    bmin, bmax = (0.0, -1.0, 0.0), (2 * TILE, 3.0, TILE)
    config = struct.pack('<6f2i2fi2fi3f3f', 0.3, 0.2, 1.5, 0.4, 0.4, 45.0, 8, 20, 12.0, 1.3, 6,
                         6.0, 1.0, 32, *bmin, *bmax)
    mesh = navigation.NavMesh(navigation.RecastConfig(0.3, 0.2, 1.5, 0.4, 0.4, 45.0, config), 1,
                              bmin, TILE, TILE, 256, 16384, [])
    return navigation.encode(mesh)


def floor():
    """A flat floor across both tiles, in the game's winding (clockwise seen from above)."""
    vertices = [(0.0, 0.0, 0.0), (2 * TILE, 0.0, 0.0), (2 * TILE, 0.0, TILE), (0.0, 0.0, TILE)]
    return vertices, [(0, 1, 2), (0, 2, 3)]


def add_box(vertices, triangles, centre, half):
    base = len(vertices)
    for corner in range(8):
        vertices.append(tuple(centre[i] + (half[i] if corner >> i & 1 else -half[i])
                              for i in range(3)))
    triangles += [(base + a, base + c, base + b) for a, b, c in blender_scene._BOX_FACES]


def walkable(body, point):
    tiles = [navigation.decode_tile(tile.data) for tile in navigation.decode(body).tiles]
    found = navbuild._SurfaceIndex(tiles).find(point, 0.5)
    return found is not None and found.flags != 0


@unittest.skipIf(HELPER is None, 'tools/navmesh is not built')
class NavRebuildTests(unittest.TestCase):
    def setUp(self):
        vertices, triangles = floor()
        everywhere = [(0.0, 0.0, 2 * TILE, TILE)]
        self.shipped, report = navbuild.rebuild(empty_navmesh(), vertices, triangles,
                                                dirty=everywhere)
        self.assertEqual(report.tiles, 2)

    def test_fresh_build_for_new_geometry(self):
        vertices, triangles = floor()
        built = navbuild.build(empty_navmesh(), vertices, triangles)
        mesh = navigation.decode(built)
        self.assertEqual(len(mesh.tiles), 2)
        self.assertEqual(len({tile.reference for tile in mesh.tiles}), 2)
        for tile in mesh.tiles:
            decoded = navigation.decode_tile(tile.data)
            self.assertTrue(all((poly.flags, poly.extra) == (1, 0) for poly in decoded.polys))
            self.assertEqual(decoded.off_mesh_count, 0)
        self.assertTrue(walkable(built, (3.2, 0.0, 3.2)))
        # Geometry past the template's box grows it by whole tiles, both ways.
        template = navigation.decode(empty_navmesh())
        for shift in (50.0, -50.0):
            moved = navbuild.build(empty_navmesh(), [(v[0] + shift, v[1], v[2]) for v in vertices],
                                   triangles)
            self.assertTrue(walkable(moved, (3.2 + shift, 0.0, 3.2)))
            origin = navigation.decode(moved).origin
            tiles = (template.origin[0] - origin[0]) / template.tile_width
            self.assertAlmostEqual(tiles, round(tiles), places=4)

    def test_blocking_obstacles_are_not_floor(self):
        # A raised slab: walkable floor on its own, never walkable when flagged as blocking.
        def with_slab(blocking):
            vertices, triangles = floor()
            count = len(triangles)
            base = len(vertices)
            vertices += [(1.0, 0.6, 1.0), (5.4, 0.6, 1.0), (5.4, 0.6, 5.4), (1.0, 0.6, 5.4)]
            triangles += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
            flags = [0] * count + [1, 1] if blocking else None
            return navbuild.build(empty_navmesh(), vertices, triangles, blocking=flags)

        def heights(body):
            tiles = [navigation.decode_tile(tile.data) for tile in navigation.decode(body).tiles]
            return {round(v[1], 1) for tile in tiles for v in tile.vertices}
        self.assertTrue(any(h > 0.5 for h in heights(with_slab(False))))
        self.assertFalse(any(h > 0.5 for h in heights(with_slab(True))))

    def test_layout_and_walkable_floor(self):
        mesh = navigation.decode(self.shipped)
        self.assertEqual(len(mesh.tiles), 2)
        for tile in mesh.tiles:
            decoded = navigation.decode_tile(tile.data)  # validates the 40-byte BOZ layout
            self.assertTrue(decoded.polys and all(poly.flags == 1 for poly in decoded.polys))
        self.assertTrue(walkable(self.shipped, (3.2, 0.0, 3.2)))
        self.assertTrue(walkable(self.shipped, (9.6, 0.0, 3.2)))

    def test_obstacle_rebuilds_only_its_tile(self):
        vertices, triangles = floor()
        add_box(vertices, triangles, (3.2, 1.0, 3.2), (1.0, 1.0, 1.0))
        rebuilt, report = navbuild.rebuild(self.shipped, vertices, triangles,
                                           dirty=[(2.2, 2.2, 4.2, 4.2)])
        self.assertEqual(report.tiles, 1)
        before = {tile.reference: tile.data for tile in navigation.decode(self.shipped).tiles}
        after = {tile.reference: tile.data for tile in navigation.decode(rebuilt).tiles}
        self.assertEqual(set(before), set(after))
        changed = [reference for reference in before if before[reference] != after[reference]]
        self.assertEqual(len(changed), 1)
        self.assertFalse(walkable(rebuilt, (3.2, 0.0, 3.2)))      # under the box
        self.assertTrue(walkable(rebuilt, (1.2, 0.0, 1.2)))       # same tile, open floor
        self.assertTrue(walkable(rebuilt, (9.6, 0.0, 3.2)))       # untouched tile

    def test_floor_outside_edits_keeps_shipped_extent(self):
        # A rebuilt tile keeps only floor the shipped navmesh had, or floor inside the edit.
        vertices, triangles = floor()
        vertices.append((20.0, 0.0, 20.0))  # unrelated geometry does not matter
        rebuilt, _ = navbuild.rebuild(self.shipped, vertices, triangles,
                                      dirty=[(0.0, 0.0, 1.0, 1.0)])
        self.assertTrue(walkable(rebuilt, (3.2, 0.0, 3.2)))

    def test_untouched_rebuild_is_identical(self):
        vertices, triangles = floor()
        rebuilt, report = navbuild.rebuild(self.shipped, vertices, triangles, dirty=[])
        self.assertEqual(rebuilt, self.shipped)

    def test_fresh_build_keeps_window_links(self):
        # A barricade's window link (user id: its name), moved with it from its level.
        vertices, triangles = floor()
        barricade = 0xc0ffee
        link = ((2.0, 0.0, 3.2), (4.0, 0.0, 3.2), 0.4, False, barricade, world_compile.WINDOW_FLAGS)
        shipped = navbuild.build(empty_navmesh(), vertices, triangles, links=[link])
        tiles = [navigation.decode_tile(tile.data) for tile in navigation.decode(shipped).tiles]
        found = [entry for tile in tiles for entry in tile.off_mesh]
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0][-1], barricade)
        self.assertAlmostEqual(found[0][3], 0.9)    # the extra float every shipped link has
        # Its polygon is flagged as a window (128), as shipped: zombies stop at the boards.
        crossing = [tile.polys[entry[4]] for tile in tiles for entry in tile.off_mesh]
        self.assertEqual([poly.flags for poly in crossing], [world_compile.WINDOW_FLAGS])
        # In its level the barricade stood at x 3 m; placed at x 9.6 m, turned 90 degrees.
        half = 0.5 ** 0.5
        moved = world_compile.window_links(shipped, barricade, ((300.0, 0.0, 320.0),
                                                                (0.0, 0.0, 0.0, 1.0)),
                                           ((960.0, 0.0, 320.0), (0.0, half, 0.0, half)))
        self.assertEqual(len(moved), 1)
        self.assertEqual(moved[0][5], world_compile.WINDOW_FLAGS)   # the flags come with it
        start, end = moved[0][0], moved[0][1]
        self.assertAlmostEqual(abs(start[2] - end[2]), 2.0, places=3)   # now across Z
        self.assertAlmostEqual(start[0], 9.6, places=3)
        self.assertAlmostEqual(end[0], 9.6, places=3)
        # A barricade without a link of its own gets one generated through it.
        generated = world_compile.window_links(shipped, 0xbad, ((300.0, 0.0, 320.0),
                                                                (0.0, 0.0, 0.0, 1.0)),
                                               ((300.0, 0.0, 320.0), (0.0, 0.0, 0.0, 1.0)))
        self.assertEqual(len(generated), 1)
        self.assertAlmostEqual(generated[0][1][2] - generated[0][0][2], 2.0, places=3)



class ZombieJumpTests(unittest.TestCase):
    def test_a_zombie_jump_lowers_to_its_two_ends(self):
        from bozkit import world
        jump = world.Prefab('Drop', (100.0, 300.0, 0.0), piece=world.ZOMBIE_JUMP, parts=[
            world.Volume('From', 'marker', (0.0, 0.0, 0.0)),
            world.Volume('To', 'marker', (0.0, -300.0, 200.0))])
        broken = world.Prefab('Half', piece=world.ZOMBIE_JUMP,
                              parts=[world.Volume('From', 'marker', (0.0, 0.0, 0.0))])
        layout = world.lower(world.World(prefabs=[jump, broken]))
        self.assertEqual(layout.jumps[0], ('Drop', (100.0, 300.0, 0.0), (100.0, 0.0, 200.0)))
        self.assertEqual(layout.jumps[1][0], 'Half')
        self.assertIsNone(layout.jumps[1][2])
        # The markers are only editor handles: nothing in the level, nothing for boz.get.
        self.assertFalse([e for e in layout.entities if e.script.get('name', '').startswith('Drop')])
        self.assertNotIn('Drop.From', [entry['name'] for entry in world.describe(
            world.World(prefabs=[jump]))])
        links, warnings = world_compile.jump_links(layout.jumps)
        self.assertEqual(links, [((1.0, 3.0, 0.0), (1.0, 0.0, 2.0), world_compile.JUMP_RADIUS,
                                  False, world_compile.iw_hash('Drop'), world_compile.JUMP_FLAGS)])
        self.assertEqual(warnings, ['zombie jump Half needs its From and To markers'])


@unittest.skipIf(HELPER is None, 'tools/navmesh is not built')
class ZombieJumpBuildTests(unittest.TestCase):
    def test_a_jump_down_is_a_one_way_link_zombies_jump(self):
        # A low floor in the first tile, a floor 3 m up in the second: no way between them.
        vertices = [(0.0, 0.0, 0.0), (TILE, 0.0, 0.0), (TILE, 0.0, TILE), (0.0, 0.0, TILE),
                    (TILE + 0.6, 3.0, 0.0), (2 * TILE, 3.0, 0.0), (2 * TILE, 3.0, TILE),
                    (TILE + 0.6, 3.0, TILE)]
        triangles = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]
        user = world_compile.iw_hash('Drop')
        jump = ((TILE + 1.2, 3.0, 3.2), (TILE - 1.0, 0.0, 3.2), world_compile.JUMP_RADIUS, False,
                user, world_compile.JUMP_FLAGS)
        built = navbuild.build(empty_navmesh(), vertices, triangles, links=[jump])
        tiles = [navigation.decode_tile(tile.data) for tile in navigation.decode(built).tiles]
        found = [(tile, entry) for tile in tiles for entry in tile.off_mesh if entry[-1] == user]
        self.assertEqual(len(found), 1)
        tile, entry = found[0]
        self.assertEqual(entry[5] & 1, 0)                       # one way: From to To only
        self.assertEqual(tile.polys[entry[4]].flags, world_compile.JUMP_FLAGS)
        self.assertEqual(world_compile.unattached_jumps(built, [jump]), [])
        # An end in the air is reported: Detour would never join it to the floor.
        floating = (jump[0], (TILE - 1.0, 6.0, 3.2), *jump[2:])
        self.assertEqual(world_compile.unattached_jumps(built, [floating]), [user])


@unittest.skipIf(HELPER is None, 'tools/navmesh is not built')
class DropdownBuildTests(unittest.TestCase):
    # A low floor in the first tile, a floor 3 m up in the second, its edge facing -x.
    VERTICES = [(0.0, 0.0, 0.0), (TILE, 0.0, 0.0), (TILE, 0.0, TILE), (0.0, 0.0, TILE),
                (TILE + 0.6, 3.0, 0.0), (2 * TILE, 3.0, 0.0), (2 * TILE, 3.0, TILE),
                (TILE + 0.6, 3.0, TILE)]
    TRIANGLES = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]

    @staticmethod
    def box(x0, x1, y0, y1, z0, z1):
        return [(x * 100, y * 100, z * 100) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]

    def drop(self, zombies=True):
        return world.Drop('Drop', self.box(TILE + 0.4, TILE + 2.0, 2.5, 3.5, 1.0, 4.0),
                          self.box(TILE - 2.5, TILE - 0.5, -0.5, 1.0, 1.0, 4.0), zombies)

    def test_ledge_and_landing_are_tagged_as_the_game_tags_a_jump_point(self):
        drop = self.drop()
        volumes, warnings = world_compile.drop_areas([drop])
        self.assertEqual(warnings, [])
        built = navbuild.build(empty_navmesh(), self.VERTICES, self.TRIANGLES, doors=volumes)
        jump, land = (world_compile.iw_hash(n) for n in world_compile.drop_names('Drop'))
        polys = [poly for tile in navigation.decode(built).tiles
                 for poly in navigation.decode_tile(tile.data).polys if poly.kind == 0]
        self.assertTrue(polys and {p.flags for p in polys if p.extra == jump} == {0x4001})
        self.assertEqual({p.flags for p in polys if p.extra == land}, {0x1})
        self.assertEqual(world_compile.drop_problems(built, [drop]), [])

    def test_the_zombie_link_starts_at_the_edge_and_lands_out_from_it(self):
        drop = self.drop()
        volumes, _warnings = world_compile.drop_areas([drop])
        built = navbuild.build(empty_navmesh(), self.VERTICES, self.TRIANGLES, doors=volumes)
        (link,) = world_compile.drop_links(built, [drop])
        start, end = link[0], link[1]
        self.assertAlmostEqual(start[1], 3.0, delta=0.3)
        self.assertAlmostEqual(end[1], 0.0, delta=0.3)
        # Just past the navmesh's edge (the floor from TILE + 0.6, less the agent's radius).
        self.assertTrue(TILE + 0.6 < start[0] < TILE + 1.0, start)
        self.assertLess(end[0], start[0] - world_compile.DROP_OUT)   # well out from the edge
        self.assertEqual(link[-1], world_compile.JUMP_FLAGS)
        self.assertEqual(world_compile.drop_links(built, [self.drop(zombies=False)]), [])

    def test_a_ledge_on_a_tile_border_still_drops(self):
        # The upper floor ends exactly on the tile border: Detour marks that edge as a link to
        # the next tile (0x8000 | side), which the game's drop skips; nothing is there, so it opens.
        end = TILE + 0.7   # eroded by the agent's radius, the floor ends on a tile border
        vertices = [(0.0, 0.0, 0.0), (2 * TILE, 0.0, 0.0), (2 * TILE, 0.0, TILE), (0.0, 0.0, TILE),
                    (0.0, 3.0, 0.0), (end, 3.0, 0.0), (end, 3.0, TILE), (0.0, 3.0, TILE)]
        triangles = [(0, 1, 2), (0, 2, 3), (4, 5, 6), (4, 6, 7)]
        drop = world.Drop('Edge', self.box(TILE - 1.0, TILE, 2.5, 3.5, 1.0, 4.0),
                          self.box(TILE + 0.5, TILE + 2.5, -0.5, 1.0, 1.0, 4.0))
        volumes, _warnings = world_compile.drop_areas([drop])
        built = navbuild.build(empty_navmesh(), vertices, triangles, doors=volumes)
        tag = world_compile.iw_hash('Edge_jump')
        opened = navbuild.open_border_edges(built, [tag])

        def border_edges(body):
            return sum(1 for _tile, poly in world_compile._tagged_polygons(body, tag)
                       for nei in poly.neighbours[:len(poly.vertices)] if nei & 0x8000)
        self.assertGreater(border_edges(built), 0)
        self.assertEqual(border_edges(opened), 0)
        # Floor that goes on across a border keeps its link.
        self.assertEqual(navbuild.open_border_edges(built, [0x12345]), built)

    def test_problems(self):
        upside_down = world.Drop('Up', self.drop().landing, self.drop().ledge)
        self.assertEqual(len(world_compile.drop_areas([upside_down])[1]), 1)
        self.assertEqual(len(world_compile.drop_areas([world.Drop('Half', None, None)])[1]), 1)
        # A Ledge over the middle of the floor holds no edge to walk off.
        inland = world.Drop("Inland", self.box(TILE + 2.0, TILE + 3.0, 2.5, 3.5, 2.0, 4.0),
                            self.drop().landing)
        volumes, _warnings = world_compile.drop_areas([inland])
        built = navbuild.build(empty_navmesh(), self.VERTICES, self.TRIANGLES, doors=volumes)
        self.assertEqual(len(world_compile.drop_problems(built, [inland])), 1)

    def test_a_jump_through_a_wall_is_not_clear(self):
        wall = [(150.0, 0.0, -500.0), (150.0, 400.0, -500.0), (150.0, 0.0, 500.0), (150.0, 400.0, 500.0)]
        triangles = [(0, 1, 2), (1, 3, 2)]
        self.assertFalse(world_compile.jump_clear(wall, triangles, (2.0, 3.0, 0.0), (1.0, 0.0, 0.0)))
        self.assertTrue(world_compile.jump_clear(wall, triangles, (3.0, 3.0, 0.0), (2.0, 0.0, 0.0)))


if __name__ == '__main__':
    unittest.main()
