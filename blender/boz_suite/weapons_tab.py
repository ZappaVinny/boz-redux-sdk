"""The Weapons tab: the project's weapons, their properties, new and imported weapons, scripts.

The weapons come from the map's base level (bozkit.weapons reads its weapons group); the
project keeps its list in source/weapons/index.json and every changed, new or imported weapon in
source/weapons/<name>.json. Edits are saved as they are made; Build & Run applies them to the
map's weapons groups.

The tab's panels live in the Properties editor's scene tab of the Weapons workspace (as the Game
tab's forms do). The form rows are a collection rebuilt for the selected weapon; changing a row
writes the weapon's file.
"""
from __future__ import annotations

import json
from pathlib import Path

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       IntProperty, StringProperty)
from bpy.types import Operator, Panel, PropertyGroup, UIList

from . import game, link

from ._bozkit import hud_icons, library, maps, weapons as wp

WORKSPACE = "Weapons"
SCRIPT_TEMPLATE = '''-- {name}: a weapon script. self is the weapon: self.name, and the live weapon's
-- self:clip(), self:reserve(), self:set_ammo(clip, reserve), self:damage(),
-- self:set_damage(head, torso, limbs), self:fire_rate(), self:set_fire_rate(rpm).
-- Global variables (not local) are saved with the game.

-- The player got this weapon (wall buy, mystery box, boz.weapons.give).
function on_given()
end

-- The player took it in hand.
function on_equip()
end

-- Every shot (data.clip: rounds left before this one).
function on_fire(data)
end

-- A reload started.
function on_reload()
end
'''

_state: dict = {"levels": {}, "refreshing": False, "items": {}}


def level_weapons(level: str) -> list:
    """The game's weapons of a level (cached), [] without the asset library."""
    level = maps.gear(level)
    if level not in _state["levels"]:
        pack = game.game_pack()
        try:
            _state["levels"][level] = wp.read_level(pack, level) if pack is not None else []
        except (KeyError, OSError, ValueError, library.LibraryError):
            _state["levels"][level] = []
    return _state["levels"][level]


def base_level(context) -> str:
    return maps.gear(link.map_scene().boz.base)


def defs() -> dict:
    source = link.source_dir()
    try:
        return {d.name: d for d in wp.load_defs(source)} if source else {}
    except wp.WeaponError:
        return {}


def project_index(context) -> list[str]:
    """The project's weapon list; written the first time (the Colt alone for a map that does
    not start from a whole shipped level)."""
    source = link.source_dir()
    if source is None:
        return []
    try:
        index = wp.load_index(source)
    except wp.WeaponError:
        index = None
    if index is None:
        template = "kino" if link.map_scene().boz.inherit else "new"
        index = wp.default_index(level_weapons(base_level(context)), template)
        if level_weapons(base_level(context)):
            wp.save_index(source, index)
    return index


def game_weapon(level: str, name: str):
    target = wp.hash_of(name)
    return next((w for w in level_weapons(level) if w.name_hash == target), None)


def base_values(context, weapon_def) -> dict:
    """The values a weapon has before the project's changes (its game weapon's)."""
    level = weapon_def.level or base_level(context)
    found = game_weapon(level, weapon_def.source)
    return dict(found.values) if found else {f.key: f.default for f in wp.FIELDS}


def weapon_def(context, name: str):
    return defs().get(name) or wp.WeaponDef(name)


def wall_display(context, name: str, base: str):
    """(game model override, mesh of your own) a wall buy selling weapon *name* shows: a weapon
    with a model of its own shows it as the game will (its asset placed by the fit); a new weapon
    its base's model; an imported one its own map's."""
    from . import game
    weapon = weapon_def(context, name)
    asset = (weapon.model or {}).get("asset")
    if asset:
        from . import assets_tab, weapon_view
        data = bpy.data.meshes.get(f"BOZ wall weapon {name}")
        if data is not None:
            bpy.data.meshes.remove(data)       # the fit may have changed: made again
        data = assets_tab.build_mesh(asset, f"BOZ wall weapon {name}", unit_scale=1.0)
        if data is not None:
            data.transform(weapon_view.fit_matrix(weapon.model.get("fit") or {}))
            return None, data
    return game.weapon_model(weapon.level or base, weapon.source or name), None


def current_values(context, name: str) -> tuple[dict, dict]:
    """(values with the project's changes, the base values)."""
    weapon = weapon_def(context, name)
    base = base_values(context, weapon)
    values = dict(base)
    values.update(weapon.fields)
    return values, base


def save(context, weapon) -> None:
    source = link.source_dir()
    if source is None:
        return
    is_new = weapon.base and weapon.base != weapon.name
    if not weapon.fields and not weapon.level and not is_new and not weapon.script \
            and not weapon.model and not weapon.display and not weapon.sounds and not weapon.icon:
        wp.delete_def(source, weapon.name)
    else:
        wp.save_def(source, weapon)


def start_weapon() -> tuple[str, int]:
    source = link.source_dir()
    try:
        return wp.load_start(source) if source else (wp.DEFAULT_START, wp.DEFAULT_START_RESERVE)
    except wp.WeaponError:
        return wp.DEFAULT_START, wp.DEFAULT_START_RESERVE


