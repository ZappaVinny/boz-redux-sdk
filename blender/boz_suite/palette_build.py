"""Build the editor's palettes: a Blender asset library made from the SDK's asset library.

Run in background Blender by palette.py:

    blender -b --factory-startup --python palette_build.py -- <bozkit dir> <library dir> <out dir>

Writes ``<out dir>/boz_game_assets.blend`` and ``blender_assets.cats.txt`` with:

- **Toolkit**: one curated piece for each thing a map needs (bozkit.toolkit), resolved to a
  working entity of the project's base level when it is dropped;
- **Models** and **Textures**: every model and texture in the game, for use anywhere.

Assets are light stand-ins (an empty, or a material without its image) carrying what they place
in custom properties, with the library's preview. palette.py turns a dropped one into the real
thing.
"""
import math
import struct
import sys
import uuid
from pathlib import Path

import bpy

bozkit_dir, library_dir, out_dir = (Path(value) for value in sys.argv[sys.argv.index("--") + 1:][:3])
sys.path.insert(0, str(bozkit_dir))
from bozkit import library, maps, png, toolkit  # noqa: E402
from bozkit.hashing import iw_hash  # noqa: E402

NAMESPACE = uuid.UUID("6d1f1c52-7a0e-4d43-9a58-1f2a6b9c0b11")
ICON_COLOURS = {"Spawns": (200, 60, 60), "Jump points": (230, 230, 230), "Sound": (50, 170, 170),
                "Defence": (150, 110, 70), "Buying": (210, 130, 50), "Machines": (120, 90, 200),
                "Doors": (230, 140, 30), "Barricades": (190, 130, 80),
                "trigger": (50, 215, 190), "hit": (240, 70, 50), "use": (90, 240, 80),
                "sector": (75, 115, 255), "zone": (255, 190, 25), "portal": (215, 75, 255),
                "lure": (255, 115, 205), "marker": (240, 240, 240)}
VOLUMES = (("trigger", "Trigger volume", "An invisible box: scripts hear \"enter\" and \"exit\""),
           ("hit", "Hit volume", "An invisible box: scripts hear \"hit\" when it is shot"),
           ("use", "Use volume", "An invisible box: scripts hear \"use\" when a player presses use"),
           ("sector", "Sector", "A room the game draws only while the camera is in it or sees it "
            "through a portal. Cover the room with it"),
           ("zone", "Zone", "An area whose zombie spawns wake when a door that opens it opens. "
            "Boxes with one zone name are one zone"),
           ("portal", "Portal", "A doorway between two sectors: the game sees through it. Make "
            "it thin and fill the doorway"),
           ("lure", "Lure point", "Zombies go here while a script runs it, like a monkey bomb "
            "pulls them"),
           ("marker", "Marker", "An empty point for scripts: where it is and which way it faces. "
            "Nothing shows or happens in the game"))
VOLUME_CATALOGS = {"marker": "Level markers/Markers"}   # the rest are in Volumes
catalogs: dict[str, str] = {}


def catalog(path: str) -> str:
    if path not in catalogs:
        catalogs[path] = str(uuid.uuid5(NAMESPACE, path))
    return catalogs[path]


def set_preview(datablock, width: int, height: int, rgba: bytes) -> None:
    rows = [rgba[y * width * 4:(y + 1) * width * 4] for y in range(height)][::-1]
    image = datablock.preview_ensure()
    image.image_size = (width, height)
    image.image_pixels.foreach_set(struct.unpack(f"<{width * height}i", b"".join(rows)))


def preview_file(datablock, path) -> bool:
    if path is None or not Path(path).is_file():
        return False
    try:
        width, height, rgba = png.read_rgba(Path(path).read_bytes())
    except ValueError:
        return False
    set_preview(datablock, width, height, rgba)
    return True


