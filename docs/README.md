# Introduction

The BOZ Redux SDK is the toolkit for modding *Call of Duty: Black Ops Zombies* (Android 1.0.11) on
PC with the [BOZ Redux client](https://github.com/ZappaVinny/boz-redux). Build your own Zombies
maps, make your own weapons, and change how the game plays, all with free tools. You don't need
any reverse engineering, but if you want to dig deeper, [How the game works](how-the-game-works.md)
shows you the game's insides.

No game files come with the SDK. You need your own copy of the game, installed with the client.

## What you can do

**Build maps.** Start from an empty floor, or remix Kino der Toten, Ascension or Call of the Dead.
The editor is Blender set up for Zombies: it draws your map the way the game does, and **Build &
Run** puts you in it in one click.

**Use everything in the game.** Every model, texture, machine, door and trap from every map is in
the asset browser, ready to drag in. Perk machines, the mystery box, Pack-a-Punch, wall buys, traps
and windows work as soon as you place them.

**Build big maps.** Doors open new zones and wake their spawns, the game draws only the rooms the
player can see, and teleporters carry players through the wormhole.

**Bring your own models and textures.** Import FBX, glTF and OBJ. The editor makes a game version
with the right number of triangles, and shows you how it will look.

**Make weapons.** Copy any gun, change its damage, fire rate and ammo, or give it your own model.
Edit its animations on top of the original, add new ones, and play them from scripts. Any gun can
fire a projectile, and a charged shot is a few lines of Lua.

**Change the sound.** Replace any of the game's sounds with your own, give each weapon its own
sounds, and play music and voice lines from scripts.

**Add effects.** Make your own particle effects and watch them play in the editor, or use the
game's: black holes, explosions, lightning. Make your own projectiles too: they can explode, lure
zombies, open a black hole, or do whatever their script says.

**Set the rules.** Shape every round: how many zombies, their health and speed, and how the game
scales as rounds climb. Set dog rounds, points, power-ups and the box, and give each difficulty and
player count its own round set.

**Script anything.** Group objects into prefabs and give them a Lua script: buttons, traps,
teleporters, easter eggs. Extend the game's own objects to change what they do, with settings and
links right in the editor.

**Add your own controls and settings.** Give your mod key binds and pause-menu settings, or show
your own panels on screen.

**Play together.** Every map works in co-op, on PC and Android together, and your scripts work
in co-op too: what one player opens, everyone sees open.

**Share it.** Your map or mod is a `.zip` that players install from the client's launcher, on PC
and Android.

## Where to start

New here? Go through these in order:

1. [Getting started](getting-started.md): install the tools and make a small map with your first
   script.
2. [Blender basics](blender-basics.md): the little Blender a map maker needs.
3. [Your first full map](first-full-map.md): a complete map with doors, zones, windows and the
   box, then share it.
4. [How a map works](how-a-map-works.md): the whole model, on one page.
5. [Prefabs](prefabs.md): make your own objects, with recipes to copy.

Stuck? See [Troubleshooting](troubleshooting.md). A word you don't know? See the
[Glossary](glossary.md).

## The documentation

### Start here

| Page | What it covers |
| --- | --- |
| [Getting started](getting-started.md) | Install, a first small map, a first script, a first script mod |
| [Blender basics](blender-basics.md) | Looking around, selecting, moving, copying and undoing in the editor |
| [Your first full map](first-full-map.md) | Two rooms to a shared mod, step by step |
| [Playing on Android](android.md) | Installing the client's APK, game files, mods and updates on a phone |
| [Glossary](glossary.md) | Every word these pages use |
| [Troubleshooting](troubleshooting.md) | Build messages, script errors, crashes, and where to look |

### Building maps

| Page | What it covers |
| --- | --- |
| [How a map works](how-a-map-works.md) | Models, volumes, prefabs, zones, sectors, walking, links, scripts |
| [The editor](editor.md) | A tour of every tab, box and button, and the game rules |
| [Game prefabs](game-prefabs.md) | Each of the game's objects and editor pieces: placing, settings, scripts |
| [Weapons & assets](weapons-and-assets.md) | Weapons, your own models, animations, effects, sounds |

### Scripting

| Page | What it covers |
| --- | --- |
| [Prefabs](prefabs.md) | Lua in five minutes, your own objects: hooks, volumes, settings, links, recipes |
| [Events](events.md) | Everything your scripts can react to |
| [Scripting reference](scripting.md) | Every function of the standard library |
| [Scripts in co-op](coop-scripting.md) | How scripts run in co-op, what every player sees, your own messages |
| [Script mods](script-mods.md) | Mods with no map, function hooks, packaging, the client's Lua API |
| [Testing your mod](testing.md) | Tests that play your map by themselves, on every build |

### Reference (advanced)

| Page | What it covers |
| --- | --- |
| [SDK reference](sdk-reference.md) | The `bozkit` command line, project files, the SDK app, compatibility |
| [Console reference](console-reference.md) | Every console variable and command |
| [Low-level events](game-events.md) | Every `SUBJECT_*` event the game sends |
| [Map internals](map-internals.md) | Game prefab fields, navmeshes, editing shipped files |
| [How the game works](how-the-game-works.md) | The game's systems and data formats |
| [Contributing](contributing.md) | Working on the SDK and reverse engineering |