def _start_reserve_changed(self, context):
    if _state["refreshing"] or link.source_dir() is None:
        return
    name, _reserve = start_weapon()
    wp.save_start(link.source_dir(), name, self.boz_start_reserve)


def label_of(context, name: str) -> str:
    found = game_weapon(base_level(context), name)
    return found.label if found else name


def used_items(context, kind: str) -> list:
    """What the level's weapons use for fields of *kind* ("sound", "effect"), named after the
    first weapon using each: a new weapon can take any of them."""
    key = (kind, base_level(context))
    if key not in _state["items"]:
        seen = {}
        for weapon in level_weapons(base_level(context)):
            for spec in wp.FIELDS:
                if spec.kind == kind:
                    value = weapon.values.get(spec.key) or 0
                    if value and value not in seen:
                        seen[value] = f"{weapon.label}: {spec.label}"
        _state["items"][key] = [("0", "None", "")] + [
            (str(value), text, "") for value, text in sorted(seen.items(), key=lambda kv: kv[1].lower())]
    return _state["items"][key]


NONE = "_none"   # Blender takes an empty identifier as a divider, not a choice


def projectile_items(context) -> list:
    """What a launcher can fire: your projectiles (Effects tab), then the ones the map's weapons
    fire (any other map's: name it in a script)."""
    from ._bozkit import fx
    source = link.source_dir()
    own = []
    try:
        own = [p["name"] for p in fx.load(source).get("projectiles", [])] if source else []
    except fx.FxError:
        pass
    key = ("projectiles", base_level(context), tuple(own))
    if key not in _state["items"]:
        items = [(NONE, "None", "")]
        items += [(wp.OWN_PROJECTILE_PREFIX + name, f"{name} (yours)", "One of your projectiles") for name in own]
        seen = {}
        for weapon in level_weapons(base_level(context)):
            value = weapon.values.get("m_projectileName") or 0
            if value and value not in seen:
                seen[value] = f"{weapon.label}'s projectile"
        items += [(f"0x{value:08x}", text, "") for value, text in sorted(seen.items(), key=lambda kv: kv[1].lower())]
        _state["items"][key] = items
    return _state["items"][key]


def projectile_choice(value) -> str:
    """A stored projectile (name or hash) as one of projectile_items' identifiers."""
    if not value:
        return NONE
    if isinstance(value, str) and (value.startswith(wp.OWN_PROJECTILE_PREFIX) or value.startswith("0x")):
        return value
    return f"0x{wp.hash_of(value):08x}"


def weapon_items(context, include_none=True, listed_only=False) -> list:
    """Weapons to choose from: the project's list first, then (unless *listed_only*) every other
    weapon of the map (Pack-a-Punch results are rarely listed)."""
    key = ("weapons", base_level(context), include_none, listed_only, tuple(project_index(context)))
    if key not in _state["items"]:
        names = list(project_index(context))
        if not listed_only:
            names = list(dict.fromkeys(names + [w.name for w in level_weapons(base_level(context))]))
        items = [(NONE, "None", "")] if include_none else []
        items += [(name, label_of(context, name), "") for name in names]
        _state["items"][key] = items
    return _state["items"][key]


def clear_caches() -> None:
    _state["items"].clear()


def _enum_items(self, context):
    spec = wp.FIELD_BY_KEY.get(self.key)
    if spec is None:
        return [("0", "-", "")]
    if spec.kind == "enum":
        key = ("enum", self.key)
        if key not in _state["items"]:
            _state["items"][key] = [(str(v), label, "") for v, label in spec.options]
        return _state["items"][key]
    if spec.kind == "weapon":
        return weapon_items(context)
    if spec.kind in ("sound", "effect"):
        return used_items(context, spec.kind)
    if spec.kind == "projectile":
        return projectile_items(context)
    return [("0", "-", "")]


def _row_value(row):
    spec = wp.FIELD_BY_KEY[row.key]
    if spec.kind == "int":
        return int(row.value_int)
    if spec.kind == "float":
        return round(float(row.value_float), 4)
    if spec.kind == "bool":
        return bool(row.value_bool)
    if spec.kind == "enum":
        return int(row.value_enum)
    if spec.kind in ("sound", "effect"):
        return int(row.value_enum)
    if spec.kind in ("weapon", "projectile"):
        return "" if row.value_enum == NONE else row.value_enum
    return None


def _row_changed(self, context):
    if _state["refreshing"]:
        return
    scene = link.map_scene()
    item = selected(scene)
    if item is None:
        return
    weapon = weapon_def(context, item.name)
    base = base_values(context, weapon)
    value = _row_value(self)
    original = base.get(self.key)
    if self.key == "Upgrade":
        same = (value or "") == (original or "")
    elif wp.FIELD_BY_KEY[self.key].kind == "projectile":
        same = wp.hash_of(value or 0) == wp.hash_of(original or 0)
    elif isinstance(value, float):
        same = abs(value - float(original or 0)) < 1e-4
    else:
        same = value == original
    if same:
        weapon.fields.pop(self.key, None)
    else:
        weapon.fields[self.key] = value
    save(context, weapon)
    self.changed = not same
    refresh_list(context, keep=item.name)


