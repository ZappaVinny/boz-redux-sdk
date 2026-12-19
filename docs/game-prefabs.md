# Game prefabs

Game prefabs are the game's own objects: perk machines, doors, the mystery box and the rest. Drag
one in and it works with no script. Each is a class you can extend, so you can change what it
does and keep the parts you like.

## How extending works

Select a game prefab and click **New** in its **Script** box. The popup starts on **Object**, with
the right class in **Extends**, and the script has that class's hooks ready.

Here a door stays shut until an easter egg is done:

```lua
local SealedDoor = boz.Door:extend("SealedDoor")

function SealedDoor:on_use(player)
    if not boz.saved.egg_done then
        player:message("It won't move")
        return
    end
    boz.Door.on_use(self, player)     -- pay and open as normal
end

return SealedDoor
```

Three rules cover every class on this page:

1. **Your `on_use` replaces the game's.** When a player uses the object, your function runs *instead*
   of the purchase.
2. **To keep the game's behaviour, hand the use back to it.** That's the line
   `boz.Door.on_use(self, player)`. Without it nothing is paid and nothing opens.
3. **Only an object's script can stop it.** A map script's `:on()` can watch, never stop.

### Handing it back to the game

This pattern is how every game prefab works, so it's worth reading once, slowly:

```lua
function LuckyBox:on_use(player)
    boz.MysteryBox.on_use(self, player)
end
```

- **`function LuckyBox:on_use(player)`** is your version. The game gives you `player`.
- **`boz.MysteryBox.on_use`** is the original, on the class you extended. Your version replaced it
  for this object, but the original is still there on `boz.MysteryBox`.
- **`(self, player)`** is the data, passed back by hand. The original doesn't see what your function
  was given, so you pass it on: first `self`, the object it should act on, then everything your
  function received.
- **The dot matters.** You've used a colon everywhere else, but `boz.MysteryBox:on_use(player)` would
  pass the *class* as `self`, not your box. Calling a parent is the one place you write the dot and
  pass `self` yourself.

Everything you want to change goes around that line:

```lua
local LuckyBox = boz.MysteryBox:extend("LuckyBox")

function LuckyBox:on_use(player)
    if boz.round() < 3 then                  -- before: decide whether it happens
        player:message("The box is sleeping")
        return                               -- leaving now stops it. Nothing is paid.
    end
    player:message("Good luck")              -- before: add something
    boz.MysteryBox.on_use(self, player)      -- hand it back: the game pays and spins
end

function LuckyBox:on_weapon(player, weapon)  -- after: react to the result
    player:message("You got " .. weapon)
end

return LuckyBox
```

Code placed after the hand-back line runs straight away, and it can't tell whether the player could
pay. To react to what really happened, use the object's event hook, like `on_weapon` here.

### What to hand back, by class

| Class | The line |
| --- | --- |
| Door | `boz.Door.on_use(self, player)` |
| Debris | `boz.Debris.on_use(self, player)` |
| Perk | `boz.Perk.on_use(self, player)` |
| MysteryBox | `boz.MysteryBox.on_use(self, player)` |
| PackAPunch | `boz.PackAPunch.on_use(self, player)` |
| PowerSwitch | `boz.PowerSwitch.on_use(self, player)` |
| TrapSwitch | `boz.TrapSwitch.on_use(self, player)` |
| WallBuy | `boz.WallBuy.on_use(self, player)` |
| Barricade | `boz.Barricade.on_use(self, player)` |

Debris has two more originals, because it's written in Lua and not by the game:

| When you override | Hand back with |
| --- | --- |
| `open(player)` | `boz.Debris.open(self, player)`, which returns false when it was open already |
| `start()` | `boz.Debris.start(self)`, or a saved game forgets that it was opened |

