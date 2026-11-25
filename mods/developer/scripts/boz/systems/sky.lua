-- boz.sky: the map's sky (World tab, Sky). Every sky of the map comes with it, so scripts can
-- switch between them; the sky material (on the sky box, skylights, windows) then shows the new one.
--
--   boz.sky.set("night")        -- switch the sky everywhere (co-op: on every game)
--   boz.sky.get()               -- "night"
--   boz.sky.list()              -- {"day", "night"}
--
-- game: a sky material (shader skyboxQuad) samples the cube texture in CIwMaterial.texture0.

local sky = {}

local core = require("boz.engine.core")
local resources = require("boz.engine.resources")
local net = require("boz.engine.net")

local TEXTURE = core.offset("CIwMaterial", "texture0")

local current = nil   -- the sky scripts switched to (nil: as built)

local function data()
    local ok, world = pcall(require, "boz.world_data")
    return ok and type(world) == "table" and world.skies or {names = {}, used = {}}
end

--- The map's skies (names).
function sky.list()
    local out = {}
    for _, name in ipairs(data().names or {}) do out[#out + 1] = name end
    return out
end

--- The sky showing now: the last one set, else the one the map's sky surfaces use.
function sky.get()
    return current or (data().used or {})[1]
end

local function apply(name)
    local cube = resources.find("boz_sky_" .. name, "CIwTexture")
    if not cube then
        return false
    end
    for _, used in ipairs(data().used or {}) do
        local material = resources.find("boz_sky_" .. used .. "_mat", "CIwMaterial")
        if material then
            game.write("ptr", material + TEXTURE, cube)
        end
    end
    current = name
    return true
end

--- Switches every sky surface to the sky `name` (one of sky.list()). Returns true when done.
function sky.set(name)
    if type(name) ~= "string" then
        error("boz.sky.set takes a sky's name", 2)
    end
    local known = false
    for _, sky_name in ipairs(sky.list()) do known = known or sky_name == name end
    if not known then
        error("the map has no sky " .. string.format("%q", name) .. " (World tab, Sky)", 2)
    end
    if net.route("sky", {name = name}) == "skip" then
        return true
    end
    return apply(name)
end

net.op("sky", function(args) apply(args.name) end)

--- A new level: its skies start as built.
function sky.reset()
    current = nil
end

return sky