class BOZ_WeaponField(PropertyGroup):
    key: StringProperty()
    value_int: IntProperty(min=0, update=_row_changed)
    value_float: FloatProperty(precision=3, step=1, update=_row_changed)
    value_bool: BoolProperty(update=_row_changed)
    value_enum: EnumProperty(items=_enum_items, update=_row_changed)
    changed: BoolProperty()


def _selected_changed(self, context):
    refresh_fields(context)
    request_preview()


class BOZ_WeaponItem(PropertyGroup):
    label: StringProperty()
    status: StringProperty()   # game, edited, new, imported


def selected(scene):
    index = scene.boz_weapon_index
    return scene.boz_weapons[index] if 0 <= index < len(scene.boz_weapons) else None


def refresh_list(context, keep: str | None = None) -> None:
    scene = link.map_scene()
    keep = keep or (selected(scene).name if selected(scene) else None)
    all_defs = defs()
    _state["refreshing"] = True
    try:
        scene.boz_weapons.clear()
        start, reserve = start_weapon()
        scene.boz_start_reserve = reserve
        for name in project_index(context):
            item = scene.boz_weapons.add()
            item.name = name
            weapon = all_defs.get(name)
            item.label = label_of(context, name) if not (weapon and weapon.level) else \
                f"{name} ({weapon.level})"
            if name == start:
                item.label += "  (start)"
            if weapon is None:
                item.status = "game"
            elif weapon.level:
                item.status = "imported"
            elif weapon.base and weapon.base != weapon.name:
                item.status = "new"
            else:
                item.status = "edited"
        names = [item.name for item in scene.boz_weapons]
        if keep in names:
            scene.boz_weapon_index = names.index(keep)
        elif scene.boz_weapon_index >= len(names):
            scene.boz_weapon_index = max(0, len(names) - 1)
    finally:
        _state["refreshing"] = False


def _display_changed(self, context):
    if _state.get("refreshing"):
        return
    item = selected(link.map_scene())
    if item is None:
        return
    weapon = weapon_def(context, item.name)
    weapon.display = self.boz_weapon_display.strip()
    save(context, weapon)


def refresh_fields(context) -> None:
    scene = link.map_scene()
    item = selected(scene)
    _state["refreshing"] = True
    try:
        scene.boz_weapon_fields.clear()
        scene.boz_weapon_display = weapon_def(context, item.name).display if item else ""
        if item is not None:
            like = (weapon_def(context, item.name).icon or {}).get("like")
            try:
                scene.boz_icon_like = like or "BASE"
            except TypeError:
                pass
        if item is None:
            return
        values, base = current_values(context, item.name)
        changed = weapon_def(context, item.name).fields
        for spec in wp.FIELDS:
            row = scene.boz_weapon_fields.add()
            row.key = spec.key
            value = values.get(spec.key, spec.default)
            if spec.kind == "int":
                row.value_int = max(0, int(value or 0))
            elif spec.kind == "float":
                row.value_float = float(value or 0.0)
            elif spec.kind == "bool":
                row.value_bool = bool(value)
            elif spec.kind in ("enum", "sound", "effect"):
                wanted = str(int(value or 0))
                if wanted in {i[0] for i in _enum_items(row, context)}:
                    row.value_enum = wanted
            elif spec.kind == "weapon":
                wanted = str(value or NONE)
                if wanted in {i[0] for i in _enum_items(row, context)}:
                    row.value_enum = wanted
            elif spec.kind == "projectile":
                wanted = projectile_choice(value)
                if wanted in {i[0] for i in _enum_items(row, context)}:
                    row.value_enum = wanted
            row.changed = spec.key in changed
    finally:
        _state["refreshing"] = False
    try:
        update_icon_preview(context)
    except (RuntimeError, AttributeError):
        pass


def refresh(context) -> None:
    clear_caches()
    refresh_list(context)
    refresh_fields(context)


def _import_items(self, context):
    key = ("import", base_level(context), tuple(project_index(context)))
    if key not in _state["items"]:
        listed = set(project_index(context))
        items = []
        for level in maps.WITH_WEAPONS:
            for weapon in level_weapons(level):
                if weapon.name in listed or not wp.is_gun(weapon):
                    continue
                here = level == base_level(context)
                items.append((f"{level}:{weapon.name}",
                              f"{weapon.label} ({'this map' if here else level})",
                              "From this map's weapons" if here else
                              f"Copied from {level} with its models and animations"))
        _state["items"][key] = items or [("", "Every weapon is listed already", "")]
    return _state["items"][key]