**Event hooks have nothing to hand back.** `on_opened`, `on_bought`, `on_spun`, `on_weapon`,
`on_upgraded`, `on_on`, `on_activated`, `on_cooled` and `on_repaired` are yours alone, and the thing has already happened. Don't call a parent
in them. The same goes for `on_event`, and for `start` on everything but Debris. Your own prefabs,
Trap, ZombieSpawn, Volume and Weapon have no `on_use` of the game's, so there's nothing to hand back
there either.

**Always pass everything you were given.** Leaving out `player` happens to work on some classes, but
not all: Debris passes it on to `on_opened`.

### When it goes wrong

The error goes to the log. In the first two the use does nothing and no points are taken. In the
third the door has already opened, and only the rest of your hook is skipped.

| The log says | You wrote | Write |
| --- | --- | --- |
| `attempt to index a nil value (field '_handle')` | `boz.Perk:on_use(player)` | `boz.Perk.on_use(self, player)`, with a dot |
| `attempt to call a nil value (method '_piece')` | `boz.Perk.on_use(player)` | `boz.Perk.on_use(self, player)`, with `self` first |
| `attempt to call a nil value (field 'on_opened')` | `boz.Door.on_opened(self, player)` | Nothing: event hooks have no parent |

### What you can and can't change

**What you can override:** `on_use` on everything a player can use, and the `on_<event>` hooks in
each class's table. Those hooks run *after* the event, so they add to it.

**What you can't override:** the rest of what the game does by itself, such as how a box picks a
weapon, how a trap kills, or how zombies pick a spawn. Change those with settings, or use the
methods to trigger things yourself.

### Settings

Every class has settings in the editor's **Settings** box, and your script reads them through
`self.settings`, by the names in each table below.

The **Live** column says what a change does while the game runs:

- **Yes:** read it or write it at any time, and the game uses the new value at once.
- **Read only:** you get the value set in the editor; writing it changes nothing in the game.
- **Next move:** the game uses the new value the next time the box arrives somewhere.

```lua
local CheapPerk = boz.Perk:extend("CheapPerk")

function CheapPerk:on_event(name, data)
    if name == "round_started" and data.round == 10 then
        self.settings.cost = self.settings.cost // 2      -- half price from round 10
    end
end

return CheapPerk
```

You can add your own `---@setting` and `---@link` lines too. They join the same boxes.

### What every class has

