# Your first full map

This page builds a small but complete Zombies map, step by step: two rooms, a door between them,
zombies that climb in through a window, a wall buy, the power, a perk, the mystery box,
Pack-a-Punch and one script. At the end you share it as a mod others can install.

![The finished map from above: the Start zone with the player spawns, a ground spawn, Juggernog and the wall buy; the door; the Back zone with the mystery box, the power and Pack-a-Punch; and the window with its zombie spawn outside](images/first-full-map-plan.png)

Before you start, do [Getting started](getting-started.md) (it installs everything and makes a
first small map), and if Blender is new to you, read [Blender basics](blender-basics.md). Each step
here says what to do, then why, so you can change it for your own maps later.

## 1. Make the map

1. In the SDK app, click **New project**, choose **Map**, pick **New map**, and name it
   `first_map`.
2. Click **Open in Editor**.

You start with a floor 6 m square, four player spawns, and the Colt. This floor is the first room,
where players start.

## 2. Build two rooms

1. Click **Shapes** in the World header and add a **Floor**. Move it (**G**, holding **Ctrl** to
   snap) so it sits edge to edge with the first floor. Add more floors the same way until the
   second room is about as big as the first.
2. Add a **Floor** outside one wall of the second room, where zombies will wait to climb in.
3. Add **Wall**s (**Shapes → Wall**) around both rooms. Copy walls with **Shift+D**.
4. Leave two gaps: one in the wall between the rooms, for the door, and one in the outside wall of
   the second room, next to the extra floor, for the window.

Shapes are ready to use: floors are walked on, walls block walking and stop bullets. To check, turn
on **Show → Walkable** in the viewport: the floor turns blue where players and zombies can walk,
and the walls cut it. Press **Refresh** after changes.

## 3. Mark the zones

Zombies only come from spawns in an **open zone**. The first room is open from the start; the
second opens when a player buys the door. ([Zones](how-a-map-works.md#zones) explains why.)

1. From **Volumes** in the asset browser, drag a **Zone** into the first room.
2. In its **Settings** box, tick **Starting zone**. Rename it `Start` (**F2**).
3. Drag a second **Zone** into the second room and rename it `Back`.

A zone doesn't have to fill its room: in step 5 you link each zombie spawn to its zone.

## 4. Add the door

1. In the asset browser, open **Game prefabs → Doors** and drag a door into the gap between the
   rooms.
2. In its **Settings** box, set **Cost** to 750.
3. In its **Links** box, find **Opens zones**, press **+** and choose `Back`.

Now buying the door opens the second room, and its zombie spawns wake up.

## 5. Add zombie spawns

**A spawn in the first room:** from **Level markers → Spawns**, drag a **Zombie spawn** into a
corner of the first room and set its **Type** to **Ground**. In its **Links** box, set **Zone** to
`Start`. Zombies burst out of the floor there.

**A window in the second room:**

1. From **Game prefabs → Barricades**, drag a **Window** into the gap in the outside wall. Turn it
   (**R Z 90**) until its **Spawn** part stands outside, on the extra floor. The black arrow shows
   the way zombies climb in.
2. Select the window's **Barricade** part (click it in the outliner). In its **Links** box, set
   **Window spawns** to the window's **Spawn**.
3. Select the **Spawn** part. In its **Links** box, set **Zone** to `Back`, so it wakes when the
   door opens.

Zombies now wait outside the window until the door is bought, then tear down the boards and climb
in. Players can rebuild the boards for points.

## 6. Add a weapon to buy

The mystery box and wall buys offer the weapons on the map's list. A new map's list has only the
Colt.

1. Open the **Weapons** tab. Press **Import from game** and pick a gun, such as the MP40.
2. Back in the **World** tab, from **Game prefabs → Buying**, drag a **Wall buy** onto a wall of
   the first room.
3. In its **Settings** box, press **Choose…** next to **Weapon** and pick the gun you imported.

## 7. The power, a perk, the box and Pack-a-Punch

1. From **Game prefabs → Machines**, drag the **Power switch** into the second room.
2. From the same group, drag **Juggernog** into the first room. Its **Needs power** is ticked, so
   it works once the power is on.
3. Drag a **Mystery box** into the second room. It gives the weapons on the map's list (you can
   choose them in the Game tab → **Mystery box**).
4. Drag a **Pack-a-Punch** into the second room. It needs a mystery box in the map, and a map with
   a box and a power switch needs a Pack-a-Punch, so always place the three together.

## 8. One script

Make the power switch announce itself.

1. Select the **Power switch**. In its **Script** box, click **New**.
2. The template is **Object**, extending `PowerSwitch`. Name it `Generator` and click OK.
3. In the **Scripts** tab, replace what's there with:

```lua
local Generator = boz.PowerSwitch:extend("Generator")

function Generator:on_on(player)
    boz.hud.message("The power is on. Pack-a-Punch is awake.", 4)
end

return Generator
```

`on_on` runs when the power comes on. It only adds to what the switch does, so there's nothing to
hand back. ([Game prefabs](game-prefabs.md#powerswitch) lists what else you can change.)

## 9. Check and play

1. Open the **Problems** panel (**N** → **Problems**) and press **Project → Check for problems**.
   Fix anything it lists; each line has a button that selects the object.
2. Click **Build & Run**.
3. In the game: kill the zombies from the ground, buy the wall gun, open the door, turn on the
   power, buy Juggernog, spin the box and Pack-a-Punch what you get.

Something wrong? [Troubleshooting](troubleshooting.md) has the common problems.

## 10. Name it and give it a picture

Open the **Game** tab. Under **Level**:

- **Name** is the map's name in the launcher.
- **Map picture** is the picture on its card on the launcher's **PLAY** screen. **Capture the 3D
  view** takes one from the editor.

Build & Run once more to put them into the mod.

## 11. Share it

Your map is a mod in the client, in a folder named after the project, `first_map`, inside the
client folder's `mods/`. To share it:

1. Build & Run once, so the mod in `mods/first_map` is up to date.
2. Make a `.zip` of that `first_map` folder (right-click it → **Compress** or **Send to →
   Compressed (zipped) folder**).
3. Send the `.zip`. Players install it in the launcher's **MODS** tab with **Install a mod
   (.zip)...**, or by dragging it onto the launcher, on PC and Android. Your map then has a card
   on their **PLAY** screen.

With the command line, `bozkit package` makes the same `.zip` from the project
([Share a mod](script-mods.md#share-a-mod)).

## Where next

- [Sectors](how-a-map-works.md#sectors) make a big map fast: the game draws only the rooms the
  player can see into.
- [Game prefabs](game-prefabs.md): traps, teleporters, dropdowns and the rest.
- [Prefabs](prefabs.md): make objects of your own with scripts.
- [The Game tab](editor.md#game-rules): rounds, points, power-ups.
