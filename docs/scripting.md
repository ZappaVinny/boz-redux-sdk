# Scripting reference

Every function of the standard library (`boz`), by topic. This page is the lookup: to learn how
the pieces fit together, start with [Prefabs](prefabs.md), and for the words used here, see the
[Glossary](glossary.md).

In an object script `boz` is already there. In `main.lua` and other files, start with:

```lua
local boz = require("boz")
```

Positions are tables `{x = 0, y = 100, z = 0}` in centimetres, with y up. A function that "returns
false and why" gives a second value, a short text saying what went wrong:

```lua
local ok, why = boz.pickups.spawn("max_ammo", spot)
if not ok then log(why) end
```

## The basics

| Call | What it does |
| --- | --- |
| `log(...)` | Writes to `boz-log.txt` and the editor's Log area |
| `boz.get(name)` | The object with that name, as its class. A part is `"Prefab.Part"`. |
| `boz.all(class)` | Every object of a class: `boz.all(boz.Perk)` |
| `boz.player()` | You |
| `boz.players()` | Every player in the match, including the other players in co-op |
| `boz.on(name, fn)` | Calls `fn(data, name)` on a game event or a `boz.send` ([Events](events.md)) |
| `boz.send(name, data)` | Sends an event to every `boz.on` and every `on_event` |
| `boz.after(seconds, fn)` | Runs `fn` once, later |
| `boz.every(seconds, fn)` | Runs `fn` again and again; `:cancel()` stops it |
| `boz.saved` | A table all scripts share, kept in saved games |
| `boz.end_match(options)` | Ends the match with the game's game over and results. `{win = true}`: scripts hear `match_ended` with `win = true` (the game has no win screen of its own). |
| `boz.VERSION` | The standard library's version, like `"0.4.0"` |

```lua
for _, perk in ipairs(boz.all(boz.Perk)) do
    perk.settings.cost = 500
end

local timer = boz.every(10, function()
    boz.player():give_points(10)
end)
boz.after(60, function() timer:cancel() end)    -- stop after a minute
```

## Objects