class BOZ_OT_weapon_import(Operator):
    bl_idname = "boz.weapon_import"
    bl_label = "Import from game"
    bl_description = ("Add a game weapon to the project: one of this map's, or another map's "
                      "(copied with its models and animations)")
    bl_property = "choice"

    choice: EnumProperty(items=_import_items)

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        if not self.choice:
            return {"CANCELLED"}
        level, _, name = self.choice.partition(":")
        if level != base_level(context) and game_weapon(base_level(context), name) is not None:
            self.report({"WARNING"}, f"This map has its own {name}: added that one")
        _add_game_weapons(context, [(level, name)])
        refresh_list(context, keep=name)
        refresh_fields(context)
        return {"FINISHED"}


def _add_game_weapons(context, chosen: list[tuple[str, str]]) -> None:
    """List game weapons (level, name) in the project; another map's is copied from that map
    unless this map has one of the same name."""
    source = link.source_dir()
    base = base_level(context)
    for level, name in chosen:
        if level != base and game_weapon(base, name) is None:
            wp.save_def(source, wp.WeaponDef(name, "", level))
    wp.save_index(source, project_index(context) + [name for _, name in chosen])
    clear_caches()


class BOZ_OT_weapon_import_all(Operator):
    bl_idname = "boz.weapon_import_all"
    bl_label = "Import all"
    bl_description = ("Add every game weapon the project does not list yet: this map's, then "
                      "the other maps' (copied with their models and animations)")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        listed = set(project_index(context))
        base = base_level(context)
        chosen = []
        for level in [base] + [m for m in maps.WITH_WEAPONS if m != base]:
            for weapon in level_weapons(level):
                if weapon.name not in listed and wp.is_gun(weapon):
                    listed.add(weapon.name)
                    chosen.append((level, weapon.name))
        if not chosen:
            self.report({"INFO"}, "Every weapon is listed already")
            return {"CANCELLED"}
        _add_game_weapons(context, chosen)
        refresh_list(context)
        refresh_fields(context)
        self.report({"INFO"}, f"Added {len(chosen)} weapons")
        return {"FINISHED"}


class BOZ_OT_weapon_new(Operator):
    bl_idname = "boz.weapon_new"
    bl_label = "New weapon"
    bl_description = "A new weapon made from the selected one (its model and animations, your values)"

    name: StringProperty(name="Name", description="The new weapon's name")

    def invoke(self, context, event):
        item = selected(link.map_scene())
        if item is None:
            self.report({"WARNING"}, "Select the weapon to start from")
            return {"CANCELLED"}
        self.name = f"{item.name if not item.name.startswith('0x') else 'weapon'}_custom"
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        item = selected(link.map_scene())
        name = self.name.strip()
        if not wp.NAME_RE.fullmatch(name):
            self.report({"ERROR"}, "Use letters, digits and _ (starting with a letter)")
            return {"CANCELLED"}
        if name in project_index(context) or game_weapon(base_level(context), name):
            self.report({"ERROR"}, f"There is already a weapon called {name}")
            return {"CANCELLED"}
        start = weapon_def(context, item.name)
        new = wp.WeaponDef(name, start.source, start.level, dict(start.fields), "",
                           json.loads(json.dumps(start.model)))
        source = link.source_dir()
        wp.save_def(source, new)
        wp.save_index(source, project_index(context) + [name])
        clear_caches()
        refresh_list(context, keep=name)
        refresh_fields(context)
        return {"FINISHED"}


class BOZ_OT_weapon_remove(Operator):
    bl_idname = "boz.weapon_remove"
    bl_label = "Remove weapon"
    bl_description = ("Take the weapon off the project's list (a new or imported weapon is "
                      "deleted; the map's own weapons stay in the game files)")

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        item = selected(link.map_scene())
        if item is None:
            return {"CANCELLED"}
        source = link.source_dir()
        if item.status in ("new", "imported"):
            wp.delete_def(source, item.name)
        wp.save_index(source, [n for n in project_index(context) if n != item.name])
        clear_caches()
        refresh(context)
        return {"FINISHED"}


class BOZ_OT_weapon_reset(Operator):
    bl_idname = "boz.weapon_reset"
    bl_label = "Reset"
    bl_description = "Undo every change to this weapon's values (or one value)"

    key: StringProperty()

    def execute(self, context):
        item = selected(link.map_scene())
        if item is None:
            return {"CANCELLED"}
        weapon = weapon_def(context, item.name)
        if self.key:
            weapon.fields.pop(self.key, None)
        else:
            weapon.fields.clear()
        save(context, weapon)
        refresh_list(context, keep=item.name)
        refresh_fields(context)
        return {"FINISHED"}


class BOZ_OT_weapon_field_help(Operator):
    bl_idname = "boz.weapon_field_help"
    bl_label = "About this value"
    bl_options = {"INTERNAL"}

    key: StringProperty()

    @classmethod
    def description(cls, context, properties):
        spec = wp.FIELD_BY_KEY.get(properties.key)
        if spec is None:
            return ""
        note = "" if spec.confirmed else "\n(Meaning from the shipped weapons, not yet proven in the game's code.)"
        return spec.description + note

    def execute(self, context):
        return {"FINISHED"}


def _script_path(name: str) -> str:
    return f"weapons/{name}.lua"