All of [What every object has](prefabs.md#what-every-object-has): `self.name`, `self.settings`,
`self:position()`, `self:visible()`, `self:links("power")`, `self:class_name()` and the rest. On top
of that:

| Method | What it does |
| --- | --- |
| `on_use(player)` | The game's purchase: pays and runs it. If you override it, [hand it back](#handing-it-back-to-the-game). |
| `use_free()` | Runs it without paying |
| `field("name")`, `set_field("name", value)` | Any field of the game's data by its game name, for when no setting exists. See [Under the hood](map-internals.md#game-prefab-fields). |

## Door

A door the player buys open. Pick one of the game's designs from **Doors** in the asset browser.
Its **Opens zones** link is the zones behind it: their spawns wake once it opens
([Zones](how-a-map-works.md#zones)).

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `cost` | Cost | Whole number | Yes |
| `needs_power` | Needs power | Link | Read only |
| `disappears_when_opened` | Disappears when opened | On or off | Yes |

| Method | What it does |
| --- | --- |
| `open()` | Opens it, free |
| `is_open()` | True once open |
| `zones()` | The zones it opens, as [boz.Zone](scripting.md#zones-and-sectors) |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player tries to buy it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_opened(player)` | It has opened | No |

Pay out when a door opens:

```lua
local BonusDoor = boz.Door:extend("BonusDoor")

function BonusDoor:on_opened(player)
    player:give_points(250)
end

return BonusDoor
```

A door can also open by itself, from any script:

```lua
boz.get("Front_Door"):open()
```

## Debris

Debris is a **door of your own**: any model that vanishes when bought. There's no game design to
pick. You bring the model, and it does the rest. `boz.Debris` extends `boz.Door`, so it is a door
to everything else, and `is_a(boz.Door)` is true.

**Make it:** drag **Debris** from **Doors**, or make a prefab with your model and a **Use**
volume. The volume holds the **Cost** and **Prompt**, not a Cost setting.

When bought it hides, which opens walking and bullets, plays the debris sound, sends `opened`, and
opens anything in its **Opens with** link and the zones in its **Opens zones** link. It stays open
in saved games.

| Method | What it does |
| --- | --- |
| `open(player)` | Opens it. Returns false when already open. **Override this one.** |
| `is_open()` | True once open |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | The Use volume was bought, already paid | **Yes**, but the points are gone. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `open(player)` | It opens, from any cause | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_opened(player)` | It has opened | No |

Because a Debris can be anything, it can do more than open a path:

```lua
local Rubble = boz.Debris:extend("Rubble")

function Rubble:open(player)
    if not boz.Debris.open(self, player) then
        return false
    end
    boz.audio.play("buy_debris")
    boz.send("zone_opened", {name = self.name})
    return true
end

return Rubble
```

## Teleporter

A Teleporter is a **teleporter of your own**: a **Use** volume that sends the player somewhere
else, with an optional stop on the way. It has no model; add any model as its pad.

**Make it:** drag **Teleporter** from **Teleporting**. In its **Links** box, set **Destination**
to any object: the player stands on it, facing the way it faces. To stop on the way, drag a
**Wormhole** from the same place somewhere out of sight, such as under the map, and set **Stop
over at** to it: players stand on its first Spot, facing down the tunnels. Link one of its four
**Spot** volumes instead to pick a lane. The Use volume holds the **Cost** and **Prompt**.

| Setting | What it does |
| --- | --- |
| **Time at the stop-over** | Seconds the player is held at the stop-over, view and all (2, as in the game) |
| **Wait between uses** | Seconds it charges after a use (30). While it charges the prompt says *Charging* and a use costs nothing. |
| **Plays where a player sets off (none when empty)** | A sound played at the teleporter as a player leaves (`depart_sound`) |
| **Plays where a player arrives (none when empty)** | A sound played where the player arrives (`arrive_sound`) |

The stop-over can be a [Wormhole](#wormhole) or any object of yours.

| Method | What it does |
| --- | --- |
| `teleport(player)` | Sends the player. Returns false without a Destination. **Override this one.** |
| `charge()` | Starts charging |
| `ready()` | True when it can send someone |
| `usable(player)` | False, with a reason, while it charges or has no Destination: the use costs nothing |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player, volume)` | The Use volume was bought, already paid | **Yes**, but the points are gone. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `teleport(player)` | It sends someone | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_teleported(player)` | The player has left | No |
| `on_arrived(player)` | The player has arrived | No |
| `on_ready()` | It has charged | No |

```lua
local Booth = boz.Teleporter:extend("Booth")

function Booth:teleport(player)
    if not boz.rounds.powered() then
        player:message("No power")
        return false
    end
    return boz.Teleporter.teleport(self, player)
end

function Booth:on_arrived(player)
    player:give_points(100)
end

return Booth
```

## Wormhole

The wormhole from Kino der Toten, as **a prefab of your own**: the game's tunnel models and swirl
effects, and a place for each player to stand. Its job is to be a stop-over on the way somewhere,
for a [Teleporter](#teleporter) or for `player:teleport` in a script.

**Make it:** drag **Wormhole** from **Teleporting** and put it somewhere players can't see or
reach, such as well under the map. A map needs only one; every teleporter can stop over at it.

| Part | What it is |
| --- | --- |
| **Spot_1** to **Spot_4** | Where a player stands, one per lane: flat Trigger volumes, facing down the tunnels |
| **Tunnel_1** to **Tunnel_4** | The tunnel each lane looks into |
| **Swirl_1** to **Swirl_4** | The swirling effect in each tunnel |
| **Room**, **Shell** | The dark box around it all |

The Wormhole itself stands on **Spot_1**, facing the same way, so linking the whole Wormhole puts
players there. Link a **Spot** to pick a lane.

It is yours to change, like any prefab you made: move, swap or delete parts, swap a swirl for
another effect, or build a stop-over of your own from scratch and use that instead. While players
are in it they can't move or look around, as in the game, for the stop-over's time.

From a script, any object can be the stop-over:

```lua
boz.player():teleport(boz.get("Roof"), {via = boz.get("Wormhole.Spot_2"), seconds = 4})
```

## Perk

A perk machine. Pick one from **Machines**.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `cost` | Cost | Whole number | Yes |
| `co_op_cost` | Co-op cost | Whole number | Yes |
| `needs_power` | Needs power | Link | Read only |
| `use_distance` | Use distance | Number (cm) | Yes |

Players also need to be in front of the machine. Standing behind it or to one side shows no prompt.

| Method | What it does |
| --- | --- |
| `give()` | Gives the perk to the player for free |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player tries to buy it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_bought(player, perk)` | A player bought it. `perk` is its name. | No |

A perk you must earn:

```lua
local EarnedPerk = boz.Perk:extend("EarnedPerk")

function EarnedPerk:on_use(player)
    if boz.round() < 5 then
        player:message("Come back on round 5")
        return
    end
    boz.Perk.on_use(self, player)
end

return EarnedPerk
```

`on_bought` needs a real purchase at this machine. A perk given by a script
(`player:give_perk("Juggernog")`) goes to the player without touching any machine, so no machine
hears about it. `boz.on("perk_bought", ...)` still does.

Perk names: `Deadshot`, `Double Tap`, `Juggernog`, `Stamin-Up`, `PHD Flopper`, `Quick Revive`,
`Speed Cola`.

## MysteryBox

The mystery box. The map can have several; the game moves it between them.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `cost` | Cost | Whole number | Yes |
| `fire_sale_cost` | Fire sale cost | Whole number | Yes |
| `uses_before_it_moves_at_least` | Uses before it moves, at least | Whole number | Next move |
| `uses_before_it_moves_at_most` | Uses before it moves, at most | Whole number | Next move |

Which weapons the box gives isn't a setting of each box. Every box in the map rolls from one list,
set in the Game tab: **Mystery box → Weapons (every box) → Edit…** ([Mystery box](editor.md#mystery-box)).

| Method | What it does |
| --- | --- |
| `bring_out()` | Brings the box out here |
| `send_away()` | Sends it away, with its animation |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player tries to spin it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_spun(player)` | A player spun it | No |
| `on_weapon(player, weapon)` | The box picked a weapon | No |

```lua
local LoudBox = boz.MysteryBox:extend("LoudBox")

function LoudBox:on_weapon(player, weapon)
    player:message("You rolled: " .. weapon)
end

return LoudBox
```

## PackAPunch

Upgrades the weapon in the player's hands. **It needs a mystery box in the map**: the build stops
with an error otherwise. The other way round matters too: a map with boxes and a power switch but
no Pack-a-Punch can crash as the level starts, so the Problems panel warns about it. A weapon with no upgrade is refused, and nothing is paid. Set a weapon's
upgrade with **Pack-a-Punch result** in the **Weapons** tab.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `cost` | Cost | Whole number | Yes |
| `needs_power` | Needs power | Link | Read only |
| `use_distance` | Use distance | Number (cm) | Yes |

| Method | What it does |
| --- | --- |
| `bring_out()` | Brings the machine out |
| `send_away()` | Sends it away |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player tries to use it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_upgraded(player, weapon)` | A weapon went in | No |

```lua
local OnePunch = boz.PackAPunch:extend("OnePunch")

function OnePunch:on_use(player)
    if self.used then
        player:message("It's spent")
        return
    end
    boz.PackAPunch.on_use(self, player)
end

function OnePunch:on_upgraded(player, weapon)
    self.used = true
end

return OnePunch
```

## PowerSwitch

Turns on the power. Anything with **Needs power** waits for it.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `usable_from_the_start` | Usable from the start | On or off | Yes |

| Method | What it does |
| --- | --- |
| `turn_on()` | Turns the power on |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player pulls it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_on(player)` | The power came on, from any cause | No |

The power needing a key:

```lua
local LockedSwitch = boz.PowerSwitch:extend("LockedSwitch")

function LockedSwitch:on_use(player)
    if not boz.saved.has_key then
        player:message("It needs a key")
        return
    end
    boz.PowerSwitch.on_use(self, player)
end

return LockedSwitch
```

## TrapSwitch and Trap

A **Trap** is the thing that hurts. A **TrapSwitch** is what players pay at. Link them in the
switch's **Traps** link. Any switch can run any trap, and one switch can run several. The palette
has **Trap: Firepit**, **Trap: Electro zapper** and **Trap: Firewall** in **Defence**.

### TrapSwitch

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `cost` | Cost | Whole number | Yes |
| `needs_power` | Needs power | Link | Read only |
| `use_distance` | Use distance | Number (cm) | Yes |

| Method | What it does |
| --- | --- |
| `activate()` | Runs its traps without paying |
| `busy()` | True while one of its traps runs or cools down |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player tries to run it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_activated(player)` | A player ran it | No |
| `on_cooled()` | A trap of its traps is ready again | No |

While a linked trap runs or cools down, the switch does nothing and costs nothing.

### Trap

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `runs_for` | Runs for | Seconds | Yes |
| `cool_down` | Cool-down | Seconds | Yes |
| `player_damage` | Player damage | Whole number | Yes |

| Method | What it does |
| --- | --- |
| `activate(seconds)` | Runs the trap, for `seconds` or its own time |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_cooled()` | Its cool-down ended, and it's ready again | No |

A trap always stops bullets, and a script can't switch that off: `set_stops_bullets(false)` and
`hide()` leave the trap's own parts solid, because the game reads them while the trap runs. If you
gave the trap your own mesh (**Edit its model**), that mesh still switches.

A trap has no player use, so there's no `on_use`. Run it from something else:

```lua
local Tripwire = boz.Prefab:extend("Tripwire")

---@link trap trap one "Trap it sets off"

function Tripwire:on_enter(who)
    self:links("trap")[1]:activate(5)
end

return Tripwire
```

## WallBuy

A weapon on a wall. Pick the weapon with **Choose…**; it must be one of the map's weapons, which
you add in the **Weapons** tab.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `weapon` | Weapon | Picked with **Choose…** | Read only |
| `cost` | Cost | Whole number | Yes |
| `ammo_cost` | Ammo cost | Whole number | Yes |
| `upgraded_ammo_cost` | Upgraded ammo cost | Whole number | Yes |
| `chalk` | Chalk | The drawing on the wall | Read only |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player tries to buy it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_bought(player, weapon)` | A player paid for the weapon or its ammo. `weapon` is its name. | No |

```lua
local Sniper = boz.WallBuy:extend("Sniper")

function Sniper:on_use(player)
    if boz.round() < 10 then
        player:message("Locked until round 10")
        return
    end
    boz.WallBuy.on_use(self, player)
end

return Sniper
```

## Barricade

The boards across a window. Zombies tear them down, and players rebuild them. Link a barricade to
a zombie spawn of **Type: Window** to make a working window, or use **Window** in the palette,
which gives you both to link yourself.

A black arrow in the viewport shows which way zombies cross.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `starts_broken` | Starts broken | On or off | Read only |

**Stops bullets** in the **In the game** box is off by default, so players can shoot through
windows. It can't be changed from a script.

| Method | What it does |
| --- | --- |
| `repair()` | Puts one board back |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_use(player)` | A player uses it | **Yes**. To keep it, [hand it back](#handing-it-back-to-the-game). |
| `on_repaired(player)` | A player put a board back. Runs for each board. | No |

There's no event yet for a torn board. `on_repaired` is for a player's repairs: a Carpenter or
`repair()` from a script only shows as the game event `barricade_repaired`.

## ZombieSpawn

Where zombies come from. **Zombie spawn** is one marker in **Level markers**; its **Type** picks
how they arrive: Window, Ground, From above, Ceiling, Climb, Dogs or Monkeys.

| Setting | Label | Kind | Live |
| --- | --- | --- | --- |
| `active_from_the_start` | Active from the start | On or off | Read only here; use `set_active` |

**Off** means it works once its zone is open: from the start in the starting zone, else once a
door opens its zone ([Zones](how-a-map-works.md#zones)).

A spawn belongs to the zone box it stands in. When it stands outside its room (a window spawn
outside the wall, say), set its **Zone** link to the zone it should wake with.

| Method | What it does |
| --- | --- |
| `set_active(on)` | Lets zombies come out of it, or not, whatever its zone |
| `active()` | True while zombies can come out of it |

There's nothing to override: a spawn has no player use. Switch them from another object:

```lua
local Alarm = boz.Prefab:extend("Alarm")

---@link spawns zombie_spawn many "Spawns it wakes"

function Alarm:on_use(player)
    for _, spawn in ipairs(self:links("spawns")) do
        spawn:set_active(true)
    end
end

return Alarm
```

## Dropdown

A Dropdown is a **one-way drop to a lower floor**, like jumping off a ledge into the room below.
Players walk off the edge and fly down on an arc; they can't climb back up the same way. It's the
game's own ledge drop, from Call of the Dead.

**Make it:**

1. Drag **Dropdown** from **Level markers → Dropdowns**. You get a prefab with two boxes.
2. Move the **Ledge** box so it sits over the edge of the upper floor, half over the floor and half
   over the drop.
3. Move the **Landing** box onto the floor below, where players should come down.
4. If the drop leads into a new area, set its **Opens zones** link to that area's zones, as you
   would for a door ([Zones](how-a-map-works.md#zones)).

A player who walks off the floor under the Ledge, in any direction, lands in the Landing.

![A Dropdown: the Ledge box hangs over the edge of the upper floor, and players fly on an arc down into the Landing box on the lower floor](images/game-prefabs-dropdown.png)

| Setting | What it does |
| --- | --- |
| **Zombies jump down here too** | On (the default): zombies use the drop as well, to chase players down. Off: only players. |

**Build warnings** show in the Problems panel, under **Last build**. The map still builds, but the
drop won't work until you fix it.

| It says | What to do |
| --- | --- |
| `needs its Ledge and Landing boxes` | You deleted one: drag a new Dropdown in |
| `its Landing is not below its Ledge` | Move the Landing down onto the lower floor |
| `its Ledge holds no floor edge` | Move the Ledge so it hangs over the edge of the upper floor, not over the middle of it |
| `its Landing holds no walkable floor` | Move the Landing onto floor people can walk on ([Walkable areas](editor.md#walkable-areas)) |

Dropdowns work on new maps only. A remix keeps the shipped level's walkable area, so the build
leaves dropdowns out and says so.

| Method | What it does |
| --- | --- |
| `dropped(player)` | Runs the drop's result by hand: opens its zones and sends `dropped` |
| `zones()` | The zones it opens, as [boz.Zone](scripting.md#zones-and-sectors) |

| Override | When | Can stop it? |
| --- | --- | --- |
| `on_dropped(player)` | A player came down it (reached the Landing) | No |

```lua
local Chute = boz.Dropdown:extend("Chute")

function Chute:on_dropped(player)
    player:message("Down the chute")
end

return Chute
```

The drop notices a player by its Landing box. If your script has its own `on_enter`, call
`boz.Dropdown.on_enter(self, who, volume)` inside it, or the zones won't open.

For a drop with no arc (a fall through a trapdoor, say), `player:fall()` still works
([Players](scripting.md#players)), but a Dropdown is the better choice for a one-way path.

## Zombie jump

A Zombie jump is a **shortcut for zombies only**: they jump down from one spot to another, or climb
up when the second spot is higher. Use it so zombies can follow players down a drop or up onto a
ledge they couldn't otherwise reach. Players can't use it.

**Make it:**

1. Drag **Zombie jump** from **Level markers → Zombie jumps**. You get two markers.
2. Put **From** at the very edge of the upper floor.
3. Put **To** on the floor where they land, a little out from the wall.

![A Zombie jump: From at the edge of the upper floor, To on the floor below, and the jump between them](images/game-prefabs-zombie-jump.png)

Zombies go only from **From** to **To**. For a way back, place a second Zombie jump the other way
round. The markers are only handles in the editor: they aren't in the game, and scripts can't
find them.

**Build warnings:**

| It says | What to do |
| --- | --- |
| `needs its From and To markers` | You deleted one: drag a new Zombie jump in |
| `its From or To is not on walkable floor` | Move it onto the floor, or [paint](editor.md#painting-the-walkable-area) the floor walkable |
| `cuts through the level` | Something is in the way of the jump. Put From right at the edge of the upper floor and To further out from the wall. |

Like Dropdowns, Zombie jumps work on new maps only.

Don't mix it up with the **Jump point** in the same group: that's Call of the Dead's lighthouse
jump for players, and only works the way that map uses it.

## Sound emitter

A Sound emitter **plays a sound at its spot**: a generator's hum, a radio, a fire's crackle. Drag
**Sound emitter** from **Level markers → Sound** and put it where the sound comes from. It gets
quieter with distance, like any sound in the game.

| Setting | What it does |
| --- | --- |
| **Sound** | The name of the sound: one of the game's, or one of yours from the Audio tab |
| **Plays from the start** | On (the default): it plays all match. Off: it stays silent. |

You can use the same sound on as many emitters as you like: the build makes sure they can all
play at once.

Scripts can't switch an emitter on or off yet. For a sound that a script starts, play it at a spot
instead:

```lua
boz.audio.play("my_hum", boz.get("Generator"):position())   -- one of your Audio tab sounds
```

## Effect emitter

An Effect emitter **plays one of the game's effects at its spot, all match**: a fire, smoke,
sparks, steam. It loops the way the effect does in its own map.

**Make it:**

1. In the **Effects** tab, add the effect you want to the project (from any map).
2. Drag **Effect emitter** from **Level markers → Effects** to where the effect should be.
3. In its **Settings** box, press **Choose…** next to **Effect** and pick it.

| Setting | What it does |
| --- | --- |
| **Effect** | The effect it plays: one of your Effects tab's |
| **Size** | How big it plays: 1 is the size it has in its own map |

The build stops with a message when an emitter has no effect chosen, or names one the Effects tab
doesn't have. For the sound of a fire, put a [Sound emitter](#sound-emitter) next to it.

## Weapon

A weapon isn't placed in the map, but it takes a script the same way: **Weapons** tab → **Script**.
Weapons extend `boz.Weapon`.

| Hook | When it runs |
| --- | --- |
| `on_given()` | Bought, rolled from the box, or given by a script |
| `on_equip()` | Taken in hand |
| `on_fire(data)` | Every shot. `data.clip` is the rounds before it. |
| `on_reload()` | A reload started |

| Method | What it does |
| --- | --- |
| `clip()`, `reserve()` | Ammo now |
| `clip_size()`, `reserve_size()` | The most it holds |
| `set_ammo(clip, reserve)` | Sets the ammo |
| `fire_rate()`, `set_fire_rate(rpm)` | Rounds per minute |
| `damage()`, `set_damage(head, torso, limbs)` | Damage |
| `in_hand()` | True while in the player's hand |
| `upgraded()` | True when this is a Pack-a-Punched weapon |

Ammo and damage calls need the player to have the weapon, and otherwise give `nil`.

```lua
local IdGun = boz.Weapon:extend("IdGun")

function IdGun:on_fire(data)
    if data.clip == 1 then
        boz.player():message("Last round!")
    end
end

return IdGun
```

The hooks only watch, so they can't stop a shot. For the rest of what a weapon can be (its model,
animations, sounds, numbers), see [Weapons & assets](weapons-and-assets.md).
