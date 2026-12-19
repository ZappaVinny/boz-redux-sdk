"""The editor (boz_suite app template) in background Blender. Run with run_suite_test.py, which
builds the suite, makes a map project and starts Blender with it."""
import os
import shutil
import sys
from pathlib import Path

import bpy

suite = sys.modules["bl_app_templates_user.boz_suite"]
link, tabs, placeholders, convert = suite.link, suite.tabs, suite.placeholders, suite.convert
objects_ui = suite.objects
world = link.world
LIBRARY = bool(os.environ.get("BOZ_TEST_LIBRARY"))
PICKUP = "ingame/pickups/pickups.group.bin#0x105caeb0"


def check(condition, message):
    if not condition:
        print(f"BOZ_SUITE_FAILED: {message}")
        sys.exit(1)


def select_only(*objects, active=None):
    for other in bpy.context.selected_objects:
        other.select_set(False)
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = active or objects[-1]


def same_rotation(a, b):
    return abs(sum(x * y for x, y in zip(a, b))) > 0.9999   # q and -q are the same rotation


project = Path(os.environ["BOZ_PROJECT"])
scene = bpy.context.scene

# The shell
check(set(tabs.TAB_NAMES) <= {w.name for w in bpy.data.workspaces}, "every tab exists")
check("Shading" not in bpy.data.workspaces, "unused factory workspaces are gone")
check(hasattr(bpy.types, "BOZ_PT_shipped_files"), "the shipped-map tools are registered")
registered = [name for name in dir(bpy.types) if name.startswith("BOZ_PT_placeholder")]
check(len(registered) == len(placeholders.PLACEHOLDERS), "every placeholder has a panel")
check(not bpy.types.OBJECT_PT_relations.poll(bpy.context), "stock object panels are hidden")
check(bpy.types.TOPBAR_HT_upper_bar.draw_left.__module__.endswith("shell"), "the top bar is ours")
check(scene.unit_settings.scale_length < 0.011, "one unit is a centimetre")

source = world.load(project / "source")


def map_volume_checks(anchor, door):
    """Sector, zone and portal volumes: their boxes, settings, a door's Opens zones link and the
    Show switches."""
    sector = convert.volume_object(world.Volume("Hall", "sector", size=(800.0, 300.0, 800.0)), scene)
    box = convert.volume_object(world.Volume("Hall_Box", "zone", size=(800.0, 300.0, 800.0),
                                             zone="Hall_Zone"), scene)
    start = convert.volume_object(world.Volume("Start", "zone", size=(400.0, 300.0, 400.0),
                                               starting=True), scene)
    for obj, dx in ((sector, 0.0), (box, 0.0), (start, 1200.0)):
        obj.location = (anchor[0] + dx, anchor[1], anchor[2] + 150.0)
    check(sector.instance_collection.name == "BOZ Volume: sector" and box.boz.zone == "Hall_Zone"
          and start.boz.starting, "sector and zone volumes keep their kind and settings")
    kinds = [k.name for k in suite.prefab_links.kinds(door, scene.boz.base)]
    check("zones" in kinds, f"a door of yours has Opens zones ({kinds})")
    _bad, warn = suite.prefab_links.check(scene)
    check(any("zone Hall_Zone never opens" in m for m, _n in warn),
          f"a zone no door opens is warned ({warn})")
    suite.prefab_links.write(door, {"zones": ["Hall_Box"]})
    bad, warn = suite.prefab_links.check(scene)
    check(not any("never opens" in m for m, _n in warn), f"and not once a door opens it ({warn})")
    check(not any("Hall_Box" in m for m, _n in bad), f"a zone box is a zone link target ({bad})")
    back = link.scene_to_world(scene, [])
    hall = next(v for v in back.volumes if v.name == "Hall_Box")
    check((hall.kind_of, hall.zone, hall.starting) == ("zone", "Hall_Zone", False)
          and next(v for v in back.volumes if v.name == "Start").starting,
          "zone volumes are written with their zone and starting flag")
    # Zone markers show unless Links' Zones is unticked, not with Volumes.
    scene.boz_show_links = True
    scene.boz_link_zones = True
    check(not box.hide_get() and not start.hide_get(), "Links with Zones shows the zone markers")
    scene.boz_link_zones = False
    check(box.hide_get() and start.hide_get() and not sector.hide_get(),
          "Links without Zones hides the zone markers only")
    scene.boz_link_zones = True
    scene.boz_show_links = False
    check(not box.hide_get(), "Links off keeps the zone markers")
    check(not hasattr(scene, "boz_volume_zone"), "zones are no longer a Volumes kind")
    scene.boz_volume_sector = False
    check(sector.hide_get(), "the Volumes filter hides a kind")
    scene.boz_volume_sector = True
    scene.boz_show_volumes = False
    check(sector.hide_get(), "Volumes off hides every volume")
    scene.boz_show_volumes = True
    check(not sector.hide_get(), "and Volumes on brings them back")
    scene.boz_show_links = True
    # A Lure point: its settings are panel fields, written as the volume's settings.
    bait = convert.volume_object(world.Volume("Bait", "lure", size=(60.0, 60.0, 60.0),
                                              properties={"arrive": "attack", "zombies": 2}), scene)
    bait.location = (anchor[0] + 2400.0, anchor[1], anchor[2] + 30.0)
    check(bait.boz.volume == "lure" and bait.boz.lure_arrive == "attack" and bait.boz.lure_zombies == 2
          and bait.boz.lure_enabled, "a Lure point reads its settings into the panel")
    bait.boz.lure_seconds = 12.5
    bait.boz.lure_enabled = False
    lure = next(v for v in link.scene_to_world(scene, []).volumes if v.name == "Bait")
    check(lure.kind_of == "lure" and lure.properties.get("arrive") == "attack"
          and lure.properties.get("seconds") == 12.5 and lure.properties.get("enabled") is False
          and lure.properties.get("zombies") == 2,
          f"a Lure point is written with its settings ({lure.properties})")
    # A Marker: an empty point with arrows, written back as a marker where it stands.
    spot = convert.volume_object(world.Volume("Spot", "marker", size=(20.0, 20.0, 20.0)), scene)
    spot.location = (anchor[0] + 2600.0, anchor[1], anchor[2] + 30.0)
    check(spot.empty_display_type == "ARROWS", "a Marker shows arrows")
    marker = next(v for v in link.scene_to_world(scene, []).volumes if v.name == "Spot")
    check(marker.kind_of == "marker", f"a Marker is written as a marker ({marker.kind_of})")


def walk_checks(label):
    """Walkable paint: strokes, erasing, undo, saving, the live tiles and the problems found."""
    walk, live_view = suite.walk_tab, suite.walk_live
    navpaint = walk.navpaint
    if scene.boz.inherit:
        check("new maps" in walk.refused(scene), "an inherited map refuses paint")
        check(live_view.live is None, "and has no live view")
        return
    floor = next(o for o in scene.objects if o.boz.role == "model" and o.boz.collision == "floor"
                 and not o.boz.source)
    check(walk.refused(scene) == "", f"a new map can be painted ({walk.refused(scene)})")
    bpy.context.view_layer.update()
    centre = sum((floor.matrix_world @ v.co for v in floor.data.vertices),
                 floor.location * 0.0) / len(floor.data.vertices)
    surface = walk.Surface(bpy.context)
    cx, cy, cz = live_view.from_blender(centre)
    live_view.stop()
    walk.write(scene, navpaint.Paint())

    def stroke(brush, points, radius=0.4, **options):
        made = walk.Stroke(scene, brush, radius, surface, **options)
        for point in points:
            made.add(point)
        return made

    line = [(cx - 1 + i * 0.5, cy, cz) for i in range(5)]
    bpy.ops.ed.undo_push(message="before paint")
    made = stroke("blocked", line)
    check(made.finish() > 100, "a stroke paints cells")
    painted = walk.read(scene).copy()
    off = navpaint.stale(painted, walk.near_surface(bpy.context))
    check(not off, f"the paint is on what is there ({len(off)} of {len(painted)} off)")
    bpy.ops.ed.undo_push(message="paint")
    made = stroke("walkable", line)
    made.cancel()
    check(list(walk.read(scene).entries()) == list(painted.entries()), "a cancelled stroke changes nothing")
    stroke("erase", line[:2]).finish()
    check(0 < len(walk.read(scene)) < len(painted), "the eraser takes paint off")
    bpy.ops.ed.undo_push(message="erase")
    bpy.ops.ed.undo()
    check(list(walk.read(bpy.context.scene).entries()) == list(painted.entries()),
          f"undo brings a stroke back ({len(walk.read(bpy.context.scene))} of {len(painted)})")


def walk_more_checks(label):
    """(after undo: objects are new ones)"""
    walk, live_view = suite.walk_tab, suite.walk_live
    scene = bpy.context.scene
    floor = next(o for o in scene.objects if o.boz.role == "model" and o.boz.collision == "floor"
                 and not o.boz.source)
    centre = sum((floor.matrix_world @ v.co for v in floor.data.vertices),
                 floor.location * 0.0) / len(floor.data.vertices)
    cx, cy, cz = live_view.from_blender(centre)
    surface = walk.Surface(bpy.context)
    paint = walk.read(scene)
    check(bpy.ops.boz.walk_area_add("EXEC_DEFAULT", name="gate", open=False) == {"FINISHED"},
          "a named area is added")
    check(walk.read(scene).areas == {"gate": False} and scene.boz_walk.area == "gate", "and chosen")
    try:
        refused_name = bpy.ops.boz.walk_area_add("EXEC_DEFAULT", name=floor.name)
    except RuntimeError as exc:
        refused_name = str(exc)
    check("taken" in str(refused_name), f"an object's name is refused ({refused_name})")
    area = walk.Stroke(scene, "area", 0.4, surface, area="gate")
    area.add((cx, cy, cz + 1.5))
    check(area.finish() > 20, "the area is painted")
    ramp = walk.Stroke(scene, "ramp", 0.5, surface)
    ramp.add((cx - 2, cy, cz - 2))
    ramp.add((cx, cy + 0.5, cz - 2))
    check(ramp.finish() > 100, "a ramp is laid")
    smooth = walk.Stroke(scene, "floor", 0.5, surface)
    smooth.add((cx + 1.5, cy, cz - 1.0))
    check(smooth.finish() > 50, "smooth floor is laid")
    positions, colours = walk._drawn.geometry(paint, list(walk.read(scene).cells)[:50])
    check(len(positions) == len(colours) and len(positions) % 6 == 0, "the paint draws")
    source_world = link.scene_to_world(scene, [])
    check(list(source_world.paint.entries()) == list(walk.read(scene).entries()), "the world has the paint")
    if not LIBRARY:
        return
    import time
    message = suite.preview.build(bpy.context)
    live = live_view.live
    check(live is not None and live.tiles, f"the walkable view is live ({message})")
    overlay = live_view.overlay()
    before = len(overlay.data.polygons)
    began = time.perf_counter()
    spot = next(tile.vertices and tuple(sum(tile.vertices[v][i] for v in poly.vertices) / len(poly.vertices)
                                        for i in range(3))
                for tile in live.tiles.values() for poly in tile.polys
                if poly.flags and poly.kind == 0 and len(poly.vertices) > 3)
    check(live.islands.polygon_at(spot, 0.4) is not None, "there is floor to block")
    made = walk.Stroke(scene, "blocked", 0.6, surface)
    made.add(spot)
    made.finish()
    took = time.perf_counter() - began
    check(not live.dirty and len(overlay.data.polygons) > 0, "a stroke rebuilds its tiles")
    check(live.islands.polygon_at(spot, 0.4) is None, "and closes the floor there")
    print(f"BOZ_SUITE_INFO walk: live stroke {took * 1000:.0f} ms, {before} -> {len(overlay.data.polygons)} faces")
    alone = {key: live.builder.tiles([key], walk.read(scene)) for key in live.tiles}
    whole = live.builder.tiles(live.builder.grid(walk.read(scene)), walk.read(scene))
    nav = suite.walk_live.navigation
    check(all(whole.get(key) == got.get(key) for key, got in alone.items()), "a tile alone equals the whole")
    check({k: (v.vertices, [(p.vertices, p.flags, p.extra) for p in v.polys]) for k, v in live.tiles.items()}
          == {k: (d.vertices, [(p.vertices, p.flags, p.extra) for p in d.polys])
              for k, d in ((k, nav.decode_tile(b)) for k, b in whole.items())},
          "the live view equals a full build")
    check(not live.stale, "painting is not a geometry change")
    floor.location.z += 300.0
    bpy.context.view_layer.update()
    check(live.stale, "moving a model is")
    found = walk.warnings(scene)
    check(any("no surface" in m for m, _n in found), f"paint left behind is reported ({found})")
    bpy.ops.boz.walk_stale("EXEC_DEFAULT", action="drop")
    floor.location.z -= 300.0
    bpy.context.view_layer.update()
    bpy.ops.boz.walk_stale("EXEC_DEFAULT", action="drop")
    suite.preview.build(bpy.context)
    check(not live_view.live.stale, "Refresh brings the view up to date")
    spawn = next(o for o in scene.objects if o.boz.source == "spawn_player_2")
    spawn.location.x += 5000.0
    bpy.context.view_layer.update()
    live_view.live.stale = False
    check(any(spawn.name in m for m, _n in walk.warnings(scene)), "a spawn off the floor is reported")
    spawn.location.x -= 5000.0
    bpy.context.view_layer.update()