Anything from `boz.get`, and `self` in a script. The ideas, with examples, are in
[What every object has](prefabs.md#what-every-object-has).

| Call | What it does |
| --- | --- |
| `.name`, `.kind`, `.settings` | Its name, `"model"`/`"volume"`/`"prefab"`/`"zone"`/`"sector"`, and its settings |
| `class_name()`, `is_a(class)` | Its class |
| `part_name()`, `parent()`, `part(name)`, `parts()` | Prefabs and their parts. `parts()` is a list of `{name =, object =}`. |
| `position()`, `rotation()` | Where it is, and its rotation (a quaternion `{x, y, z, w}`); nil when it isn't in the level |
| `near(target, cm)`, `exists()` | Whether it's within `cm` of a position or object; whether it's in the running level |
| `visible()`, `show()`, `hide()`, `set_visible(on)` | Visible. Hidden, it stops nothing and blocks nothing. |
| `blocks_walking()`, `set_blocks_walking(on)` | Walking (the model needs **Walking: Blocks**) |
| `stops_bullets()`, `set_stops_bullets(on)` | Stops bullets. A trap's own parts always do ([Trap](game-prefabs.md#trap)). |
| `links(name)`, `linked_from(name)` | The objects it links to by a link's name, and the ones that link to it |
| `on(event, fn)`, `send(name, data)` | Calls `fn(object, ...)` when an event happens to it; sends an event to every script |
| `move_to(place, options)`, `move_by(offset, options)` | Moves it, at once or over `seconds` ([Moving and turning](prefabs.md#moving-and-turning)) |
| `turn_to(degrees, options)`, `turn_by(degrees, options)` | Turns it about the vertical axis (positive turns left, seen from above) |
| `set_position(position)`, `set_rotation(degrees)` | Puts it somewhere, or turns it, at once |
| `moving()`, `stop()` | Whether it's gliding; stops a glide where it is |
| `play_animation(state, blend)`, `bone_position(bone)` | An animated object: plays one of its animation states (`blend`: seconds of cross-fade); where one of its bones is |

### Volumes

A volume (`boz.get("Button.Use")`, say) has everything above, and:

| Call | What it does |
| --- | --- |
| `type()` | `"trigger"`, `"hit"` or `"use"` |
| `set_off_by()` | Who sets it off: `"players"`, `"zombies"` or `"anyone"` |
| `once()`, `used()` | Whether it works one time only; whether it has fired |
| `prompt()`, `set_prompt(text)` | A Use volume's text. Players see a new one the next time they reach it. |
| `cost()`, `set_cost(points)` | A Use volume's price |

Each game prefab's own methods are on [Game prefabs](game-prefabs.md).

## Players

Get one with `boz.player()`, or from a hook's `player` argument.

| Call | What it does |
| --- | --- |
| `points()`, `give_points(n)` | Points the player has; gives points (a negative number takes them) |
| `spend(n)` | Takes points if the player has enough; returns true when paid |
| `health()`, `set_health(n, raise_max)` | Health and the most they can have; sets it (`raise_max`: raise the most too) |
| `set_god(on)`, `god()` | No damage |
| `give_perk(name)`, `take_perk(name)`, `has_perk(name)`, `perks()` | Perks, by name. `perks()` is `{["Juggernog"] = true, ...}`. |
| `give_weapon(name)`, `take_weapon(name)`, `weapon()` | Weapons. The new weapon goes in hand. `weapon()` is the one in hand ([Weapons](#weapons)). |
| `position()` | Where the player is: the camera, about 136 cm above their feet |
| `teleport(place, options)` | Moves the player ([below](#moving-players)) |
| `fall(options)` | Lets them drop off a ledge with gravity ([below](#moving-players)) |
| `land()` | Puts them on the floor under them, after you moved them to a position |
| `floor_below(position, depth, reach)` | The height (cm) of the highest walkable floor under a point, within `depth` (1000) and `reach` (10 cm to the side), or nil |
| `zone()`, `sector()` | The [zone and sector](#zones-and-sectors) they're in, or nil |
| `movement()`, `set_movement(on, look)` | Off holds the player where they stand. With `look` false their view is held too. |
| `downed()`, `kill()` | Down in last stand; kills them |
| `stance()`, `set_stance(name)` | `"standing"`, `"crouching"`, `"prone"` or `"downed"` |
| `speed(name)`, `set_speed(name, value)` | A movement speed: `"WalkSpeed"`, `"SprintSpeed"`, `"CrouchSpeed"`, `"ProneSpeed"`, `"AimWalkSpeed"`, `"LastStandSpeed"`, and the `Perked...` ones (with Stamin-Up) |
| `stat(name)`, `add_stat(name, n)` | A stat, like `"STAT_ZOMBIESKILLED"` |
| `message(text, seconds)` | A line of text on the screen (3 seconds unless you say) |
| `is_local()` | True for you, false for another player in co-op |

Perk names: `Deadshot`, `Double Tap`, `Juggernog`, `Stamin-Up`, `PHD Flopper`, `Quick Revive`,
`Speed Cola`.

```lua
local player = boz.player()
if player:spend(1000) then
    player:give_perk("Juggernog")
    player:set_speed("SprintSpeed", 1.5)
end
```

### Moving players

`teleport(place, options)` moves a player to an object (they stand on it, facing its way) or to a
position (eye height, like `position()`). Options:

| Option | What it does |
| --- | --- |
| `via` | An object to stop over at first. They're held still, view and all, as in the game's wormhole. |
| `seconds` | How long the stop-over lasts (2, the game's wormhole time) |
| `effect` | The teleport flash (on unless you say `false`) |
| `keep_view` | `true`: they keep facing their own way |
| `done(player)` | Runs when they arrive |

```lua
boz.player():teleport(boz.get("Roof"), {via = boz.get("Wormhole"), seconds = 4})
```

`fall(options)` lets a player who walks off a ledge drop with gravity onto the floor below; they
keep their view and walk on from there. False when they stand still or nothing is below. Options:
`speed` (forward, cm/s, 250), `gravity` (cm/s², 981), `radius` (how close to a wall they go, cm,
40), `depth` (the deepest drop, cm, 1500), `done(player, landed)`. For a one-way drop to a lower
floor, a [Dropdown](game-prefabs.md#dropdown) is easier: it needs no script, and zombies can
follow.

## Zombies

| Call | What it does |
| --- | --- |
| `boz.zombies(kind)` | The zombies alive. `kind` is `"zombie"`, `"dog"`, `"monkey"`, `"george"` or `"all"`. |
| `boz.spawn_zombie(spec, position, options)` | Spawns one the way rounds do. `spec` is `"zombie"`, `"zombie_dog"`, ... Options: `health`, `speed`. |
| `boz.lure(place, options)` | Pulls zombies to a position or an object, like a monkey bomb ([Lures](#lures)) |

A zombie that just died stays in the list for a moment, with 0 health.

Each zombie has `.zombie` (always true, to tell it from a player in a volume's hooks), and:

| Call | What it does |
| --- | --- |
| `kind()`, `alive()` | `"zombie"`, `"dog"`, `"monkey"` or `"george"`; whether it's still in the match |
| `position()`, `teleport(position)` | Where it is; moves it (it walks on from there) |
| `health()`, `max_health()`, `set_health(n)` | Health |
| `damage(n)`, `kill()` | Hurts or kills it. The kill counts for the player. |
| `set_speed(tier)` | `"walk"`, `"walk_fast"`, `"run"` or `"sprint"` |
| `freeze()`, `shatter()` | Encases it in ice (it dies when the ice breaks); breaks a frozen one |
| `burn()`, `explode()`, `lightning()`, `gersch()`, `shockwave()` | The game's weapon effects: fire (looks only), blown apart, chain lightning, black hole, Thundergun |
| `frozen()`, `burning()`, `crawler()`, `human()` | True while frozen; while on fire; for a crawler (legs gone); once turned human |
| `dying()`, `state()` | True once it's dying; its AI state number (2 chasing, 13 frozen, 15 dying, 21 dead) |
| `get(field)`, `set(field, value)` | A field of its AI by its game name ([Advanced](#advanced)) |
| `component(class)`, `send(event, ...)` | One of its components, by class; sends it a [low-level event](game-events.md) |

```lua
boz.on("round_started", function(data)
    if data.round == 5 then
        boz.spawn_zombie("zombie", boz.get("Boss_Spot"):position(), {health = 5000, speed = "sprint"})
    end
end)

for _, zombie in ipairs(boz.zombies("dog")) do
    zombie:freeze()
end
```

### Lures

`boz.lure(place, options)` pulls zombies to a position or an object (followed as it moves), the
way a monkey bomb does. A [Lure point](editor.md#lure-points) placed in the editor is the same
thing with its options set there: `boz.get("Bait")`.

| Option | What it does |
| --- | --- |
| `seconds` | How long it pulls (0: until `stop()`) |
| `zombies` | How many, the nearest first (0: all) |
| `radius` | Only zombies this close come (cm; 0: any distance) |
| `arrive` | `"wait"` (gather and wait) or `"attack"` (swing at it) |

| Call | What it does |
| --- | --- |
| `start(options)` | Starts it (a Lure point; missing options are its settings). Returns the lure, or nil and why. |
| `stop()`, `running()` | Stops it, and its zombies go back to the players; whether it runs |
| `zombies()` | The zombies it holds now |
| `set_enabled(on)`, `enabled()` | Off: `start()` does nothing and a running lure stops |

```lua
local lure = boz.lure(boz.get("Radio"), {seconds = 10, zombies = 8})
```

Only walking zombies come (not hellhounds, monkeys or George), and they stop about 4.5 m away.

## Rounds

| Call | What it does |
| --- | --- |
| `boz.round()` | The round number (0 before the first) |
| `boz.start_round(n)` | Makes the next round that starts be round `n` |
| `boz.rounds.set(n)` | Starts round `n` now, with that round's zombies and health. Zombies left over go. |
| `boz.rounds.start_next()` | Starts the next round now, as the game does when the break ends |
| `boz.rounds.zombies_left()` | Zombies still to kill this round |
| `boz.rounds.alive()`, `spawned()`, `killed()`, `total()` | Zombies alive now; spawned this round; killed this round; in the round in all |
| `boz.rounds.powered()` | True once the power is on |
| `boz.rounds.special()` | True during a dog or monkey round |
| `boz.rounds.special_history()` | The round the last special round ran in, and how many have run |
| `boz.rounds.set_spawning(on)`, `spawning()` | Stops or starts spawning: the round waits |
| `boz.rounds.timers()` | Milliseconds until the next spawn, the next round, and spawning starts |
| `boz.rounds.on_start(fn)`, `on_end(fn)` | Calls `fn(round)` when a round starts, or its last zombie dies |
| `boz.rounds.wave()`, `set_wave(field, value)` | The running round's settings by their game names, and changing one (like `"m_ZombieHealth"`) until the level loads again |
| `boz.rounds.queue(wave)` | Makes one of the level's rounds, by its game name (`"wave1"`), the next one |

```lua
boz.rounds.on_end(function(round)
    if round == 10 then
        boz.end_match({win = true})
    end
end)
```

To shape a map's rounds as a whole, use the [Game tab](editor.md#game-rules). `boz.rules` reads
what it set:

| Call | What it does |
| --- | --- |
| `boz.rules.mode()` | The mode being played: `"easy"`, `"normal"`, `"hard"`, `"coop2"`, `"coop3"` or `"coop4"` |
| `boz.rules.mode_names()` | Every mode, in that order |
| `boz.rules.round_set(mode)` | The round set a mode plays (default: this one; `""`: the base map's own) |
| `boz.rules.sets()` | The map's round set names |
| `boz.rules.modes()` | Each mode's `{set, zombies, health}` from the Modes table |

## Zones and sectors

`boz.get` gives a [zone](how-a-map-works.md#zones) by its zone name, as a `boz.Zone`:

| Call | What it does |
| --- | --- |
| `open()` | Opens it, as a door that opens it would. False when it was open already. |
| `close()` | Closes it: its spawns aren't used until it opens again. False when it was closed. |
| `is_open()`, `starting()` | Whether its spawns are used, and whether it's the starting zone |
| `spawns()`, `doors()` | Its zombie spawns, and the doors, debris and dropdowns that open it |
| `contains(target)`, `players()` | Whether a position or object is inside it, and the players in it |
| `position()` | The middle of its first box |

Events: `opened`, `closed`, `enter(player)` and `exit(player)`. Every script also hears the game
events `zone_opened` and `zone_closed`, with `zone`, its name.

```lua
local cellar = boz.get("Cellar")
cellar:on("enter", function(zone, player)
    player:message("It's cold down here")
end)
boz.on("zone_opened", function(data)
    log(data.zone .. " is open")
end)
```

A [sector](how-a-map-works.md#sectors) is a `boz.Sector`, by its name:

| Call | What it does |
| --- | --- |
| `contains(target)`, `players()` | Whether a position or object is inside it, and the players in it |
| `drawn()` | True when the game drew it this frame |
| `position()` | Its middle |

Events: `enter(player)` and `exit(player)`. `boz.sectors.set_culling(false)` draws every sector in
view, ignoring portals, to compare against; `boz.sectors.culling()` says which is on.

## Weapons

`boz.weapons` works with the player's weapons by name (`"mp40"`). Names are in the
[Console reference](console-reference.md).

| Call | What it does |
| --- | --- |
| `give(name)` | Gives it and puts it in hand, full ammo. False when the map has no such weapon. |
| `take(name)` | Takes it away. The one in hand: the other gun comes up. |
| `upgrade(name)` | Pack-a-Punches a weapon the player holds, free and at once |
| `refill(name)` | Refills one weapon, or (no name) every weapon and the grenades, like max ammo |
| `current()` | The weapon in hand, or nil |
| `get(name)` | The player's weapon called `name`, owned or not |
| `slot(slot)`, `slot_of(name)` | The weapon in a slot (`"primary"` is in hand, `"secondary"`, `"melee"`, `"grenade"`, `"tactical"`); which slot a weapon is in |
| `owned()` | The player's weapons by slot: `{primary = ..., secondary = ...}` |
| `grenades()`, `set_grenades(grenades, tacticals)` | Grenades and tactical grenades (monkey bombs, Gersch devices) |
| `swap()` | Swaps the gun in hand with the other one at once. False without another gun. |
| `on_event(fn)`, `off(handle)` | Calls `fn(event, weapon, data)` on `"equipped"`, `"given"`, `"fired"` and `"reloaded"`; stops it |
| `replace_animation(weapon, state, clip or fn)` | Plays another clip instead of one of the game's (a reload, for example) |
| `set_fires_projectile(weapon, on)` | Every shot launches its projectile instead of bullets (the Weapons tab's **Fires its projectile**) |
| `set_always_switch(weapon, on)` | The switch key swaps away from it even when its animation never allows that (the Weapons tab's **Can always switch**) |
| `name(hash)` | A weapon's name from its hash |

```lua
boz.weapons.give("mp40")
boz.weapons.upgrade("mp40")
boz.weapons.refill()
```

A weapon (from `current()`, `get(name)` or `player:weapon()`) has:

| Call | What it does |
| --- | --- |
| `clip()`, `reserve()`, `clip_size()`, `reserve_size()` | Ammo now, and the most each can hold |
| `set_ammo(clip, reserve)` | Sets the ammo (nil keeps one) |
| `fire_rate()`, `set_fire_rate(rpm)` | Rounds per minute, for this match |
| `damage()`, `set_damage(head, torso, limbs)` | Damage per hit, for this match |
| `upgraded()`, `upgrade_name()` | True for a Pack-a-Punched weapon; the name of its upgraded version, or nil |
| `in_hand()` | True while it's the weapon in hand |
| `play(clip, blend)`, `stop_animation()` | Plays one of its animations, such as a clip you added in the Weapons tab; back to idle |
| `projectile()`, `set_projectile(name)` | The projectile it fires |
| `entity()` | The gun model in hand (for `boz.effects.attach` and bones like `tag_flash`) |
| `get(field)`, `set(field, value)`, `fields()` | Its game data by name ([Advanced](#advanced)) |

A charged shot: hold fire to charge, release to fire.

| Call | What it does |
| --- | --- |
| `boz.charge(weapon, options)` | Options: `levels` (`{projectile, after, ammo}` each), `effect`, `bone`, `clip`, `sound`, `max`, and `on_start`, `on_level`, `on_fire` |

```lua
boz.charge("ice_rifle", {
    levels = {{projectile = "ice_bolt"}, {after = 1.2, projectile = "ice_blast", ammo = 3}},
    effect = "frost", bone = "tag_flash", clip = "charge", max = 3,
})
```

A weapon's own script (Weapons tab → **Script**) extends `boz.Weapon`. Its hooks are on
[Game prefabs](game-prefabs.md#weapon).

## Systems

Each one is ready as `boz.<name>`.

### boz.hud

| Call | What it does |
| --- | --- |
| `message(text, seconds, x, y)` | A line of text in the game's font, where the game writes "Reviving", or at `x, y` (screen pixels). A new one replaces the last. |
| `clear_message()` | Removes it now |
| `show(name)`, `hide(name)`, `set_visible(name, on)` | Shows or hides a part of the HUD. `boz.hud.ELEMENTS` lists the names. |

```lua
boz.hud.message("The power is on", 3)
boz.hud.hide("Clip_Label")
```

### boz.audio

| Call | What it does |
| --- | --- |
| `play(name, position)` | Plays a sound everywhere, or at a place |
| `sequence(name)` | A voice line or sting |
| `music(file, options)` | Plays a music track. Options: `loop`, `fade` (from the current track), `volume` (0 to 1), `lock` (nothing else changes the music until it ends). |
| `music_volume(volume)` | 0 to 1 |
| `pause_music()`, `resume_music()`, `music_track()` | Pauses and resumes it; which track plays (a number, 0 for none) |

```lua
boz.audio.play("my_sound")                        -- everywhere
boz.audio.play("gersch_opens", self:position())   -- at a place
boz.audio.sequence("dog_wave_start")
boz.audio.music("115.mp3", {loop = true})
```

See [Sounds](weapons-and-assets.md#sounds) for finding names and adding your own.

### boz.effects

Effects and projectiles, yours from the Effects tab or the game's.

| Call | What it does |
| --- | --- |
| `spawn(name, position, options)` | An effect. Options: `lifetime` (seconds), `rotation`. Returns it. |
| `projectile(name, position, options)` | A projectile, flying on its own. Options: `trigger`, `lifetime`, `raise`, `hidden`, `freeze`. |
| `explode(position, options)` | An explosion, the player's (its kills count, and it can hurt them). Options: `radius`, `inner`, `damage`, `min_damage`. |
| `attach(name, target, options)` | An effect that follows an object, an entity, or `"weapon"` (the gun in hand). Options: `bone` (like `"tag_flash"`), `offset`, `lifetime`. |
| `detach(effect)` | Stops it following (it stays where it is) |
| `run_pieces(position, pieces)` | Runs Effects tab pieces at a place: `blast = {damage, radius}`, `lure = {seconds}`, `black_hole = {seconds}` |
| `aim()` | The point the crosshair is on (up to 100 m), and whether it's a live zombie |
| `known()` | The map's effects by name |

An effect it returns has:

| Call | What it does |
| --- | --- |
| `set(settings)` | Changes it while it plays: `scale`, `rate = {min, max}`, `velocity`, `spread`, `position`, `duration`, `spawning` |
| `remove()`, `lifetime(seconds)` | Removes it now, or later |
| `alive()`, `ready()`, `position()`, `move(position)` | Whether it's still there; set up yet; where it is; moves it |
| `show()`, `hide()`, `set_visible(on)` | Its own model |
| `trigger(name)`, `freeze()`, `explode(options)` | Sends a projectile `"open"` or `"explode"`; stops it where it is; an explosion where it is |

```lua
boz.effects.spawn("frost", self:position(), {lifetime = 3})
boz.effects.attach("frost", "weapon", {bone = "tag_flash"})
boz.effects.explode(self:position())
```

Your projectiles and effects can have scripts of their own (`boz.Projectile`, `boz.Effect`). See
[Effects and projectiles](weapons-and-assets.md#effects-and-projectiles).

### boz.pickups

| Call | What it does |
| --- | --- |
| `spawn(name, position)` | Drops a power-up there. Returns true, or false and why. |
| `give(name)` | As if the player collected it |
| `active()` | The timed power-ups running, with milliseconds left: `{insta_kill = 12000, ...}` |
| `set_time(name, ms)` | How long a running one lasts from now (0 ends it) |
| `on_collect(fn)` | Calls `fn(name)` whenever a power-up is collected |

```lua
boz.pickups.spawn("max_ammo", self:position())
```

Names are in [Events](events.md#machines-and-the-map).

### boz.camera and boz.screen

| Call | What it does |
| --- | --- |
| `boz.camera.fov()`, `set_fov(degrees)` | The field of view (and the map's default); sets it, nil goes back |
| `boz.camera.shake(name)`, `stop_shake()`, `shaking()` | Shakes the camera; stops it; whether it shakes |
| `boz.screen.effect(name, ms)` | A full-screen effect, like `"nuke"` |
| `boz.screen.fog(name)` | Switches to one of the level's fog settings |

```lua
boz.camera.set_fov(90)
boz.camera.shake("romero-transform-shake")
boz.screen.effect("nuke")
```

### boz.sky

Switches the sky on every face that shows one (see [Sky](editor.md#sky)). In co-op it changes on
every game.

```lua
boz.sky.set("night")          -- one of the map's skies
boz.sky.get()                 -- "night"
boz.sky.list()                -- {"day", "night"}
```

`set` raises an error for a sky the map doesn't have. A new match starts with the sky as built.

### boz.walkable

Opens and closes the named areas painted in the editor
([Painting the walkable area](editor.md#painting-the-walkable-area)). A closed area isn't floor:
nobody walks onto it. In co-op it changes on every game.

```lua
boz.walkable.open("bridge")
boz.walkable.close("bridge")
boz.walkable.is_open("bridge")    -- false
boz.walkable.list()               -- {"bridge", "tunnel"}
```

- A name the map doesn't have raises an error. Areas share their names with objects.
- A new match starts with each area as set in the editor.
- A player standing on an area as it closes can still walk off it. A player teleported onto it
  who hasn't moved yet is held until it opens, so open it before teleporting someone there.
- Zombies wait behind a closed area. One standing on it as it closes stops until it opens again.

### boz.input

Works with the game's actions, whatever keys the player bound: `shoot`, `aim`, `reload`, `use`,
`melee`, `grenade`, `tactical`, `crouch`, `fire_mode`, `switch_weapon`.

| Call | What it does |
| --- | --- |
| `on_action(name, fn)` | Calls `fn(down)` when the action is pressed (true) or released (false). Return true to keep it from the game. |
| `send(name, down)` | Presses (or releases) an action for the player |
| `held(name)`, `aiming()` | Whether it's held now; whether the player aims down the sights |
| `native()` | True when actions work (false with the old touch controls) |

```lua
boz.input.on_action("melee", function(down)
    if down then log("knife") end
end)
boz.input.send("reload")
```

For keys, use the client's `input.bind("F5", fn)` ([Script mods](script-mods.md#input-module)).

### boz.console and boz.cvars

The game's own settings and cheats ([Console reference](console-reference.md)). `boz.console`
works with text, as typed; `boz.cvars` converts values for you.

| Call | What it does |
| --- | --- |
| `boz.console.exec(line)` | Runs a console line as if typed. Returns what it printed. |
| `boz.console.get(name)`, `set(name, value)` | A setting as text; sets it |
| `boz.console.register(name, value, kind)` | Adds a setting of your own (`"bool"`, `"int"`, `"float"`, `"string"`) |
| `boz.console.print(text)`, `on_output(fn)` | Prints on the console; calls `fn(text)` for every line it prints |
| `boz.console.vars()`, `commands()`, `ready()` | Every setting and command; whether the console exists yet |
| `boz.cvars.get(name)`, `set(name, value)`, `reset(name)` | A setting as a number or true/false; sets it (it takes effect even for settings the game only reads at the start); back to the game's |
| `boz.cvars.info(name)`, `find(text)`, `all()` | What's known about one; every name containing `text`; every name |
| `boz.cvars.commands()`, `run(name, ...)` | Every command; runs one with arguments |

```lua
boz.cvars.set("WeaponsUnlimitedAmmo", true)
log(boz.cvars.get("WalkSpeed"))
boz.console.exec("SwitchPowerOn")
```

### boz.menu

Rows in the pause menu's Settings page ([example](script-mods.md#add-a-setting-to-the-pause-menu)):

| Call | What it does |
| --- | --- |
| `add_checkbox{id, label, get, set}` | A tick box |
| `add_slider{id, label, min, max, step, get, set}` | A slider |

```lua
boz.menu.add_checkbox{
    id = "hard_mode",
    label = "Hard mode",
    get = function() return settings.get("hard_mode", false) end,
    set = function(on) settings.set("hard_mode", on) end,
}
```

### boz.text

Your own text for the game's menus and prompts: `boz.text.add(id, value)`.

### boz.stats

| Call | What it does |
| --- | --- |
| `get(name)`, `add(name, n)`, `all()` | A stat, like `"STAT_HEADSHOTS"`; adds to it; every stat |
| `unlock(name)`, `unlocked(name)` | Unlocks an achievement; whether it is |
| `progress(name)`, `set_progress(name, value)` | An achievement's progress and target; sets it (reaching the target unlocks it) |

```lua
boz.stats.add("STAT_HEADSHOTS", 1)
boz.stats.unlock("BOGravity")
```

### boz.net

Your own messages between the games in a co-op match: `boz.net.send`, `boz.net.on`,
`boz.is_host()` and `boz["local"](fn)`. See [Scripts in co-op](coop-scripting.md).

### boz.online

Online play: `server()` (the server the player chose in the launcher, `""` when it's off),
`available()`, `check(host, fn)`, `connected()`, and `on_screen(fn)`, which calls `fn(true)` when
the game's Multiplayer screen opens and `fn(false)` when it closes. Players choose the server in
the launcher's **Settings** → **Online**; `set_server` no longer does anything. See the
[network module](script-mods.md#network-module).

### boz.map

The level itself.

| Call | What it does |
| --- | --- |
| `name()`, `difficulty()` | The level's name; `"easy"`, `"normal"` or `"hard"` |
| `playing()`, `resuming()` | Whether a level with a player is running; whether it was started from a save |
| `on_level_start(fn)` | Calls `fn()` every time a level starts (and now, if one is running) |
| `restart()`, `power_on()` | Restarts the level; turns the power on |
| `toggle_pause()`, `set_time_scale(factor)` | Pauses game time; game speed (1 is normal) |
| `fog(name)` | Switches to one of the level's fog settings |
| `nearest_poi()`, `set_nearest_poi(entity)` | What the use button acts on now; makes it act on something else |

### boz.animation

Animated objects and characters: `play(entity, state, blend)`, `stop(entity)`, `state(entity)`,
`view_model()` (the gun model in hand), `bone_position(entity, bone)`, and `on_play(fn)`, which
can swap the state the game is about to play for another. Objects have `play_animation(state)` and
`bone_position(bone)` too.

### boz.fly

Noclip: `set(on)` (nil switches it), `active()`, `available()`, `speed()`, `set_speed(speed)`,
and `move_vertical(direction, seconds)`, which moves up (1) or down (-1); call it every frame
while a key is held.

### boz.deadops

For the Dead Ops Arcade mini-game. `active()` is true in it; the rest are its cheats and values:
`set_round(n)`, `set_god(on)`, `many_lives()`, `infinite_bombs()`, `auto_aim()`,
`toggle_spawning()`, `spawn_enemy()`, `spawn_pickup()`, `spawn_gems()`, `score()`,
`set_score(points)`, `health()`, `enemies()`, `horde()` and `storage()`.

## Classes of your own

`boz.class` is what every class here is built on. You can use it for your own helpers:

```lua
local Counter = boz.class:extend("Counter")

function Counter:init(limit)
    self.count, self.limit = 0, limit
end

function Counter:add()
    self.count = self.count + 1
    return self.count >= self.limit
end

local kills = Counter:new(10)
```

Your own effects and projectiles are classes too: a projectile's script extends
`boz.Projectile`, an effect's extends `boz.Effect` ([Scripts for effects and
projectiles](weapons-and-assets.md#scripts-for-effects-and-projectiles)).

## Advanced

These reach the game's own data. Most mods never need them, and a wrong value can crash the game.

- **Game data by name:** a weapon's or zombie's `get(field)` / `set(field, value)`, a game
  prefab's `field("name")` / `set_field("name", value)`, and `boz.rounds.wave()`, use the game's
  own field names (`m_clipSize`, `m_ZombieHealth`). [Map internals](map-internals.md#game-prefab-fields)
  lists them.
- **Rounds:** `boz.rounds.first_wave()`, `wave_for(n)` (the round `n` plays), `wave_class()`.
- **The level:** `boz.map.level_info()`, `difficulty_index()`, `level_key()` (changes when another
  level starts), `dead_ops()`. Shipped levels' own actions: `boz.map.kino.teleport(kind)`,
  `boz.map.callofthedead.lighthouse(state)`, `boz.map.ascension.gersch_teleport()` and
  `launch_rocket()`, which only work in those levels.
- **Animation:** `boz.animation.instances(entity)`, `play_machines(machines, state, blend)`,
  `entity_running(machine)`.
- **Sectors:** `boz.sectors.list()`, `find(name)`, `drawn(sector)`.
- **Below all this** is `boz.engine.*`: `require("boz.engine.reflect")` reaches every field of the
  game's data, `require("boz.engine.entities")` every entity, and
  `require("boz.engine.game_events")` the [low-level events](game-events.md). Each file in the
  SDK's `lib/boz/engine` starts with a short description.