class BOZ_OT_weapon_script_new(Operator):
    bl_idname = "boz.weapon_script_new"
    bl_label = "Add script"
    bl_description = "A Lua script for this weapon (on_fire, on_equip, ...) opened in the Scripts tab"

    def execute(self, context):
        from . import objects
        item = selected(link.map_scene())
        folder = objects.scripts_dir()
        if item is None or folder is None:
            return {"CANCELLED"}
        name = "".join(c if c.isalnum() or c == "_" else "_" for c in item.name)
        relative = _script_path(name)
        path = folder / relative
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(SCRIPT_TEMPLATE.format(name=item.name), encoding="utf-8", newline="\n")
        weapon = weapon_def(context, item.name)
        weapon.script = relative
        save(context, weapon)
        refresh_list(context, keep=item.name)
        objects.show_script(context, path)
        return {"FINISHED"}


class BOZ_OT_weapon_script_open(Operator):
    bl_idname = "boz.weapon_script_open"
    bl_label = "Open script"
    bl_description = "Open the weapon's script in the Scripts tab"

    def execute(self, context):
        from . import objects
        item = selected(link.map_scene())
        folder = objects.scripts_dir()
        weapon = weapon_def(context, item.name) if item else None
        if weapon is None or not weapon.script or folder is None:
            return {"CANCELLED"}
        objects.show_script(context, folder / weapon.script)
        return {"FINISHED"}


class BOZ_OT_weapon_script_clear(Operator):
    bl_idname = "boz.weapon_script_clear"
    bl_label = "Remove script"
    bl_description = "Detach the script from the weapon (the file stays)"

    def execute(self, context):
        item = selected(link.map_scene())
        if item is None:
            return {"CANCELLED"}
        weapon = weapon_def(context, item.name)
        weapon.script = ""
        save(context, weapon)
        refresh_list(context, keep=item.name)
        return {"FINISHED"}


class BOZ_PoolItem(PropertyGroup):
    label: StringProperty()
    enabled: BoolProperty(name="")


_stock_pools: list = []   # [set of the game's own box pools] once read


POOL_KEY = "boz_f:CMysteryBox.m_Weapons"   # a box's own pool (older projects)


def map_pool(context) -> tuple[list[str], bool]:
    """(the weapons every mystery box of the map rolls, whether that is the default), as the
    build makes it (weapons.shared_box_pool): the Game tab's pool kept to the listed weapons;
    without one, older projects' own box pools merged; else every listed weapon but the start."""
    index = list(project_index(context))
    source = link.source_dir()
    try:
        pool = wp.load_box_pool(source) if source else None
    except wp.WeaponError:
        pool = None
    if not _stock_pools:
        from . import game
        pack = game.game_pack()
        _stock_pools.append(wp.stock_box_pools(pack) if pack is not None else set())
    own, names = [], {wp.hash_of(n): n for n in index}
    for obj in link.map_scene().objects:
        chosen = [n for n in str(obj.get(POOL_KEY, "")).split(",") if n]
        hashes = [wp.hash_of(n) for n in chosen]
        names.update(zip(hashes, chosen))
        if hashes and frozenset(hashes) not in _stock_pools[0]:
            own.append(hashes)
    shared = wp.shared_box_pool(index, start_weapon()[0], pool, own) or []
    return [names.get(h, f"0x{h:08x}") for h in shared], pool is None and not own


class BOZ_OT_box_pool(Operator):
    bl_idname = "boz.box_pool"
    bl_label = "Mystery box weapons"
    bl_description = "Choose the weapons the mystery boxes roll: one pool for every box (the project's weapons)"
    bl_options = {"REGISTER", "UNDO"}

    def invoke(self, context, event):
        if link.source_dir() is None:
            return {"CANCELLED"}
        chosen = {wp.hash_of(n) for n in map_pool(context)[0]}
        items = context.window_manager.boz_pool_items
        items.clear()
        for name, label, _desc in weapon_items(context, include_none=False, listed_only=True):
            item = items.add()
            item.name, item.label, item.enabled = name, label, wp.hash_of(name) in chosen
        return context.window_manager.invoke_props_dialog(self, width=360)

    def draw(self, context):
        column = self.layout.column(align=True)
        for item in context.window_manager.boz_pool_items:
            column.prop(item, "enabled", text=item.label)

    def execute(self, context):
        chosen = [i.name for i in context.window_manager.boz_pool_items if i.enabled]
        wp.save_box_pool(link.source_dir(), chosen)
        # The boxes' own pools of older projects are replaced by the map's.
        for obj in link.map_scene().objects:
            if POOL_KEY in obj:
                del obj[POOL_KEY]
        return {"FINISHED"}


class BOZ_OT_weapon_start(Operator):
    bl_idname = "boz.weapon_start"
    bl_label = "Starting weapon"
    bl_description = ("Players start with this weapon instead of the Colt (they also get the knife "
                      "and two grenades); untick to go back to the Colt")

    def execute(self, context):
        item = selected(link.map_scene())
        if item is None or link.source_dir() is None:
            return {"CANCELLED"}
        current, reserve = start_weapon()
        wp.save_start(link.source_dir(), wp.DEFAULT_START if current == item.name else item.name, reserve)
        refresh_list(context, keep=item.name)
        return {"FINISHED"}


