# Glossary

The words these pages use, in a line or two each, with where to read more.

| Word | What it means |
| --- | --- |
| **Asset browser** | The list of the game's objects on the left of the World tab, ready to drag into your map. [The editor](editor.md#the-asset-browser) |
| **Asset library** | The SDK's copy of every model, texture and sound in your game, built once from your game files (the SDK app's **Library** page). |
| **Base level** | The shipped map a new map takes its rounds, zombie types, sounds and cameras from. Set in Build & Run's ⚙. [The editor](editor.md#build-run) |
| **Build & Run** | Saves your map, turns it into a mod, installs it into the client and starts the game in it. [The editor](editor.md#build-run) |
| **Class** | What a script defines: a kind of object, with its own hooks and functions. `boz.Prefab:extend("Skull")` makes a class. [Prefabs](prefabs.md#the-shape-of-a-script) |
| **Client** | The BOZ Redux program that runs the game on PC and loads mods. Its folder holds `mods/`, `saves/` and `boz-log.txt`. [Getting started](getting-started.md#1-the-client-and-the-game) |
| **Console** | The game's own settings and cheats, opened with `` ` `` or F1 when the Developer mod is on. [Console reference](console-reference.md) |
| **Developer mod** | The SDK's example mod: a console, cheats and noclip. It's always on when you test with Build & Run. |
| **Dropdown** | A one-way drop to a lower floor: players walk off a ledge and land below. [Game prefabs](game-prefabs.md#dropdown) |
| **Event** | Something that happened in the game (`round_started`, `power_on`) that scripts can react to. [Events](events.md) |
| **Extend** | Making a class from another one: yours gets everything the other has, and changes what you write. [Game prefabs](game-prefabs.md#how-extending-works) |
| **Function hook** | In a script mod, Lua that runs when one of the game's own functions does (`hook.add`). Advanced. [Script mods](script-mods.md) |
| **Game panel** | Properties → Object → **Game**: what the selected object is, and its In the game, Settings, Script and Links boxes. |
| **Game prefab** | One of the game's own objects: a perk machine, a door, the mystery box. It works with no script. [Game prefabs](game-prefabs.md) |
| **Game tab** | The editor tab with the map's rules: rounds, points, power-ups, the box. [Game rules](editor.md#game-rules) |
| **Hand back** | Calling the game's original from your own `on_use`, so the game still does its part: `boz.Door.on_use(self, player)`. [Game prefabs](game-prefabs.md#handing-it-back-to-the-game) |
| **Hook script** | A script that follows one event, made in the Scripts tab's **BOZ › Hooks**. [Events](events.md#how-to-catch-one) |
| **Link** | An object pointing at another, set in the Links box: a door's **Opens zones**, a switch's **Traps**. [How a map works](how-a-map-works.md#links) |
| **Load order** | The order of mods in the launcher's **MODS** tab. When two mods change the same file, the later one wins. |
| **Lua** | The language scripts are written in. [Lua in five minutes](prefabs.md#lua-in-five-minutes) |
| **Mod** | What players install: a folder or `.zip` with a `mod.toml`. A map is a mod; so is a script mod. |
| **Navmesh** | The game's name for the walkable area. Advanced pages use it. |
| **New map** | A map you build from an empty floor, from the SDK app's **New map** template. |
| **Part** | One piece of a prefab: a model, a volume, or another prefab. Scripts reach it by its part name, like `"Skull.Hit"`. |
| **Point of interest** | Anything a player can press use on. The game offers the nearest one. |
| **Portal** | A thin volume across a doorway between two sectors. [Sectors](how-a-map-works.md#sectors) |
| **Prefab** | Parts grouped into one object, with an optional script. **Make prefab** (Ctrl+G) makes one. [Prefabs](prefabs.md) |
| **Prefab hook** | A function in a prefab's script with a special name, run when something happens to it: `on_use`, `on_hit`, `start`. [Prefabs](prefabs.md#hooks) |
| **Problems panel** | The editor sidebar's list of what looks wrong in the map, and what the last build said. [Troubleshooting](troubleshooting.md#where-to-look) |
| **Project** | The source of one mod, kept by the SDK app. A map project builds into a map mod. |
| **Remix** | A map that starts as a whole shipped map, to change and add to. [Remixing a shipped map](editor.md#remixing-a-shipped-map) |
| **Round set** | A list of rounds made in the Game tab; each mode plays one. [Rounds](editor.md#rounds) |
| **Script mod** | A mod with Lua and no map: it changes the game everywhere. [Script mods](script-mods.md) |
| **Sector** | A room the game draws only while the camera can see into it. [Sectors](how-a-map-works.md#sectors) |
| **Setting** | A value in an object's Settings box, like a door's **Cost**. Your script adds its own with `---@setting`. [Prefabs](prefabs.md#settings) |
| **Shipped map** | One of the game's own maps: Kino der Toten, Call of the Dead, Ascension, the Tutorial. |
| **Spawn** | Where players start (**Player spawn**) or zombies come from (**Zombie spawn**). |
| **Standard library** | The Lua functions every script gets as `boz`: `boz.get`, `boz.player()`, the classes. [Scripting reference](scripting.md) |
| **Volume** | An invisible box. Some notice things (Trigger, Hit, Use), some mark out the map (Zone, Sector, Portal), some are points for scripts (Lure point, Marker). [How a map works](how-a-map-works.md) |
| **Walkable area** | Where players and zombies can walk. **Show → Walkable** draws it blue. [Walkable areas](editor.md#walkable-areas) |
| **Window** | The game prefab with a barricade (the boards) and a zombie spawn outside it. [Barricade](game-prefabs.md#barricade) |
| **Zombie jump** | A one-way shortcut only zombies take, from a From marker to a To marker. [Game prefabs](game-prefabs.md#zombie-jump) |
| **Zone** | An area of the map. Zombies only come from spawns in open zones; buying a door opens the zones behind it. [Zones](how-a-map-works.md#zones) |
