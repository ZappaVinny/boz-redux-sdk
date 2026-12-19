-- boz.engine.weapons: the local player's weapons during a match: the one in hand, ammo, live stats,
-- giving weapons, and events when weapons are equipped, given, fired and reloaded.
--
--   local weapons = require("boz.engine.weapons")
--   local gun = weapons.current()               -- nil outside a match
--   if gun then gun:set_ammo(gun:clip_size(), 999) end
--   weapons.give("thundergun")    weapons.upgrade("mp40")    weapons.take("mp40")
--   weapons.on_event(function(event, name) print(event .. " " .. name) end)
--
-- Weapons are named as in the editor's Weapons tab ("mp40", or "0x..." for an unnamed one).
-- Changes made here last for the match; the Weapons tab changes the weapons for good.
--
-- game: WeaponManager_FindWeapon, CWeaponManager::GiveWeapon, SUBJECT_WEAPON_EQUIPPED

local core = require("boz.engine.core")
local hash = require("boz.engine.hash")
local components = require("boz.engine.components")

local weapons = {}
-- The slots: primary (in hand), secondary, melee, grenade, tactical (monkey bomb, Gersch, ...);
-- grenades and tactical grenades left (gamedef CWeaponManager).
local function wm(field) return core.offset("CWeaponManager", field) end
local function pw(field) return core.offset("CPlayerWeapon", field) end
weapons.SLOTS = {primary = wm("primary"), secondary = wm("secondary"), melee = wm("melee"),
                 grenade = wm("grenade"), tactical = wm("tactical")}
local GRENADES, TACTICALS = wm("grenades"), wm("tacticals")
local MANAGER_PLAYER = wm("player")
local MANAGER_IN_HAND = wm("primary")
local WEAPON_NAME = pw("m_name")
local WEAPON_UPGRADE = pw("Upgrade")   -- the Pack-a-Punched weapon's name hash
local CLIP, RESERVE = pw("clip"), pw("reserve")
local CLIP_SIZE, RESERVE_SIZE = pw("m_clipSize"), pw("m_ammoSize")
local FIRE_RATE = pw("autoROF")
local DAMAGE, LIMB_DAMAGE = pw("damage"), pw("limbDamage")
local PROJECTILE, LAUNCH_FORCE = pw("m_projectileName"), pw("m_projectileLaunchForce")

local names = {}        -- hash -> name, for the weapons the map knows

