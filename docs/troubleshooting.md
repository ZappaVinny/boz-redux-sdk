# Troubleshooting

What to do when something goes wrong: where to look, what the messages mean, and how to fix the
common ones. Find your problem in the headings below.

## Where to look

There are three places that tell you what happened. Look in this order:

1. **The Problems panel** (the editor's sidebar, N → **Problems**). **Warnings** are what looks
   wrong in the map right now; **Last build** is what the build said. Each one has a button that
   selects the object at fault.
2. **The editor's Log area.** It shows the build's output, and the game's log while it runs.
3. **`boz-log.txt`** in the client folder (the folder you unpacked the client into). Everything the
   game and your scripts say ends up here, including errors. Each run starts it fresh.

When you ask for help, send `boz-log.txt` from the run that went wrong, and say what you did just
before.

## The build stops

When the build can't make your map, it stops and the Problems panel lists why, under **Last
build**. Fix each line, then **Build & Run** again.

| It says | What it means | What to do |
| --- | --- | --- |
| `the world needs a player spawn` | There's nowhere for players to start | Drag a **Player spawn** from **Level markers → Spawns** |
| `two player spawns are for player N` | You copied a Player spawn, so two are for the same player | Select one and pick another number with its **Player 1 2 3 4** buttons |
| `the world needs a walkable model to stand on` | Nothing in the map is a floor | Set a floor's **Walking** to **Walk on it** |
| `one zone must be the starting zone` | You have zones, but none is ticked as the start | Select the zone players start in and tick **Starting zone** |
| `'Name': two objects have this name` | Scripts find objects by name, so names must be different | Rename one in the outliner |
| `names use a-z, 0-9 and _` | A name has spaces or other signs | Rename it with letters, digits and `_` only |
| `sectors, zones and portals are for new maps` | A remix keeps the shipped map's own rooms and zones | Take them out; a remix doesn't need them |
| `the starting weapon X is not one of the map's weapons` | The Weapons tab's starting weapon isn't on its list | Add it to the list (**Import from game**), or pick another |
| `its Zone link names X, which is not a zone` | A zombie spawn's **Zone** link points at something else | Link it to a Zone box |
| `effect emitter X: choose its effect` | An Effect emitter has no effect | Press **Choose…** next to its **Effect** |
| `building a map needs the game data` | The SDK can't find the game's files | In the SDK app, check the **Client** page, and build the library on the **Library** page |

## Build warnings

Warnings don't stop the build: the map runs, but the part they name won't work as you meant.

| It says | What to do |
| --- | --- |
| `zone X never opens: no door or debris opens it` | Set a door's **Opens zones** link to it, or its spawns stay asleep ([Zones](how-a-map-works.md#zones)) |
| `X is not on walkable floor` | Move the spawn onto the floor. With **Show → Walkable** on, the floor is blue. |
| `X: zombies cannot walk from it to the players` | Something walls the spawn off. Check the walkable area between it and the players. |
| `the player spawns are on floors that do not connect` | Players start in places they can't walk between. Join the floors, or move a spawn. |
| `X is more than 6 m from the barricade it is linked to` | Move the Window's zombie spawn closer to its boards |
| `trap switch X runs no trap` | Set the switch's **Traps** link ([TrapSwitch and Trap](game-prefabs.md#trapswitch-and-trap)) |
| `mystery boxes and a power switch without a Pack-a-Punch` | Add a Pack-a-Punch, or the game can crash as the level starts |
| `No From above zombie spawn` (Game tab, crawlers) | Add a Zombie spawn with **Type: From above**, or turn **Crawlers after the power** off ([Rounds](editor.md#rounds)) |
| Dropdown and Zombie jump warnings | See [Dropdown](game-prefabs.md#dropdown) and [Zombie jump](game-prefabs.md#zombie-jump) |
| `walkable paint is for new maps` | A remix keeps the shipped map's walkable area, so paint is left out |
| `painted cells have no surface near them` | A model under your paint moved. **Walkable paint → Re-drop paint** or **Clear stale paint**. |

## The game doesn't start

- **Build & Run does nothing:** the game is already running. Close it first.
- **The launcher's PLAY is greyed out:** the game files aren't installed, or they're from another
  version. Only the Android game's version 1.0.11 works ([Installation](getting-started.md#1-the-client-and-the-game)).
- **My map isn't on the PLAY screen:** in the launcher's **MODS** tab, check that your map's mod is
  there and switched on. Build & Run puts it there the first time.

## Script errors

A script error never crashes the game. It's written to the log once, with the file and line:

```text
[lua] my_map: scripts/prefabs/Skull.lua:5: attempt to index a nil value (local 'self')
```

The rest of your scripts keep running, and a handler with an error stays on. Add `log("here")` to
a hook to see whether it runs at all.

| What you see | Why | Fix |
| --- | --- | --- |
| The log says the script must return a class | The last line is missing | End the script with `return Name` |
| `attempt to index a nil value (local 'self')` | A dot where a colon goes | `function Skull:on_hit`, `self:hide()` ([Lua in five minutes](prefabs.md#lua-in-five-minutes)) |
| `attempt to index a nil value (field '_handle')` | You called a game prefab's original with a colon | `boz.Perk.on_use(self, player)`, with a dot ([Handing it back](game-prefabs.md#handing-it-back-to-the-game)) |
| `attempt to call a nil value (method '_piece')` | You left out `self` when handing back | `boz.Perk.on_use(self, player)` |
| A game prefab stopped working after you gave it a script | Your `on_use` replaced the game's, and doesn't hand it back | Add the hand-back line ([Handing it back](game-prefabs.md#handing-it-back-to-the-game)) |
| `on_hit` never runs | No **Hit** volume, it's too small, or a model in front of it takes the shot | Add or resize the volume. Turn on **Volumes** in the viewport to see it. |
| `on_use` never runs | No **Use** volume, the player can't afford its **Cost**, or `usable` refuses | Check all three |
| `hide()` does nothing | No script names the object, so the build baked it into the map | Name it in a script (`boz.get("Name")`) or give it a script |
| A new setting isn't in the Settings box | The box wasn't reloaded | Press **Reload** in the Script box |
| `who:message` errors in `on_enter` | A zombie set the volume off | Check `who.zombie` first, or set **Set off by** to **Players** |
| `boz.get` gives `nil` | The name is wrong | Use the name in the outliner; a part is `"Prefab.Part"` |
| A call does nothing and the log names it | A wrong kind of value, like `give_points("lots")` | Fix the value; the log line says where |

## The game crashes

Scripts can't crash the game, but a few things in a map can. If the game closes or freezes:

1. Open `boz-log.txt`. The last lines say what the game was doing. Lines starting `[arm]` are the
   game's own code going wrong.
2. Think about what you changed since the last build that worked, and take it out to check.
   Things known to crash:
   - mystery boxes and a power switch with no Pack-a-Punch (the Problems panel warns);
   - writing a game value by its game name (`set_field`, `set`) with a wrong value;
   - a function hook (`hook.add`) on the wrong address, in a script mod.
3. If you can't find it, ask for help with `boz-log.txt` and the steps that make it happen.

## Mod warnings in the log

| It says | What it means |
| --- | --- |
| `[mods] X was made for game version Y` | The mod was made for another version of the game and may not work |
| `[mods] X was built for BOZ Redux API N` | The mod was made for another client version. Update the client, or rebuild the mod with the current SDK. |
| `[mods] X: a replaces b` | Two mods change the same file; the one later in the load order (the **MODS** tab) wins |

## Walking and zombies

- **Players walk through a wall:** the wall's **Walking** isn't **Blocks**. Turn on **Show →
  Walkable**: there's blue floor through the wall.
- **Nobody can reach a room:** the floor isn't **Walk on it**, or something blocks the way in. Look
  for a gap in the blue.
- **No zombies come:** the spawns' zones aren't open. A spawn wakes when its zone opens: the
  starting zone at once, the others when a door opens them ([Zones](how-a-map-works.md#zones)).
- **The walkable area didn't change after an edit:** press **Refresh** in the viewport's switches.
- **Edits keep the old walkable area and the editor says so:** the navmesh helper is missing
  ([The navmesh helper](getting-started.md#the-navmesh-helper)).
