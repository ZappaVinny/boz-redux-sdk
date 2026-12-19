# Getting started

This page takes you from nothing to a playable map with your own scripted object. Install the
tools, build a small room, play it, then make something in it react to you.

## Installation

You need three things: the BOZ Redux client with the game installed, the SDK, and (for maps)
the editor's Blender.

### 1. The client and the game

The client is the program that runs the game on PC. It also loads mods.

1. Download the client for your system from the
   [BOZ Redux releases](https://github.com/ZappaVinny/boz-redux/releases) and unpack it anywhere.
2. Start `boz-redux` (Linux) or `boz-redux.exe` (Windows).
3. In the launcher's **Game files** tab, choose your own copy of the Android game (APK, version
   1.0.11) and click **Install**. Then click **Download** to fetch the game's data packs, or
   import them from a folder.
   Only version 1.0.11 works: with any other version the launcher says so and PLAY stays off.
4. Click **PLAY** once to check that the game runs.

The launcher's **Settings** tab has the rest: your name, the display and the **Field of view**
(the game's own number; most maps use 50), mouse and keys, and **Online**. Play Online needs a
server running [cod-boz-online](https://github.com/Producdevity/cod-boz-online): add it by name
or address under **Online**. The launcher checks that it's a BOZ server first.

Playing on a phone? See [Playing on Android](android.md).

The folder you unpacked is your **client folder**. It holds `mods/` (installed mods),
`saves/`, `client.ini` (settings) and `boz-log.txt` (the log you will read when something goes
wrong). The SDK asks for this folder the first time it starts.

### 2. The SDK

Download the SDK from the
[SDK releases](https://github.com/ZappaVinny/boz-redux-sdk/releases/latest). It needs the client
v0.4.0 or newer.

**Windows:** download `BOZ-Redux-SDK-<version>-windows.zip`, unzip it anywhere and run
`boz-sdk.exe`. Nothing else is needed.

**Linux:** download `BOZ-Redux-SDK-<version>.zip` and unzip it. On Linux the SDK needs Python 3.11
or newer. In the unzipped folder, run:

```bash
python3 -m pip install -e '.[desktop]'
boz-sdk
```

`boz-sdk` starts [the SDK app](#the-sdk-app): your projects, the asset library and the editor. You
can also run the app from that folder without installing the command, with `./boz-sdk`.
`boz-sdk --add-to-menu` adds it, with its icon, to your desktop's application menu.

`bozkit` is the [command line](sdk-reference.md#bozkit-command-line): build, install and package
projects, and read or edit game files. The install above adds it on Linux; leave out `[desktop]` if
you only want the command line. On Windows, `boz-sdk.exe` doesn't need it. To use it there, install
Python 3.11 or newer and run `python -m pip install -e .` in the unzipped folder.

From then on, the SDK app updates itself: when a new SDK is out, it offers **Update now**
([Updates](sdk-reference.md#updates)).

To work on the SDK itself, see [Working from Git](contributing.md#working-from-git).

### 3. The map editor (maps only)

The map editor is Blender 5.2 LTS with the SDK's editor add-on. Install Blender 5.2 LTS from
[blender.org](https://www.blender.org/download/lts/), or put it in the SDK's `blender/` folder.
The SDK app finds it there or on your `PATH`; **Settings** in the app can point at another
Blender. The app prepares the editor itself the first time you open a map.

#### The navmesh helper

When you change a map's walls or floors, the SDK rebuilds where players and zombies can walk
with a small native helper, `boz-navmesh`. The SDK releases include it for Windows and Linux, so
there is nothing to set up. From a Git checkout you build it yourself
([Working from Git](contributing.md#working-from-git)).

Without it everything still works, but edits that change collision keep the old walkable area
(the editor tells you so when you save). See [Navigation meshes](map-internals.md#navigation-meshes).

### Check that it works

1. Start the SDK (`boz-sdk.exe` on Windows, `boz-sdk` on Linux), and choose your client folder
   when it asks.
2. The **Client** page should say the game data is installed.
3. The **Library** page builds the asset library from your game files the first time (about
   half a minute). When it shows previews of the game's models, you are ready.

New to Blender? Read [Blender basics](blender-basics.md) before your first map: it's short, and
it's all the Blender you need.

## Your first map

You need the tools above, and the asset library built once (the **Library** page in the SDK app).

### 1. Make a new map

In the SDK app, click **New project**, choose **Map**, pick **New map** and name it `my_arena`. The
name becomes the level's name, so it can't be one of the game's own maps.

The other choices there start from a whole shipped map (Kino der Toten, Call of the Dead,
Ascension or the Tutorial) to change and add to, called a **remix**, or from a level in a map pack
(**Import a map pack**: a `.dz`, `.apk` or `.zip` file).

Click **Open in Editor**. The editor opens on the **World** tab. You start with a floor and four
player spawns, and players start with the Colt. On the left is the asset browser.

### 2. Add a wall, a perk and some zombies

1. Click **Shapes** in the World header and add a **Wall**. Move it to the edge of the floor with
   G. Shapes are ready to use: a wall blocks walking and stops bullets.
2. In the asset browser, open **Game prefabs → Machines** and drag **Juggernog** onto the floor.
3. From the same group, drag in the **Power switch**. Perk machines wait for the power.
4. From **Level markers → Spawns**, drag a **Zombie spawn** onto the floor and set its **Type** to
   **Ground**.

Select the perk machine. Its **Settings** box in the **Game** panel shows its **Cost**. Set it to
1000.

Move objects with **G**, turn them with **R** ([Blender basics](blender-basics.md)).

### 3. Build & Run

Click **Build & Run** at the right of the top bar. The editor saves the map, builds it into a mod,
and starts the game straight into your map. Turn on the power, buy the perk, and shoot some
zombies.

If something stops the build, the **Problems** panel in the sidebar lists it, with a button that
selects the object at fault.

### 4. Your first script

Now make something of your own: a skull that pays out when you shoot it.

1. Drag a small model from **Models** onto the floor.
2. From **Volumes**, drag a **Hit** volume over it and scale it to cover the model.
3. Select both and press **Ctrl+G**. They're now a prefab. Name it `Skull`.
4. In the **Script** box of the **Game** panel, click **New**, choose **Basic prefab** and click OK.
   The **Scripts** tab opens.
5. Replace what is there with this:

```lua
local Skull = boz.Prefab:extend("Skull")

function Skull:on_hit(player)
    self:hide()
    player:give_points(500)
    player:message("Skull found")
end

return Skull
```

Click **Build & Run** and shoot the skull. It vanishes, and you get 500 points.

That's the whole idea: **a prefab is parts plus a script, and hooks like `on_hit` say what it does
when things happen.** Everything else builds on this.

### 5. Play it from the client

Your map is now a mod in the client. In the client's launcher, press **PLAY**: your map has a card
there. **SOLO** starts it. **CO-OP** joins a friend's room on the same map, or hosts one
(everyone needs the map's mod). Give it a picture for the card in the editor's
[Level info](editor.md#level-info).

### Where next

- [Your first full map](first-full-map.md): doors, zones, windows, the box and sharing your map,
  step by step.
- [How a map works](how-a-map-works.md): the model behind all of this, in one page.
- [Prefabs](prefabs.md): everything a prefab can do, with recipes to copy.
- [Game prefabs](game-prefabs.md): change perk machines, doors and the rest.

## Your first mod

A script mod changes the game without a map. This one gives you points with a key.

In the SDK app, click **New project**, choose **Script-only mod** and the **Blank** template, and
name it `hello`. Click **Open folder** and replace `scripts/main.lua` with:

```lua
local boz = require("boz")

log("Hello from my first mod")

input.bind("F5", function()
    boz.player():give_points(1000)
end)

boz.on("round_started", function(data)
    boz.player():message("Round " .. data.round)
end)
```

Click **Run in game**, start a match and press F5.

Everything your mod logs goes to `boz-log.txt` in the client folder, and errors show there too,
with the line they happened on:

```text
[lua] hello: Hello from my first mod
```

An error never crashes the game: it's logged once, with the line it happened on, and the rest of
your mod keeps running. [Troubleshooting](troubleshooting.md#script-errors) lists the common
ones.

More in [Script mods](script-mods.md).

## The SDK app

The SDK app (`boz-sdk`) is where your work lives. It keeps your projects, opens maps in the editor,
builds and installs mods into the client, and browses every asset in the game. The full tour is
in the [SDK reference](sdk-reference.md#the-sdk-app).
