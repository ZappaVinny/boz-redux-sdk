-- boz.Player: the local player in a Zombies match: points, health, perks, weapons and place.
--
--   local player = boz.player()
--   player:give_points(500)  player:set_health(500, true)  player:give_perk("Juggernog")
--   player:teleport(boz.get("Roof"))                          stand on it, facing its way
--   player:teleport(boz.get("Roof"), {via = boz.get("Wormhole.Spot"), seconds = 3})
--   player:fall()                                             off a ledge, landing on the floor below
--
-- game: CPlayerController::PlaceAt

local Class = require("boz.class")
local engine = require("boz.engine.player")
local physics = require("boz.engine.physics")
local score = require("boz.engine.score")
local weapons = require("boz.engine.weapons")

---@class boz.Player
local Player = Class:extend("Player")

function Player:init(entity)
    self.entity = entity or 0
end

--- True for you; false for another player in co-op.
function Player:is_local()
    return true
end

-- Co-op: another game's player. Its methods run on that game (points, perks, teleports, ...);
-- what they return is not known here (nil). Its position is the one its game reported last.
local function send_value(value)
    if type(value) == "table" and type(value.position) == "function" and value.name then
        return {object = value.name}            -- an object: by name
    end
    return value
end

function Player.remote(tag)
    local net = require("boz.engine.net")
    return setmetatable({tag = tag, remote = true}, {__index = function(_, key)
        if key == "position" then
            return function() local peer = net.peers()[tag]; return peer and peer.position or nil end
        elseif key == "is_local" then
            return function() return false end
        elseif key == "is_a" then
            return function(_, class) return class == Player end
        end
        if type(Player[key]) ~= "function" then
            return nil
        end
        return function(_, ...)
            local args = table.pack(...)
            for i = 1, args.n do args[i] = send_value(args[i]) end
            net.tell(tag, "player", {method = key, args = args})
            return nil
        end
    end})
end