--- Tell boz.weapons the names of weapons (the map's world data does this for its weapons).
function weapons.know(list)
    for _, name in ipairs(list or {}) do
        names[hash.name(name)] = name
    end
end

local function name_of(name_hash)
    return names[name_hash] or string.format("0x%08x", name_hash)
end

--- A weapon's name from its hash ("0x..." when boz.weapons does not know it: weapons.know).
function weapons.name(name_hash)
    return name_of(name_hash)
end

--- The local player's weapon manager, or nil outside a match.
function weapons.manager()
    local player = require("boz.engine.map").player()
    if not player then
        return nil
    end
    -- On a child of the player entity: it points back at the player.
    local only, count = nil, 0
    for manager in components.each("CWeaponManager") do
        if game.read("ptr", manager + MANAGER_PLAYER) == player then
            return manager
        end
        only, count = manager, count + 1
    end
    return count == 1 and only or nil
end

local Weapon = {}
Weapon.__index = Weapon

local function handle(pointer)
    if not pointer or pointer == 0 then
        return nil
    end
    local name_hash = game.read("u32", pointer + WEAPON_NAME)
    return setmetatable({pointer = pointer, hash = name_hash, name = name_of(name_hash)}, Weapon)
end

--- The name of its Pack-a-Punched version, or nil when it has none.
function Weapon:upgrade_name()
    local up = game.read("u32", self.pointer + WEAPON_UPGRADE)
    return up ~= 0 and name_of(up) or nil
end

local upgrades, upgrades_for = {}, nil   -- name hashes weapons upgrade into, per weapon manager

--- True for a Pack-a-Punched weapon (one another weapon of the map upgrades into).
function Weapon:upgraded()
    local manager = weapons.manager()
    if upgrades_for ~= manager then
        upgrades, upgrades_for = {}, manager
    end
    if not upgrades[self.hash] then
        -- Not known yet: look again (weapons given since the last look are new components).
        for weapon in components.each("CPlayerWeapon") do
            local up = game.read("u32", weapon + WEAPON_UPGRADE)
            if up ~= 0 then upgrades[up] = true end
        end
    end
    return upgrades[self.hash] == true
end

--- Rounds in the clip and spare rounds; the most each can hold.
function Weapon:clip() return game.read("u32", self.pointer + CLIP) end
function Weapon:reserve() return game.read("u32", self.pointer + RESERVE) end
function Weapon:clip_size() return game.read("u32", self.pointer + CLIP_SIZE) end
function Weapon:reserve_size() return game.read("u32", self.pointer + RESERVE_SIZE) end

--- Sets the rounds in the clip and in reserve (nil keeps one). Returns the weapon.
function Weapon:set_ammo(clip, reserve)
    if clip then game.write("u32", self.pointer + CLIP, clip) end
    if reserve then game.write("u32", self.pointer + RESERVE, reserve) end
    return self
end

--- Fire rate in rounds per minute (automatic fire modes).
function Weapon:fire_rate() return game.read("u32", self.pointer + FIRE_RATE) end

--- Sets the fire rate for this match. Returns the weapon.
function Weapon:set_fire_rate(rounds_per_minute)
    game.write("u32", self.pointer + FIRE_RATE, rounds_per_minute)
    return self
end

--- Damage per hit: head, torso, limbs.
function Weapon:damage()
    return game.read("u32", self.pointer + DAMAGE + 4), game.read("u32", self.pointer + DAMAGE + 8),
        game.read("u32", self.pointer + LIMB_DAMAGE)
end

--- Sets the damage per hit for this match (nil keeps one). Returns the weapon.
function Weapon:set_damage(head, torso, limbs)
    if head then game.write("u32", self.pointer + DAMAGE + 4, head) end
    if torso then game.write("u32", self.pointer + DAMAGE + 8, torso) end
    if limbs then game.write("u32", self.pointer + LIMB_DAMAGE, limbs) end
    return self
end

--- The projectile it fires (a launcher: name hash), and changing it for this match (one of
--- your projectiles by name, or a game projectile's name or hash). Returns the weapon.
function Weapon:projectile() return game.read("u32", self.pointer + PROJECTILE) end
function Weapon:set_projectile(name)
    local fx = require("boz.game.effects").known()[name]
    game.write("u32", self.pointer + PROJECTILE, fx and fx.hash or hash.of(name))
    return self
end

--- Its gun model entity while it is in hand (skeleton, bones such as "tag_flash", its state
--- machine): the animated child of the player's arms. Else the weapon's own entity.
function Weapon:entity()
    local entities = require("boz.engine.entities")
    if self:in_hand() then
        local gun = require("boz.engine.animation").view_model()
        if gun then return gun end
    end
    return entities.of_component(self.pointer)
end

--- Plays one of its animations now: an extra clip made in the Weapons tab ("charge") or one of
--- the game's states ("reloading"); blend: seconds of cross-fade. The gun and the arms play it
--- (each that has it). True when one did.
function Weapon:play(clip, blend)
    return require("boz.engine.animation").play_machines({self.name .. "_gun", self.name .. "_arms"},
        clip, blend)
end

--- True while this is the weapon in hand.
function Weapon:in_hand()
    local manager = weapons.manager()
    return manager ~= nil and game.read("ptr", manager + MANAGER_IN_HAND) == self.pointer
end

--- Ends whatever animation it plays: back to idle (before it shoots again, say).
function Weapon:stop_animation()
    return require("boz.engine.animation").stop({self.name .. "_gun", self.name .. "_arms"})
end

--- Whenever weapon `name` would play animation `state` ("reloading", "shooting", ...), plays
--- `replacement` instead (an extra clip of it, or a function(state) returning a clip name or
--- nil to keep the game's). Returns a handle for animation.on_play.
function weapons.replace_animation(name, state, replacement)
    local animation = require("boz.engine.animation")
    local machines = {[hash.of(name .. "_gun")] = true, [hash.of(name .. "_arms")] = true}
    local wanted = hash.of(state)
    return animation.on_play(function(machine, playing)
        if machines[machine] and playing == wanted then
            if type(replacement) == "function" then
                return replacement(state)
            end
            return replacement
        end
    end)
end

local projectile_firing, firing_hooked = {}, false

--- Weapons whose shots launch their projectile instead of bullets, whatever their fire mode
--- (the Weapons tab's "Fires its projectile": entries {name, fires_projectile}); also
--- weapons.set_fires_projectile(name, on) during a match.
function weapons.fire_projectiles(list)
    for _, entry in ipairs(list or {}) do
        if entry.fires_projectile then
            weapons.set_fires_projectile(entry.name, true)
        end
    end
end

function weapons.set_fires_projectile(name, on)
    projectile_firing[hash.of(name)] = on and true or nil
    if on and not firing_hooked then
        firing_hooked = true
        -- One shot's bullets (fire type 0) become the weapon's projectile (fire type 1's launch).
        hook.add(core.sym("PlayerWeapon_ShootBullets"), {before = function(call)
            local shooter = call:arg(1)
            local data = core.call("PlayerWeapon_Data", shooter)
            local projectile = data ~= 0 and game.read("u32", data + PROJECTILE) or 0
            if projectile ~= 0 and projectile_firing[game.read("u32", data + WEAPON_NAME)] then
                if game.read("f32", data + LAUNCH_FORCE) <= 0 then
                    -- A gun has no launch force of its own: the projectile's speed.
                    local speed = 3000
                    for _, entry in pairs(require("boz.game.effects").known()) do
                        if entry.hash == projectile and entry.speed then speed = entry.speed end
                    end
                    game.write("f32", data + LAUNCH_FORCE, speed)
                end
                core.call("PlayerWeapon_ShootProjectile", shooter, 0)
                call:skip()
            end
        end})
    end
end

--- Swaps the gun in hand with the other one at once (what the switch key does, without waiting
--- for the animation to allow it). Returns false when the player has no other gun.
function weapons.swap()
    local manager = weapons.manager()
    local other = manager and game.read("ptr", manager + weapons.SLOTS.secondary) or 0
    if other == 0 then
        return false
    end
    local equip = core.sym("CWeaponManager::EquipWeapon")
    game.call(equip, manager, 0, 1, 0)       -- the other slot emptied, so ...
    game.call(equip, manager, other, 0, 0)   -- ... the gun in hand moves there as the other comes up
    return true
end

local always_switch, switch_hooked = {}, false
local SWAP_REQUEST = 0x42   -- CInputManager: the swap waiting for the gun's animation

--- Weapons the switch key always swaps away from (the Weapons tab's "Can always switch":
--- entries {name, always_switch}); also weapons.set_always_switch(name, on) during a match.
function weapons.always_switch(list)
    for _, entry in ipairs(list or {}) do
        if entry.always_switch then
            weapons.set_always_switch(entry.name, true)
        end
    end
end

function weapons.set_always_switch(name, on)
    always_switch[hash.of(name)] = on and true or nil
    if on and not switch_hooked then
        switch_hooked = true
        -- The game only switches once the gun's animation says so (its "CanSwapWeapons" event):
        -- the Wunderwaffe's never does, as the original's power-up weapon.
        -- Every swap request (the switch key, a double tap or hold of the touch weapon button)
        -- goes through NotifySwapWeapons.
        hook.add(core.sym("CInputManager::NotifySwapWeapons"), {before = function(call)
            local gun = weapons.current()
            if gun and always_switch[gun.hash] and weapons.swap() then
                game.write("u8", call:arg(1) + SWAP_REQUEST, 0)   -- done: nothing left waiting
                call:skip()
            end
        end})
    end
end

--- The weapon in the player's hands, or nil.
function weapons.current()
    local manager = weapons.manager()
    return manager and handle(game.read("ptr", manager + MANAGER_IN_HAND)) or nil
end

--- The player's weapon called *name* (every weapon of the map is there, owned or not), or nil.
function weapons.get(name)
    local manager = weapons.manager()
    if not manager then
        return nil
    end
    return handle(core.call("WeaponManager_FindWeapon", manager, hash.of(name)))
end

local guarded = false

--- Makes equipping a weapon whose animations are not loaded (another map's: the AllWeapons
--- command, weapons.give) safe: the game looks its animation ids up in a missing state machine
--- (Anim_FindId through a null pointer); this answers "not found" (0xffff) instead.
--- weapons.give calls it.
function weapons.guard_missing_animations()
    if guarded then
        return
    end
    guarded = true
    hook.add(core.sym("Anim_FindId"), {before = function(call)
        if call:arg(3) == 0 then
            game.write("u16", call:arg(1), 0xffff)
            call:skip()
        end
    end})
end

--- Gives the player *name* and puts it in hand, with full ammo. Returns false outside a match
--- or when the map has no such weapon.
function weapons.give(name)
    local manager = weapons.manager()
    if not manager or not weapons.get(name) then
        return false
    end
    weapons.guard_missing_animations()
    core.call("CWeaponManager::GiveWeapon", manager, hash.of(name), 0, 1)
    return true
end

--- The slot a weapon the player holds is in ("primary", "secondary", ...), or nil.
function weapons.slot_of(name)
    local manager = weapons.manager()
    if not manager then
        return nil
    end
    local wanted = hash.of(name)
    for slot, offset in pairs(weapons.SLOTS) do
        local pointer = game.read("ptr", manager + offset)
        if pointer ~= 0 and game.read("u32", pointer + WEAPON_NAME) == wanted then
            return slot
        end
    end
    return nil
end

local SLOT_INDEX = {primary = 0, secondary = 1, melee = 2, grenade = 3, tactical = 4}

--- Takes a weapon away from the player. The one in hand: the other gun comes up (false when it
--- is the only gun); grenades and tactical: none left (the slot keeps the kind, with 0). Returns
--- true when taken.
function weapons.take(name)
    local manager, slot = weapons.manager(), weapons.slot_of(name)
    if not manager or not slot or slot == "melee" then
        return false
    end
    local equip = core.sym("CWeaponManager::EquipWeapon")
    if slot == "primary" then
        local other = game.read("ptr", manager + weapons.SLOTS.secondary)
        if other == 0 then
            return false
        end
        game.call(equip, manager, other, 0, 0)     -- the other gun into the hand ...
    end
    game.call(equip, manager, 0, slot == "primary" and 1 or SLOT_INDEX[slot], 0)   -- ... and its slot emptied
    return true
end

--- Pack-a-Punches a weapon the player holds (the upgraded version replaces it in its slot, full
--- ammo), as the machine does but free and at once. Returns false when it has no upgrade.
function weapons.upgrade(name)
    local manager, slot = weapons.manager(), weapons.slot_of(name)
    local gun = slot and weapons.slot(slot)
    local up = gun and game.read("u32", gun.pointer + WEAPON_UPGRADE) or 0
    if not manager or up == 0 or (slot ~= "primary" and slot ~= "secondary") then
        return false
    end
    core.call("CWeaponManager::GiveWeapon", manager, up, SLOT_INDEX[slot], 1)
    -- Into the hand, the replaced gun drops to an empty secondary slot: the upgrade replaces it.
    if slot == "primary" and game.read("ptr", manager + weapons.SLOTS.secondary) == gun.pointer then
        core.call("CWeaponManager::EquipWeapon", manager, 0, 1, 0)
    end
    return true
end

--- The weapon in a slot ("primary" = in hand, "secondary", "melee", "grenade", "tactical"), or nil.
function weapons.slot(name)
    local manager, offset = weapons.manager(), weapons.SLOTS[name]
    if not manager or not offset then
        return nil
    end
    return handle(game.read("ptr", manager + offset))
end

--- The player's weapons by slot: {primary = weapon, secondary = ..., ...} (empty slots left out).
function weapons.owned()
    local out = {}
    for name in pairs(weapons.SLOTS) do
        out[name] = weapons.slot(name)
    end
    return out
end

--- Grenades and tactical grenades (monkey bombs, Gersch devices, ...) the player has.
function weapons.grenades()
    local manager = weapons.manager()
    if not manager then
        return nil
    end
    return game.read("u32", manager + GRENADES), game.read("u32", manager + TACTICALS)
end

--- Sets the grenades (and tactical grenades; nil keeps one).
function weapons.set_grenades(grenades, tacticals)
    local manager = weapons.manager()
    if not manager then
        return false
    end
    if grenades then game.write("u32", manager + GRENADES, grenades) end
    if tacticals then game.write("u32", manager + TACTICALS, tacticals) end
    return true
end

--- Refills every weapon and the grenades (what max ammo does), or one weapon by name.
function weapons.refill(name)
    local manager = weapons.manager()
    if not manager then
        return false
    end
    if name then
        core.call("WeaponManager_RefillWeapon", manager, hash.of(name))
    else
        core.call("WeaponManager_RefillAll", manager)
    end
    return true
end

--- A field of the weapon's CPlayerWeapon by name (boz.reflect: m_clipSize, m_spreadMin, ...).
function Weapon:get(field)
    return require("boz.engine.reflect").get(self.pointer, "CPlayerWeapon", field)
end

--- Sets a field of the weapon's CPlayerWeapon for this match. Returns true, or false and why.
function Weapon:set(field, value)
    return require("boz.engine.reflect").set(self.pointer, "CPlayerWeapon", field, value)
end

--- Every field of the weapon's CPlayerWeapon.
function Weapon:fields()
    return require("boz.engine.reflect").dump(self.pointer, "CPlayerWeapon")
end

local listeners = {}
local hooked = false

local function emit(event, name, data)
    for fn in pairs(listeners) do
        core.safely("boz.weapons: " .. event .. " listener", fn, event, name, data or {})
    end
end

local function is_players(manager)
    return manager ~= 0 and manager == weapons.manager()
end

local function fired()
    local gun = weapons.current()
    if gun then
        emit("fired", gun.name, {clip = gun:clip()})
    end
end

local function install()
    hooked = true
    hook.add(core.sym("CWeaponManager::GiveWeapon"), {before = function(call)
        if is_players(call:arg(1)) then
            emit("given", name_of(call:arg(2)))
        end
    end})
    hook.add(core.sym("CWeaponManager::EquipWeapon"), {before = function(call)
        local manager, weapon, slot = call:arg(1), call:arg(2), call:arg(3)
        if slot == 0 and weapon ~= 0 and is_players(manager)
                and game.read("ptr", manager + MANAGER_IN_HAND) ~= weapon then
            emit("equipped", name_of(game.read("u32", weapon + WEAPON_NAME)))
        end
    end})
    for _, fire in ipairs({"CPlayerController::FireWeapon", "CPlayerController::FireWeaponAimed",
                           "CPlayerController::FireWeaponAlternate"}) do
        hook.add(core.sym(fire), {before = fired})
    end
    hook.add(core.sym("CWeaponManager::SetReloading"), {before = function(call)
        if call:arg(2) ~= 0 and is_players(call:arg(1)) then
            local gun = weapons.current()
            if gun then
                emit("reloaded", gun.name)
            end
        end
    end})
end

--- Calls fn(event, weapon name, data) on "equipped", "given", "fired" (data.clip: rounds left
--- before the shot) and "reloaded" of the local player's weapons. Returns a handle for off().
function weapons.on_event(fn)
    if not hooked then
        install()
    end
    listeners[fn] = true
    return fn
end

--- Stops a handler on_event() returned.
function weapons.off(handle)
    listeners[handle] = nil
end

return weapons