class BOZ_OT_weapons_refresh(Operator):
    bl_idname = "boz.weapons_refresh"
    bl_label = "Reload weapons"
    bl_description = "Read the project's weapon files again"

    def execute(self, context):
        refresh(context)
        show_preview(context)
        return {"FINISHED"}


STATUS_ICONS = {"game": "BLANK1", "edited": "GREASEPENCIL", "new": "ADD", "imported": "IMPORT"}


class BOZ_UL_weapons(UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_property, index=0):
        layout.label(text=item.label or item.name, icon=STATUS_ICONS.get(item.status, "BLANK1"))


class _WeaponsPanel:
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "scene"

    @classmethod
    def poll(cls, context):
        return context.workspace is not None and context.workspace.name == WORKSPACE


class BOZ_PT_weapons(_WeaponsPanel, Panel):
    bl_idname = "BOZ_PT_weapons"
    bl_label = "Weapons"

    def draw(self, context):
        layout = self.layout
        scene = link.map_scene()
        if link.project_root() is None:
            layout.label(text="Open a map project to edit its weapons", icon="INFO")
            return
        if not level_weapons(base_level(context)):
            layout.label(text="Build the asset library to see the game's weapons", icon="ERROR")
            return
        if not len(scene.boz_weapons) and project_index(context):
            layout.operator(BOZ_OT_weapons_refresh.bl_idname, text="Show the project's weapons",
                            icon="FILE_REFRESH")
            return
        row = layout.row()
        row.template_list("BOZ_UL_weapons", "", scene, "boz_weapons", scene, "boz_weapon_index",
                          rows=8)
        column = row.column(align=True)
        column.operator(BOZ_OT_weapon_import.bl_idname, text="", icon="IMPORT")
        column.operator(BOZ_OT_weapon_new.bl_idname, text="", icon="DUPLICATE")
        column.operator(BOZ_OT_weapon_remove.bl_idname, text="", icon="REMOVE")
        column.separator()
        column.operator(BOZ_OT_weapons_refresh.bl_idname, text="", icon="FILE_REFRESH")
        row = layout.row(align=True)
        row.operator(BOZ_OT_weapon_import.bl_idname, icon="IMPORT")
        row.operator(BOZ_OT_weapon_import_all.bl_idname, icon="IMPORT")
        row.operator(BOZ_OT_weapon_new.bl_idname, icon="DUPLICATE")
        layout.label(text="Pencil: changed. Plus: new. Arrow: from another map.", icon="INFO")


def _draw_group(layout, context, group: str) -> None:
    scene = link.map_scene()
    rows = [r for r in scene.boz_weapon_fields if wp.FIELD_BY_KEY[r.key].group == group]
    for row in rows:
        spec = wp.FIELD_BY_KEY[row.key]
        line = layout.row(align=True)
        text = spec.label + (f" ({spec.unit})" if spec.unit and spec.unit != "x" else "")
        if not spec.confirmed:
            text += " *"
        if spec.kind == "readonly":
            values, _base = current_values(context, selected(scene).name)
            value = values.get(spec.key) or 0
            shown = wp.known_names().get(value, f"0x{value:08x}") if value else "none"
            line.label(text=f"{text}: {shown}")
        elif spec.kind == "int":
            line.prop(row, "value_int", text=text)
        elif spec.kind == "float":
            line.prop(row, "value_float", text=text)
        elif spec.kind == "bool":
            line.prop(row, "value_bool", text=text)
        else:
            line.prop(row, "value_enum", text=text)
        if row.changed:
            line.operator(BOZ_OT_weapon_reset.bl_idname, text="", icon="LOOP_BACK").key = row.key
        line.operator(BOZ_OT_weapon_field_help.bl_idname, text="", icon="QUESTION").key = row.key


def _make_group_panel(group: str, index: int):
    class _Group(_WeaponsPanel, Panel):
        bl_idname = f"BOZ_PT_weapon_group_{index}"
        bl_label = group
        bl_parent_id = "BOZ_PT_weapon_properties"
        bl_options = {"DEFAULT_CLOSED"} if group in ("Sounds", "HUD", "Projectile") else set()

        def draw(self, context):
            _draw_group(self.layout, context, group)

    _Group.__name__ = f"BOZ_PT_weapon_group_{index}"
    return _Group