def sky_checks(label):
    """The Sky panel: a sky from one picture (a cross), Kino's sky, the sky box, a sky on a face."""
    from PIL import Image
    sky_tab = suite.sky_tab
    sky = sky_tab.sky
    colours = {"right": (220, 40, 40), "left": (40, 200, 40), "up": (40, 80, 230),
               "down": (230, 220, 40), "front": (230, 40, 230), "back": (40, 220, 220)}
    picture = Image.new("RGB", (512, 384))
    for face, (column, row) in sky.LAYOUTS["cross"][1].items():
        picture.paste(colours[face], (column * 128, row * 128, (column + 1) * 128, (row + 1) * 128))
    path = project / "cross_sky.png"
    picture.save(path)
    bpy.ops.boz.sky_add_image("EXEC_DEFAULT", filepath=str(path), name="dusk")
    folder = project / "source" / "skies" / "dusk"
    check((folder / "front.png").is_file() and (folder / "picture.png").is_file(),
          f"{label}: a sky from a picture is cut into its faces")
    check(Image.open(folder / "up.png").getpixel((5, 5)) == colours["up"], f"{label}: the up face is right")
    bpy.ops.boz.sky_swap("EXEC_DEFAULT", name="dusk", first="front", second="back")
    check(Image.open(folder / "front.png").getpixel((5, 5)) == colours["back"], f"{label}: Swap swaps faces")
    bpy.ops.boz.sky_recut("EXEC_DEFAULT", name="dusk", layout_kind="cross")
    check(Image.open(folder / "front.png").getpixel((5, 5)) == colours["front"], f"{label}: Cut again")
    if LIBRARY:
        bpy.ops.boz.sky_add_game("EXEC_DEFAULT")
        check(any(s.get("game") == "kino" for s in sky_tab.skies()), f"{label}: Kino's sky is listed")
    bpy.ops.boz.sky_box("EXEC_DEFAULT", name="dusk")
    box = bpy.data.objects.get(sky_tab.SKY_BOX)
    check(box is not None and box.boz.collision == "none", f"{label}: the sky box is made, no collision")
    material = box.material_slots[0].material
    check(sky_tab.sky_of(material) == "dusk", f"{label}: the sky box shows the sky")
    node = material.node_tree.nodes.get("BOZ Sky")
    check(node is not None and node.image is not None and tuple(node.image.size) == (512, 256),
          f"{label}: the sky material has its viewport picture")
    fake = type("Panel", (), {"layout": FakeLayout()})()
    try:
        sky_tab.BOZ_PT_sky.draw(fake, bpy.context)
    except Exception as exc:   # noqa: BLE001
        check(False, f"{label}: the Sky panel fails: {exc!r}")
    saved = link.scene_to_world(scene, [])
    mesh = next((m for m in saved.meshes if m.name == convert.mesh_name(box)), None)
    check(mesh is not None and [t.sky for t in mesh.textures] == ["dusk"],
          f"{label}: the sky box is written with a sky slot "
          f"({[(m.name, [t.sky for t in m.textures]) for m in saved.meshes][-4:]})")
    check(sky_tab.problems(scene) == [], f"{label}: no sky problems ({sky_tab.problems(scene)})")


def build_and_compile(label):
    bpy.ops.wm.save_as_mainfile(filepath=str(project / "map.blend"))
    saved = world.load(project / "source")
    check(world.validate(saved) == [], f"{label}: the saved world is valid ({world.validate(saved)})")
    if LIBRARY:
        sdk_project = link.sdk_project
        built = sdk_project.load_project(project)
        output, _report = sdk_project.build_project(built, game=suite.palette.library.LibraryPack())
        data = (output / "scripts" / "boz" / "world_data.lua").read_text(encoding='utf-8')
        check((output / "scripts" / "boz" / "objects" / "runtime.lua").is_file(),
              f"{label}: the map runtime is installed")
        return saved, data
    return saved, ""


def material_own_checks(label):
    """Meshes with the same texture share a material; Make own gives one its own copy, which
    stays its own when the map opens again (share_materials)."""
    scene = link.map_scene()
    obj = next((o for o in scene.objects if o.type == "MESH" and o.material_slots
                and o.material_slots[0].material is not None
                and convert.SHARED_KEY in o.material_slots[0].material), None)
    if obj is None:
        print(f"BOZ_SUITE_INFO {label}: no shared material to check Make own")
        return
    shared = obj.material_slots[0].material
    twin = obj.copy()
    twin.data = obj.data.copy()
    scene.collection.objects.link(twin)
    check(twin.material_slots[0].material == shared and shared.users > 1,
          f"{label}: the copy shares the material ({shared.users} users)")
    select_only(twin, active=twin)
    bpy.ops.boz.material_own(slot=0)
    own = twin.material_slots[0].material
    check(own != shared and obj.material_slots[0].material == shared,
          f"{label}: Make own gives only that mesh a copy")
    convert.share_materials()
    check(twin.material_slots[0].material == own, f"{label}: an own material is not merged back")
    data = twin.data
    bpy.data.objects.remove(twin)
    bpy.data.meshes.remove(data)
    bpy.data.materials.remove(own)


def texture_relink_checks(label):
    """Saving names texture files after meshes and removes old ones: an image follows its
    file through a rename, nothing is packed into map.blend, and the pixels survive a reopen."""
    source = (project / "source" / "textures").resolve()
    scene = link.map_scene()
    found = None
    for obj in scene.objects:
        if obj.type != "MESH" or obj.data is None or not obj.material_slots:
            continue
        image = convert.image_of(obj.material_slots[0].material)
        if image is not None and image.filepath and \
                Path(bpy.path.abspath(image.filepath)).resolve().parent == source:
            found = obj, image
            break
    if found is None:
        print(f"BOZ_SUITE_INFO {label}: no mesh with a texture file to check relinking")
        return
    obj, image = found
    before = convert.texture_of_image(image)
    old_name = obj.data.name
    for name in ("Relinked_Mesh", old_name):
        obj.data.name = name
        bpy.ops.wm.save_as_mainfile(filepath=str(project / "map.blend"))
        path = Path(bpy.path.abspath(image.filepath))
        check(path.is_file(), f"{label}: the image follows its file after a save as {name} ({path})")
        check(convert.texture_of_image(image).bgra == before.bgra, f"{label}: its pixels are kept")
    packed = [i.name for i in bpy.data.images if i.packed_file and i.filepath
              and Path(bpy.path.abspath(i.filepath)).resolve().parent == source]
    check(not packed, f"{label}: no project textures packed into map.blend ({packed[:5]})")
    image_name = image.name
    bpy.ops.wm.open_mainfile(filepath=str(project / "map.blend"))
    again = bpy.data.images.get(image_name)
    detail = "missing" if again is None else (
        f"{again.source} {again.filepath!r} {tuple(again.size)} packed={bool(again.packed_file)} "
        f"file={Path(bpy.path.abspath(again.filepath)).is_file()}")
    got = convert.texture_of_image(again) if again is not None else None
    check(got is not None and got.bgra == before.bgra,
          f"{label}: the texture reads back after reopening map.blend ({detail}; "
          f"{got and (got.width, got.height)} vs {(before.width, before.height)}; "
          f"names {[i.name for i in bpy.data.images][:8]})")


def _synthetic_gun(path):
    """A high-quality test gun: a dense textured tube (colour and normal maps) skinned to an
    armature with tag_weapon and tag_clip (no magazine mesh), written to *path*."""
    import bmesh
    mesh = bpy.data.meshes.new("HQ gun")
    shape = bmesh.new()
    bmesh.ops.create_cone(shape, cap_ends=True, segments=64, radius1=4.0, radius2=4.0, depth=60.0)
    bmesh.ops.subdivide_edges(shape, edges=shape.edges[:], cuts=6, use_grid_fill=True)
    shape.to_mesh(mesh)
    shape.free()
    mesh.uv_layers.new(name="UVMap")
    for loop, uv in zip(mesh.loops, mesh.uv_layers[0].data):
        co = mesh.vertices[loop.vertex_index].co
        uv.uv = ((co.x + 4) / 8, (co.z + 30) / 60)
    colour = bpy.data.images.new("hq_gun_c", 1024, 1024)
    colour.pixels.foreach_set([0.6, 0.3, 0.2, 1.0] * (1024 * 1024))
    normal = bpy.data.images.new("hq_gun_n", 256, 256)
    normal.pixels.foreach_set([0.5, 0.5, 1.0, 1.0] * (256 * 256))
    for image in (colour, normal):
        image.pack()
    material = bpy.data.materials.new("hq_gun")
    material.use_nodes = True
    nodes = material.node_tree.nodes
    principled = nodes["Principled BSDF"]
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = colour
    material.node_tree.links.new(tex.outputs["Color"], principled.inputs["Base Color"])
    ntex = nodes.new("ShaderNodeTexImage")
    ntex.image = normal
    nmap = nodes.new("ShaderNodeNormalMap")
    material.node_tree.links.new(ntex.outputs["Color"], nmap.inputs["Color"])
    material.node_tree.links.new(nmap.outputs["Normal"], principled.inputs["Normal"])
    mesh.materials.append(material)
    gun = bpy.data.objects.new("HQ gun", mesh)
    rig_data = bpy.data.armatures.new("Joints")
    rig = bpy.data.objects.new("Joints", rig_data)
    bpy.context.scene.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    for name, head in (("tag_weapon", (0, 0, 0)), ("tag_clip", (0, 0, -10))):
        bone = rig_data.edit_bones.new(name)
        bone.head, bone.tail = head, (head[0], head[1] + 5, head[2])
    rig_data.edit_bones["tag_clip"].parent = rig_data.edit_bones["tag_weapon"]
    bpy.ops.object.mode_set(mode="OBJECT")
    group = gun.vertex_groups.new(name="tag_weapon")
    group.add(range(len(mesh.vertices)), 1.0, "REPLACE")
    gun.modifiers.new("Armature", "ARMATURE").object = rig
    gun.parent = rig
    bpy.data.libraries.write(str(path), {gun, rig}, fake_user=True)
    triangles = sum(len(p.vertices) - 2 for p in mesh.polygons)
    for obj in (gun, rig):
        bpy.data.objects.remove(obj)
    return triangles


IDGUN = Path(os.environ.get("BOZ_SDK_ROOT", ".")).parent / "boz-redux" / "original" / "idgun_world.blend"


def asset_checks(label):
    """The Assets tab: import a high-quality model, make its game version (both presets), the
    checks, Save edits, place it in the map."""
    at = suite.assets_tab
    assets_mod = at.assets
    source_path = project.parent / f"hq_gun_{label}.blend"
    high = _synthetic_gun(source_path)
    check(high > 4000, f"{label}: the test gun is high quality ({high} triangles)")
    bpy.ops.boz.asset_import("EXEC_DEFAULT", filepath=str(source_path), kind="weapon", preset="stock")
    names = [i.name for i in scene.boz_assets]
    check(names == [f"hq_gun_{label}"], f"{label}: the asset is listed ({names})")
    name = names[0]
    stats = at.stats_of(name)
    check(stats and not stats["errors"], f"{label}: the game version is made ({stats})")
    check(stats["triangles"] <= 1500 and max(max(t) for t in stats["textures"]) <= 512,
          f"{label}: the stock preset's budget and textures ({stats['triangles']}, {stats['textures']})")
    check(any("magazine" in w for w in stats["warnings"]), f"{label}: the missing magazine warns")
    print(f"BOZ_SUITE_INFO {label} asset: {high} -> {stats['triangles']} triangles")
    check((project / "assets" / name / source_path.name).is_file(), f"{label}: the source is copied")
    scene.boz_asset_settings.preset = "pc"
    bpy.ops.boz.asset_make()
    stats = at.stats_of(name)
    check(1500 < stats["triangles"] <= 4000 and max(max(t) for t in stats["textures"]) <= 1024,
          f"{label}: the PC preset ({stats['triangles']}, {stats['textures']})")
    view = bpy.data.scenes.get(link.ASSET_SCENE)
    check(view is not None and view.objects.get(at.GAME_OBJECT) is not None
          and any(o.get("boz_preview") == "asset_high" for o in view.objects),
          f"{label}: the Assets view shows both versions")
    check(not any(o.get("boz_preview") for o in scene.objects), f"{label}: the map is untouched")
    game_obj = view.objects[at.GAME_OBJECT]
    game_obj.data.vertices[0].co.z += 5.0
    bpy.ops.boz.asset_save_edits()
    check(at.asset_def(name).edited, f"{label}: Save edits keeps the hand edit")
    model, _textures = assets_mod.load_game(project / "source", name)
    check(model.weights and len(model.weights) == len(model.vertices), f"{label}: edits keep bone weights")
    scene.cursor.location = (0.0, -300.0, 0.0)
    bpy.ops.boz.asset_place(name=name)
    copy = next((o for o in scene.objects if o.get("boz_asset") == name), None)
    check(copy is not None and copy.type == "MESH" and copy.data.materials,
          f"{label}: the asset is placed in the map")
    try:
        bpy.ops.boz.asset_remove("EXEC_DEFAULT")
    except RuntimeError:
        pass        # refused (reported as an error)
    check(at.asset_def(name) is not None, f"{label}: an asset placed in the map is not removed")
    stand_in = bpy.data.objects.new("dropped asset", None)   # dragged from My assets
    stand_in["boz_asset_kind"], stand_in["boz_asset"] = "asset", name
    convert.map_collection(scene).objects.link(stand_in)
    stand_in.location = (200.0, -300.0, 0.0)
    suite.palette.realize()
    copies = [o for o in scene.objects if o.get("boz_asset") == name]
    check(len(copies) == 2 and "dropped asset" not in bpy.data.objects,
          f"{label}: an asset dropped from the palette is placed ({[o.name for o in copies]})")
    back = link.scene_to_world(scene, [])
    placed = [m for m in back.models if m.asset == name]
    check(placed and placed[0].collision == "solid", f"{label}: the placed asset is written ({placed})")
    fake = type("Panel", (), {"layout": FakeLayout()})()
    for panel in (at.BOZ_PT_assets, at.BOZ_PT_asset_settings, at.BOZ_PT_asset_checks):
        try:
            panel.draw(fake, FakeContext(None))
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {panel.__name__} fails: {exc!r}")
    if IDGUN.is_file() and label == "inherited":   # local only: never committed
        bpy.ops.boz.asset_import("EXEC_DEFAULT", filepath=str(IDGUN), kind="weapon", preset="stock")
        stats = at.stats_of("idgun_world")
        check(stats and not stats["errors"] and stats.get("see_through", 1) <= 0.05,
              f"the idgun's game version is made with nothing see-through ({stats})")
        print(f"BOZ_SUITE_INFO idgun: {stats['high_triangles']} -> {stats['triangles']} triangles "
              f"({stats['see_through']}% see-through), "
              f"textures {stats['textures']}, warnings {stats['warnings']}")
    bulk_import_checks(label)
    return name


CUBE_OBJ = "\n".join(["v -50 -50 0", "v 50 -50 0", "v 50 50 0", "v -50 50 0", "v -50 -50 100",
                      "v 50 -50 100", "v 50 50 100", "v -50 50 100",
                      "f 1 2 3 4", "f 5 8 7 6", "f 1 5 6 2", "f 2 6 7 3", "f 3 7 8 4", "f 4 8 5 1"]) + "\n"


