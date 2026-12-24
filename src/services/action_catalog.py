"""
Action catalog and plugin service for applications and games.

Inspired by Logitech G HUB's assignment system:
- Organizes actions by category (Abilities, Combat, Movement, Interface, Macros).
- Loads modular preset manifests from presets/ and ~/.config/g502-profile-manager/presets/.
- Supports registering custom actions per application.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Iterable, Sequence

logger = logging.getLogger("g502.catalog")

from domain import Action, Application


def _resolve_builtin_presets_dir() -> Path:
    """Resolve the path to built-in presets for both development and installed packages."""
    try:
        import importlib.resources as pkg_resources
        pkg_presets = Path(str(pkg_resources.files("services").joinpath("presets")))
        if pkg_presets.exists() and any(pkg_presets.glob("*.json")):
            return pkg_presets
    except Exception as exc:
        logger.debug("Built-in presets not found via importlib.resources: %s", exc)
    dev_dir = Path(__file__).resolve().parent.parent.parent / "presets"
    if dev_dir.exists():
        return dev_dir
    sys_dir = Path("/usr/share/g502-profile-manager/presets")
    if sys_dir.exists():
        return sys_dir
    return dev_dir


DEFAULT_BUILTIN_DIR = _resolve_builtin_presets_dir()
DEFAULT_USER_DIR = Path.home() / ".config" / "g502-profile-manager" / "presets"

IGNORED_GAME_PATTERNS = (
    "proton",
    "steam linux runtime",
    "steamworks common",
    "steam controller",
    "soundtrack",
    "dedicated server",
)


def generate_default_game_actions(app_id: str, game_name: str) -> list[Action]:
    """
    Automatically generate a standard catalog of categorized game actions
    (Combat, Movement, Abilities, Interaction) when a new Steam or Epic Games
    title is detected.
    """
    safe_prefix = "".join(c if c.isalnum() else "_" for c in game_name.lower())[:8].strip("_") or "game"
    return [
        # Combat
        Action(f"{safe_prefix}_fire", "Primary Fire", app_id, "Primary attack or fire action", "special", "button 1", "Combat"),
        Action(f"{safe_prefix}_aim", "Aim / Secondary", app_id, "Aim down sights or alternate attack", "special", "button 2", "Combat"),
        Action(f"{safe_prefix}_melee", "Melee Attack", app_id, "Quick melee strike", "key", "e", "Combat"),
        Action(f"{safe_prefix}_reload", "Reload", app_id, "Reload ammunition", "key", "r", "Combat"),
        Action(f"{safe_prefix}_weapon_switch", "Switch Weapon", app_id, "Toggle weapon", "key", "q", "Combat"),

        # Abilities
        Action(f"{safe_prefix}_skill_1", "Ability 1", app_id, "First ability", "key", "1", "Abilities"),
        Action(f"{safe_prefix}_skill_2", "Ability 2", app_id, "Second ability", "key", "2", "Abilities"),
        Action(f"{safe_prefix}_skill_3", "Ability 3", app_id, "Third ability", "key", "3", "Abilities"),
        Action(f"{safe_prefix}_ultimate", "Ultimate Ability (Ult)", app_id, "Elite or ultimate ability", "key", "4", "Abilities"),

        # Movement
        Action(f"{safe_prefix}_jump", "Jump", app_id, "Jump over obstacle", "key", "space", "Movement"),
        Action(f"{safe_prefix}_crouch", "Crouch / Slide", app_id, "Crouch or slide", "key", "leftctrl", "Movement"),
        Action(f"{safe_prefix}_sprint", "Sprint", app_id, "Run at high speed", "key", "leftshift", "Movement"),
        Action(f"{safe_prefix}_dodge", "Dodge", app_id, "Roll or evade", "key", "c", "Movement"),

        # Interaction
        Action(f"{safe_prefix}_interact", "Use / Interact", app_id, "Open, loot, or interact", "key", "f", "Interaction"),
        Action(f"{safe_prefix}_map", "Map", app_id, "Open navigation map", "key", "m", "Interaction"),
        Action(f"{safe_prefix}_inventory", "Inventory", app_id, "Open backpack or inventory", "key", "tab", "Interaction"),
        Action(f"{safe_prefix}_voice", "Voice Chat (VoIP)", app_id, "Talk with team", "key", "v", "Interaction"),
    ]


class ActionCatalogService:
    """
    Manages discovery, categorization, and loading of action libraries
    for video games and software applications (Steam, Epic Games, and desktop).
    """

    def __init__(self, search_paths: Sequence[Path] | None = None) -> None:
        if search_paths is None:
            self._search_paths = [DEFAULT_BUILTIN_DIR, DEFAULT_USER_DIR]
        else:
            self._search_paths = [Path(p) for p in search_paths]

        # Structure: app_id (casefold) -> {"name": str, "description": str, "actions": dict[str, Action]}
        self._catalogs: dict[str, dict] = {}
        self._alias_map: dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        """
        Scan configured paths and load all JSON preset manifests.
        Manifests found in later paths override or extend earlier ones
        (allowing users to customize built-in presets).
        """
        self._catalogs.clear()
        self._alias_map.clear()

        for directory in self._search_paths:
            if not directory.is_dir():
                continue

            for file_path in sorted(directory.glob("*.json")):
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    self._parse_and_register_manifest(data)
                except (json.JSONDecodeError, OSError, ValueError):
                    continue

    def _parse_and_register_manifest(self, data: dict) -> None:
        """Parse a manifest dictionary and register its actions."""
        if not isinstance(data, dict):
            return

        app_id = data.get("application_id")
        if not isinstance(app_id, str) or not app_id.strip():
            return

        app_key = app_id.strip().casefold()
        app_name = str(data.get("name", app_id)).strip()
        description = str(data.get("description", "")).strip()

        if app_key not in self._catalogs:
            self._catalogs[app_key] = {
                "application_id": app_id.strip(),
                "name": app_name,
                "description": description,
                "actions": {},
            }
        else:
            if app_name and app_name != app_id:
                self._catalogs[app_key]["name"] = app_name

        self._alias_map[app_key] = app_key
        if app_name:
            self._alias_map[app_name.casefold()] = app_key

        raw_aliases = data.get("aliases", [])
        if isinstance(raw_aliases, (list, tuple)):
            for alias in raw_aliases:
                if isinstance(alias, str) and alias.strip():
                    self._alias_map[alias.strip().casefold()] = app_key

        raw_actions = data.get("actions", [])
        if isinstance(raw_actions, list):
            for item in raw_actions:
                if not isinstance(item, dict):
                    continue
                action_id = item.get("action_id")
                name = item.get("name")
                if not action_id or not name:
                    continue

                action = Action(
                    action_id=str(action_id).strip(),
                    name=str(name).strip(),
                    application_id=app_id.strip(),
                    description=str(item.get("description", "")).strip(),
                    binding_type=str(item.get("binding_type", "key")).strip(),
                    binding_value=str(item.get("binding_value", "")).strip(),
                    category=str(item.get("category", "General")).strip(),
                )
                self._catalogs[app_key]["actions"][action.action_id] = action

    def _resolve_app_key(
        self, application_id: str, exact_alias_only: bool = False
    ) -> str | None:
        """
        Resolve an application identifier or alias to the canonical catalog key.
        Supports exact matches, prefixes (steam:, desktop:, etc.), registered aliases,
        and normalized similarity matching for launcher/name variants.
        If exact_alias_only is True, only exact or explicit prefix/alias matches are allowed.
        """
        if not isinstance(application_id, str):
            return None
        raw = application_id.strip().casefold()
        if not raw:
            return None

        if raw in self._catalogs:
            return raw
        if raw in self._alias_map:
            return self._alias_map[raw]

        if ":" in raw:
            bare = raw.split(":", 1)[1].strip()
            if bare in self._catalogs:
                return bare
            if bare in self._alias_map:
                return self._alias_map[bare]

        if exact_alias_only:
            return None

        norm_query = "".join(c for c in raw if c.isalnum())
        if norm_query:
            for alias, target_key in self._alias_map.items():
                norm_alias = "".join(c for c in alias if c.isalnum())
                if norm_query == norm_alias:
                    return target_key
            if len(norm_query) >= 4:
                for alias, target_key in self._alias_map.items():
                    norm_alias = "".join(c for c in alias if c.isalnum())
                    if len(norm_alias) >= 4 and (norm_query.startswith(norm_alias) or norm_alias in norm_query):
                        return target_key

        return None

    def get_alias_map(self) -> dict[str, str]:
        """Return a copy of the alias-to-canonical-catalog-ID map."""
        return dict(self._alias_map)

    def resolve_application_id(
        self, application_id: str, exact_alias_only: bool = False
    ) -> str | None:
        """Resolve an application identifier or alias to the canonical catalog key."""
        return self._resolve_app_key(application_id, exact_alias_only=exact_alias_only)

    def has_catalog(self, application_id: str) -> bool:
        """Determine whether a catalog is loaded for the given ID or its aliases."""
        return self._resolve_app_key(application_id) is not None

    def get_application_name(self, application_id: str) -> str | None:
        """Get the display name of the game or application in the catalog."""
        resolved = self._resolve_app_key(application_id)
        if not resolved:
            return None
        catalog = self._catalogs.get(resolved)
        return catalog["name"] if catalog else None

    def get_actions_for_application(self, application_id: str) -> tuple[Action, ...]:
        """
        Return the complete list of available actions for an application.
        """
        resolved = self._resolve_app_key(application_id)
        if not resolved:
            return ()
        catalog = self._catalogs.get(resolved)
        if not catalog:
            return ()
        return tuple(catalog["actions"].values())

    def get_categories_for_application(
        self, application_id: str
    ) -> dict[str, list[Action]]:
        """
        Return actions grouped by category (Logitech G HUB style).
        Example: {'Abilities': [Action(...), ...], 'Combat': [...]}
        """
        actions = self.get_actions_for_application(application_id)
        categories: dict[str, list[Action]] = {}

        for action in actions:
            cat = action.category or "General"
            if cat not in categories:
                categories[cat] = []
            categories[cat].append(action)

        return categories

    def register_custom_action(
        self,
        application_id: str,
        action: Action,
        persist_user_preset: bool = False,
    ) -> bool:
        """
        Register a custom action in the catalog at runtime.
        Optionally persist it under the user directory ~/.config/g502-profile-manager/presets/.
        """
        if not isinstance(application_id, str) or not application_id.strip():
            return False
        if not isinstance(action, Action):
            return False

        app_key = application_id.strip().casefold()
        if app_key not in self._catalogs:
            self._catalogs[app_key] = {
                "application_id": application_id.strip(),
                "name": application_id.strip(),
                "description": "Application profile with custom actions",
                "actions": {},
            }

        self._catalogs[app_key]["actions"][action.action_id] = action

        if persist_user_preset:
            self._save_user_custom_preset(application_id)

        return True

    def _save_user_custom_preset(self, application_id: str) -> None:
        """Persist an application's catalog in the user preset directory."""
        app_key = application_id.strip().casefold()
        catalog = self._catalogs.get(app_key)
        if not catalog:
            return

        DEFAULT_USER_DIR.mkdir(parents=True, exist_ok=True)
        safe_id = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in app_key)
        file_path = DEFAULT_USER_DIR / f"{safe_id}.json"

        data = {
            "application_id": catalog["application_id"],
            "name": catalog["name"],
            "description": catalog["description"],
            "actions": [
                {
                    "action_id": a.action_id,
                    "name": a.name,
                    "category": a.category,
                    "description": a.description,
                    "binding_type": a.binding_type,
                    "binding_value": a.binding_value,
                }
                for a in catalog["actions"].values()
            ],
        }

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def sync_with_installed_applications(
        self,
        installed_apps: Iterable[Application],
        auto_generate_for_games: bool = True,
        persist: bool = True,
    ) -> list[str]:
        """
        Synchronize the catalog with installed games/apps (Steam and Epic Games).
        If a newly installed game lacks a catalog, dynamically generate its
        actions on the fly so they are immediately available.
        Return the application_ids of newly generated catalogs.
        """
        newly_added = []
        for app in installed_apps:
            resolved = self._resolve_app_key(app.application_id) or self._resolve_app_key(app.name)
            if resolved:
                app_key = app.application_id.strip().casefold()
                self._alias_map[app_key] = resolved
                continue

            app_key = app.application_id.strip().casefold()
            is_game = (
                getattr(app, "is_game", False)
                or app.application_id.startswith("steam:")
                or app.application_id.startswith("epic:")
            )
            if is_game and auto_generate_for_games:
                name_lower = app.name.strip().casefold()
                if any(ignored in name_lower for ignored in IGNORED_GAME_PATTERNS):
                    continue

                actions = generate_default_game_actions(app.application_id, app.name)
                self._catalogs[app_key] = {
                    "application_id": app.application_id,
                    "name": app.name,
                    "description": f"Dynamic catalog generated for {app.name}",
                    "actions": {a.action_id: a for a in actions},
                }
                if persist:
                    self._save_user_custom_preset(app.application_id)
                newly_added.append(app.application_id)

        return newly_added

    def populate_application_actions(self, application: Application) -> int:
        """
        Populate a domain Application instance with all actions
        available in the catalog for its application_id.
        Return the number of newly added actions.
        """
        if not isinstance(application, Application):
            raise TypeError("application must be an instance of Application.")

        actions = self.get_actions_for_application(application.application_id)
        added = 0
        for action in actions:
            if not application.has_action(action.action_id):
                application.add_action(action)
                added += 1

        return added

    def list_supported_applications(
        self,
        installed_app_ids: set[str] | None = None,
    ) -> list[dict[str, str | int]]:
        """
        List applications that have an available catalog.
        If installed_app_ids is provided, filter to show ONLY
        applications that are actually installed on the system.
        """
        result = []
        installed_resolved: set[str] | None = None
        if installed_app_ids is not None:
            installed_resolved = {
                self._resolve_app_key(i) or i.casefold() for i in installed_app_ids
            }

        for cat in self._catalogs.values():
            app_id = cat["application_id"]
            if installed_resolved is not None:
                if app_id != "desktop:general" and app_id.casefold() not in installed_resolved:
                    continue

            result.append(
                {
                    "application_id": app_id,
                    "name": cat["name"],
                    "description": cat["description"],
                    "action_count": len(cat["actions"]),
                }
            )
        return result