class BOZ_PT_weapon_properties(_WeaponsPanel, Panel):
    bl_idname = "BOZ_PT_weapon_properties"
    bl_label = "Properties"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and selected(link.map_scene()) is not None

    def draw_header(self, context):
        item = selected(link.map_scene())
        self.layout.label(text=item.label if item else "")

    def draw(self, context):
        layout = self.layout
        scene = link.map_scene()
        item = selected(scene)
        if not len(scene.boz_weapon_fields):
            layout.operator(BOZ_OT_weapons_refresh.bl_idname, text="Show its values",
                            icon="FILE_REFRESH")
            return
        weapon = weapon_def(context, item.name)
        if weapon.base and weapon.base != weapon.name:
            layout.label(text=f"Made from {label_of(context, weapon.base)}: its model and animations",
                         icon="DUPLICATE")
        if weapon.level:
            layout.label(text=f"From {weapon.level}: its sounds and effects may be missing here",
                         icon="IMPORT")
        from . import weapon_view
        if weapon_view.editor_state.get("preview"):
            layout.label(text=weapon_view.editor_state["preview"], icon="VIEW_CAMERA")
        layout.prop(scene, "boz_weapon_display")
        start, _reserve = start_weapon()
        is_start = start == item.name
        row = layout.row(align=True)
        row.operator(BOZ_OT_weapon_start.bl_idname, depress=is_start,
                     icon="CHECKBOX_HLT" if is_start else "CHECKBOX_DEHLT")
        if is_start:
            row.prop(scene, "boz_start_reserve", text="Spare rounds")
        row = layout.row(align=True)
        row.label(text="* meaning from the shipped weapons")
        if weapon.fields:
            row.operator(BOZ_OT_weapon_reset.bl_idname, text="Reset all", icon="LOOP_BACK").key = ""


class BOZ_PT_weapon_script(_WeaponsPanel, Panel):
    bl_idname = "BOZ_PT_weapon_script"
    bl_label = "Script"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and selected(link.map_scene()) is not None

    def draw(self, context):
        layout = self.layout
        item = selected(link.map_scene())
        weapon = weapon_def(context, item.name)
        if not weapon.script:
            layout.label(text="Only for special behaviour; boz.weapons covers the rest")
            layout.operator(BOZ_OT_weapon_script_new.bl_idname, icon="ADD")
            return
        row = layout.row(align=True)
        row.operator(BOZ_OT_weapon_script_open.bl_idname, text=weapon.script, icon="TEXT")
        row.operator(BOZ_OT_weapon_script_clear.bl_idname, text="", icon="X")


ICON_IMAGE = "BOZ HUD icon"


def update_icon_preview(context) -> None:
    """Draw the selected weapon's HUD picture into the preview image."""
    item = selected(link.map_scene())
    source = link.source_dir()
    picture = None
    if item is not None and source is not None:
        weapon = weapon_def(context, item.name)
        try:
            picture = hud_icons.preview(game.game_pack(), source, weapon, base_level(context))
        except (hud_icons.IconError, OSError, ValueError, KeyError):
            picture = None
    image = bpy.data.images.get(ICON_IMAGE)
    if picture is None:
        if image is not None:
            bpy.data.images.remove(image)
        return
    from PIL import Image
    canvas = Image.new("RGBA", picture.size, (32, 32, 32, 255))   # as on the dark HUD
    canvas.alpha_composite(picture)
    canvas = canvas.transpose(Image.FLIP_TOP_BOTTOM)
    if image is None or tuple(image.size) != canvas.size:
        if image is not None:
            bpy.data.images.remove(image)
        image = bpy.data.images.new(ICON_IMAGE, canvas.size[0], canvas.size[1], alpha=True)
    image.pixels.foreach_set([v / 255.0 for v in canvas.tobytes()])
    image.update()
    image.preview_ensure()
    image.preview.reload()


def _icon_like_items(self, context):
    return [("BASE", "Its base weapon's", "")] + [i for i in weapon_items(context, include_none=False)]


def _icon_like_changed(self, context):
    if _state.get("refreshing"):
        return
    item = selected(link.map_scene())
    if item is None:
        return
    weapon = weapon_def(context, item.name)
    value = self.boz_icon_like
    weapon.icon = {} if value == "BASE" or value == weapon.source else {"like": value}
    save(context, weapon)
    update_icon_preview(context)


class BOZ_OT_weapon_icon_image(Operator):
    bl_idname = "boz.weapon_icon_image"
    bl_label = "Use my picture"
    bl_description = ("A picture of your own for the HUD (PNG with a transparent background, the "
                      "gun seen from the side, pointing left as the game's are). The build fits it in")
    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.png", options={"HIDDEN"})

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        import shutil
        item = selected(link.map_scene())
        source = link.source_dir()
        if item is None or source is None:
            return {"CANCELLED"}
        try:
            from PIL import Image
            with Image.open(self.filepath) as picture:
                hud_icons.fit(picture)
        except (OSError, ValueError) as exc:
            self.report({"ERROR"}, f"Not a usable picture: {exc}")
            return {"CANCELLED"}
        folder = hud_icons.icons_dir(source)
        folder.mkdir(parents=True, exist_ok=True)
        name = f"{item.name}.png"
        shutil.copyfile(self.filepath, folder / name)
        weapon = weapon_def(context, item.name)
        weapon.icon = {"image": name}
        save(context, weapon)
        update_icon_preview(context)
        link.append_log(f"sdk   {item.name}: HUD icon from {Path(self.filepath).name}")
        return {"FINISHED"}