-- Another game asked this one to do something to its player.
require("boz.engine.net").op("player", function(args)
    local runtime = require("boz.objects.runtime")
    local list = args.args or {}
    for i = 1, (list.n or #list) do
        local value = list[i]
        if type(value) == "table" and value.object then list[i] = runtime.get(value.object) end
    end
    local me = runtime.player()
    local method = type(args.method) == "string" and me[args.method]
    if type(method) == "function" then method(me, table.unpack(list, 1, list.n or #list)) end
end, function() return require("boz.objects.runtime").running_map() end)

--- Points the player has.
function Player:points() return score.get() end
--- Gives points (negative takes them).
function Player:give_points(points)
    points = require("boz.engine.check").number(points, "give_points")
    return points and score.add(points) or nil
end
--- Takes points if the player has enough; returns true when paid.
function Player:spend(points)
    points = require("boz.engine.check").number(points, "spend")
    return points ~= nil and score.spend(points)
end

--- Health and the most it can have.
function Player:health() return engine.health() end
--- Sets health (raise_max: raise the most it can have too).
function Player:set_health(value, raise_max) return engine.set_health(value, raise_max) end
--- No damage (true) or normal damage again.
function Player:set_god(on) return engine.set_god(on) end

--- Gives a perk by name ("Juggernog", "Quick Revive", ...).
function Player:give_perk(name)
    return require("boz.engine.check").name(name, "give_perk") and engine.give_perk(name) or false
end
--- Takes a perk away.
function Player:take_perk(name) return engine.take_perk(name) end
--- True when the player has the perk.
function Player:has_perk(name) return (engine.perks() or {})[name] == true end
--- The perks the player has ({["Juggernog"] = true, ...}).
function Player:perks() return engine.perks() or {} end

--- Gives a weapon by name and puts it in hand.
function Player:give_weapon(name)
    return require("boz.engine.check").name(name, "give_weapon") and weapons.give(name) or false
end
--- Takes a weapon away.
function Player:take_weapon(name) return weapons.take(name) end
--- The weapon in hand (a boz.weapons handle), or nil.
function Player:weapon() return weapons.current() end

--- Position {x, y, z} (centimetres, y up; the camera, about 136 above the feet).
function Player:position() return engine.position() end
local TELEPORT_FLASH = 0x43d9cbd8   -- the game's teleport flash (CTeleportSpawnConfig)

-- Puts the player at a target: on an object (facing its way, or as they face with keep_view),
-- else at a position {x, y, z} (eye height, like position()).
local function place(target, keep_view)
    if type(target) == "table" and target._handle then
        local entity = target._handle:entity_pointer()
        if entity ~= 0 and keep_view then
            local p = target:position()
            return p ~= nil and engine.place_at(p, engine.rotation())
        end
        if entity ~= 0 then
            return engine.place_on(entity)
        end
        local spot = target._entry and target._entry.place   -- a prefab of yours: its own place
        if spot then
            local p = spot.position
            return engine.place_at({x = p[1], y = p[2], z = p[3]},
                                   keep_view and engine.rotation() or spot.rotation)
        end
        local position = target:position()
        return position ~= nil and engine.place_at(position, keep_view and engine.rotation() or target:rotation())
    end
    return target ~= nil and engine.teleport(target)
end

--- Moves the player to an object (standing on it, facing its way) or a position.
--- options: via (an object or position to stop at first, held there, view too, like the game's
--- wormhole), seconds (how long, 2: the game's wormhole time),
--- effect (the teleport flash, true), keep_view (true: keep facing the way they face instead of
--- the target's way), done(player) (runs on arrival).
function Player:teleport(target, options)
    options = options or {}
    local function jump(to)
        if options.effect ~= false then
            require("boz.systems.screen").effect(TELEPORT_FLASH)
        end
        return place(to, options.keep_view)
    end
    if options.via == nil then
        local ok = jump(target)
        if ok and options.done then
            options.done(self)
        end
        return ok
    end
    if not jump(options.via) then
        return false
    end
    engine.set_movement(false, false)
    require("boz.engine.timers").after(options.seconds or 2, function()
        engine.set_movement(true, true)
        jump(target)
        if options.done then
            options.done(self)
        end
    end)
    return true
end

--- Puts them on the floor under them as they stand (after moving them by position: teleport to
--- a position, or your own fall), so they walk on that floor from there.
function Player:land() return engine.land() end

--- The height (cm) of the highest floor under a point {x, y, z} within depth (cm, 1000) and reach
--- (cm to the side, 10), and the x, z of its nearest point; nil when there is none.
function Player:floor_below(position, depth, reach) return engine.floor_below(position, depth, reach) end

local falling = false   -- one fall at a time (the local player)

--- Lets them fall off a ledge they walk into, with gravity, onto the floor below, keeping their
--- view; they walk on from there. For a one-way drop, call it from a Trigger volume at the edge.
--- options: speed (forward, cm/s, 250), gravity (cm/s², 981), radius (how close to a wall they
--- go, cm, 40), depth (the deepest drop they take, cm, 1500), done(player, landed).
--- False when they stand still or nothing is below.
function Player:fall(options)
    options = options or {}
    local start = engine.position()
    if falling or not start then
        return false
    end
    falling = true
    local eye = engine.eye_height() or 136
    local speed, gravity = options.speed or 250, options.gravity or 981
    local from, dx, dz, time, waited = nil, 0, 0, 0, 0
    local last = start
    local x, z, radius = 0, 0, options.radius or 40   -- radius: kept from walls (cm), as walking
    local step, over
    local function finish(landed)
        if over then
            return
        end
        over = true
        events.off("frame", step)
        if from then                        -- only after moving them: back on the navmesh
            engine.land()
            engine.set_movement(true)
        end
        falling = false
        if options.done then
            options.done(self, landed)
        end
    end
    local function tick(dt)
        dt = (dt and dt > 0) and dt or 1 / 30
        local p = engine.position()
        if not p then
            return finish(false)
        end
        if not from then
            -- Watch them walk (the game moves the player a few times a second, not every
            -- frame) and take over only when they walk off the edge: no floor ahead at their
            -- height. Walking back or along the ledge never drops them.
            waited = waited + dt
            local mx, mz = p.x - last.x, p.z - last.z
            local moved = math.sqrt(mx * mx + mz * mz)
            local sx, sz = p.x - start.x, p.z - start.z
            if waited > 5 or sx * sx + sz * sz > 200 * 200 then
                return finish(false)        -- they stayed on the ledge or walked away
            end
            if moved < 2 then
                return
            end
            last = p
            local ax, az = mx / moved, mz / moved
            local feet = p.y - eye
            local ahead = {x = p.x + ax * (radius + 30), y = feet + 40, z = p.z + az * (radius + 30)}
            if engine.floor_below(ahead, 80) then
                return                      -- floor ahead: not over the edge
            end
            ahead.y = feet - 50
            local below = engine.floor_below(ahead, options.depth or 1500, radius + 20)
            if not below then
                return                      -- the map's edge: nothing below to land on
            end
            -- A real ledge is open air: no wall ahead, and nothing solid between them and the
            -- floor below (else that floor is under the one they stand on).
            if physics.raycast({x = p.x, y = feet + 50, z = p.z}, {x = ahead.x, y = feet + 50, z = ahead.z})
                    or physics.raycast({x = ahead.x, y = feet + 40, z = ahead.z},
                                       {x = ahead.x, y = below + 20, z = ahead.z}) then
                return
            end
            from, dx, dz = p, ax, az
            x, z = p.x, p.z
            engine.set_movement(false)
            return
        end
        time = time + dt
        local feet = from.y - eye - gravity * time * time / 2
        if speed > 0 then
            -- On the way they go unless a wall is that close ahead (at knee and eye height):
            -- then they drop straight down.
            local nx, nz = x + dx * speed * dt, z + dz * speed * dt
            for _, height in ipairs({50, eye}) do
                if physics.raycast({x = x, y = feet + height, z = z},
                                   {x = nx + dx * radius, y = feet + height, z = nz + dz * radius}) then
                    speed = 0
                end
            end
            if speed > 0 then
                x, z = nx, nz
            end
        end
        -- The floor under them, from below the ledge they left down to where they are now.
        -- Walkable floor stops short of walls (the player's radius): look that far to the side
        -- too, and land on its nearest point.
        local floor, fx, fz = engine.floor_below({x = x, y = from.y - eye - 50, z = z},
                                                 math.max(10, from.y - eye - 40 - feet), radius + 20)
        if floor and feet <= floor then
            engine.teleport({x = fx, y = floor + eye, z = fz})
            return finish(true)
        end
        engine.teleport({x = x, y = feet + eye, z = z})
        if time > 3 then
            engine.teleport(from)           -- nothing below: back onto the ledge
            finish(false)
        end
    end
    step = function(dt)   -- an error ends the fall, so they never stay held
        local ok, err = pcall(tick, dt)
        if not ok then
            log("boz: fall: " .. tostring(err))
            finish(false)
        end
    end
    events.on("frame", step)
    return true
end

--- True while the player may walk; set_movement(false) holds them where they stand, and
--- set_movement(false, false) holds their view too.
function Player:movement() return engine.movement() end
function Player:set_movement(on, look) return engine.set_movement(on, look) end

--- True while down (last stand).
function Player:downed() return engine.downed() end
--- Kills the player.
function Player:kill() return engine.kill() end
--- True while the player takes no damage.
function Player:god() return engine.god() end
--- The stance ("standing", "crouching", "prone", "downed"), and setting it.
function Player:stance() return engine.stance() end
function Player:set_stance(name) return engine.set_stance(name) end
--- A movement speed by name (boz.engine.player.SPEEDS), and setting it.
function Player:speed(name) return engine.speed(name) end
function Player:set_speed(name, value) return engine.set_speed(name, value) end
--- A stat by name ("STAT_ZOMBIESKILLED", ...; boz.stats), and adding to it.
function Player:stat(name) return require("boz.game.stats").get(name) end
function Player:add_stat(name, amount) return require("boz.game.stats").add(name, amount) end
--- The zone it is in (boz.Zone), or nil.
function Player:zone() return self:_in(require("boz.objects.zone")) end
--- The sector it is in (boz.Sector), or nil.
function Player:sector() return self:_in(require("boz.objects.sector")) end

function Player:_in(class)
    for _, area in ipairs(require("boz.objects.runtime").each(class)) do
        if area:contains(self) then
            return area
        end
    end
    return nil
end

--- Shows a line of text on the HUD for seconds (default 3).
function Player:message(text, seconds) return require("boz.systems.hud").message(text, seconds) end

return Player
