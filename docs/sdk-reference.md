# SDK reference

Reference for the SDK's own tools and formats: every `bozkit` command, the files of a map
project, the SDK app, and which versions of the game, client and formats work together.

## bozkit command line

`bozkit` is the SDK's command-line tool. It builds and packages projects, and reads and edits the
game's data files. The SDK app and the editor use the same code, so the command line always
gives the same result. Install it with the SDK ([Installation](getting-started.md#installation));
without installing, run `python3 -m bozkit` from `tools/bozkit`.

Every command that edits a file writes a new file (`-o`) and never changes its input. Parts of a
file bozkit does not understand are kept byte for byte.

### All commands

| Command | What it does |
| --- | --- |
| **Projects** | |
| `new` | Create a project: `bozkit new my-mod --id my_mod --name "My mod" --author you [--kind map] [--template ...]` |
| `import-map` | Turn a level from a map pack (`.dz`, `.apk`, `.zip` or a folder) into a new map project: `bozkit import-map pack.zip my-map [--level name] [--id] [--name] [--author]`. `--list` lists the pack's levels. The SDK app's **Import a map pack** does the same. |
| `inspect` | Show a project and its validation result |
| `validate` | Check a project (`--profile distribution` warns about game files) |
| `build` | Build a project into `build/<mod id>/` |
| `install` | Build and install a project into a client: `--client path/to/boz-redux [--force]` |
| `package` | Build a project into a reproducible ZIP |
| `test` | Run mods' and projects' tests in the game: `bozkit test my-mod --client path/to/boz-redux` ([Testing your mod](testing.md)) |
| **Game data** | |
| `extract` | Extract a `.dz` pack or a `.group.bin` (with `dade`; the source is never deleted) |
| `dump` | A group file as JSON (`--class CIsEntitySpec` limits it to one class) |
| `set` | Change one reflected field: `bozkit set weapons_kino.group.bin colt45 m_clipSize 12 --component CPlayerWeapon -o out.group.bin` |
| `names` | Add the names found in the given files to the local name dictionary (`~/.cache/bozkit`), so hashes show as names |
| `corpus` | Check that bozkit reads and writes every file in a folder byte for byte |
| **Saves** | |
| `save` | A game save (`.i3d`) as JSON |
| `settings` | Show or change `save_settings.i3d` (`--set name=value`) |
| **Resources** | |
| `model-export`, `model-import` | A model to glTF and back |
| `material-dump`, `material-set` | Show a material; change its flags or textures |
| `texture-export`, `texture` | A texture to PNG; replace a texture with a PNG |
| `collision-export`, `collision-import` | A collision mesh to glTF and back |
| `nav` | Show or change a navmesh's build settings |
| `nav-connection` | Show or move a navigation connection (window and barricade climbs) |
| `portal` | Show or change a visibility portal |

`bozkit <command> --help` lists each command's options. Projects are explained in
[Projects and packaging](script-mods.md#projects-and-packaging); the file formats in
[Asset formats](how-the-game-works.md#asset-formats).

### Getting the game's files

The game's data is in `.dz` packs in your client's `original/obb/` folder. Extract one to a
folder of its own (keep extracted files out of any repository):

```bash
bozkit extract path/to/boz-redux/original/obb/blackops_etc.dz ~/boz-etc --kind dz
```

The examples below use `~/boz-etc` and write their results to `~/boz-edits`. To change a map in
the editor instead, see [Editing shipped map files](map-internals.md#editing-shipped-map-files).

### Models and glTF

Export the named Colt M1911 model and open the resulting glTF in Blender:

```bash
bozkit model-export \
  ~/boz-etc/ingame/weapons/weapons_kino.group.bin colt45 ~/boz-edits/colt45.gltf
```

The exporter decodes center-offset component-planar positions, the unique-to-render vertex remap,
UVs, and GL triangle lists. Model bodies and unknown blocks still round-trip byte-identically.
Source-backed geometry edits require unchanged topology. Models using other primitive block types
or multiple primitive groups are rejected or remain preservation-only rather than being guessed.

### Material commands

Inspect a material and change its flags or a texture hash by zero-based slot:

```bash
bozkit material-dump \
  ~/boz-etc/ingame/ingame.group.bin 0x61ec0f93 -o ~/boz-edits/material.json
bozkit material-set \
  ~/boz-etc/ingame/ingame.group.bin 0x61ec0f93 \
  --texture 0=0x12345678 -o ~/boz-edits/ingame-material-test.group.bin
```

The material writer retains unknown header and trailer bytes.

### Navigation commands

Inspect the tutorial map's Recast settings and create a copy with a different agent radius:

```bash
bozkit nav \
  ~/boz-etc/levels/tutorial/tutorial_statics.group.bin 0x021eeaf7
bozkit nav \
  ~/boz-etc/levels/tutorial/tutorial_statics.group.bin 0x021eeaf7 \
  --set agent_radius=0.5 -o ~/boz-edits/tutorial-nav-test.group.bin
```

The editable settings are `cell_size`, `cell_height`, `agent_height`, `agent_radius`,
`agent_max_climb`, and `agent_max_slope`. Detour tiles remain byte-identical.

Inspect or translate a navigation connection from the shared in-game group:

```bash
bozkit nav-connection \
  ~/boz-etc/ingame/ingame.group.bin 0x67b09c42
bozkit nav-connection \
  ~/boz-etc/ingame/ingame.group.bin 0x67b09c42 \
  --translate 0 0 10 -o ~/boz-edits/ingame-nav-connection-test.group.bin
```

Fields whose behavior is not yet proven retain offset-based names in output and `--set`; this keeps
the format writable without presenting guesses as stable semantics.

### Portal commands

Inspect a tutorial visibility portal or translate it while retaining its sector relationship:

```bash
bozkit portal \
  ~/boz-etc/levels/tutorial/tutorial_statics.group.bin 0x332aca12
bozkit portal \
  ~/boz-etc/levels/tutorial/tutorial_statics.group.bin 0x332aca12 \
  --translate 0 0 10 -o ~/boz-edits/tutorial-portal-test.group.bin
```

`--front` and `--back` change the connected sector names and regenerate their cached hashes.

### Collision commands

Export and losslessly re-import the tutorial map's collision triangles:

```bash
bozkit collision-export \
  ~/boz-etc/levels/tutorial/tutorial_statics.group.bin 0xebf33ad1 \
  ~/boz-edits/tutorial-collision.gltf
bozkit collision-import \
  ~/boz-etc/levels/tutorial/tutorial_statics.group.bin 0xebf33ad1 \
  ~/boz-edits/tutorial-collision.gltf -o ~/boz-edits/tutorial-collision-test.group.bin
```

The default import requires unchanged vertex and index counts and keeps the material names and
per-triangle material bytes. `--rebuild-mesh` allows topology changes; new triangles receive
material byte zero when the old material array no longer fits. Either way, the embedded Bullet
physics shape is updated to the same triangles, and its stale BVH is dropped so the game rebuilds
it at load (see [collision meshes](how-the-game-works.md#collision-meshes)).

### Texture commands

Export the main menu's red logo:

```bash
bozkit texture-export \
  ~/boz-etc/frontend/frontend.group.bin main_menu_logo ~/boz-edits/main_menu_logo.png
```

Row-major ABGR_4444 (`0x05`) and ABGR_8888 (`0x0e`, bytes R, G, B, A) textures can be exported and replaced. PNG import
preserves a source texture's unknown header fields and native pixel format. Cooked ETC1 and DXT1
textures, which make up most map textures, decode for previews (Blender) but cannot be written yet.
Other layouts fail rather than producing a plausible-looking corrupt image.

Edited groups go in a project's `assets/` folder, and the build puts them in the mod (see
[Projects and packaging](script-mods.md#game-files-in-a-mod)).

## Project files

The formats of a map project's `source/` folder. The editor writes these files every time you
save, and the build reads them; you can also read or edit them by hand, or generate them with
your own tools. Positions are in game centimetres with Y up; rotations are `x, y, z, w`
quaternions in the game's axes.

### The source folder

```text
source/
  world.json                 the world: base level, meshes, models, volumes, prefabs
  meshes/<name>.json         a mesh of the world's own
  textures/<name>.png        its textures (<name>_1.png, ... for further textures)
  prefabs/<Name>.json        the prefab library (with <Name>/meshes and <Name>/textures)
  chalk/<file>.png           wall-buy chalk drawings of your own
  weapons/index.json         the weapon list, the starting weapon, the mystery box's list ("box")
  weapons/<name>.json        a changed, new or imported weapon
  weapons/anims/<weapon>/<state>.json   your animations of a weapon
  assets/<name>.json         one of your models: its settings
  assets/<name>/             its game version: model.json, textures/N.png, stats.json
  sounds/<name>.json         one of your sounds: its settings
  sounds/<name>/             source.wav (as imported) and game.wav (saved)
  sounds/slots.json          which game sounds you replaced
  weapons/anims/<weapon>/extra.clips   the clips you added to a weapon
  effects.json               the game's effects and projectiles the map names
  fx.json                    your own effects and projectiles
  fx/<file>.png              their pictures
  game.json                  the map's rules: round sets, modes, and what you changed
                             (level.crawlers: Crawlers after the power, when you set it)
assets/<name>/<file>         the original file a model was imported from, with the files it
                             links to (never shipped)
scripts/                     Lua: main.lua, prefab scripts, weapon scripts, hooks
scripts/effects/<name>.lua   an effect's script
scripts/projectiles/<name>.lua   a projectile's script
tests/<name>.lua             tests (Testing your mod)
```

The other files are described with their tools: [Weapons](weapons-and-assets.md#weapon-project-files),
[Your own models](weapons-and-assets.md#model-project-files), [Sounds](weapons-and-assets.md#sound-project-files),
[Effects and projectiles](weapons-and-assets.md#effects-and-projectiles) and [Game rules](editor.md#game-rules).

### world.json

```json
{
  "format": 3,
  "base": "kino",
  "meshes": [
    {"name": "wall", "file": "meshes/wall.json", "textures": ["textures/wall.png"], "double_sided": false}
  ],
  "models": [
    {"name": "Wall_1", "mesh": "wall", "collision": "solid", "shape": "mesh", "position": [0.0, 0.0, 300.0], "rotation": [0.0, 0.0, 0.0, 1.0]},
    {"name": "Rock", "game": "levels/kino/alley_shared.group.bin#0x1a2b3c4d", "collision": "solid", "shape": "box", "position": [0.0, 0.0, 600.0], "rotation": [0.0, 0.0, 0.0, 1.0], "start": {"visible": false}}
  ],
  "volumes": [
    {"name": "Room", "volume": "trigger", "position": [0.0, 100.0, 0.0], "rotation": [0.0, 0.0, 0.0, 1.0], "size": [400.0, 200.0, 400.0], "who": "players"}
  ],
  "prefabs": [
    {"name": "Vault_1", "script": "prefabs/Vault.lua", "properties": {"delay": 2.0}, "position": [500.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0, 1.0],
     "parts": [{"name": "Door", "mesh": "wall", "collision": "solid", "shape": "mesh", "position": [0.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0, 1.0], "start": {"blocks": true}},
               {"name": "Skull", "volume": "hit", "position": [0.0, 150.0, 0.0], "rotation": [0.0, 0.0, 0.0, 1.0], "size": [40.0, 40.0, 40.0], "who": "players", "once": true}]},
    {"name": "Juggernog", "source": "Juggernog", "piece": "juggernog", "settings": {"CPerk.m_perkSinglePCost": 2000}, "position": [-100.0, 0.0, 0.0], "rotation": [0.0, 0.0, 0.0, 1.0]},
    {"name": "spawn_player_1", "source": "spawn_player_1", "piece": "player_spawn", "position": [-100.0, 5.0, -100.0], "rotation": [0.0, 0.0, 0.0, 1.0]}
  ]
}
```

#### The level

- `format` is 3. Other versions are refused.
- `base` is the shipped level that provides the rounds, zombie types, sounds, cameras, weapons
  and arms.
- `"inherit": true` makes the map the **whole base level** (rooms, entities, navmesh) plus the
  world's contents. The original-map templates use it.

#### Names, positions and start state

- Every object has a `name` (letters, digits and `_`). It is the object's name in the game and
  in scripts. A prefab's parts are named `<Prefab>.<Part>` in the game.
- `position` is in centimetres, `rotation` an `x, y, z, w` quaternion, `scale` optional.
- `start` sets how an object starts: `visible`, `collision`, and `blocks` (the navmesh under it
  is shut until a script opens it). An object a script may change gets its own collision entity
  (`<name>_collision`) so scripts can switch it.
- `script` is a Lua file in the project's `scripts/` folder, and `properties` the values of the
  `---@setting` lines it declares ([Settings](prefabs.md#settings)).

#### Meshes and models

- A **mesh** file holds vertices (centimetres, the model's own space), UVs, triangles, and for
  each triangle the texture it uses. Textures are PNGs with power-of-two sides from 4 to 1024.
  `double_sided` also draws the backs of triangles.
- A **model** draws one mesh: one of the world's `meshes` (`mesh`), a game model (`game`:
  `<group path>#0x<hash>`, copied into the level with its materials and textures), or one of
  your models (`asset`, stored in tenths of a centimetre and placed at 0.1 scale).
- `collision` is `floor` (walkable: the navmesh is built on its top), `solid` (blocking: it cuts
  the navmesh) or `none`. The editor calls these Walkable, Blocking and None. `shape` is `box`
  (its bounds) or `mesh` (its triangles).
- Models that share a mesh share one game model.

#### Volumes

Invisible boxes that send events to scripts. `size` is in centimetres.

| `volume` | Event | Made from |
| --- | --- | --- |
| `trigger` | enter / exit | Call of the Dead's snow trigger (a ghost box) |
| `hit` | shot, caught in an explosion, or hit by a projectile within 1 m of its middle | Kino's musical easter-egg skull, with a song of its own; a sphere of the box's largest side |
| `use` | the player pressed use | a point of interest without a game prompt; `prompt` and `cost` add one |

`who` is `players`, `zombies` or `anyone`; `once` fires the first time only.

Three more kinds mark out a new map instead of sending events (refused in a remix):

| `volume` | What it is | Fields |
| --- | --- | --- |
| `zone` | A box of a [zone](how-a-map-works.md#zones): its zombie spawns wake when it opens | `zone`: the zone it belongs to (empty: its own name); `starting`: players start in it (exactly one zone) |
| `sector` | A [sector](how-a-map-works.md#sectors): a room drawn only while the camera can see it | |
| `portal` | A doorway between two sectors: its thinnest side faces them | |

#### Prefabs

- **Your prefabs** have `parts`: models, volumes and prefabs, placed in the prefab's space. A
  `piece` gives one a class of its own: `"debris"` (boz.Debris), `"teleporter"`
  (boz.Teleporter, with `wait`, `cooldown`, `depart_sound` and `arrive_sound` in `properties`),
  `"dropdown"` (boz.Dropdown, with its `Ledge` and `Landing` parts and `zombies` in `properties`)
  or `"zombie_jump"` (its `From` and `To` markers; the build turns it into a path for zombies).
- `links` is the **Links** box: a link's name, then the names it points at. Built-in ones include
  `"zones"` (a door's, Debris's or Dropdown's Opens zones: any box of a zone), `"zone"` (a zombie
  spawn's Zone), `"destination"` and `"stop_over"` (a Teleporter's); your script's `---@link`
  names work the same.
- **Game prefabs** are one of the game's entities: `source` (a name or `0x` hash, from the base
  level or from any `group`), the editor `piece` it came from, its `settings` as the editor
  shows them, and the `fields` they write (`"CPerk.m_perkSinglePCost": 2000`; names and the power
  link as names, `0` for none). A game prefab can draw one of the world's meshes (`mesh`) or a
  game model (`game`) instead of its own model, keeping its behaviour.
- In a remix (`"inherit": true`), a game prefab with `"base": true` is one of the base level's own entities
  (by its `0x` hash), moved and edited; further copies of it are ordinary game prefabs. `removed`
  lists base-level entities taken out.
- In a wall buy's `fields`, `"boz.weapon"` picks its weapon; in its `settings`, `"boz.chalk"` is
  `""` (automatic), `"none"` or an image in `source/chalk/`.
- In an effect emitter's `settings`, `"boz.effect"` names its effect (one of `effects.json`'s); the
  build makes it that effect's own entity.

### What the build does with it

- **Compiling:** `bozkit.world_compile.compile_world` flattens prefabs into their parts and
  writes the level's groups into the mod's `assets/`. A generated map gets a collision mesh and a
  navmesh built from its floor and solid geometry (entities with a model get a box). An inherited
  map adds its own collision entity and rebuilds only the navmesh tiles near what changed.
- **Bringing things in from other maps:** an entity or model from another map brings what it
  uses (models, materials, textures, skins, skeletons, animations, state machines, sounds),
  found by name hash in that map's groups and the shared `ingame` group, unless the level
  already loads it. A wall buy sells a weapon of the level's own weapons group.
- **Chalk:** a shipped wall buy's chalk drawing is a separate decal next to it. Each placed wall
  buy gets one at the same offset: the weapon's own chalk when the game has one, else an outline
  drawn from the weapon model's side.
- **Doors:** the floor under a door's collision box is cut out as its own navmesh polygons,
  tagged with the door's name, so players and zombies pass only once the door is bought. The cut
  reaches past the door by the player's width, so nobody walks into it. Copies get names of their
  own.
- **Zones:** each zone becomes a game area (`CArea`, `<level>_zone_<zone>`) listing the zombie
  spawns inside its boxes (spawns outside every box join the starting zone), and the starting one
  is the level's starting area. A door's Opens zones becomes its `m_AreasUnlock`. Placed doors
  otherwise unlock nothing.
- **Sectors:** each sector becomes a group of its own (`<level>_sector_<sector>`), listed by
  `<level>_sectors`: a shell model of the box's corners, which the game turns into the room's
  volume and doesn't draw, and the portals that face into it (each portal names the sectors on its
  two sides). The game puts every other model in the room that holds its middle.
- **Scripts:** the build adds `require("boz.game.world").start()` to `main.lua`, the standard
  library, and a generated `boz/world_data.lua` (start state, scripted objects, volumes).
  The runtime applies the start state when the level starts, starts the scripts, powers perk
  machines whose power switch is `boz_no_power` (the editor's **Needs power** off), and starts
  the map when the launcher or Build & Run asks for it.
- **The manifest:** the mod's `mod.toml` gets `maps = ["<level name>"]`, which is how the
  client's launcher knows to offer the map.

## The SDK app

The SDK app (`boz-sdk`) is where your work lives: it keeps your projects, opens maps in the
editor, builds and installs mods into the client, and browses every asset in the game. It uses
the same compiler as the `bozkit` command line, so both always give the same result.

The first time it starts, it asks for your BOZ Redux client folder and checks that the game data
is installed. Without game data, script mods still work, but maps cannot be built.

### Projects

The project list, with search and sorting. A **project** is the source of one mod (see
[Projects and packaging](script-mods.md#projects-and-packaging)).

- **New project** makes a map or a script mod from a template. Projects go in `~/BOZ Projects`
  unless you choose another folder in **Settings**.
- **Open**, **Duplicate**, **Rename**, **Delete** (to the trash), **Show in file manager** and
  **Remove from list** work on the selected project.

### A project's page

- Edit the mod's details: name, version, author, description.
- **Open folder** opens the project in VS Code if you have it, else in the file manager.
- **Run in game** (script mods) installs the mod and the Developer mod into the client, then
  starts the game.
- **Build & Run** (maps) builds the map, installs it into the client last in the load order, and
  starts the game straight into the map once the main menu is up.
- **Open in Editor** (maps) opens the map in [the editor](editor.md), which has its
  own Build & Run with start options (unlimited health or points, starting points).
- **Run tests** builds the project and runs its tests in the game, then opens the report. See
  [Testing your mod](testing.md).
- **Export…** builds the mod and saves it as a `.zip` to share (it suggests the project's
  `build/` folder), then shows the folder. See [Share it](first-full-map.md#11-share-it).
- The game's log, filtered to your mod and to errors.

### Client

Your client folder, whether the game data is installed, and the installed mods, which you can
switch on and off. **Open client launcher** starts the client's own launcher.

### Library

Every Zombies asset in the game, with previews: props, weapons, models, textures, materials,
effects, sounds and animations. Search by name, description or `0x` hash, filter by kind and
map, and copy an asset's name or hash for your scripts.

The app builds the library from your own game files the first time it sees them (about half a
minute, in the background), and again when the game files change. Nothing in it is shipped. The
editor's palettes use the same library.

The game stores most assets by a hash of their name only, so many have no name. The library
labels them by what uses them (for example *Model of Juggernog perk*) or shows the hash. The same
name can hold different contents in different files (each map's loading screen, for example);
the library lists each one as a separate *variant*.

### Learn

The guides and references, and the Developer mod as an example to read.

### Settings

Your client folder, where new projects go, the default author, the editor's Blender (by default
the SDK's own, else `blender` on your `PATH`) and **Rebuild library**.

### Updates

The SDK app updates itself, like the client's launcher. When it starts, it asks GitHub whether a
newer SDK is out. If one is, a line at the top of the app says so:

1. Click **What's new** to read the release notes, or **Later** to hide the line for now.
2. Save your map and close the editor.
3. Click **Update now**. The app downloads the new SDK, checks it isn't damaged, and puts it in
   place.
4. Click **Restart now**.

Your projects, settings and asset library stay as they are. The update only replaces the SDK's
own files: anything you added to the SDK folder yourself, such as a Blender in `blender/`, is
left alone. If anything goes wrong, the old SDK is put back.

To turn the check off, untick **Settings → Updates → Check when the SDK starts**. **Check now**
checks at any time.

- **Linux:** if a new SDK needs other Python packages, the app tells you to run
  `python3 -m pip install -e '.[desktop]'` in the SDK folder again.
- **From Git:** a Git checkout can't update itself, so the line offers the download page. Use
  `git pull` instead.

### Where the app keeps its data

Settings, the project list and the asset library live in the SDK data folder:
`~/.local/share/boz-redux-sdk` on Linux, `%APPDATA%\BOZ Redux SDK` on Windows. Set
`BOZ_SDK_HOME` to use another folder.

| Path | What it is |
| --- | --- |
| `library/1.0.11/groups/` | Untouched copies of every Zombies group file; map templates start from these |
| `library/1.0.11/index.sqlite` | One row per asset: kind, hash, variant, name, label, description, groups, maps, size, triangles, thumbnail |
| `library/1.0.11/thumbs/` | 128-pixel previews |
| `library/1.0.11/names.txt` | Names recovered from the game's strings, for hash lookups |
| `library/1.0.11/stamp.json` | The game files and library version the library was built from |

Tools can read the library with `bozkit.library.Library`.

## Compatibility

Which versions of the game, the client and the SDK's formats work together. BOZ Redux is in
development, and formats can still change. When one of the
formats below changes, its version number goes up and these notes say what to do.

| Component | Current version | Notes |
| --- | --- | --- |
| Game | Android 1.0.11 (versionCode 1045111) | The only supported version. A mod's `game` must be `1.0.11`. |
| Client | v0.4.0 or newer | Client Lua API 1 (`client.api`). Reads game definition schema 1, mod folders with `mod.toml`, the `maps` list and `[sdk]`. |
| Standard library | 0.4.0 (`boz.VERSION`) | Written for client Lua API 1 (`boz.CLIENT_API`). Each mod carries its own copy; the SDK records both numbers in `mod.toml`. |
| Game definition | Schema 1, target `boz-1.0.11` | `gamedef/gamedef.toml`; the client and the SDK check it before loading. |
| Projects | Schema 3 (`boz-project.toml`) | Older projects still load; their rounds convert to round sets the first time the Game tab saves. |
| Map worlds | Format 3 (`source/world.json`) | Older formats are refused. |
| Lua | 5.4 | The client's [Lua API](script-mods.md#client-lua-api) and the [standard library](scripting.md). |
| Editor | Blender 5.2 LTS | |
| Python | 3.11 or newer | For `bozkit`, the SDK app and the symbol tools. |

### Keeping mods working

A mod built today keeps working on later clients and with later SDKs. The client's Lua API and
the standard library only grow: nothing public is renamed or removed without warning. When
something has to change, the old name keeps working for at least one more minor version and
writes one line to `boz-log.txt` saying what replaces it. The game itself never changes (1.0.11
is the only version), so this is the only way a mod can break.

When a mod was built for another client API than the one running it, the launcher's **Mods** tab
and `boz-log.txt` say it may not work. It still loads; rebuilding it with the current SDK clears
the warning.