def icon(datablock, colour, size: int = 96) -> None:
    """A plain round badge for pieces that draw nothing in the game (spawns, logic)."""
    out = bytearray()
    centre, radius = (size - 1) / 2, size * 0.42
    for y in range(size):
        for x in range(size):
            distance = math.hypot(x - centre, y - centre)
            if distance <= radius:
                shade = 1.0 - 0.35 * distance / radius
                out += bytes((int(colour[0] * shade), int(colour[1] * shade),
                              int(colour[2] * shade), 255))
            else:
                out += bytes((0, 0, 0, 0))
    set_preview(datablock, size, size, bytes(out))


def describe(datablock, catalog_path: str, description: str, tags=()) -> None:
    datablock.asset_mark()
    data = datablock.asset_data
    data.catalog_id = catalog(catalog_path)
    data.description = description
    for tag in tags:
        data.tags.new(tag, skip_if_exists=True)


def main() -> None:
    built = library.Library(library_dir)
    pack = library.LibraryPack(library_dir)
    names = {}
    for line in (library_dir / "names.txt").read_text(encoding="latin-1").split():
        names.setdefault(iw_hash(line), line)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    collection = bpy.context.scene.collection
    count = 0
    for piece in toolkit.all_pieces(pack):
        if not piece.palette:
            continue   # another Type of a listed marker (zombie spawns)
        found = None
        for base in ("kino", "callofthedead", "ascension", "tutorial"):
            found = toolkit.resolve(pack, base, piece.key, names)
            if found is not None:
                break
        if found is None:
            continue
        obj = bpy.data.objects.new(piece.label, None)
        obj.empty_display_type = "PLAIN_AXES"
        obj.empty_display_size = 40.0
        obj["boz_asset_kind"] = "piece"
        obj["boz_piece"] = piece.key
        collection.objects.link(obj)
        # Native: the game's own prefab, working as in its map (My prefabs are "Your prefab").
        describe(obj, piece.catalog, f"Game prefab (native): {piece.description}", ("native",))
        group_name = piece.catalog.split("/")[-1]
        if not (found.model and preview_file(obj, built.thumb_for("model", found.model))):
            icon(obj, ICON_COLOURS.get(group_name, (120, 120, 120)))
        count += 1
    # A window: a barricade and a window zombie spawn outside it, placed as one prefab of yours
    # (link the barricade's Window spawns yourself).
    obj = bpy.data.objects.new("Window", None)
    obj.empty_display_type = "PLAIN_AXES"
    obj["boz_asset_kind"] = "window"
    collection.objects.link(obj)
    describe(obj, "Game prefabs/Barricades", "A window barricade and a window zombie spawn "
             "outside it, as one prefab (link the spawn in the barricade's Links yourself)",
             ("native",))
    icon(obj, ICON_COLOURS.get("Barricades", (120, 120, 120)))
    count += 1
    # Debris: a door of yours (boz.Debris): any model and a Use volume; bought, it vanishes.
    obj = bpy.data.objects.new("Debris", None)
    obj.empty_display_type = "PLAIN_AXES"
    obj["boz_asset_kind"] = "debris"
    collection.objects.link(obj)
    describe(obj, "Game prefabs/Doors", "Debris: a door of yours. Any model and a Use volume; "
             "bought, it vanishes. Opens with other doors (Links)")
    icon(obj, ICON_COLOURS.get("Doors", (120, 120, 120)))
    count += 1
    # A zombie jump: From and To markers; zombies path through it (a navmesh link).
    obj = bpy.data.objects.new("Zombie jump", None)
    obj.empty_display_type = "PLAIN_AXES"
    obj["boz_asset_kind"] = "zombie_jump"
    collection.objects.link(obj)
    describe(obj, "Level markers/Zombie jumps", "Zombie jump: zombies jump down from From to To "
             "(or climb up when To is higher), and plan their way through it. Put From on the "
             "upper floor's edge and To on the floor below")
    icon(obj, (230, 230, 230))
    count += 1
    # A dropdown of yours (boz.Dropdown): the game's ledge drop, Ledge and Landing boxes.
    obj = bpy.data.objects.new("Dropdown", None)
    obj.empty_display_type = "PLAIN_AXES"
    obj["boz_asset_kind"] = "dropdown"
    collection.objects.link(obj)
    describe(obj, "Level markers/Dropdowns", "Dropdown: players walking off the floor in its "
             "Ledge box fly down onto the floor in its Landing box, in any direction (the game's "
             "own drop). Zombies jump down there too (its setting), and Opens zones wakes the "
             "zones below")
    icon(obj, (120, 200, 255))
    count += 1
    # A teleporter of yours (boz.Teleporter): a Use volume; link its Destination and stop-over.
    obj = bpy.data.objects.new("Teleporter", None)
    obj.empty_display_type = "PLAIN_AXES"
    obj["boz_asset_kind"] = "teleporter"
    collection.objects.link(obj)
    describe(obj, "Game prefabs/Teleporting", "Teleporter: a Use volume that sends players to its "
             "Destination link, stopping over at its Stop over at link (a Wormhole spot). Add any "
             "model as its pad", ("native",))
    icon(obj, (90, 60, 200))
    count += 1
    # The wormhole: the game's own models and effects plus a Spot per player, as a prefab of
    # yours (toolkit.wormhole_prefab) to stop over in with player:teleport's via.
    obj = bpy.data.objects.new("Wormhole", None)
    obj.empty_display_type = "PLAIN_AXES"
    obj["boz_asset_kind"] = "wormhole"
    collection.objects.link(obj)
    describe(obj, "Game prefabs/Teleporting", "The wormhole: a place to stop over on the way when "
             "teleporting (player:teleport's via). Its parts are yours to move, swap or delete",
             ("native",))
    if not preview_file(obj, built.thumb_for("model", 0xc1bc6ebb)):
        icon(obj, (90, 60, 200))
    count += 1
    for kind, label, description in VOLUMES:
        obj = bpy.data.objects.new(label, None)
        obj.empty_display_type = "CUBE"
        obj.empty_display_size = 50.0
        obj["boz_asset_kind"] = "volume"
        obj["boz_volume"] = kind
        collection.objects.link(obj)
        describe(obj, VOLUME_CATALOGS.get(kind, "Volumes"), description)
        icon(obj, ICON_COLOURS[kind])
        count += 1
    for kind in ("model", "texture"):
        for asset in built.search(kind=kind, limit=100000):
            if not asset.thumb:
                continue
            level = maps.LABELS.get(asset.maps[0], "Shared") if asset.maps else "Shared"
            tags = [maps.LABELS.get(m, "Shared") for m in asset.maps]
            source = f"{asset.groups[0]}#0x{asset.hash:08x}"
            if kind == "texture":
                material = bpy.data.materials.new(asset.title)
                material["boz_asset_texture"] = source
                describe(material, f"Textures/{level}", asset.label or asset.name, tags)
                preview_file(material, built.thumb_path(asset))
            else:
                obj = bpy.data.objects.new(asset.title, None)
                obj.empty_display_type = "PLAIN_AXES"
                obj.empty_display_size = 40.0
                obj["boz_asset_kind"] = "model"
                obj["boz_source"] = source
                collection.objects.link(obj)
                describe(obj, f"Models/{level}", asset.label or asset.name, tags)
                preview_file(obj, built.thumb_path(asset))
            count += 1
    catalog("My prefabs")   # the open project's prefabs (prefab_library.py writes my_prefabs.blend)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = ["# Blender asset catalogs, written by the BOZ Redux editor", "VERSION 1", ""]
    for path, identifier in sorted(catalogs.items()):
        lines.append(f"{identifier}:{path}:{path.replace('/', '-')}")
    (out_dir / "blender_assets.cats.txt").write_text("\n".join(lines) + "\n", encoding='utf-8',
                                                     newline='\n')
    bpy.ops.wm.save_as_mainfile(filepath=str(out_dir / "boz_game_assets.blend"), compress=True)
    print(f"BOZ_PALETTE_OK {count}")


main()
