-- boz.Dropdown: a drop of yours. Players walking off its Ledge fly down onto its Landing (the
-- game's own ledge drop, set up by the build); with "Zombies jump here too" zombies take it as
-- well. A player coming down opens its "Opens zones" zones, as a door would. Extend it:
--
--   local Chute = boz.Dropdown:extend("Chute")
--   function Chute:on_dropped(player) player:message("Down the chute") end
--   return Chute
--
-- Events: on_dropped(player) when a player lands.

local Prefab = require("boz.objects.prefab")

---@class boz.Dropdown : boz.Prefab
local Dropdown = Prefab:extend("Dropdown")

--- Its Landing box: a player came down. Opens its zones. (Extending on_enter: call this too.)
function Dropdown:on_enter(who, volume)
    if string.lower(volume or "") ~= "landing" or not who or who.zombie then
        return
    end
    self:dropped(who)
end

--- A player came down it: opens its zones and tells scripts.
function Dropdown:dropped(player)
    for _, zone in ipairs(self:zones()) do
        zone:open()
    end
    self:_emit("dropped", player)
end

--- The zones it opens (its "Opens zones" link).
function Dropdown:zones()
    return self:links("zones")
end

return Dropdown