def bulk_import_checks(label):
    """Import a folder (models in subfolders too, a broken file that does not stop the others),
    then several files at once; the PC preset unless another is picked; each made in turn."""
    at = suite.assets_tab
    folder = project.parent / f"bulk_{label}"
    (folder / "props").mkdir(parents=True, exist_ok=True)
    (folder / "Wooden Crate.obj").write_text(CUBE_OBJ, encoding="utf-8")
    (folder / "props" / "barrel.obj").write_text(CUBE_OBJ, encoding="utf-8")
    (folder / "broken.obj").write_text("this is not a model\n", encoding="utf-8")
    (folder / "notes.txt").write_text("not a model either\n", encoding="utf-8")
    bpy.ops.boz.asset_import_folder("EXEC_DEFAULT", directory=str(folder))
    for name in ("Wooden_Crate", "barrel"):
        asset = at.asset_def(name)
        stats = at.stats_of(name)
        check(asset is not None and asset.preset == "pc", f"{label}: bulk {name} imported with the PC preset")
        check(stats and stats["triangles"] > 0, f"{label}: bulk {name} made ({stats})")
    check(not at._state["queue"] and at._state["building"] is None, f"{label}: the queue ran to the end")
    errors = at._state["import_errors"]
    check(any("broken" in e for e in errors), f"{label}: the broken file is listed, the rest went on ({errors})")
    check(at.asset_def("notes") is None, f"{label}: other files are left out")
    bpy.ops.boz.asset_import("EXEC_DEFAULT", directory=str(folder), kind="prop",
                             files=[{"name": "Wooden Crate.obj"}, {"name": "props/barrel.obj"}])
    check(at.asset_def("Wooden_Crate_2") is not None and at.asset_def("barrel_2") is not None,
          f"{label}: several files at once, named after their files")


def own_model_checks(label, asset_name):
    """A weapon made from the Thundergun with your Weapon asset on its own skeleton in the rig:
    fitted in the hand, the original reload moving it, a gun change of its own, built."""
    wt = suite.weapons_tab
    wv = suite.weapon_view
    from mathutils import Vector
    names = [i.name for i in scene.boz_weapons]
    if "thundergun" not in names:
        return None
    wm = bpy.context.window_manager
    scene.boz_weapon_index = names.index("thundergun")
    bpy.ops.boz.weapon_new("EXEC_DEFAULT", name="hq_wonder")
    scene.boz_weapon_index = [i.name for i in scene.boz_weapons].index("hq_wonder")
    wv.flush()
    wm.boz_weapon_model = asset_name
    wv.flush()
    weapon = {d.name: d for d in wt.wp.load_defs(project / "source")}["hq_wonder"]
    check(weapon.model.get("asset") == asset_name and weapon.model.get("fit") == wv.AS_MADE,
          f"{label}: the weapon uses your model as it was made, no resizing ({weapon.model.get('fit')})")
    model, _textures = suite._bozkit.assets.load_game(project / "source", asset_name)
    rig_obj = bpy.data.objects[wv.RIG]
    check(all(f"gun {b.name}" in rig_obj.data.bones for b in model.bones),
          f"{label}: the rig has your model's bones under the gun position")
    check(len(bpy.data.objects[wv.GUN].data.vertices) == len(model.vertices), f"{label}: the view shows your model")
    view = bpy.data.scenes[link.VIEW_SCENE]
    states = {i[1].split("  (")[0]: i[0] for i in wv._state_items(None, bpy.context)}
    wm.boz_anim_state = states["reloading"]
    depsgraph = view.view_layers[0].depsgraph

    def gun_points(frame):
        view.frame_set(frame)
        depsgraph.update()
        gun = bpy.data.objects[wv.GUN].evaluated_get(depsgraph)
        mesh = gun.to_mesh()
        points = [gun.matrix_world @ v.co for v in mesh.vertices]
        gun.to_mesh_clear()
        return points

    idle = gun_points(0)
    best = max(max((a - b).length for a, b in zip(idle, gun_points(f))) for f in range(5, view.frame_end, 10))
    check(best > 1.0, f"{label}: the original reload moves your model ({best:.1f})")
    # Fit model in hand: a rigid copy to move, the stock gun see-through, kept when done.
    before = list(weapon.model["fit"]["location"])
    wm.boz_fit_edit = True
    fit_obj = bpy.data.objects.get(wv.FIT_MODEL)
    check(fit_obj is not None and bpy.data.objects.get(wv.GHOST) is not None
          and view.view_layers[0].objects.active == fit_obj, f"{label}: Fit model in hand shows your model to move")
    check(bpy.data.objects[wv.GHOST].hide_viewport, f"{label}: the stock gun's wireframe is hidden by default")
    wm.boz_fit_show_stock = True
    check(not bpy.data.objects[wv.GHOST].hide_viewport, f"{label}: Show stock gun shows it")
    wm.boz_fit_show_stock = False
    fit_obj.location.x += 100.0
    wm.boz_fit_edit = False
    wv.flush()
    after = {d.name: d for d in wt.wp.load_defs(project / "source")}["hq_wonder"].model["fit"]["location"]
    check(abs(after[0] - before[0] - 100.0) < 0.5, f"{label}: moving your model moves the fit ({before} -> {after})")
    wm.boz_fit_location = (after[0] - 100.0, after[1], after[2])
    wv.flush()
    again = {d.name: d for d in wt.wp.load_defs(project / "source")}["hq_wonder"].model["fit"]["location"]
    check(abs(again[0] - before[0]) < 0.5, f"{label}: the Position field sets the fit")
    bpy.ops.boz.weapon_auto_fit()
    fitted = {d.name: d for d in wt.wp.load_defs(project / "source")}["hq_wonder"].model["fit"]
    check(fitted != wv.AS_MADE and fitted.get("scale"), f"{label}: Auto fit sizes it only when clicked ({fitted})")
    # A gun change of its own: the magazine lower from frame 10 on.
    rig_obj = bpy.data.objects[wv.RIG]
    wm.boz_anim_state = states["reloading"]
    clip_name = next((f"gun {b.name}" for b in model.bones if b.name.lower() == "tag_clip"), None)
    if clip_name is not None:
        bone = rig_obj.pose.bones[clip_name]
        view.frame_set(10)
        bone.location.z -= 30.0
        changed = Vector(bone.location)
        bpy.ops.boz.weapon_key_pose()
        view.frame_set(30)
        view.frame_set(10)
        held = (Vector(bone.location) - changed).length
        check(held < 0.01, f"{label}: the magazine key holds ({held:.4f} off)")
        bpy.ops.boz.weapon_anim_save()
        stored = wv.weapon_anim.load_clips(project / "source", "hq_wonder").get(int(states["reloading"]), {})
        check(any(clip_name in c["path"] for c in stored.get("layer", [])) and stored.get("gun"),
              f"{label}: your magazine key is stored ({[c['path'] for c in stored.get('layer', [])][:3]})")
    wv.BOZ_PT_weapon_model.draw(type("Panel", (), {"layout": FakeLayout()})(), FakeContext(None))
    print(f"BOZ_SUITE_INFO {label} own model: reload moves it up to {best:.0f} units")
    return "hq_wonder"

