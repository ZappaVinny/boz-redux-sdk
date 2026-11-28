-- boz.engine.pieces: the map's interactive pieces: mystery boxes, perk machines, doors, traps, wall buys,
-- Pack-a-Punch, power switches, barricades, landers, turrets, flingers, teleporters, ...
--
--   for box in pieces.each("CMysteryBox") do log(box:get("m_Cost")) end
--   local box = pieces.active_box()                 -- the box that is out
--   box:set("m_Cost", 500)
--   pieces.perks()[1]:use()                         -- as if the player pressed use there
--   pieces.doors()                                  -- every door, with :get("m_DoorState")
--
-- game: Poi_SendUse

local pieces = {}

local core = require("boz.engine.core")
local reflect = require("boz.engine.reflect")
local entities = require("boz.engine.entities")
local map = require("boz.engine.map")

pieces.CLASSES = {"CMysteryBox", "CPerk", "CDoor", "CTrap", "CTrapSwitch", "CWeaponChalkOutline",
                  "CPackAPunch", "CPowerSwitch", "CBarricade", "CLunarLander", "CLunarLanderStation",
                  "CTurret", "CFlinger", "CTeleporter", "CTeleportMainframe", "CCentrifuge", "CLighthouse",
                  "CRocketLauncher", "CMonkeyLander", "CZipLine", "CEasterEgg"}

--- A door's m_DoorState when it is open.
pieces.DOOR_OPEN = 2

local Piece = {}
Piece.__index = Piece

local function make(entity, class_name, component)
    return setmetatable({entity = entity, class = class_name, component = component}, Piece)
end

--- A field of its component (by name).
function Piece:get(field)
    return reflect.get(reflect.object(self.component, self.class), self.class, field)
end

--- Sets a field of its component. Returns true, or false and why.
function Piece:set(field, value)
    return reflect.set(reflect.object(self.component, self.class), self.class, field, value)
end

--- Every field and its value.
function Piece:fields()
    return reflect.dump(reflect.object(self.component, self.class), self.class)
end

--- Its position {x, y, z}.
function Piece:position()
    return entities.position(self.entity)
end

--- Its name hash (what the World tab named it, hashed).
function Piece:name_hash()
    return entities.name_hash(self.entity)
end

--- Uses it as the player would (the game charges the cost and does the rest). Returns true when
--- the use was sent.
function Piece:use()
    local before = map.set_nearest_poi(self.entity)
    if not before then
        return false
    end
    core.call("Poi_SendUse", 0, 0)
    map.set_nearest_poi(before)
    return true
end

-- The fields that hold what using a piece costs (all zeroed for a free use).
local COSTS = {CDoor = {"m_Cost"}, CMysteryBox = {"m_Cost", "m_FireSaleCost"}, CPackAPunch = {"m_Cost"},
               CPerk = {"m_perkSinglePCost", "m_perkMultiPCost"}, CTurret = {"m_Cost"},
               CLunarLander = {"m_Cost"}, CTrapSwitch = {"m_Cost"}, CWeaponChalkOutline = {"m_cost", "m_ammoCost", "m_upgradedAmmoCost"}}

--- What using it costs (points), or nil for a piece without a cost.
function Piece:cost()
    local fields = COSTS[self.class]
    return fields and self:get(fields[1]) or nil
end

local UNKNOWN_COST = 50000      -- credit for a piece whose cost is not a reflected field
local FREE_SECONDS = 3          -- traps charge a while after the use

local pending, watching = {}, false

local function run_pending()
    local score = require("boz.engine.score")
    for i = #pending, 1, -1 do
        local job = pending[i]
        job.frames = job.frames + 1
        if job.frames == 2 then
            score.free_purchases(FREE_SECONDS)
            job.piece:use()
        elseif job.frames >= 5 then
            score.add(-job.credit)
            table.remove(pending, i)
        end
    end
end

--- Uses it for free: opens a door, buys the perk, spins the box, buys the wall weapon, switches
--- a trap on, ... without the player losing points (purchases are free for a few seconds around
--- the use). Returns true when queued.
function Piece:use_free()
    local score = require("boz.engine.score")
    if not score.get() then
        return false
    end
    local credit = self:cost() or UNKNOWN_COST
    score.add(credit)
    table.insert(pending, {piece = self, credit = credit, frames = 0})
    if not watching then
        watching = true
        events.on("frame", run_pending)
    end
    return true
end

local SWITCH_TRAPS, SWITCH_TRAPS_END = core.offset("CTrapSwitch", "traps"), core.offset("CTrapSwitch", "trapsEnd")
local TRAP_MACHINE = core.offset("CTrap", "machine")
local TRAP_RUNNING, TRAP_COOLING = 1, 2

--- True while a trap of the trap switch (its entity) runs or cools down. The game only takes the
--- prompt's use button away then; its own check lets a single trap through.
function pieces.trap_switch_busy(entity)
    local component = entity ~= 0 and reflect.component(entity, "CTrapSwitch")
    if not component then
        return false
    end
    local switch = reflect.object(component, "CTrapSwitch")
    local at, stop = game.read("ptr", switch + SWITCH_TRAPS), game.read("ptr", switch + SWITCH_TRAPS_END)
    while at < stop do
        local trap = game.read("ptr", at)
        local state = trap ~= 0 and core.call("CIsStateMachine::GetState", trap + TRAP_MACHINE)
        if state == TRAP_RUNNING or state == TRAP_COOLING then
            return true
        end
        at = at + 4
    end
    return false
end

--- Sends the piece's entity an event (boz.entities.send): "SUBJECT_MB_SPAWN", ...
function Piece:send(event, a, b)
    return entities.send(self.entity, event, a, b)