class BOZ_OT_weapon_icon_reset(Operator):
    bl_idname = "boz.weapon_icon_reset"
    bl_label = "Base weapon's icon"
    bl_description = "Show its base weapon's HUD picture again"

    def execute(self, context):
        item = selected(link.map_scene())
        if item is None:
            return {"CANCELLED"}
        weapon = weapon_def(context, item.name)
        weapon.icon = {}
        save(context, weapon)
        _state["refreshing"] = True
        try:
            link.map_scene().boz_icon_like = "BASE"
        finally:
            _state["refreshing"] = False
        update_icon_preview(context)
        return {"FINISHED"}


class BOZ_PT_weapon_icon(_WeaponsPanel, Panel):
    bl_idname = "BOZ_PT_weapon_icon"
    bl_label = "HUD icon"

    @classmethod
    def poll(cls, context):
        return super().poll(context) and selected(link.map_scene()) is not None

    def draw(self, context):
        layout = self.layout
        scene = link.map_scene()
        weapon = weapon_def(context, selected(scene).name)
        image = bpy.data.images.get(ICON_IMAGE)
        if image is not None and image.preview is not None:
            layout.template_icon(icon_value=image.preview.icon_id, scale=6.0)
        else:
            layout.label(text="(no preview: build the asset library in the launcher)", icon="IMAGE_DATA")
        own = (weapon.icon or {}).get("image")
        if own:
            row = layout.row(align=True)
            row.label(text=f"Your picture: {own}", icon="IMAGE_DATA")
            row.operator(BOZ_OT_weapon_icon_reset.bl_idname, text="", icon="X")
        else:
            layout.prop(scene, "boz_icon_like", text="Same as")
        layout.operator(BOZ_OT_weapon_icon_image.bl_idname, icon="FILEBROWSER")
        layout.label(text="Shown top right in game, beside the ammo count")


GROUP_PANELS = [_make_group_panel(group, index) for index, group in enumerate(wp.GROUPS)]

CLASSES = (BOZ_WeaponField, BOZ_WeaponItem, BOZ_PoolItem, BOZ_OT_box_pool, BOZ_UL_weapons,
           BOZ_OT_weapon_import, BOZ_OT_weapon_import_all, BOZ_OT_weapon_new, BOZ_OT_weapon_remove, BOZ_OT_weapon_reset,
           BOZ_OT_weapon_field_help, BOZ_OT_weapon_script_new, BOZ_OT_weapon_script_open,
           BOZ_OT_weapon_script_clear, BOZ_OT_weapon_start, BOZ_OT_weapons_refresh,
           BOZ_OT_weapon_icon_image, BOZ_OT_weapon_icon_reset,
           BOZ_PT_weapons, BOZ_PT_weapon_properties, BOZ_PT_weapon_icon, *GROUP_PANELS,
           BOZ_PT_weapon_script)


# The view (weapon_view)

def show_preview(context) -> str:
    from . import weapon_view
    return weapon_view.show_preview(context)


def request_preview() -> None:
    from . import weapon_view
    weapon_view.request_preview()


def leave_view(window) -> None:
    from . import weapon_view
    weapon_view.leave_view(window)


def refresh_view(window) -> None:
    from . import weapon_view
    weapon_view.refresh_view(window)


def on_load() -> None:
    """After a map opens: fill the tab (from a timer, where scene data may change)."""
    def later():
        try:
            if link.project_root() is not None and level_weapons(base_level(bpy.context)):
                refresh(bpy.context)
        except (AttributeError, RuntimeError):
            pass
        return None
    _state["levels"].clear()
    bpy.app.timers.register(later, first_interval=0.5)


def register():
    from . import weapon_view
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    weapon_view.register()
    bpy.types.Scene.boz_weapons = CollectionProperty(type=BOZ_WeaponItem)
    bpy.types.Scene.boz_weapon_index = IntProperty(update=_selected_changed)
    bpy.types.Scene.boz_weapon_fields = CollectionProperty(type=BOZ_WeaponField)
    bpy.types.Scene.boz_weapon_display = StringProperty(
        name="In-game name",
        description="The name players see in game, as on wall buys (empty: the game's own name; "
                    "a new weapon has none)",
        update=_display_changed)
    bpy.types.Scene.boz_start_reserve = IntProperty(
        name="Starting spare rounds", min=0, default=wp.DEFAULT_START_RESERVE,
        description="Spare rounds of the starting weapon (the game's default: 40)",
        update=_start_reserve_changed)
    bpy.types.WindowManager.boz_pool_items = CollectionProperty(type=BOZ_PoolItem)
    bpy.types.Scene.boz_icon_like = EnumProperty(
        name="HUD icon", items=_icon_like_items, update=_icon_like_changed,
        description="Show another weapon's HUD picture (any weapon of the map)")


def unregister():
    from . import weapon_view
    del bpy.types.Scene.boz_icon_like
    del bpy.types.WindowManager.boz_pool_items
    del bpy.types.Scene.boz_start_reserve
    del bpy.types.Scene.boz_weapon_display
    del bpy.types.Scene.boz_weapon_fields
    del bpy.types.Scene.boz_weapon_index
    del bpy.types.Scene.boz_weapons
    weapon_view.unregister()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