def weapon_checks(label):
    """The Weapons tab: the list, a changed value, a new weapon, an import, a script, the box pool."""
    wt = suite.weapons_tab
    wp = wt.wp
    context = bpy.context
    wt.refresh(context)
    names = [item.name for item in scene.boz_weapons]
    if scene.boz.inherit:
        check("mp40" in names and len(names) > 20, f"{label}: an original map lists its guns ({len(names)})")
    else:
        # The Colt alone, plus what the test listed for its wall buy.
        check(names[0] == "colt45" and set(names) <= {"colt45", "commando"},
              f"{label}: a new map lists the Colt alone ({names})")
    scene.boz_weapon_index = names.index("colt45")
    rows = {row.key: row for row in scene.boz_weapon_fields}
    check(rows["m_clipSize"].value_int == 8 and rows["behaviour"].value_enum == "1",
          f"{label}: the Colt's values show")
    rows["m_clipSize"].value_int = 12
    saved_defs = {d.name: d for d in wp.load_defs(project / "source")}
    check(saved_defs["colt45"].fields == {"m_clipSize": 12}, f"{label}: a changed value is saved")
    rows = {row.key: row for row in scene.boz_weapon_fields}
    rows["m_clipSize"].value_int = 8
    check("colt45" not in {d.name for d in wp.load_defs(project / "source")},
          f"{label}: changing it back drops the weapon's file")
    rows = {row.key: row for row in scene.boz_weapon_fields}
    rows["m_damage.m_headDamage"].value_int = 250
    rows = {row.key: row for row in scene.boz_weapon_fields}
    rows["behaviour"].value_enum = "2"
    rows = {row.key: row for row in scene.boz_weapon_fields}
    rows["autoROF"].value_int = 600
    bpy.ops.boz.weapon_new("EXEC_DEFAULT", name="colt_auto")
    made = {d.name: d for d in wp.load_defs(project / "source")}["colt_auto"]
    check(made.source == "colt45" and made.fields.get("behaviour") == 2,
          f"{label}: New weapon copies the selected one ({made})")
    check("colt_auto" in wp.load_index(project / "source"), f"{label}: the new weapon is listed")
    if wt.level_weapons("callofthedead"):
        bpy.ops.boz.weapon_import("EXEC_DEFAULT", choice="callofthedead:humangun")
        imported = {d.name: d for d in wp.load_defs(project / "source")}.get("humangun")
        check(imported is not None and imported.level == "callofthedead",
              f"{label}: a weapon of another map is imported")
        # No Pack-a-Punch version: its Upgrade shows None (an empty choice once broke this).
        bpy.ops.boz.weapon_import("EXEC_DEFAULT", choice="callofthedead:Wunderwaffe")
        scene.boz_weapon_index = [i.name for i in scene.boz_weapons].index("Wunderwaffe")
        upgrade = next(r for r in scene.boz_weapon_fields if r.key == "Upgrade")
        check(upgrade.value_enum == wt.NONE and wt._row_value(upgrade) == "",
              f"{label}: a weapon without an upgrade shows None")
        # Import all: every gun of every map, once each, this map's own kept.
        bpy.ops.boz.weapon_import_all("EXEC_DEFAULT")
        index = wp.load_index(project / "source")
        guns = {w.name for level in wt.maps.WITH_WEAPONS for w in wt.level_weapons(level) if wp.is_gun(w)}
        check(guns <= set(index) and len(index) == len(set(index)),
              f"{label}: Import all lists every game weapon once ({len(index)} listed)")
        made = {d.name: d for d in wp.load_defs(project / "source")}
        mine = {w.name for w in wt.level_weapons(wt.base_level(bpy.context))}
        check(not any(made[n].level for n in mine if n in made),
              f"{label}: Import all keeps this map's own weapons")
        check(bpy.ops.boz.weapon_import_all("EXEC_DEFAULT") == {"CANCELLED"},
              f"{label}: Import all again adds nothing")
    scene.boz_weapon_index = [i.name for i in scene.boz_weapons].index("colt_auto")
    bpy.ops.boz.weapon_script_new()
    check((project / "scripts" / "weapons" / "colt_auto.lua").is_file()
          and {d.name: d for d in wp.load_defs(project / "source")}["colt_auto"].script,
          f"{label}: Add script makes the weapon's script")
    # The view: one rig (arms, the gun under the gun position, grips), the models skinned by Blender.
    wv = suite.weapon_view
    from mathutils import Vector
    scene.boz_weapon_index = [i.name for i in scene.boz_weapons].index("colt45")
    stale = bpy.data.objects.new("BOZ bone bone 9", None)    # what an older version left behind
    wv.view_scene().collection.objects.link(stale)
    message = wt.show_preview(bpy.context)
    check("BOZ bone bone 9" not in bpy.data.objects, f"{label}: the view clears what older versions left")
    view = bpy.data.scenes.get(link.VIEW_SCENE)
    names = sorted(o.name for o in view.objects) if view else []
    check({wv.RIG, wv.ARMS, wv.GUN, wv.VIEW_CAMERA} <= set(names), f"{label}: the view is built ({names}, {message})")
    rig_obj = bpy.data.objects[wv.RIG]
    check(rig_obj.data.bones["gun root"].parent.name == wv.TAG and "hand L" in rig_obj.data.bones,
          f"{label}: the gun and the grips hang from the gun position")
    check(not any(o.get("boz_preview") for o in scene.objects), f"{label}: the map is untouched")
    wm = bpy.context.window_manager
    states = {i[1].split("  (")[0]: i[0] for i in wv._state_items(None, bpy.context)}
    check({"idle", "reloading", "shooting"} <= set(states), f"{label}: the animations are listed ({sorted(states)})")
    reload_state = int(states["reloading"])
    wm.boz_anim_state = states["reloading"]
    rig = wv.editor_state["rig"]
    reload_anim = rig._anim(rig.arm_anims, rig.arm_states, reload_state)
    depsgraph = view.view_layers[0].depsgraph
    worst = 0.0
    for number in (0, len(reload_anim.keyframes) // 2, len(reload_anim.keyframes) - 1):
        frame = wv.weapon_anim.frame_of(reload_anim.keyframes[number].time)
        view.frame_set(frame)
        depsgraph.update()
        arms = bpy.data.objects[wv.ARMS].evaluated_get(depsgraph)
        mesh = arms.to_mesh()
        want = rig.pose(reload_state, number)[0].positions
        worst = max(worst, max((v.co - Vector(suite.convert.blender_scene.to_blender(p))).length
                               for v, p in zip(mesh.vertices, want)))
        arms.to_mesh_clear()
    size = max(bpy.data.objects[wv.ARMS].dimensions)
    check(worst < size * 0.002, f"{label}: Blender skins the arms as the game does ({worst:.2f} off, {size:.0f} across)")
    print(f"BOZ_SUITE_INFO {label} skinning: Blender within {worst:.2f} of the game's ({size:.0f} across)")
    camera = bpy.data.cameras[wv.VIEW_CAMERA]
    check(camera.sensor_fit == "HORIZONTAL" and abs(__import__("math").degrees(camera.angle) - 71.3) < 0.5,
          f"{label}: the camera frames the game's view")
    wm.boz_view_fov = 90.0
    check(abs(camera.angle - wv.viewmodel.view_angle(90.0)) < 1e-4, f"{label}: the field of view slider sets the camera")
    wm.boz_view_fov = 50.0
    wm.boz_view_free = True
    check(bpy.data.objects[wv.VIEW_CAMERA].hide_viewport, f"{label}: the free view hides the camera")
    wm.boz_view_arms = False
    check(bpy.data.objects[wv.ARMS].hide_viewport, f"{label}: the arms can be hidden")
    wm.boz_view_arms, wm.boz_view_free = True, False
    # Position on screen: clicking the arms picks the rig; moved, saved, kept on a rebuild.
    layer = view.view_layers[0]
    layer.objects.active = bpy.data.objects[wv.ARMS]
    wv._picked()
    check(layer.objects.active == rig_obj and wm.boz_arms_edit, f"{label}: clicking the arms picks the rig to place it")
    rig_obj.location.z -= 50.0
    wv._position_changed()
    wm.boz_arms_edit = False
    saved_arms = {d.name: d for d in wp.load_defs(project / "source")}["colt45"].arms
    check(saved_arms and abs(saved_arms["location"][1] + 50.0) < 0.5, f"{label}: the position is saved ({saved_arms})")
    wt.show_preview(bpy.context)
    rig_obj = bpy.data.objects[wv.RIG]
    check(abs(rig_obj.location.z + 50.0) < 0.5, f"{label}: the position stays after a rebuild")
    wm.boz_anim_state = states["reloading"]
    view.frame_set(0)
    bpy.ops.boz.weapon_anim_play()
    check(wm.boz_anim_playing, f"{label}: Play starts the animation")
    wv._play_tick()
    check(view.frame_current == 1, f"{label}: playing steps the frames")
    bpy.ops.boz.weapon_anim_play()
    check(not wm.boz_anim_playing, f"{label}: Play again pauses")
    # Editing: your keys on top of the original (Combine); the hand stays on the gun.
    check(wv.key_count() == 0, f"{label}: no keys before an edit")
    check(any(t.name == wv.ORIGINAL_TRACK for t in rig_obj.animation_data.nla_tracks)
          and rig_obj.animation_data.action_blend_type == "COMBINE", f"{label}: the original is a layer under yours")
    check(view.tool_settings.use_keyframe_insert_auto, f"{label}: auto-key is on")
    hand = rig_obj.pose.bones["hand L"]
    view.frame_set(20)
    original_20 = Vector(hand.location)
    hand.location.z += 4.0
    edited_20 = Vector(hand.location)
    bpy.ops.boz.weapon_key_pose()
    check(wv.key_count() > 0, f"{label}: Key pose keys the moved hand ({wv.key_count()} keys)")
    view.frame_set(25)
    view.frame_set(20)
    check((Vector(hand.location) - edited_20).length < 1e-2, f"{label}: the key holds at frame 20")
    view.frame_set(40)                                  # back to the original at 40: it blends
    hand.location = wv.editor_state["baked"][40]["hand L"][0]
    bpy.ops.boz.weapon_key_pose()
    view.frame_set(30)
    middle = Vector(hand.location)
    original_30 = Vector(wv.editor_state["baked"][30]["hand L"][0])
    check(0.1 < (middle - original_30).length < 4.0, f"{label}: between keys it blends ({(middle - original_30).length:.2f})")
    view.frame_set(50)
    gun_bone = rig_obj.pose.bones[wv.TAG]
    gun_bone.location.x += 3.0
    bpy.ops.boz.weapon_key_pose()
    check(any('"gun position"' in c["path"] for c in wv._layer_of()), f"{label}: the gun is keyed too")
    depsgraph.update()
    evaluated = rig_obj.evaluated_get(depsgraph)
    wrist = evaluated.pose.bones["wrist L"].matrix.to_translation()
    grip = evaluated.pose.bones["hand L"].matrix.to_translation()
    check((wrist - grip).length < 2.0, f"{label}: the hand stays on the gun ({(wrist - grip).length:.2f})")
    bpy.ops.boz.weapon_clear_keys()
    check(not any(abs(k[0] - 50) < 0.5 for c in wv._layer_of() for k in c["keys"]), f"{label}: clearing frame 50's keys")
    bpy.ops.boz.weapon_anim_save()
    stored = wv.weapon_anim.load_clips(project / "source", "colt45").get(reload_state, {})
    check(stored.get("layer") and stored.get("arms") and stored.get("gun") and
          len(stored["arms"].frames[0][1]) == len(rig.arm_bones),
          f"{label}: your keys and the result at every frame are stored")
    wv.show_state(bpy.context, reload_state)
    check(wv.key_count() == sum(len(c["keys"]) for c in stored["layer"]), f"{label}: the keys come back")
    for workspace in ("Weapons", "Animation"):
        wv.BOZ_PT_weapon_animations.draw(type("Panel", (), {"layout": FakeLayout()})(),
                                         FakeContext(None, workspace))
    wv.BOZ_PT_weapon_model.draw(type("Panel", (), {"layout": FakeLayout()})(), FakeContext(None))
    bpy.ops.boz.weapon_reset_anim("EXEC_DEFAULT")
    check(reload_state not in wv.weapon_anim.load_clips(project / "source", "colt45"),
          f"{label}: Reset gives the original back")
    view.frame_set(30)                                 # one change kept, for the build
    rig_obj.pose.bones["hand R"].location.y += 2.0
    bpy.ops.boz.weapon_key_pose()
    bpy.ops.boz.weapon_anim_save()
    window = bpy.context.window_manager.windows[0]
    window.scene = view                 # as when the Weapons tab is on screen
    check(link.map_scene() == scene, f"{label}: the map is still the map while the view shows")
    bpy.ops.wm.save_as_mainfile(filepath=str(project / "map.blend"))
    check(world.load(project / "source").base == scene.boz.base,
          f"{label}: saving from the Weapons tab writes the map")
    window.scene = scene
    scene.boz_weapon_index = [i.name for i in scene.boz_weapons].index("colt_auto")
    bpy.ops.boz.weapon_start()
    check(wp.load_start(project / "source")[0] == "colt_auto", f"{label}: the starting weapon is ticked")
    scene.boz_start_reserve = 120
    check(wp.load_start(project / "source") == ("colt_auto", 120), f"{label}: its spare rounds are saved")
    fake = type("Panel", (), {"layout": FakeLayout()})()
    for panel in (wt.BOZ_PT_weapons, wt.BOZ_PT_weapon_properties, wt.BOZ_PT_weapon_script,
                  *wt.GROUP_PANELS):
        try:
            panel.draw(fake, FakeContext(None))
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {panel.__name__} fails: {exc!r}")
    boxes = [o for o in scene.objects if o.get("boz_piece") == "mystery_box"
             or (o.boz.role == "prefab" and o.get(convert.FIELD_PREFIX + "CMysteryBox.m_Cost") is not None)]
    if boxes:
        boxes[0][wt.POOL_KEY] = "colt_auto"   # an older project's own box pool
        check(wt.map_pool(bpy.context)[0] == ["colt_auto"], f"{label}: an older box's own pool is the map's")
        items = bpy.context.window_manager.boz_pool_items
        items.clear()
        for name in ("colt45", "colt_auto"):
            item = items.add()
            item.name, item.enabled = name, True
        bpy.ops.boz.box_pool("EXEC_DEFAULT")
        check(wp.load_box_pool(project / "source") == ["colt45", "colt_auto"]
              and wt.map_pool(bpy.context) == (["colt45", "colt_auto"], False)
              and not any(wt.POOL_KEY in o for o in boxes),
              f"{label}: one box pool for the map, the boxes' own pools gone")


def weapon_build_checks(label, data):
    if not LIBRARY:
        return
    from importlib import import_module
    package = suite.convert.world.__name__.rsplit(".", 1)[0]
    group_mod = import_module(f"{package}.group")
    wp = suite.weapons_tab.wp
    built_project = link.sdk_project.load_project(project)
    path = next((project / "build").glob(f"*/assets/weapons_{built_project.map_name}.group.bin"))
    listed = {w.name: w for w in wp.read_group(group_mod.parse(path.read_bytes()),
                                                extra_names=["colt_auto"])}
    auto = listed.get("colt_auto")
    check(auto is not None and auto.values["behaviour"] == 2 and auto.values["autoROF"] == 600
          and auto.values["m_damage.m_headDamage"] == 250,
          f"{label}: the new weapon is built with its values")
    if suite.weapons_tab.level_weapons("callofthedead"):
        check("humangun" in listed, f"{label}: the imported weapon is in the map's weapons")
    check('script = "weapons.colt_auto"' in data, f"{label}: the weapon script is in the runtime data")
    check('name = "colt_auto"' in data and "reserve = 120" in data,
          f"{label}: the starting weapon is in the runtime data")


class FakeLayout:
    """Stands in for a panel's layout: accepts every call, and checks that the properties it is
    asked to show exist (catches typos in draw code, which only runs with a window)."""

    def __getattr__(self, name):
        return lambda *args, **kwargs: FakeLayout()

    def prop(self, data, name, **kwargs):
        if name.startswith('["'):
            check(name[2:-2] in data.keys(), f"panel shows a missing custom property {name}")
        else:
            check(hasattr(data, name), f"panel shows a missing property {name}")
        return FakeLayout()


class FakeContext:
    def __init__(self, obj, workspace="Weapons"):
        self.workspace = bpy.data.workspaces.get(workspace)
        self.object = obj
        self.scene = scene
        self.window_manager = bpy.context.window_manager


def draw_panels(label):
    """Every object panel, for one object of each kind in the scene."""
    seen = {}
    for obj in scene.objects:
        key = (obj.boz.role, bool(obj.boz.source), obj.boz.original, obj.type)
        seen.setdefault(key, obj)
    panels = [objects_ui.BOZ_PT_object, link.BOZ_PT_textures]
    for obj in seen.values():
        for panel in panels:
            fake = type("Panel", (), {"layout": FakeLayout()})()
            if panel is link.BOZ_PT_textures and obj.type != "MESH":
                continue
            try:
                panel.draw(fake, FakeContext(obj))
            except Exception as exc:   # noqa: BLE001 - report what broke and where
                check(False, f"{label}: {panel.__name__} fails for {obj.name}: {exc!r}")
    fake = type("Panel", (), {"layout": FakeLayout()})()
    objects_ui.BOZ_MT_prefab_library.draw(fake, FakeContext(None))
    suite.preview.BOZ_PT_show.draw(fake, FakeContext(None))
    return len(seen)


def sound_checks(label):
    """Audio tab: import a recording, shape it, save it, put it in a game sound's slot."""
    import math
    import struct
    import tempfile
    import wave
    tab = suite.sounds_tab
    snd = tab.sound
    recording = Path(tempfile.mkdtemp()) / "Roar Take 2.wav"
    with wave.open(str(recording), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        frames = b"".join(struct.pack("<hh", int(9000 * math.sin(i / 9)), int(6000 * math.sin(i / 7)))
                          for i in range(22050))
        w.writeframes(frames)
    bpy.ops.boz.sound_import("EXEC_DEFAULT", filepath=str(recording))
    item = tab.selected_sound(scene)
    check(item is not None and item.name == "roar_take_2" and not item.saved,
          f"{label}: an imported recording waits to be saved ({item and item.name})")
    settings = scene.boz_sound_settings
    settings.rate, settings.fade_out = "11025", 0.1
    values, rate = snd.preview(suite.link.source_dir(), item.name, tab._from_settings(settings))
    check(rate == 11025 and abs(len(values) - 5512) < 4, f"{label}: the preview is the game's ({len(values)})")
    check(bpy.ops.boz.sound_preview("EXEC_DEFAULT") == {"FINISHED"}, f"{label}: Preview runs")
    bpy.ops.boz.sound_save("EXEC_DEFAULT")
    item = tab.selected_sound(scene)
    check(item.saved and snd.is_saved(suite.link.source_dir(), item.name), f"{label}: Save makes the game version")
    settings.trim_start = 0.1
    tab._wave_of_sound(item.name)
    image = bpy.data.images.get(tab.WAVE_IMAGE)
    pixels = list(image.pixels[:]) if image else []
    orange = sum(1 for i in range(0, len(pixels), 4) if pixels[i] > 0.9 and 0.5 < pixels[i + 1] < 0.7)
    grey = sum(1 for i in range(0, len(pixels), 4) if 0.6 < pixels[i] < 0.64 and pixels[i + 2] > 0.7)
    check(orange > 1000 and grey > 1000, f"{label}: the wave view draws the recording and the game version ({grey}, {orange})")
    if os.environ.get("BOZ_TEST_WAVE"):
        image.filepath_raw = os.environ["BOZ_TEST_WAVE"]
        image.file_format = "PNG"
        image.save()
    settings.trim_start = 0.0
    if not LIBRARY:
        return None
    bpy.ops.boz.sounds_refresh("EXEC_DEFAULT")
    slots = tab.catalog(bpy.context)
    categories = {s.category for s in slots}
    check(len(slots) > 200 and {"shared", "map"} <= categories,
          f"{label}: the map's sounds are slots ({len(slots)}, {sorted(categories)})")
    check(any(": Fire" in s.label for s in slots), f"{label}: weapon sounds are named after the weapon")
    scene.boz_sound_category = "weapons"
    check(len(scene.boz_sound_slots) and all(": " in i.users for i in scene.boz_sound_slots),
          f"{label}: the Weapons filter shows weapon sounds")
    scene.boz_sound_category = "all"
    target = next(s for s in slots if s.category == "shared")
    bpy.ops.boz.sound_slot_replace("EXEC_DEFAULT", key=target.key, sound=item.name)
    check(snd.load_slots(suite.link.source_dir()) == {target.key: item.name}, f"{label}: Replace with fills the slot")
    shown = next(i for i in scene.boz_sound_slots if i.key == target.key)
    check(shown.replaced == item.name, f"{label}: the slot shows its replacement")
    # A weapon's own reload sound (its own sequence; the weapon it is made from keeps its sounds).
    wt = suite.weapons_tab
    own_weapon = sorted(wt.defs())[0]
    scene.boz_weapon_index = [i.name for i in scene.boz_weapons].index(own_weapon)
    bpy.ops.boz.weapon_sound_set("EXEC_DEFAULT", field="reloadSoundSequence", sound=item.name)
    check(wt.weapon_def(bpy.context, own_weapon).sounds == {"reloadSoundSequence": item.name},
          f"{label}: Use one sound gives {own_weapon} its own reload sound")
    target.weapon = own_weapon
    for panel, workspace in ((tab.BOZ_PT_sound_slots, "Audio"), (tab.BOZ_PT_sound_processor, "Audio"),
                             (tab.BOZ_PT_weapon_sounds, "Weapons")):
        fake = type("Panel", (), {"layout": FakeLayout()})()
        try:
            panel.draw(fake, FakeContext(None, workspace))
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {panel.__name__} fails: {exc!r}")
    folder = recording.parent
    shutil.copyfile(recording, folder / "Growl.wav")
    (folder / "broken.wav").write_bytes(b"not audio")
    before = {d.name for d in tab.defs()}
    bpy.ops.boz.sound_import("EXEC_DEFAULT", directory=str(folder),
                             files=[{"name": "Growl.wav"}, {"name": "broken.wav"}, {"name": "Roar Take 2.wav"}])
    added = {d.name for d in tab.defs()} - before
    check(added == {"growl", "roar_take_2_2"}, f"{label}: several recordings at once, a broken one skipped ({added})")
    return target


def fx_checks(label):
    """The Effects tab: one list (yours and the game's): a new effect with a texture, its values
    (labelled pairs), a second emitter, the preview's simulation, a game effect added and made
    editable, a game projectile with its options, own projectiles (blank and from a preset) and
    scripts. Returns (effect, projectile, weapon) for the build checks."""
    from PIL import Image
    tab = suite.fx_tab
    fxm = tab.fx
    source = suite.link.source_dir()
    picture = project.parent / f"frost_{label}.png"
    Image.new("RGBA", (128, 64), (180, 220, 255, 200)).save(picture)
    bpy.ops.boz.fx_new("EXEC_DEFAULT", name="frost", kind="lasting")
    check([e["name"] for e in fxm.load(source)["effects"]] == ["frost"], f"{label}: a new effect")
    check(scene.boz_fx_effects[scene.boz_fx_effect_index].source == "own", f"{label}: it is listed as yours")
    bpy.ops.boz.fx_texture("EXEC_DEFAULT", filepath=str(picture), target="emitter")
    stored = fxm.load(source)["effects"][0]["emitters"][0]
    check(stored["texture"] == "source/fx/frost_0.png" and (project / stored["texture"]).is_file(),
          f"{label}: its texture is copied ({stored['texture']})")
    form = scene.boz_fx_emitter
    form.frames, form.columns = 4, 4
    form.life_a, form.life_b = 0.4, 0.8
    form.velocity = (0.0, 150.0, 0.0)
    form.blend = "blend"
    form.fade_out = True
    stored = fxm.load(source)["effects"][0]["emitters"][0]
    check(stored["life"] == [400, 800] and stored["velocity"][1] == 150 and stored["blend"] == "blend"
          and stored["frames"] == 4 and "fade_out" in stored["flags"], f"{label}: emitter values are stored ({stored})")
    bpy.ops.boz.fx_emitter_add("EXEC_DEFAULT")
    check(len(fxm.load(source)["effects"][0]["emitters"]) == 2, f"{label}: a second emitter")
    pieces_form = scene.boz_fx_effect_pieces
    pieces_form.use_lure, pieces_form.lure_seconds = True, 8.0
    stored = fxm.load(source)["effects"][0].get("pieces")
    check(stored == {"lure": {"seconds": 8.0}}, f"{label}: an effect lures where it appears ({stored})")
    pieces_form.use_lure = False
    check("pieces" not in fxm.load(source)["effects"][0], f"{label}: and stops when unticked")
    pieces_form.use_lure = True
    tab.refresh(bpy.context)
    check(scene.boz_fx_effect_pieces.use_lure and abs(scene.boz_fx_effect_pieces.lure_seconds - 8.0) < 1e-6,
          f"{label}: its pieces load back")
    effect = tab.preview_effect()
    sim = tab.fx_preview.Simulation(effect)
    for _ in range(20):
        sim.step_moving(50)
    check(effect is not None and len(sim.particles) > 0, f"{label}: the preview runs ({len(sim.particles)} particles)")
    if LIBRARY:
        library = [i[0] for i in tab._library_items(type("Op", (), {"kind": "effect"})(), bpy.context) if i[0] != "_none"]
        wanted = next((k for k in library if k.endswith(f"0x{world.iw_hash('iceShatter'):08x}")), library[0] if library else None)
        if wanted:
            bpy.ops.boz.fx_add_game("EXEC_DEFAULT", kind="effect", entry=wanted)
            item = scene.boz_fx_effects[scene.boz_fx_effect_index]
            check(item.source == "game" and any(u.name == item.name for u in tab.used()),
                  f"{label}: a game effect is added as it is ({item.name})")
            check(tab.preview_effect() is not None, f"{label}: a game effect previews")
            name = item.name
            bpy.ops.boz.fx_make_editable("EXEC_DEFAULT")
            mine = [e for e in fxm.load(source)["effects"] if e["name"] == name]
            check(mine and mine[0]["emitters"] and not any(u.name == name for u in tab.used()),
                  f"{label}: Make editable: the same name, now yours")
        projectiles = [i[0] for i in tab._library_items(type("Op", (), {"kind": "projectile"})(), bpy.context)
                       if i[0] != "_none"]
        if projectiles:
            bpy.ops.boz.fx_add_game("EXEC_DEFAULT", kind="projectile", entry=projectiles[0])
            scene.boz_fx_game_anchored = True
            game_one = scene.boz_fx_projectiles[scene.boz_fx_projectile_index].name
            check(any(u.name == game_one and u.anchored for u in tab.used()), f"{label}: a game projectile's options")
            bpy.ops.boz.fx_remove("EXEC_DEFAULT", kind="projectile")
    scene.boz_fx_effect_index = 0
    bpy.ops.boz.fx_projectile_new("EXEC_DEFAULT", name="blank_one")
    check([p for p in fxm.load(source)["projectiles"] if p["name"] == "blank_one"][0]["pieces"] == {},
          f"{label}: a new projectile is blank")
    bpy.ops.boz.fx_projectile_new("EXEC_DEFAULT", name="ice_bolt", preset="bolt")
    pform = scene.boz_fx_projectile
    pform.damage_centre, pform.damage_edge = 900, 500
    pform.trail = "frost"
    pform.use_lure = True
    pform.radius = 200.0
    projectile = [p for p in fxm.load(source)["projectiles"] if p["name"] == "ice_bolt"][0]
    pieces = projectile["pieces"]
    check(pieces["blast"]["damage"] == [500, 900] and pieces["trail"] == "frost" and "lure" in pieces
          and "ribbon" in pieces and projectile["radius"] == 200.0, f"{label}: a projectile from a preset ({projectile})")
    bpy.ops.boz.fx_script("EXEC_DEFAULT", kind="projectile")
    script = project / [p for p in fxm.load(source)["projectiles"] if p["name"] == "ice_bolt"][0]["script"]
    check(script.is_file() and "boz.Projectile:extend" in script.read_text(), f"{label}: its script is made ({script})")
    scene.boz_fx_effect_index = [i.name for i in scene.boz_fx_effects].index("frost")
    bpy.ops.boz.fx_script("EXEC_DEFAULT", kind="effect")
    check((project / [e for e in fxm.load(source)["effects"] if e["name"] == "frost"][0]["script"]).is_file(),
          f"{label}: an effect script is made")
    check(not any(n == link.EFFECTS_TAB for _m, n in link.problems_of(scene)),
          f"{label}: no problems ({link.problems_of(scene)})")
    for panel in (tab.BOZ_PT_fx_effects, tab.BOZ_PT_fx_emitter, tab.BOZ_PT_fx_projectiles):
        fake = type("Panel", (), {"layout": FakeLayout()})()
        try:
            panel.draw(fake, FakeContext(None, "Effects"))
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {panel.__name__} fails: {exc!r}")
    try:
        tab.draw_view_header(type("Header", (), {"layout": FakeLayout()})(), FakeContext(None, "Effects"))
    except Exception as exc:   # noqa: BLE001
        check(False, f"{label}: the preview header fails: {exc!r}")
    # A launcher weapon firing it, with an extra clip.
    wt = suite.weapons_tab
    names = [i.name for i in scene.boz_weapons]
    if "colt45" not in names:
        return "frost", "ice_bolt", None
    scene.boz_weapon_index = names.index("colt45")
    wt.refresh_fields(bpy.context)
    rows = {r.key: r for r in scene.boz_weapon_fields}
    rows["boz_fires_projectile"].value_bool = True
    rows["m_projectileName"].value_enum = "boz_proj_ice_bolt"
    fields = wt.weapon_def(bpy.context, "colt45").fields
    check(fields.get("boz_fires_projectile") is True and fields.get("m_projectileName") == "boz_proj_ice_bolt",
          f"{label}: any weapon fires a projectile ({fields})")
    items = {i[0] for i in wt.projectile_items(bpy.context)}
    check("boz_proj_ice_bolt" in items, f"{label}: the projectile picker lists yours ({sorted(items)[:5]})")
    wv = suite.weapon_view
    if wv.load(bpy.context):
        bpy.ops.boz.weapon_clip_new("EXEC_DEFAULT", name="charge", frames=20)
        check(("charge", 20) in wv.weapon_anim.extra_clips(source, "colt45"), f"{label}: an extra clip")
        check(any(s[1].startswith("charge") for s in wv.states()), f"{label}: it is listed with the animations")
    return "frost", "ice_bolt", "colt45"


def effect_checks(label):
    """Effects tab: find the Gersch device, name it, get its script line."""
    tab = suite.effects_tab
    fx = tab.effects
    if not LIBRARY:
        return None
    bpy.ops.boz.effects_refresh("EXEC_DEFAULT")
    check(len(tab.catalog()) > 50, f"{label}: the game's effects are listed ({len(tab.catalog())})")
    scene.boz_effect_kind = "projectile"
    check(all(i.kind == "projectile" for i in scene.boz_effect_entries), f"{label}: the Projectiles filter")
    names = [i.label for i in scene.boz_effect_entries]
    gersch = next(i for i, e in enumerate(scene.boz_effect_entries) if e.label.startswith("bh_bomb"))
    scene.boz_effect_index = gersch
    scene.boz_effect_new_name = "gersch"
    bpy.ops.boz.effect_use("EXEC_DEFAULT")
    stored = fx.load(suite.link.source_dir())
    check([(u.name, u.level, u.behaviour) for u in stored] == [("gersch", "ascension", 6)],
          f"{label}: Name it stores the black hole ({stored})")
    scene.boz_effect_rename = "black_hole"
    check([u.name for u in fx.load(suite.link.source_dir())] == ["black_hole"], f"{label}: renaming it")
    scene.boz_effect_rename = "gersch"
    scene.boz_effect_hidden = True
    scene.boz_effect_anchored = True
    stored = fx.load(suite.link.source_dir())
    check(stored[0].hidden and stored[0].anchored, f"{label}: Hide its model and Stays where spawned are stored")
    item = tab.selected(scene.boz_effects_used, scene.boz_effect_used_index)
    check(tab.snippet(item) == 'effects.projectile("gersch", effects.aim(), {trigger = "open", lifetime = 6, raise = 200})',
          f"{label}: its script line ({tab.snippet(item)})")
    for panel in (tab.BOZ_PT_effects_game, tab.BOZ_PT_effects_used):
        fake = type("Panel", (), {"layout": FakeLayout()})()
        try:
            panel.draw(fake, FakeContext(None, "Effects"))
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {panel.__name__} fails: {exc!r}")
    scene.boz_effect_kind = "all"
    return stored[0]


def game_checks(label):
    """Game tab: the base level's rounds show (view only), a new round set copies a mode and that
    mode plays it, table edits and resets, the After that growth, a dog round, modes and their
    multipliers, a zombie look, settings stored only when changed, problems as you edit."""
    tab = suite.game_tab
    gm = tab.game
    source = suite.link.source_dir()
    if not LIBRARY:
        return False
    bpy.ops.boz.game_refresh("EXEC_DEFAULT")
    check(len(scene.boz_game_modes) == 6, f"{label}: the modes table has six modes")
    check(len(scene.boz_game_rounds) >= 2, f"{label}: the base level's rounds show ({len(scene.boz_game_rounds)})")
    check(scene.boz_game_rounds[-1].label == "After that", f"{label}: the last row is After that")
    check(not gm.load(source).get("rounds"), f"{label}: nothing stored before a change")
    bpy.ops.boz.game_set_add("EXEC_DEFAULT", source="mode:normal")
    stored = gm.load(source)["rounds"]
    check([s["name"] for s in stored["sets"]] == ["Standard"] and stored["modes"]["normal"]["set"] == "Standard"
          and stored["modes"]["easy"]["set"] == "", f"{label}: New round set from normal: normal plays it ({stored['modes']})")
    check(scene.boz_game_set == "Standard", f"{label}: the new set shows")
    scene.boz_game_round_index = 0
    scene.boz_game_rounds[0].zombies = 3
    stored = gm.load(source)["rounds"]
    check(stored["sets"][0]["rounds"][0]["m_ZombieCount"] == 3, f"{label}: a table edit is stored")
    base_first = tab.base_chain("normal")[0]["m_ZombieCount"]
    bpy.ops.boz.game_reset("EXEC_DEFAULT", owner="boz_game_rounds[0]", attr="zombies", value=repr(base_first))
    check(gm.load(source)["rounds"]["sets"][0]["rounds"][0]["m_ZombieCount"] == base_first, f"{label}: and reset")
    scene.boz_game_rounds[0].zombies = 3
    scene.boz_game_round.m_ZombieRun = 1.0
    shares = [getattr(scene.boz_game_round, n) for n in gm.SPEEDS]
    check(abs(sum(shares) - 1.0) < 0.01 and shares[2] == 1.0, f"{label}: the speed mix stays at 100% ({shares})")
    before = len(gm.load(source)["rounds"]["sets"][0]["rounds"])
    bpy.ops.boz.game_round_add("EXEC_DEFAULT")
    check(len(gm.load(source)["rounds"]["sets"][0]["rounds"]) == before + 1, f"{label}: a round is added")
    bpy.ops.boz.game_round_remove("EXEC_DEFAULT")
    check(len(gm.load(source)["rounds"]["sets"][0]["rounds"]) == before, f"{label}: and removed")
    scene.boz_game_round_index = len(scene.boz_game_rounds) - 1
    scene.boz_game_after_health = "grow"
    scene.boz_game_round.m_ZombieHealthMultiplier = 1.2
    after = gm.load(source)["rounds"]["sets"][0]
    check(after["after_health"] == "grow" and after["rounds"][-1]["m_ZombieHealthMultiplier"] == 1.2
          and after["rounds"][-1]["class"] == "CWaveRepeatable", f"{label}: After that grows health x 1.2")
    specials = len(after.get("specials") or [])
    bpy.ops.boz.game_special_add("EXEC_DEFAULT")
    check(len(gm.load(source)["rounds"]["sets"][0]["specials"]) == specials + 1, f"{label}: a dog round is added")
    for key in gm.MODE_KEYS:
        bpy.ops.boz.game_mode_set("EXEC_DEFAULT", mode=key, choice="Standard")
    scene.boz_game_modes[5].zombies = 1.5
    modes = gm.load(source)["rounds"]["modes"]
    check(all(m["set"] == "Standard" for m in modes.values()) and modes["coop4"]["zombies"] == 1.5,
          f"{label}: every mode plays Standard, co-op 4 with zombies x 1.5")
    scene.boz_game_set_rename = "Main"
    modes = gm.load(source)["rounds"]["modes"]
    check(all(m["set"] == "Main" for m in modes.values()), f"{label}: renaming a set keeps the modes on it")
    scene.boz_game_modes[0].health = 50.0          # clamped to the maximum
    check(scene.boz_game_modes[0].health == gm.MULTIPLIER_RANGE[1], f"{label}: multipliers have a maximum")
    scene.boz_game_modes[0].health = 1.0
    check(len(scene.boz_game_looks) >= 1, f"{label}: the zombie looks show")
    scene.boz_game_looks[0].used = not scene.boz_game_looks[0].used
    if len(scene.boz_game_looks) > 1:
        check("zombies" in gm.load(source), f"{label}: a changed look is stored")
    scene.boz_game_looks[0].used = not scene.boz_game_looks[0].used
    check("zombies" not in gm.load(source), f"{label}: the base looks again: nothing stored")
    form = scene.boz_game_economy
    form.StartingScore = 2500
    form.score_SUBJECT_ZOMBIE_SCORE_HIT = 20
    form.box_m_Cost = 1200
    form.pickup_nuke = 0
    form.DoublePointsTime = 45.0
    economy = gm.load(source)["economy"]
    check(economy["cvars"] == {"StartingScore": 2500, "DoublePointsTime": 45000} and economy["box"] == {"m_Cost": 1200}
          and economy["scores"] == {"SUBJECT_ZOMBIE_SCORE_HIT": 20} and economy["pickups"] == {"nuke": 0},
          f"{label}: only changed settings are stored ({economy})")
    form.DoublePointsTime = 30.0
    check("DoublePointsTime" not in gm.load(source)["economy"]["cvars"], f"{label}: a setting back at the game's goes")
    form.box_m_MinWeapons = 12
    check(any("at least more weapons" in m for m, _n in link.problems_of(scene)),
          f"{label}: a problem shows as you edit ({link.problems_of(scene)})")
    form.box_m_MinWeapons = 4
    check(not any(n == link.GAME_TAB for _m, n in link.problems_of(scene)), f"{label}: and goes when fixed")
    scene.boz_game_power_on = True
    check(gm.load(source)["level"]["power_on"], f"{label}: power on at the start")
    check(scene.boz_game_crawlers == bool(scene.boz.inherit),
          f"{label}: crawlers default on only for an edited shipped map")
    scene.boz_game_crawlers = not scene.boz.inherit
    check(gm.load(source)["level"].get("crawlers") == (not scene.boz.inherit),
          f"{label}: crawlers away from the default are stored")
    scene.boz_game_crawlers = bool(scene.boz.inherit)
    check("crawlers" not in gm.load(source)["level"], f"{label}: crawlers back at the default go")
    spawn = next((o for o in scene.objects if o.get("boz_piece") == gm.CRAWLER_PIECE), None)
    check(tab.has_crawler_spawn(scene) == (spawn is not None), f"{label}: From above spawns are found")
    bpy.ops.boz.game_hook("EXEC_DEFAULT", event="round_started")
    check((project / "scripts" / "hooks" / "round_started.lua").is_file(), f"{label}: a hook stub is made")
    for panel in (tab.BOZ_PT_game_level, tab.BOZ_PT_game_rounds, tab.BOZ_PT_game_specials,
                  tab.BOZ_PT_game_zombies, tab.BOZ_PT_game_points, tab.BOZ_PT_game_powerups,
                  tab.BOZ_PT_game_box, tab.BOZ_PT_game_hooks):
        fake = type("Panel", (), {"layout": FakeLayout()})()
        try:
            panel.draw(fake, FakeContext(None, "Game"))
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {panel.__name__} fails: {exc!r}")
    for ui_list, items in ((tab.BOZ_UL_game_rounds, scene.boz_game_rounds), (tab.BOZ_UL_game_looks, scene.boz_game_looks)):
        try:
            ui_list.draw_item(None, None, FakeLayout(), scene, items[0], 0, None, "", 0)
        except Exception as exc:   # noqa: BLE001
            check(False, f"{label}: {ui_list.__name__} fails: {exc!r}")
    return True


def game_build_checks(label, data):
    """The built map plays its rounds per mode, has its score table, and boz.game gets its rules."""
    tab = suite.game_tab
    gm = tab.game
    built_project = link.sdk_project.load_project(project)
    output = next((project / "build").glob("*/assets"))
    statics = tab.group.parse((output / f"{built_project.map_name}_statics.group.bin").read_bytes())
    rounds = gm.read_rounds(statics)
    check(all(rounds["chains"][k][0]["m_ZombieCount"] == 3 for k in gm.CHAIN_KEYS[:5]),
          f"{label}: the built level starts every mode with the set's first round")
    check(rounds["chains"]["coop4"][0]["m_ZombieCount"] == 4 and rounds["chains"]["coop4"][-1]["class"] == "CWaveRepeatable",
          f"{label}: co-op 4 has zombies x 1.5 ({rounds['chains']['coop4'][0]['m_ZombieCount']})")
    names = {r.in_group_hash for t in statics.types() for r in t.resources}
    check(world.iw_hash(gm.score_table_name(built_project.map_name)) in names, f"{label}: the map's score table")
    check("StartingScore = 2500" in data and "power_on = true" in data and "repeating" in data
          and '"Main"' in data, f"{label}: boz.game gets the rules")
    check('"round_started"' in data, f"{label}: the hook is started")
    scripts = output.parent / "scripts"
    check((scripts / "boz" / "engine" / "game.lua").is_file() and (scripts / "boz" / "game" / "rules.lua").is_file()
          and (scripts / "hooks" / "round_started.lua").is_file(), f"{label}: boz.game, boz.rules and the hook ship")


def effect_build_checks(label, used, data):
    """The built map carries the black hole and tells boz.effects its name."""
    snd = suite.sounds_tab.sound
    from importlib import import_module
    package = snd.__name__.rsplit(".", 1)[0]
    group = import_module(package + ".group")
    output = next((project / "build").glob("*/assets"))
    projectiles = group.parse(next(output.glob("weapon_projectiles_*.group.bin")).read_bytes())
    held = {r.in_group_hash for t in projectiles.types() for r in t.resources}
    everything = {}
    for built_file in output.glob("*.group.bin"):
        for t in group.parse(built_file.read_bytes()).types():
            for r in t.resources:
                everything.setdefault(r.in_group_hash, set()).add(built_file.name)
    check(used.hash in held and world.iw_hash("gersch_opens") in held,
          f"{label}: the black hole and its sounds are carried into the map "
          f"(spec in {everything.get(used.hash)}, gersch_opens in {everything.get(world.iw_hash('gersch_opens'))})")
    check(used.spawn_hash in held, f"{label}: the map's own copy without the model and physics is built")
    check('name = "gersch"' in data and str(used.spawn_hash) in data, f"{label}: boz.effects knows it")
    scripts = output.parent / "scripts" / "boz"
    check((scripts / "game" / "effects.lua").is_file(), f"{label}: boz.effects is installed")


def sound_build_checks(label, target):
    """The built mod carries the replaced sound in a patched copy of its game group."""
    tab = suite.sounds_tab
    snd = tab.sound
    output = next((project / "build").glob("*/assets"))
    patched = output / target.group.rsplit("/", 1)[-1]
    check(patched.is_file(), f"{label}: the replaced sound's group is in the mod ({patched.name})")
    from importlib import import_module
    group = import_module(snd.__name__.rsplit(".", 1)[0] + ".group")
    body = snd._resources(group.parse(patched.read_bytes()), snd.DATA)[target.data]
    count = snd.decode_data(body).count
    check(abs(count - 5512) < 4, f"{label}: the slot plays the saved sound ({count} samples)")
    sources = [d.name for d in suite.assets_tab.defs() if (output / d.name).exists()]
    check(not sources, f"{label}: asset sources stay out of the mod ({sources})")
    print(f"BOZ_SUITE_INFO sounds: {target.label} replaced in {patched.name} ({count} samples)")
    weapons_file = next(output.glob("weapons_*.group.bin"))
    parsed = group.parse(weapons_file.read_bytes())
    sequence = world.iw_hash(f"{target.weapon}_reloadSoundSequence_seq")
    own = world.iw_hash(f"{target.weapon}_reloadSoundSequence")
    sequences = snd._resources(parsed, snd.SEQUENCE)
    check(sequence in sequences and snd.decode_sequence(sequences[sequence]) == [("play", own)],
          f"{label}: the weapon's own reload sequence is built")
    check(abs(snd.decode_data(snd._resources(parsed, snd.DATA)[own]).count - 5512) < 4,
          f"{label}: it plays the saved sound")
    wp = import_module(snd.__name__.rsplit(".", 1)[0] + ".weapons")
    found = next(w for w in wp.read_group(parsed) if w.name == target.weapon)
    check(found.values.get("reloadSoundSequence") == sequence, f"{label}: the weapon's Reload points at it")


def prefab_checks(anchor):
    """Make prefab, a script with properties, Save as new prefab, place an independent copy."""
    bpy.ops.boz.add_shape(kind="wall")
    wall = bpy.context.view_layer.objects.active
    wall.location = (anchor[0], anchor[1], anchor[2])
    check(wall.boz.role == "model" and not wall.boz.source and wall.boz.collision == "solid"
          and wall.boz.shape == "box", "a game shape is a model of your own, colliding as a box")
    wall.boz.padding = 10.0
    bpy.context.view_layer.update()
    corners = suite.preview.collision_box(wall)
    span = max(c.x for c in corners) - min(c.x for c in corners)
    check(abs(span - 320.0) < 0.5, f"the drawn collision box is the wall plus its padding ({span})")
    trigger = convert.volume_object(world.Volume("Skull", "hit", size=(40.0, 40.0, 40.0)), scene)
    trigger.location = (anchor[0], anchor[1], anchor[2] + 150.0)
    check(trigger.type == "EMPTY" and trigger.instance_type == "COLLECTION"
          and trigger.instance_collection.name == "BOZ Volume: hit",
          "a volume is an Empty showing its kind's box (its own outliner icon)")
    select_only(wall, trigger)
    bpy.ops.boz.make_prefab()
    prefab = bpy.context.view_layer.objects.active
    check(convert.is_prefab_group(prefab) and set(prefab.children) == {wall, trigger},
          "Make prefab groups the selection")
    check(bpy.ops.boz.make_prefab() == {"CANCELLED"} and prefab.parent is None,
          "Make prefab does not wrap a single prefab again")
    check(all(o.users_collection[0].name == convert.MAP_COLLECTION for o in (prefab, wall, trigger)),
          "the prefab and its parts sit in the Map collection")
    prefab.name = "Vault"
    convert.sync_part_names(scene)
    check(trigger.name == "Vault" + convert.PART_SEPARATOR + trigger.boz.part_name,
          f"parts are named after their prefab in the outliner ({trigger.name})")
    wall.boz.part_name = "Door"
    check(wall.name == "Vault › Door", f"a new part name renames its object ({wall.name})")
    wall.boz.blocks = True
    wall.boz.block_margin = 55.0
    # New script: the popup's three templates.
    bpy.ops.boz.script_new(name="BareVault", template="empty")
    text = (project / "scripts" / prefab.boz.script).read_text(encoding="utf-8")
    check('boz.Prefab:extend("BareVault")' in text and "function" not in text, "Empty is just the class")
    bpy.ops.boz.script_new(name="BasicVault", template="prefab")
    text = (project / "scripts" / prefab.boz.script).read_text(encoding="utf-8")
    check("BasicVault:on_use" in text and "@setting" in text, "Basic prefab has hooks and a setting")
    bpy.ops.boz.script_new(name="DoorVault", template="object", object_class="Door")
    text = (project / "scripts" / prefab.boz.script).read_text(encoding="utf-8")
    check('boz.Door:extend("DoorVault")' in text and "boz.Door.on_use(self, player)" in text,
          "Object extends the class chosen in the dropdown")
    check(objects_ui.script_class(prefab, scene.boz.base) == "Prefab", "your prefab's own class")
    # A script with settings (made as New script would).
    relative = objects_ui.scripts.new_script(project / "scripts", "Vault")
    (project / "scripts" / relative).write_text(
        'local Vault = boz.Prefab:extend("Vault")\n'
        '---@setting delay seconds 2 "Seconds"\n---@setting armed bool true\n'
        'function Vault:on_hit(player, volume)\n    self:part("Door"):hide()\nend\n'
        'return Vault\n', encoding='utf-8')
    prefab.boz.script = relative
    objects_ui.sync_properties(prefab)
    check(prefab.get("boz_p:delay") == 2.0 and prefab.get("boz_p:armed") is True,
          "the script's settings show with their defaults")
    prefab["boz_p:delay"] = 5.0
    # Scripts are edited in the Scripts tab; saving the map writes them to their files.
    text = objects_ui.show_script(bpy.context, project / "scripts" / relative)
    check(objects_ui.watch_browser() == 0.25, "the Scripts file browser watcher runs")
    text.write("\n-- edited in the Scripts tab\n")
    check(objects_ui.save_scripts() == 1 and "edited in the Scripts tab"
          in (project / "scripts" / relative).read_text(encoding='utf-8'),
          "an edited script is saved to its file")
    problems = []
    back = link.scene_to_world(scene, problems)
    vault = next((p for p in back.prefabs if p.name == "Vault"), None)
    check(vault is not None and [p.name for p in vault.parts] == ["Door", "Skull"]
          and vault.properties == {"delay": 5.0, "armed": True} and vault.script == relative,
          f"the prefab is written with its parts and property values ({vault}, {problems})")
    door = vault.parts[0]
    check(abs(door.position[1]) < 0.01 and door.start == {"blocks": True} and door.padding == 10.0
          and door.block_margin == 55.0,
          f"parts are written in the prefab's space, with their padding ({door})")
    # The library: save, place a copy at the cursor, edit the copy only.
    select_only(prefab)
    check(bpy.ops.boz.save_prefab(name="Vault") == {"FINISHED"}, "Save as new prefab")
    check(world.library_names(project / "source") == ["Vault"], "the prefab is in the library")
    if LIBRARY:
        # In the asset browser: My prefabs holds it as a marked asset, and dropping it pastes it.
        asset_file = suite.prefab_library.palette_dir() / suite.prefab_library.FILE_NAME
        with bpy.data.libraries.load(str(asset_file), assets_only=True) as (found, _wanted):
            check(list(found.objects) == ["Vault"], f"My prefabs lists it ({list(found.objects)})")
        stand_in = bpy.data.objects.new("Vault drop", None)
        stand_in["boz_asset_kind"] = "prefab"
        stand_in["boz_prefab"] = "Vault"
        stand_in.location = (anchor[0] - 600.0, anchor[1], anchor[2])
        scene.collection.objects.link(stand_in)
        suite.palette.realize()
        dropped = bpy.context.view_layer.objects.active
        bpy.context.view_layer.update()
        check(convert.is_prefab_group(dropped) and len(dropped.children) == 2
              and abs(dropped.matrix_world.translation.x - (anchor[0] - 600.0)) < 0.5,
              "a prefab dropped from the asset browser lands where it was dropped")
    scene.cursor.location = (anchor[0] + 600.0, anchor[1], anchor[2])
    bpy.ops.boz.place_prefab(name="Vault")
    copy = bpy.context.view_layer.objects.active
    check(convert.is_prefab_group(copy) and copy is not prefab and len(copy.children) == 2
          and copy.get("boz_library") == "Vault", "placing makes an independent copy")
    bpy.context.view_layer.update()
    check(abs(copy.matrix_world.translation.x - (anchor[0] + 600.0)) < 0.5, "it lands at the cursor")
    copy["boz_p:delay"] = 9.0
    back = link.scene_to_world(scene, [])
    delays = sorted(p.properties.get("delay") for p in back.prefabs if p.script == relative)
    check(delays == ([5.0, 5.0, 9.0] if LIBRARY else [5.0, 9.0]),
          f"each copy has its own values ({delays})")
    # An accidental wrapper (a prefab holding only one prefab) is removed when the map opens.
    select_only(copy)
    wrapper = bpy.data.objects.new("Wrapper", None)
    wrapper.boz.role = "prefab"
    convert.map_collection(scene).objects.link(wrapper)
    copy.parent = wrapper
    check(convert.unwrap_single_prefabs(scene) == 1 and copy.parent is None, "a lone wrapper is unwrapped")
    # Ungroup and group again.
    name, parts = copy.name, list(copy.children)
    select_only(copy)
    bpy.ops.boz.ungroup_prefab()
    check(name not in scene.objects and all(o.parent is None and not o.boz.part_name
                                            and convert.PART_SEPARATOR not in o.name for o in parts),
          "Ungroup takes it apart, and the parts get their own names back")
    return prefab


if source.inherit:
    # An original-map template: rooms read only, the base level's entities editable.
    shown = [o for o in scene.objects if o.boz.role == "reference"]
    check(len(shown) > 100 and all(o.hide_select for o in shown), "the rooms are read only")
    base = [o for o in scene.objects if o.boz.role == "prefab" and o.boz.original]
    check(len(base) > 100 and not any(o.hide_select for o in base),
          f"the base level's entities are editable game prefabs ({len(base)})")
    problems = []
    back = link.scene_to_world(scene, problems)
    check(back.inherit and not back.models and not back.volumes and not back.prefabs
          and not back.removed and not problems,
          f"an untouched inherited map writes nothing ({problems}, {back.prefabs[:2]})")
    perk = next(o for o in base if o.get("boz_piece") == "juggernog")
    door = next(o for o in base if str(o.get("boz_piece", "")).startswith("door"))
    window = next(o for o in base if o.get("boz_category") == "barricade")
    perk.location.x += 100.0
    perk["boz_f:CPerk.m_perkSinglePCost"] = 1500
    perk.boz.start_visible = False
    removed = door.boz.source
    bpy.data.objects.remove(door)
    twin = window.copy()
    twin.location.y += 300.0
    window.users_collection[0].objects.link(twin)
    bpy.context.view_layer.update()
    back = link.scene_to_world(scene, [])
    check(back.removed == [removed], f"a deleted base entity is removed ({back.removed})")
    moved = next(p for p in back.prefabs if p.source == perk.boz.source)
    check(moved.base and moved.fields == {"CPerk.m_perkSinglePCost": 1500}
          and moved.start == {"visible": False} and moved.name == perk["boz_entity_name"],
          f"a moved, repriced, hidden perk is written ({moved})")
    copies = [p for p in back.prefabs if p.source == window.boz.source]
    check(len(copies) == 2 and copies[0].base and not copies[1].base,
          "a copied base entity writes the original and the copy")
    pickup = convert.model_object(world.Model("Insta_kill", game=PICKUP), scene)
    check(pickup.type == "MESH", "a pickup model shows")
    prefab_checks((-1100.0, -1300.0, 30.0))
    check(draw_panels("inherited") > 5, "panels draw for every kind")
    weapon_checks("inherited")
    asset_name = asset_checks("inherited")
    own = own_model_checks("inherited", asset_name)
    replaced_sound = sound_checks("inherited")
    used_effect = effect_checks("inherited")
    own_fx = fx_checks("inherited")
    game_rules = game_checks("inherited")
    saved, data = build_and_compile("inherited")
    if game_rules:
        game_build_checks("inherited", data)
    if replaced_sound is not None:
        sound_build_checks("inherited", replaced_sound)
    if used_effect is not None:
        effect_build_checks("inherited", used_effect, data)
    if own_fx and LIBRARY:
        built = link.sdk_project.load_project(project)
        output = next((project / "build").glob("*/assets"))
        group_bytes = (output / f"weapon_projectiles_{built.map_name}.group.bin").read_bytes()
        for name in ("boz_fx_frost", "boz_proj_ice_bolt", "boz_proj_blank_one", "boz_fx_frost_0"):
            check(world.iw_hash(name).to_bytes(4, "little") in group_bytes, f"own effects: {name} is built")
        check('"frost"' in data and '"ice_bolt"' in data and 'projectiles/ice_bolt' in data,
              "own effects: scripts know them and their scripts")
    if own:
        built_group = next((project / "build").glob(f"*/assets/weapons_*.group.bin")).read_bytes()
        for name in ("hq_wonder_model", "hq_wonder_skel", "hq_wonder_gun"):
            check(world.iw_hash(name).to_bytes(4, "little") in built_group, f"{name} is built")
        check(b"hq_wonder_gun" in built_group, "the weapon plays its own state machine")
        arms_group = next((project / "build").glob(f"*/assets/arms_*.group.bin")).read_bytes()
        check(b"colt45_arms" in built_group and world.iw_hash("colt45_arms").to_bytes(4, "little") in arms_group,
              "the colt's own arms animations are built")
    check(any(m.asset == asset_name for m in saved.models), "the placed asset is saved")
    weapon_build_checks("inherited", data)
    check(perk["boz_entity_name"] in data, "the hidden perk is in the start state")
    # The scripted wall that blocks: its floor is a tagged area (not a hole) a script opens.
    built_project = link.sdk_project.load_project(project)
    statics = next((project / "build").glob(f"*/assets/{built_project.map_name}_statics.group.bin"))
    from importlib import import_module
    package = suite.convert.world.__name__.rsplit(".", 1)[0]
    group, levels_mod, nav = (import_module(f"{package}.{n}") for n in ("group", "levels", "navigation"))
    parsed = group.parse(statics.read_bytes())
    mesh = nav.decode(next(r for t in parsed.types() if t.class_hash == levels_mod.NAVMESH
                           for r in t.resources).body)
    want = world.iw_hash("Vault.Door")
    tagged = sum(1 for tile in mesh.tiles for poly, _tri in nav.decode_tile(tile.data).triangles()
                 if poly.extra == want)
    check(tagged > 0, f"the blocking scripted wall's floor is tagged for its script ({tagged})")
    walk_checks("inherited")
    message = suite.preview.build(bpy.context)
    navmesh = bpy.data.collections[suite.preview.COLLECTIONS["navmesh"]]
    check(navmesh.objects, f"the walkable area shows ({message})")
    suite.prefab_library.rebuild(None)   # the tests used the real palette folder: clear it
    print("BOZ_SUITE_OK")
    sys.exit(0)

# A generated map: models, game prefabs from the world source.
models = [o for o in scene.objects if o.boz.role == "model"]
prefabs = [o for o in scene.objects if o.boz.role == "prefab"]
check(len(models) == len(source.models) and len(prefabs) == len(source.prefabs),
      f"scene built from world.json ({len(models)} models, {len(prefabs)} prefabs)")
problems = []
back = link.scene_to_world(scene, problems)
check(not problems, f"no problems in a fresh template: {problems}")
check(back.meshes[0].vertices == source.meshes[0].vertices, "mesh vertices survive")
check(back.models[0].collision == source.models[0].collision, "collision survives")
for a, b in zip(source.prefabs, back.prefabs):
    check(a.source == b.source and all(abs(x - y) < 0.01 for x, y in zip(a.position, b.position))
          and same_rotation(a.quaternion(), b.quaternion()), f"prefab {a.name} survives")

spawn = next(o for o in prefabs if o.boz.source == "spawn_player_1")
spawn.location.x += 50.0
bpy.ops.wm.save_as_mainfile(filepath=str(project / "map.blend"))
saved = world.load(project / "source")
moved = next(p for p in saved.prefabs if p.source == "spawn_player_1")
check(abs(moved.position[0] - (source.prefabs[0].position[0] + 50.0)) < 0.01,
      "saving writes source/world.json")

floor = models[0]
floor_data = floor.data
bpy.data.objects.remove(floor)
bpy.ops.boz.check_world()
check(any("walkable" in message for message, _ in link.problems_of(scene)),
      "a missing floor is reported")
floor = bpy.data.objects.new("floor", floor_data)
floor.boz.role = "model"
floor.boz.collision = "floor"
scene.collection.objects.link(floor)
twin = floor.copy()                    # Alt+D: shares the mesh
twin.location.x += 900.0
scene.collection.objects.link(twin)
back = link.scene_to_world(scene, [])
check(len(back.meshes) == 1 and len(back.models) == 2 and back.models[0].mesh == back.models[1].mesh,
      f"copies sharing a mesh write it once ({len(back.meshes)} meshes)")

if LIBRARY:
    palette = suite.palette
    built = palette.library.Library()
    perk = built.search("perk", kind="prop", limit=1)[0]
    model = next(a for a in built.search(kind="model", limit=50) if a.triangles > 20)
    texture = built.search(kind="texture", limit=1)[0]
    built.close()
    for kind, src, extra in (("entity", f"0x{perk.hash:08x}", perk.groups[0]),
                             ("model", f"{model.groups[0]}#0x{model.hash:08x}", ""),
                             ("model", PICKUP, ""), ("volume", "", "")):
        stand_in = bpy.data.objects.new(f"dropped {kind}", None)
        stand_in["boz_asset_kind"] = kind
        stand_in["boz_source"] = src
        if kind == "volume":
            stand_in["boz_volume"] = "use"
        if extra:
            stand_in["boz_group"] = extra
        stand_in.location = (100.0, 200.0, 0.0)
        scene.collection.objects.link(stand_in)
    material = bpy.data.materials.new("dropped texture")
    material["boz_asset_texture"] = f"{texture.groups[0]}#0x{texture.hash:08x}"
    floor.data.materials.append(material)
    fourth = next((o for o in scene.objects if o.boz.source == "spawn_player_4"), None)
    if fourth is not None:
        bpy.data.objects.remove(fourth)
    for key in ("juggernog", "pack_a_punch", "mystery_box", "player_spawn", "wall_buy", "trap",
                "trap_switch", "trap_electro", "effect_emitter"):
        stand_in = bpy.data.objects.new(f"piece {key}", None)
        stand_in["boz_asset_kind"] = "piece"
        stand_in["boz_piece"] = key
        scene.collection.objects.link(stand_in)
    stand_in = bpy.data.objects.new("Window", None)
    stand_in["boz_asset_kind"] = "window"
    stand_in.location = (0.0, 900.0, 0.0)
    scene.collection.objects.link(stand_in)
    for number in range(2):
        stand_in = bpy.data.objects.new("Debris", None)
        stand_in["boz_asset_kind"] = "debris"
        stand_in.location = (600.0 + 400.0 * number, 900.0, 0.0)
        scene.collection.objects.link(stand_in)
    stand_in = bpy.data.objects.new("Teleporter", None)
    stand_in["boz_asset_kind"] = "teleporter"
    stand_in.location = (-2000.0, 600.0, 0.0)
    scene.collection.objects.link(stand_in)
    stand_in = bpy.data.objects.new("Wormhole", None)
    stand_in["boz_asset_kind"] = "wormhole"
    stand_in.location = (-2000.0, 900.0, -1500.0)
    scene.collection.objects.link(stand_in)
    stand_in = bpy.data.objects.new("Zombie jump", None)
    stand_in["boz_asset_kind"] = "zombie_jump"
    stand_in.location = (-2000.0, 300.0, 300.0)
    scene.collection.objects.link(stand_in)
    stand_in = bpy.data.objects.new("Dropdown", None)
    stand_in["boz_asset_kind"] = "dropdown"
    stand_in.location = (-2600.0, 300.0, 300.0)
    scene.collection.objects.link(stand_in)
    palette.realize()
    check(not any("boz_asset_kind" in o for o in scene.objects), "stand-ins are gone")
    jump = next((o for o in scene.objects if o.get("boz_piece") == "zombie_jump"), None)
    ends = sorted(c.boz.part_name for c in (jump.children if jump else []))
    check(jump is not None and jump.boz.role == "prefab" and ends == ["From", "To"],
          f"a Zombie jump drops as a prefab of yours with From and To ({ends})")
    bpy.context.view_layer.update()
    jumps = [line for line in suite.prefab_links.lines(scene) if line[0] == "jump"]
    check(len(jumps) == 1 and jumps[0][1].boz.part_name == "From"
          and jumps[0][1].matrix_world.translation.z > jumps[0][2].matrix_world.translation.z,
          "its line runs From down to To")
    check(suite.scene_view.shown_link_kind(scene, "jump"), "Zombie jumps show in the Links filter")
    lowered = suite.link.scene_to_world(scene, [])
    found = list(suite._bozkit.world.lower(lowered).jumps)
    check(len(found) == 1 and found[0][1] is not None and found[0][2] is not None
          and found[0][1][1] > found[0][2][1],
          f"the build gets its From above its To ({found})")
    drop = next((o for o in scene.objects if o.get("boz_piece") == "dropdown"), None)
    boxes = {c.boz.part_name: c for c in (drop.children if drop else [])}
    check(drop is not None and drop.boz.role == "prefab" and sorted(boxes) == ["Landing", "Ledge"]
          and boxes["Landing"].boz.volume == "trigger" and boxes["Ledge"].boz.volume == "marker"
          and drop.get(convert.PROPERTY_PREFIX + "zombies") is True
          and suite.objects.script_class(drop, scene.boz.base) == "Dropdown",
          f"a Dropdown drops as a prefab of yours with a Ledge, a Landing trigger and its setting "
          f"({sorted(boxes)})")
    drops = [line for line in suite.prefab_links.lines(scene) if line[0] == "drop"]
    check(len(drops) == 1 and drops[0][1].matrix_world.translation.z > drops[0][2].matrix_world.translation.z,
          "its line runs from the Ledge down to the Landing")
    check(suite.scene_view.shown_link_kind(scene, "drop"), "Dropdowns show in the Links filter")
    found = list(suite._bozkit.world.lower(lowered).drops)
    check(len(found) == 1 and found[0].ledge and found[0].landing and found[0].zombies
          and min(c[1] for c in found[0].ledge) > max(c[1] for c in found[0].landing),
          "the build gets its Ledge above its Landing")
    kinds = suite._bozkit.links.kinds_for(suite._bozkit.links.kinds_of(piece="dropdown", role="prefab"))
    check("zones" in [kind.name for kind in kinds], "a Dropdown has an Opens zones link")
    wormhole = scene.objects.get("Wormhole")
    spots = sorted(c.boz.part_name for c in (wormhole.children if wormhole else [])
                   if c.boz.role == "volume")
    check(wormhole is not None and wormhole.boz.role == "prefab" and len(wormhole.children) == 14
          and spots == ["Spot_1", "Spot_2", "Spot_3", "Spot_4"],
          f"the Wormhole drops as a prefab of yours with four Spots ({spots})")
    teleporter = scene.objects.get("Teleporter")
    check(teleporter is not None and teleporter.get("boz_piece") == "teleporter"
          and teleporter.get(convert.PROPERTY_PREFIX + "cooldown") == 30.0
          and suite.objects.script_class(teleporter, scene.boz.base) == "Teleporter",
          "the Teleporter drops as a prefab of yours with its settings")
    kinds = [k.name for k in suite.prefab_links.kinds(teleporter, scene.boz.base)]
    check({"destination", "stop_over"} <= set(kinds), f"it has Destination and Stop over at ({kinds})")
    suite.prefab_links.write(teleporter, {"destination": "spawn_player_1",
                                          "stop_over": "Wormhole.Spot_1"})
    bad, _warn = suite.prefab_links.check(scene)
    check(not any("Teleporter" in m for m, _n in bad), f"its links are valid ({bad})")
    dropped = [o for o in scene.objects if o.name.startswith("dropped")]
    check(sorted(o.boz.role for o in dropped) == ["model", "model", "prefab", "volume"],
          f"drops become models, a game prefab and a volume ({[o.boz.role for o in dropped]})")
    bpy.context.view_layer.update()
    for obj in dropped:
        if obj.boz.role == "model":
            corners = [obj.matrix_world @ v.co for v in obj.data.vertices]
            spot = ((min(c.x for c in corners) + max(c.x for c in corners)) / 2,
                    (min(c.y for c in corners) + max(c.y for c in corners)) / 2,
                    min(c.z for c in corners))
        else:
            spot = tuple(obj.matrix_world.translation)
        check(abs(spot[0] - 100.0) < 0.5 and abs(spot[1] - 200.0) < 0.5 and abs(spot[2]) < 0.5,
              f"{obj.name} landed at the drop point ({tuple(round(c, 1) for c in spot)})")
    pieces = {o.get("boz_piece"): o for o in scene.objects if o.get("boz_piece")}
    check(set(pieces) >= {"juggernog", "pack_a_punch", "mystery_box", "player_spawn", "wall_buy"},
          f"game prefabs are placed ({sorted(pieces)})")
    check(pieces["wall_buy"].type == "MESH" and pieces["wall_buy"].get("boz_f:boz.weapon"),
          "a wall buy shows its weapon")
    spawn = pieces["player_spawn"]
    first = next((o for o in scene.objects if o is not spawn and o.boz.source == "spawn_player_1"), None)
    before = spawn.boz.source
    select_only(spawn)
    bpy.ops.boz.player_spawn(player=1)
    check(spawn.boz.source == "spawn_player_1" and suite.objects.player_of(spawn) == 1
          and (first is None or first.boz.source == before),
          f"a player spawn picks its player, swapping with the other marker ({before})")
    bpy.ops.boz.player_spawn(player=int(before.rpartition("_")[2]))
    select_only(pieces["wall_buy"])
    # A wall buy sells the project's weapons: list the Commando first (Weapons tab, Import).
    bpy.ops.boz.weapon_import("EXEC_DEFAULT", choice=f"{suite.weapons_tab.base_level(bpy.context)}:commando")
    bpy.ops.boz.choose_weapon(weapon="commando")
    drawn = [c for c in pieces["wall_buy"].children if c.get("boz_chalk")]
    check(drawn and drawn[0].data.name.startswith("BOZ game chalk"), "a drawn chalk for Commando")
    # An effect emitter plays one of the project's effects (Effects tab), chosen in its settings.
    emitter = pieces.get("effect_emitter")
    check(emitter is not None and emitter.boz.source, "an effect emitter is placed")
    if emitter is not None:
        suite._bozkit.effects.save(link.source_dir(), suite._bozkit.effects.load(link.source_dir()) + [
            suite._bozkit.effects.Used("barrel_fire", "effect", "callofthedead", 0x6b2a7b9d)])
        select_only(emitter)
        bpy.ops.boz.choose_effect(effect="barrel_fire")
        placed = next((p for p in link.scene_to_world(scene, []).prefabs
                       if p.piece == "effect_emitter"), None)
        check(placed is not None and placed.settings.get("boz.effect") == "barrel_fire"
              and "boz.effect" not in placed.fields,
              f"it keeps its effect as a setting ({placed and placed.settings})")
    pieces["juggernog"]["boz_f:CPerk.m_perkSinglePCost"] = 1234
    pieces["juggernog"]["boz_f:CPerk.powerSwitch"] = False
    game_model = next(o for o in dropped if o.boz.role == "model" and o.boz.source != PICKUP)
    select_only(game_model)
    bpy.ops.boz.make_editable(name="my_rock")
    check(not game_model.boz.source and game_model.data.name == "my_rock",
          "Make editable gives a game model its own mesh")
    # In the game: Walking and Stops bullets are the model's kind; Visible is the master.
    game_model.boz.walking = "block"
    game_model.boz.stops_bullets = False
    check(game_model.boz.collision == "block", f"blocks walking, bullets pass ({game_model.boz.collision})")
    game_model.boz.start_visible = False
    rock = next(m for m in link.scene_to_world(scene, []).models if m.name == convert.object_name(game_model))
    check(rock.collision == "block" and rock.start == {"visible": False, "blocks": True},
          f"a hidden blocker starts hidden with its walkable area tagged ({rock.collision}, {rock.start})")
    game_model.boz.start_visible = True
    game_model.boz.switchable = True
    rock = next(m for m in link.scene_to_world(scene, []).models if m.name == convert.object_name(game_model))
    check(rock.start == {"switchable": True, "blocks": True},
          f"Scripts can switch it: its own collision and walkable area ({rock.start})")
    game_model.boz.switchable = False
    game_model.boz.walking, game_model.boz.stops_bullets = "block", True
    check(game_model.boz.collision == "solid", "blocks walking and stops bullets is solid")
    dropped_on = floor.material_slots[-1].material
    check(dropped_on is not None and dropped_on.name.startswith("BOZ Material"),
          "a dropped texture becomes a game-shaded material")
    back = link.scene_to_world(scene, [])
    pieces["juggernog"].boz.blocks_walking = False
    jug = next(p for p in link.scene_to_world(scene, []).prefabs if p.piece == "juggernog")
    check(jug.start == {"walk_through": True}, f"a machine players walk through ({jug.start})")
    pieces["juggernog"].boz.blocks_walking = True
    jug = next(p for p in back.prefabs if p.piece == "juggernog")
    check({"CPerk.m_perkSinglePCost": 1234, "CPerk.powerSwitch": "boz_no_power"}.items()
          <= jug.fields.items(), f"game prefab settings are written ({jug.fields})")
    spawns = sorted(p.source for p in back.prefabs if p.source.startswith("spawn_player"))
    check(spawns == [f"spawn_player_{n}" for n in range(1, 5)], f"a dropped spawn takes the free name ({spawns})")
    # Links: the switch runs the trap the user links, by name, and follows a rename.
    trap, switch = pieces["trap"], pieces["trap_switch"]
    kinds = [k.name for k in suite.prefab_links.kinds(switch, scene.boz.base)]
    check(kinds == ["power", "traps"], f"a trap switch has power and traps links ({kinds})")
    select_only(trap, switch)
    bpy.ops.boz.prefab_link_selected(kind="traps")
    try:
        bpy.ops.boz.prefab_link_selected(kind="power")
        check(False, "a trap cannot be a power switch")
    except RuntimeError as exc:
        check("Select what to link" in str(exc), f"linking the wrong kind says so ({exc})")
    trap.name = "Fire_Trap"
    back = link.scene_to_world(scene, [])
    linked = next(p for p in back.prefabs if p.piece == "trap_switch").links
    check(linked == {"traps": ["Fire_Trap"]}, f"the set link is written and follows a rename ({linked})")
    again = world.object_from_json(world.object_json(
        next(p for p in back.prefabs if p.piece == "trap_switch")))
    check(again.links == linked, "and read back")
    # A Window: a barricade and a window spawn outside it, one prefab of yours, not linked.
    window = next((o for o in scene.objects if o.name.startswith("Window") and convert.is_prefab_group(o)), None)
    check(window is not None and sorted(c.boz.part_name for c in window.children) == ["Barricade", "Spawn"],
          f"a Window is a barricade and a spawn ({window and [c.name for c in window.children]})")
    spawn = next(c for c in window.children if c.boz.part_name == "Spawn")
    barricade = next(c for c in window.children if c.boz.part_name == "Barricade")
    check(not suite.prefab_links.set_links(barricade), "the window is not linked for you")
    check(spawn.get("boz_piece") == "zombie_window", "its spawn is a window spawn")
    spawn_kinds = [k.name for k in suite.prefab_links.kinds(spawn, scene.boz.base)]
    check("zone" in spawn_kinds, f"a zombie spawn picks its zone by a Zone link ({spawn_kinds})")
    check(not barricade.get("boz_f:boz.stops_bullets", False), "barricades let bullets through by default")
    # A zombie spawn's Type picks the shipped spawn of that kind.
    select_only(spawn)
    bpy.ops.boz.spawn_type(kind="monkey_spawn")
    check(spawn.get("boz_piece") == "monkey_spawn" and "ascension" in spawn.boz.group,
          f"Type: monkeys come from Ascension ({spawn.boz.group})")
    bpy.ops.boz.spawn_type(kind="zombie_window")
    check(pieces["trap_electro"].boz.source and pieces["trap_electro"].boz.source != pieces["trap"].boz.source,
          "the Electro zapper is a trap piece of its own")
    # Debris: doors of yours; one opens with the other (Opens with), saved with its kind.
    debris = sorted((o for o in scene.objects if o.get("boz_piece") == "debris"), key=lambda o: o.name)
    check(len(debris) == 2 and all(len(d.children) == 2 for d in debris),
          f"Debris is a prefab of yours: a model and a Use volume ({[d.name for d in debris]})")
    debris_kinds = [k.name for k in suite.prefab_links.kinds(debris[0], scene.boz.base)]
    check(debris_kinds == ["siblings", "zones"],
          f"debris opens with other doors and opens zones ({debris_kinds})")
    other = suite.prefab_links.world_name(debris[1])
    suite.prefab_links.write(debris[0], {"siblings": [other]})
    bad, _warn = suite.prefab_links.check(scene)
    check(not any(debris[0].name in n for _m, n in bad), f"a debris may open with another ({bad})")
    saved_debris = [p for p in link.scene_to_world(scene, []).prefabs if p.piece == "debris"]
    check(len(saved_debris) == 2 and saved_debris[0].links == {"siblings": [other]},
          f"saved with its kind and links ({[(d.name, d.links) for d in saved_debris]})")
    # A script's own links (---@link) show in its object's Links box.
    script_path = project / "scripts" / "prefabs" / "Runner.lua"
    script_path.parent.mkdir(parents=True, exist_ok=True)
    script_path.write_text('local Runner = boz.Prefab:extend("Runner")\n'
                           '---@link exits volume many "Exits"\nreturn Runner\n', encoding="utf-8")
    debris[1].boz.script = "prefabs/Runner.lua"
    names = [k.name for k in suite.prefab_links.kinds(debris[1], scene.boz.base)]
    check(names == ["siblings", "zones", "exits"], f"script links join the built-in ones ({names})")
    debris[1].boz.script = ""
    # Check: a link to a missing object stops the build.
    write = suite.prefab_links.write
    write(switch, {"traps": ["Nothing_Here"]})
    bad, _warn = suite.prefab_links.check(scene)
    check(any("Nothing_Here" in m for m, _n in bad), f"Check finds a link to nothing ({bad})")
    write(switch, {"traps": ["Fire_Trap"]})
    _bad, warnings = suite.prefab_links.check(scene)
    own = suite.prefab_links.world_name(switch)
    check(not any(own in m for m, _n in warnings), f"a linked switch is not warned ({warnings})")
    check(any(v.kind_of == "use" for v in back.volumes), "the dropped volume is written")
    prefab = prefab_checks((0.0, -600.0, 0.0))
    # A game prefab inside your prefab.
    select_only(pieces["pack_a_punch"], prefab)
    bpy.ops.boz.make_prefab()
    outer = bpy.context.view_layer.objects.active
    outer.name = "Shrine"
    back = link.scene_to_world(scene, [])
    shrine = next(p for p in back.prefabs if p.name == "Shrine")
    check(sorted(p.name for p in shrine.parts) == ["Vault", "pack_a_punch"] or
          {p.kind for p in shrine.parts} == {"prefab"}, f"prefabs nest ({[p.name for p in shrine.parts]})")
    map_volume_checks((0.0, 1500.0, 0.0), debris[1])
    check(draw_panels("generated") > 5, "panels draw for every kind")
    weapon_checks("generated")
    own_model_checks("generated", asset_checks("generated"))
    sky_checks("generated")
    walk_more_checks("generated")
    saved, data = build_and_compile("generated")
    weapon_build_checks("generated", data)
    if LIBRARY:
        check("skies = " in data and '"dusk"' in data, "the skies are in the runtime data")
    check("Shrine.Vault" in data, "the nested prefab is in the runtime data")
    check('walkable = ' in data and 'gate = ' in data and 'open = false' in data, "the named area is in the runtime data")
    check((project / "source" / "walkable.json").is_file(), "the paint is saved")
    check("Hall_Zone" in data and "sectors = " in data, "zones and sectors are in the runtime data")
    check("Wormhole.Spot_1" in data, "the Wormhole's spots are in the runtime data")
    check('class = "Teleporter"' in data and '"Wormhole.Spot_1"' in data.split("links = ", 1)[-1],
          "the Teleporter's class and links are in the runtime data")
if LIBRARY:
    suite.prefab_library.rebuild(None)   # the tests used the real palette folder: clear it
walk_checks("last")     # undo replaces every object: after everything else
material_own_checks("last")
texture_relink_checks("last")   # reopens map.blend: the very last
print("BOZ_SUITE_OK")
