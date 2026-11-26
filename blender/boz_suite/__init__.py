"""BOZ Redux editor: a Blender application template for making Black Ops Zombies maps.

The SDK launcher starts Blender with this template (``--app-template boz_suite``) and the
project's folder in BOZ_PROJECT. ``tools/build_suite.py`` assembles it with the bozkit modules
it needs, and generates ``startup.blend`` from ``tabs.py``.
"""
from __future__ import annotations

import bpy

from . import (assets_tab, effects_tab, fx_tab, game_tab, link, objects, palette, placeholders, prefab_links,
               preview, scene_view, shapes, shell, shipped_maps, sky_tab, sounds_tab, walk_tab,
               weapons_tab)


def _offline() -> None:
    """The editor needs no internet: answer Blender's online-access question once."""
    preferences = bpy.context.preferences
    for owner, attribute, value in ((preferences.system, "use_online_access", False),
                                    (getattr(preferences, "extensions", None),
                                     "use_online_access_handled", True)):
        try:
            if owner is not None and hasattr(owner, attribute):
                setattr(owner, attribute, value)
        except (AttributeError, TypeError, RuntimeError):
            pass


def register():
    _offline()
    shipped_maps.register()
    scene_view.register()   # after the Shipped files panel its Selected panel nests in
    link.register()
    objects.register()
    prefab_links.register()
    weapons_tab.register()
    assets_tab.register()
    sounds_tab.register()
    effects_tab.register()
    fx_tab.register()
    game_tab.register()
    sky_tab.register()
    palette.register()
    preview.register()
    walk_tab.register()
    shapes.register()
    placeholders.register()
    shell.register()


def unregister():
    shell.unregister()
    placeholders.unregister()
    shapes.unregister()
    walk_tab.unregister()
    preview.unregister()
    palette.unregister()
    sky_tab.unregister()
    game_tab.unregister()
    fx_tab.unregister()
    effects_tab.unregister()
    sounds_tab.unregister()
    assets_tab.unregister()
    weapons_tab.unregister()
    prefab_links.unregister()
    objects.unregister()
    link.unregister()
    scene_view.unregister()
    shipped_maps.unregister()
