-- boz.walkable: the walkable areas painted and named in the editor (World tab, Walkable paint).
-- Closed, players and zombies cannot walk there. Each starts as the editor says.
--
--   boz.walkable.open("bridge")       -- (co-op: on every game)
--   boz.walkable.close("bridge")
--   boz.walkable.is_open("bridge")    -- true
--   boz.walkable.list()               -- {"bridge", "tunnel"}
--
-- game: polygons tagged with the name's hash (NavMesh_SetTagOpen, as doors do).

local walkable = {}

local net = require("boz.engine.net")
local objects = require("boz.engine.objects")

local state = {}   -- lower name -> open now
local caught = {}  -- lower name -> {entity -> where it was when the area closed}

local CAUGHT_REACH = 150   -- centimetres a zombie slides on before it stops

-- The map's areas: name -> {open = starts open, box = its bounds (min x, y, z, max x, y, z)}.
local function data()
    local ok, world = pcall(require, "boz.world_data")
    return ok and type(world) == "table" and world.walkable or {}
end

local function find(name, what)
    if type(name) ~= "string" then
        error("boz.walkable." .. what .. " takes a walkable area's name", 3)
    end
    for known, area in pairs(data()) do
        if known:lower() == name:lower() then
            return known, area.open
        end
    end
    error("the map has no walkable area " .. string.format("%q", name) ..
          " (World tab, Walkable paint)", 3)
end

local function coordinates(position)
    return position[1] or position.x, position[2] or position.y, position[3] or position.z
end

-- A zombie on an area that closes stops, and the game's crowd never starts it again: the ones
-- caught are put back on the navmesh when the area opens.
local function remember(name)
    local box, found = data()[name] and data()[name].box, {}
    for _, zombie in ipairs(box and require("boz").zombies() or {}) do
        local position = zombie:position()
        if position then
            local x, y, z = coordinates(position)
            if x >= box[1] and x <= box[4] and z >= box[3] and z <= box[6]
                    and y >= box[2] - 100 and y <= box[5] + 200 then
                found[zombie.entity] = {x, y, z}
            end
        end
    end
    caught[name:lower()] = found
end

local function release(name)
    local found = caught[name:lower()]
    caught[name:lower()] = nil
    if not found or next(found) == nil then
        return
    end
    for _, zombie in ipairs(require("boz").zombies()) do
        local was, position = found[zombie.entity], zombie:position()
        if was and position then
            local x, y, z = coordinates(position)
            if (x - was[1]) ^ 2 + (y - was[2]) ^ 2 + (z - was[3]) ^ 2 < CAUGHT_REACH ^ 2 then
                zombie:teleport({x = x, y = y, z = z})
            end
        end
    end
end

local function apply(name, open)
    if not objects.set_navmesh(name, open) then
        return false
    end
    local changed = state[name:lower()] ~= open
    state[name:lower()] = open
    if changed and net.runs_logic() then   -- the host moves the zombies
        if open then release(name) else remember(name) end
    end
    return true
end

local function set(name, open, what)
    name = find(name, what)
    if net.route("walkable", {name = name, open = open}) == "skip" then
        return true
    end
    return apply(name, open)
end

--- The map's walkable areas (names).
function walkable.list()
    local out = {}
    for name in pairs(data()) do out[#out + 1] = name end
    table.sort(out)
    return out
end

--- Lets players and zombies walk on the area. Returns true when done (false outside a match).
function walkable.open(name) return set(name, true, "open") end

--- Shuts the area: nobody walks onto it. Returns true when done (false outside a match).
function walkable.close(name) return set(name, false, "close") end

--- True while the area can be walked on.
function walkable.is_open(name)
    local known, starts = find(name, "is_open")
    local open = state[known:lower()]
    if open == nil then return starts end
    return open
end

net.op("walkable", function(args) apply(args.name, args.open) end)

--- A new level: every area as the editor says.
function walkable.reset()
    state, caught = {}, {}
    for name, area in pairs(data()) do
        if objects.set_navmesh(name, area.open) then state[name:lower()] = area.open end
    end
end

return walkable