end

--- A mystery box: brings it out here (SUBJECT_MB_SPAWN) or puts it away (SUBJECT_MB_DESPAWN: it
--- leaves with its own animation once nobody is using it; m_IsDespawning).
function Piece:spawn_box() return self:send("SUBJECT_MB_SPAWN") end
function Piece:despawn_box() return self:send("SUBJECT_MB_DESPAWN") end

--- A mystery box's weapons (name hashes; m_Weapons).
function Piece:box_weapons()
    return self:get("m_Weapons") or {}
end

--- Adds a weapon (name or hash) to a mystery box's pool (SUBJECT_MB_ADD_WEAPON), or takes one out
--- (SUBJECT_MB_REMOVE_WEAPON). The map's own pool is the Weapons tab's; this lasts the match.
function Piece:add_box_weapon(weapon)
    return self:send("SUBJECT_MB_ADD_WEAPON", require("boz.engine.hash").of(weapon))
end
--- Takes a weapon out of a mystery box's pool (SUBJECT_MB_REMOVE_WEAPON).
function Piece:remove_box_weapon(weapon)
    return self:send("SUBJECT_MB_REMOVE_WEAPON", require("boz.engine.hash").of(weapon))
end

--- Pack-a-Punch: brings it out (SUBJECT_PACKAPUNCH_SPAWN) or puts it away.
function Piece:spawn_pack_a_punch() return self:send("SUBJECT_PACKAPUNCH_SPAWN") end
function Piece:despawn_pack_a_punch() return self:send("SUBJECT_PACKAPUNCH_DESPAWN") end

--- A barricade: puts one board back (SUBJECT_BARRICADE_FIX).
function Piece:fix_barricade() return self:send("SUBJECT_BARRICADE_FIX") end

--- A door: true once it is open.
function Piece:is_open()
    return self:get("m_DoorState") == pieces.DOOR_OPEN
end

local door_openers = {}   -- fn() -> count: doors of scripts' own (boz.Debris) to open too

--- Also opens these with open_all_doors: fn() opens its own doors and returns how many.
function pieces.on_open_all_doors(fn)
    table.insert(door_openers, fn)
end

--- Opens every closed door for free (the game's, and scripts' own such as boz.Debris). Returns
--- how many were opened.
function pieces.open_all_doors()
    local opened = 0
    for door in pieces.each("CDoor") do
        if not door:is_open() then
            door:use_free()
            opened = opened + 1
        end
    end
    for _, fn in ipairs(door_openers) do
        local ok, count = pcall(fn)
        if ok then
            opened = opened + (tonumber(count) or 0)
        else
            log("boz: open_all_doors: " .. tostring(count))
        end
    end
    return opened
end

--- Moves the mystery box to another box spot (a piece of CMysteryBox, or the spot's entity name;
--- nil: a random other spot), putting the current one away. Returns true when sent, or false and
--- why.
function pieces.move_box(to)
    local current = pieces.active_box()
    if to == nil then
        local others = {}
        for box in pieces.each("CMysteryBox") do
            if not current or box.entity ~= current.entity then
                table.insert(others, box)
            end
        end
        if #others == 0 then
            return false, "the map has no other box spot"
        end
        to = others[math.random(#others)]
    end
    local target = type(to) == "string" and pieces.of(to, "CMysteryBox") or to
    if not target then
        return false, "no box spot " .. tostring(to)
    end
    if current and current.entity ~= target.entity then
        current:despawn_box()
    end
    return target:spawn_box()
end

--- Fixes every barricade fully (like the carpenter, without the points).
function pieces.fix_all_barricades()
    for barricade in pieces.each("CBarricade") do
        for _ = 1, 6 do
            barricade:fix_barricade()
        end
    end
    return true
end

--- Iterates the pieces of a class: for piece in pieces.each("CPerk") do ... end
function pieces.each(class_name)
    local iterate = entities.each(class_name)
    return function()
        local entity, component = iterate()
        if entity then
            return make(entity, class_name, component)
        end
        return nil
    end
end

--- Every piece of a class, as a list.
function pieces.list(class_name)
    local out = {}
    for piece in pieces.each(class_name) do
        table.insert(out, piece)
    end
    return out
end

--- The piece of a class an entity has (or the entity called that name), or nil.
function pieces.of(target, class_name)
    local entity = type(target) == "string" and entities.find(target) or target
    if not entity then
        return nil
    end
    local component = entities.component(entity, class_name)
    return component and make(entity, class_name, component) or nil
end

--- Every piece of a kind: mystery boxes, perk machines, doors, traps, wall buys, power switches;
--- pack_a_punch() is the map's Pack-a-Punch machine (nil without one).
function pieces.boxes() return pieces.list("CMysteryBox") end
function pieces.perks() return pieces.list("CPerk") end
function pieces.doors() return pieces.list("CDoor") end
function pieces.traps() return pieces.list("CTrap") end
function pieces.wall_buys() return pieces.list("CWeaponChalkOutline") end
function pieces.pack_a_punch() return pieces.list("CPackAPunch")[1] end
function pieces.power_switches() return pieces.list("CPowerSwitch") end

--- The mystery box that is out now (m_IsActive), or nil.
function pieces.active_box()
    for box in pieces.each("CMysteryBox") do
        if box:get("m_IsActive") then
            return box
        end
    end
    return nil
end

--- Every piece of every kind: {[class] = count} for the classes the map has.
function pieces.summary()
    local out = {}
    for _, class_name in ipairs(pieces.CLASSES) do
        local n = #pieces.list(class_name)
        if n > 0 then
            out[class_name] = n
        end
    end
    return out
end

return pieces
