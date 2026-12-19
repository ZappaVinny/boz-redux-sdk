# The editor

A tour of the BOZ Redux editor: what each part is for and where to find it. For the ideas behind
it, read [How a map works](how-a-map-works.md). For scripting, go to [Prefabs](prefabs.md).

The editor is Blender 5.2 LTS set up for making Zombies maps. It opens from the SDK app (**Open in
Editor** on a map project) and saves straight into the project. Everything is drawn the way the
game draws it, and **Build & Run** puts your map in the game in one click.

If you know Blender, it will feel familiar: G moves, R rotates, S scales, Tab enters Edit Mode.
One Blender unit is one game centimetre.

## The window

- **Top bar:** the **Project**, **Edit** and **Help** menus, the tabs, and **Build & Run** (with its
  ⚙ settings) on the right.
- **Viewport:** the map, with the game's shading.
- **Asset browser** (World tab, left): the game's objects to drag into the map.
- **Outliner:** every object. An object's name is its name in the game and in scripts.
- **Properties:** the Object tab's **Game** panel shows what the selected object is and its boxes.
- **Sidebar** (N in the viewport): the **BOZ** tab, **Problems**, and **Shipped files**.
- **Log** areas: the build's output and the game's `boz-log.txt`.

### The tabs

| Tab | What you do there | Guide |
| --- | --- | --- |
| **Game** | The map's rules: name, loading screen, rounds, special rounds, points, power-ups, the box | [Game rules](#game-rules) |
| **World** | Build the level | [Building the world](#building-the-world) |
| **Weapons** | Change, copy and import weapons; give them your own models and sounds | [Weapons](weapons-and-assets.md#weapons) |
| **Assets** | Import your own models and make game versions of them | [Your own models](weapons-and-assets.md#your-own-models) |
| **Effects** | Pick the game's effects and projectiles for your scripts | [Effects and projectiles](weapons-and-assets.md#effects-and-projectiles) |
| **Animation** | Change a weapon's animations | [Animations](weapons-and-assets.md#animations) |
| **Scripts** | Edit the map's Lua scripts | [Prefabs](prefabs.md) |
| **Audio** | Replace the game's sounds with your own | [Sounds](weapons-and-assets.md#sounds) |

**Characters** and **UI / HUD** are planned, and show what's coming.

### Menus

- **Project:** Save, Build & Run and its settings, **Import model…** (FBX, glTF and OBJ, scaled
  from metres), **Add game shape**, the **Prefab library**, **Check for problems**, **Open project
  folder**, and back to the SDK app.
- **Edit:** undo, redo, undo history, Blender's preferences.
- **Help:** these guides.

## Build & Run

**Project → Save** (Ctrl+S) saves the scene and the project's `source/` folder, which is what the
build reads.

**Build & Run** saves, builds the map into a mod, installs it into your client (last in the load
order, so its files win), and starts the game straight into your map. It won't start while the
game is already running.

The ⚙ next to it sets how the test starts: **Unlimited health**, **Unlimited points** and
**Starting points**. They only apply to the game Build & Run starts. The same dialog sets the map's
**base level**: the shipped level its rounds, zombie types, sounds and cameras come from. The
Developer mod is always on in a test, so its console (`` ` `` or F1) is at hand.

### Playing your map later

After the first Build & Run your map is a mod in the client. Press **PLAY** in the client's
launcher and it's in the list. **SOLO** starts it, and **CO-OP** joins or hosts a room for that
map. Players who install your packaged mod get the same choice.

## Problems

The **Problems** panel in the sidebar has two parts:

- **Warnings:** what looks wrong in the map right now, such as a zone no door opens, each with a
  button that selects the object.
- **Last build:** what the build said.

**Project → Check for problems** runs the checks by hand.

## Building the world

The **World** tab is where you build the level.

### The asset browser

| Group | What's in it |
| --- | --- |
| **Game prefabs** | Machines (perks, Pack-a-Punch, mystery box, power switch), Buying (wall buys), Doors (including **Debris**), Barricades (including **Window**), Defence (traps, trap switch), Teleporting (**Teleporter**, **Wormhole**) |
| **Level markers** | Spawns, [Dropdowns](game-prefabs.md#dropdown), [Zombie jumps](game-prefabs.md#zombie-jump), Jump points (Call of the Dead's lighthouse jump), [Sound](game-prefabs.md#sound-emitter), [Effects](game-prefabs.md#effect-emitter) |
| **Volumes** | Trigger, Hit, Use, [Lure point](#lure-points), [Marker](#markers), and the map's [Zone](how-a-map-works.md#zones), [Sector](how-a-map-works.md#sectors) and Portal |
| **Models**, **Textures** | Everything from every map |
| **My prefabs**, **My assets** | Your own |

The editor builds the library from the SDK's asset library the first time (about 30 seconds) and
again after that changes.

### Building with shapes

Add → **Game shapes** (also the World header's **Shapes** button) adds blocks, walls, floors, ramps,
stairs and pillars at game size, with a tiling texture and the right settings. Blender's own Add →
Mesh shapes are 2 cm big here, since one unit is a centimetre, and the Problems panel flags
anything that small.

For detailed models (a statue, a gun) use the Assets tab, which makes a game version with the right
number of triangles ([Your own models](weapons-and-assets.md#your-own-models)).

### The In the game box

Every model and prefab has this box. The ideas are in
[What an object does in the game](how-a-map-works.md#what-an-object-does-in-the-game).

| Control | What it does |
| --- | --- |
| **Visible** | The master switch. Off: it starts hidden, and stops and blocks nothing. |
| **Walking** (models) | **Walk on it**, **Blocks** or **Walk through** |
| **Blocks walking** (game prefabs) | On: nobody can walk through it |
| **Stops bullets** | Shots hit it, or pass through |
| **Shape** | **Box** uses the model's bounds, **Mesh** its triangles |

Barricades don't stop bullets by default, and a trap always does (that's its kill volume).

A line under the switches says whether scripts can change the object during play: always when it
has a script, and whenever a script names it ([How a map works](how-a-map-works.md#what-an-object-does-in-the-game)).

### The Settings box

Every setting of the object: the game's own (cost, Needs power, ...) and your script's. See each
class on [Game prefabs](game-prefabs.md).

### The Script box

**New** asks for a name and a template (**Empty**, **Basic prefab** or **Object**), makes
`scripts/prefabs/<Name>.lua` and opens it in the **Scripts** tab. See
[Choosing a template](prefabs.md#choosing-a-template). **Pick…** uses a script you already have. The other buttons open it, **Reload** its settings and links, and remove
it. See [Prefabs](prefabs.md).

### The Links box

Links point objects at each other. Each link shows who it points to, with:

- **+** to search for an object;
- the select arrow, **Link selected**, to link what you have selected;
- **×** to remove one;
- **↺** to go back to the default.

Doors, Debris and Dropdowns have **Opens zones** ([Zones](how-a-map-works.md#zones)). A Zombie
spawn has **Zone**: the zone it wakes with, when that isn't the zone box it stands in. A Teleporter
has **Destination** and **Stop over at**. Your script's `---@link` lines show here too. See
[Links](prefabs.md#links).

### Prefabs

**Make prefab** (Ctrl+G) groups the selected models, volumes and prefabs. **Ungroup** (Ctrl+Alt+G)
takes it apart. **Save as new prefab** stores it under **My prefabs**. Walkthrough:
[Make one in the editor](prefabs.md#make-one-in-the-editor).

### Game prefabs

- **Wall buy:** **Choose…** picks one of the project's weapons. The editor shows the weapon and its
  chalk drawing: the weapon's own, one drawn from its model, your image, or none.
- **Edit its model** gives a game prefab an editable copy of its mesh. It keeps its behaviour and
  the game draws your mesh. **Use the game's model** goes back.
- **Player spawn:** the **Player 1 2 3 4** buttons pick which player starts there. Picking a
  number another marker has swaps the two.
- **Zombie spawn:** **Type** picks how they arrive.
- **Window:** a barricade and a spawn, ready for you to link.
- **Mystery box:** where a box can be. Which weapons it gives is set once for every box, in the
  Game tab ([Mystery box](#mystery-box)).
- **Teleporter:** a Use volume that sends players to its **Destination**, by way of its **Stop over
  at**. Add any model as its pad. It can play a sound where a player sets off and where they
  arrive. See [Teleporter](game-prefabs.md#teleporter).
- **Dropdown:** a one-way drop to a lower floor. Players who walk off the floor under its
  **Ledge** box fly down onto its **Landing** box. See [Dropdown](game-prefabs.md#dropdown).
- **Zombie jump:** a one-way jump (or climb) for zombies, from its **From** marker to its **To**
  marker. See [Zombie jump](game-prefabs.md#zombie-jump).
- **Sound emitter:** plays a sound at its spot. See [Sound emitter](game-prefabs.md#sound-emitter).
- **Effect emitter:** plays one of the game's effects (fire, smoke, sparks) at its spot all match.
  **Choose…** picks it from your Effects tab. See [Effect emitter](game-prefabs.md#effect-emitter).
- **Wormhole:** the game's wormhole as your own prefab: its tunnel models and effects, and a
  **Spot** for each player. Place it out of sight and use it as a Teleporter's stop-over. Every
  part can be moved, swapped or deleted. See [Wormhole](game-prefabs.md#wormhole).

### Textures

Properties → Material shows every texture slot with a preview:

- **Replace…** loads an image file.
- **From game…** uses any of the game's textures, with game shading.
- **✕** goes back to the default grid texture.

Game models need **Make editable** before their textures can change. Dropping a texture from the
asset browser onto an object gives it the same game-shaded material.

### Sky

A sky shows on any face you give it, in the game and in the viewport. Use it on a box round the
whole map to have a sky all round, or on a window or a hole in a ceiling to see the sky through
it. The sky stays far away, however close the face is, so it doesn't move as you walk.

The **Sky** panel is in the sidebar's BOZ tab:

- **Add a sky from a picture…** takes one skybox picture, as skybox packs ship them: a cross
  (4 x 3 or 3 x 4), a strip of six faces, a 3 x 2 grid or a 2:1 panorama. The editor tells the
  layout from the picture's shape and cuts out the six faces. Choose **Layout** in the file
  window if it guesses wrong.
- **Add a sky from six pictures…** takes six face pictures at once. Their names say which face
  each is: `right`, `left`, `up`, `down`, `front` and `back` (or `px`, `nx`, `py`, `ny`, `pz`,
  `nz`).
- **Add Kino's sky** uses the clouds Kino der Toten shows through its windows.

Each sky shows its six faces. If one looks wrong:

- **Cut again…** cuts the picture again with another layout.
- **Swap…** swaps two faces.
- **Turn…** turns a face a quarter (an up or down face that doesn't line up).

To put a sky in the map:

- **Sky box** makes a box round the whole map that shows the sky, with nothing colliding with it.
  Press it again when the map has grown, or to switch the box to another sky.
- **On selection** gives the selected models the sky. In Edit Mode it gives it to the selected
  faces only, for a window in a wall.

Faces are square, and a power of two from 64 to 1024 pixels (the editor resizes them). Front is the
way a player faces at a rotation of zero. Every sky you add goes into the build, so a script can
switch to it ([boz.sky](scripting.md#bozsky)).

The first build after you add or change a sky takes about half a minute longer: the build packs
the pictures the way the game needs them. Later builds reuse that work.

### Seeing what the game sees

The viewport's switches are at the left of the tool settings bar (also in the sidebar's BOZ
tab). They switch overlays:

- **Markers**;
- **Volumes**: your Trigger, Use, Hit, Sector and Portal volumes, Lure points and Markers. Its
  arrow has a tick box for each kind, and **Shipped level** adds the shipped level's own trigger
  and collision shapes;
- **Links** between objects. Its arrow picks which kinds it draws: **Power**, **Traps**, **Opens
  with**, **Window spawns**, **Zones**, **Teleporting**, **Zombie jumps**, **Dropdowns** and
  **Script links**. Zone boxes show with **Zones**, so untick it to hide them while you work on
  something else;
- **Walkable** and **Collision**, which build the map and show where people can walk (blue, orange
  where a door blocks it) and what bullets hit. **Refresh** builds them again after edits.

### Walkable areas

Players and zombies walk on the walkable area, so it's what to check when someone walks through a
wall or can't reach a room. Turn on **Show → Walkable**:

- **No blue where you want people:** the floor isn't **Walk on it**.
- **Blue through a wall:** the wall isn't **Blocks**.
- **Nothing changed after an edit:** press **Refresh**.

#### Painting the walkable area

When a model's **Walking** setting isn't enough (lumpy rocks, a ramp made of steps, a ledge the
build leaves out), paint over the result. Pick **Walkable paint** in the toolbar, or open it in the
sidebar's BOZ tab. It works on new maps only; maps that remix a shipped level keep their navmesh.

- Drag to paint, hold **Ctrl** and drag to erase, **Esc** or right click cancels a stroke.
- **[** and **]** change the size. **Ctrl+Z** undoes a whole stroke.

| Brush | What it does |
| --- | --- |
| **Walkable** | Floor here, even on a steep slope, a ledge, close to a wall or on a **Blocks** model. It can't open a wall or a gap under 1.5 m of headroom. |
| **Blocked** | Never floor here. |
| **Smooth floor** | An invisible floor at the painted height that covers the lumps under it, up to **Bumps up to** (0.6 m); anything taller still blocks. **Smoothing** evens it out, **Flat** keeps the height the stroke started at. It can bridge holes. Bullets and grenades still hit the real models. |
| **Ramp** | Drag from one end to the other: a straight walkable slope between the two heights. |
| **Named area** | Keeps the floor and gives it a name from **Named areas**, which starts open or closed. Scripts open and close it with [`boz.walkable`](scripting.md#bozwalkable). |
| **Erase** | Removes paint; the build's own result comes back. |

With **Show → Walkable** on, the tiles under the brush rebuild as you paint: blue is floor, orange
is a door or a named area, and **pink** is floor the player spawns can't reach. **Problems** lists
player and zombie spawns that are off the floor or cut off, and paint whose model moved away:
**Re-drop paint** moves it onto the surface below, **Clear stale paint** removes it. After moving
models the panel says **Models changed: Refresh to update**.

A painted patch smaller than about 80 cm square on its own is dropped, so paint generously. The
paint is saved in the project's `source/walkable.json`. Its exact limits are in
[Map internals](map-internals.md#navigation-meshes).

It needs the navmesh helper ([Installation](getting-started.md#the-navmesh-helper)). How it works
inside is in [Map internals](map-internals.md#navigation-meshes).

### Lure points

A **Lure point** is a volume zombies walk to while a script runs it, the way a monkey bomb pulls
them. Its settings are what `start()` does when the script gives no options:

| Setting | What it does |
| --- | --- |
| **Zombies** | How many it pulls, the nearest first (0: all). |
| **Reach (cm)** | Only zombies this close come (0: any distance). |
| **When they get there** | **Gather and wait**, or **Attack it** (scripts hear `hit` each time). |
| **Seconds** | How long it pulls once started (0: until a script stops it). |
| **Switched on** | Off: `start()` does nothing until a script switches it on. |

```lua
boz.get("Bait"):start()
```

Only walking zombies come (not hellhounds, monkeys or George), and they stop about 4.5 m away.
See the [lure recipe](prefabs.md#a-lure) and [Lure events](events.md#object-events).

### Markers

A **Marker** is an empty point for scripts. Nothing shows or happens at it in the game; scripts
read where it is and which way it faces (its arrows), to put something or someone there:

```lua
local spot = boz.get("Spot")
spot:position()                  -- {x, y, z}
boz.player():teleport(spot)      -- stands there, facing its way
```

### Remixing a shipped map

Maps made from **Kino der Toten**, **Call of the Dead**, **Ascension** or the **Tutorial** start as
the whole original map. Its objects are game prefabs you can move, rotate, scale, delete (X), copy
(Shift+D), change the settings of, or start hidden. Only what you changed is written into the map,
and **Put back as the level has it** undoes the changes to an object. The rooms stay as they are.

## Game rules

The **Game** tab sets a map's rules, in the order a player meets them: **Level**, **Rounds**,
**Special rounds**, **Zombies**, **Points**, **Power-ups** and **Mystery box**.

Every value starts as the base map's own, shown greyed. Change one and it's highlighted, with its
own reset button next to it to go back to the base map's. Only what you change is saved
(`source/game.json`). Problems, such as a speed mix that doesn't add up, show under the section
and in the Problems panel as you type.

### Level info

- **Name:** the map's name in the launcher and the mod list.
- **Loading screen:** a picture (PNG or JPG) shown while the map loads. It fills the screen at 4:3
  (1024 x 768); the "Loading" text and the tips are drawn over it. Pure magenta (255, 0, 255) shows
  as black.
- **Map picture:** the picture on your map's card on the launcher's **PLAY** screen. Choose a
  file, or **Capture the 3D view** to take one from the editor. Without one, the card shows the
  map's name.
- **Starting weapon:** set in the Weapons tab (shown here).
- **Power on at the start:** the power is on as soon as the map starts.
- **Special behaviour:** some of the game's code only runs on a certain map. Pick Kino, Ascension
  or Call of the Dead and your map gets some of that map's start-up behaviour: Kino's teleport
  start, Ascension's round effects, Call of the Dead's snow camera and start sound. A few things
  stay with the real maps only (Call of the Dead's zombies and Pack-a-Punch, Ascension's attack
  distances).

### Rounds

The game has six **modes**: single player on easy, normal and hard, and co-op with 2, 3 or 4
players. The **Modes** table says which rounds each one plays:

| Column | What it does |
| --- | --- |
| **Rounds** | The base map's own rounds, or one of your round sets. |
| **Zombies x** | How many zombies, times this. |
| **Health x** | Their health, times this. |

So to make co-op harder, make a round set and pick it for the co-op rows, or just raise their
**Zombies x**.

A **round set** is a list of rounds. **New** makes one, as a copy of a mode's rounds (that mode then
plays it) or of another set. The base map's own rounds can be looked at but not changed: make a
round set to change them. **Played in** shows which modes use the set you're looking at.

Each row of the table is a round:

| Column | What it does |
| --- | --- |
| Zombies | how many zombies the round has |
| Health | each zombie's health (an easy game halves it) |
| At once | the most zombies alive at the same time |
| Spawn every s | seconds between spawns |
| Break after s | seconds from the round's end to the next round |
| Start delay s | seconds from the round's start to its first spawn |

Under the table, the selected round's **Speed mix** (walkers, fast walkers, runners, sprinters)
always adds up to 100%. **Advanced** holds powered zombies (extra zombies once the power is on,
like Kino's crawlers), the zombie type and the fog.

**Crawlers after the power**, at the top of Rounds, turns those powered zombies on or off for the
whole map. Crawlers only arrive at Zombie spawns with the **Type** **From above**: without one, a
round with crawlers never ends, and the tab warns you. So it starts on when your map has a From
above spawn (or is a remix), and off when it doesn't. Tick it yourself to choose.

The last row is always **After that**: it plays again and again for every round past the list,
growing each time by **Growth each round** (zombies, at once, spawn time). Its **Health** follows
**The game's formula** (10 x round x round - 150; round 20 has 3850), times the mode's Health x, or
**Grows x per round** from the row's own health. **Add a round** and **Remove the round** change the
list; **After that** always stays last.

### Special rounds

Dog rounds (and Ascension's space monkeys) come between normal rounds. They belong to a round set,
and every mode that plays the set gets them. The game runs them in order: one plays its number of
times, then the next takes over. A special round comes after at least and at most a number of
normal rounds, with a chance each round in between, and its zombie count depends on the number of
players. **Add a special round** makes a dog round to start from; **Monkey round** is Ascension's
(it needs that map's perk machines and lander).

### Zombies

**Base zombie health**, **Zombies alive at most** (the limit for every round), and the zombie
**Looks**: a level has a few looks (a skeleton and body models), and zombies spawn with one of the
ticked ones, picked at random.

### Points

**Points at start**, **Points lost when down** (share of points), **Self revive** cost and
**Grenades per round**. **Points per action** sets the points for a hit, each kind of kill
(headshot, body, limb, knife, grenade), a barricade board, Carpenter and the Nuke, and the
barricade limit (at most this times the round number per round).

### Power-ups

**Which one drops:** a slider for each power-up, with the share of all drops it gets next to it
(0: never). **When they drop:** points and kills between drops, the drop chance per kill once a
drop is due, and drops per round. **For how long:** double points, insta-kill, fire sale and the
death machine.

### Mystery box

Its cost, the fire sale cost, and how many weapons it shows at least and at most when it spins. A
box given its own cost in the World tab keeps it.

**Weapons (every box)** is the list every box rolls from. **Edit…** picks them from the Weapons
tab's list. Until you pick, every box rolls every weapon on that list except the starting weapon.
Taking a weapon off the Weapons tab's list takes it out of the box too.

A map with boxes and a power switch also needs a Pack-a-Punch, or the game can crash as the level
starts. The Problems panel warns you.

### Hook scripts

Hooks are in the **Scripts** tab's sidebar (**BOZ > Hooks**): every event a script can follow,
with **Create** and **Open**. See [How to catch one](events.md#how-to-catch-one).
