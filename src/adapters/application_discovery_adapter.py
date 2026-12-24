"""
Adapter for unified application discovery (Steam and .desktop entries).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable, Iterable

logger = logging.getLogger("g502.discovery")

from domain import Application

from .desktop_entries import (
    DESKTOP_DIRECTORIES,
    DesktopEntry,
    discover_desktop_entries,
    parse_desktop_entry,
)
from .epic_discovery import (
    EpicAppManifest,
    discover_all_installed_epic_apps,
)
from .steam_discovery import (
    SteamAppManifest,
    SteamShortcut,
    discover_installed_steam_apps,
    discover_steam_shortcuts,
)

DEFAULT_STEAM_LIBRARYFOLDERS_FILE = (
    Path.home() / ".local/share/Steam/steamapps/libraryfolders.vdf"
)


class ApplicationDiscoveryAdapter:
    """
    Coordinates discovery of installed applications from multiple sources
    (Steam, Epic Games, and .desktop entries) and converts them into 'Application' domain entities.
    """

    def __init__(
        self,
        steam_libraryfolders_file: Path | str = DEFAULT_STEAM_LIBRARYFOLDERS_FILE,
        desktop_directories: Iterable[Path | str] = DESKTOP_DIRECTORIES,
    ) -> None:
        self._steam_file = Path(steam_libraryfolders_file).expanduser().resolve()
        self._desktop_dirs = [Path(d).expanduser().resolve() for d in desktop_directories]
        self._cached_all: tuple[Application, ...] | None = None

    def invalidate_cache(self) -> None:
        """Invalidate the in-memory cache of discovered applications."""
        self._cached_all = None

    def discover_steam_applications(
        self,
        reader: Callable[[Path], list[SteamAppManifest]] = discover_installed_steam_apps,
        shortcuts_finder: Callable[..., list[SteamShortcut]] = discover_steam_shortcuts,
    ) -> list[Application]:
        """
        Discover installed Steam games (both official apps and non-Steam
        shortcuts in shortcuts.vdf) and convert them into Application entities.
        """
        steam_apps: list[SteamAppManifest] = []
        if not (reader is discover_installed_steam_apps and not self._steam_file.exists()):
            try:
                steam_apps = reader(self._steam_file)
            except OSError:
                steam_apps = []

        applications: dict[str, Application] = {}

        for app in steam_apps:
            app_id = f"steam:{app.app_id}"
            applications[app_id] = Application(
                application_id=app_id,
                name=app.name,
                is_game=True,
            )

        # Discover shortcuts (Non-Steam Games in shortcuts.vdf)
        steam_root = self._steam_file.parent.parent if self._steam_file.exists() else None
        try:
            shortcuts = shortcuts_finder(steam_root=steam_root)
        except TypeError:
            try:
                shortcuts = shortcuts_finder()
            except Exception as exc:
                logger.debug("Fallback shortcuts discovery failed: %s", exc)
                shortcuts = []
        except Exception as exc:
            logger.debug("Steam shortcuts discovery failed: %s", exc)
            shortcuts = []

        for shortcut in shortcuts:
            app_id = f"steam:{shortcut.app_id}"
            if app_id not in applications:
                applications[app_id] = Application(
                    application_id=app_id,
                    name=shortcut.name,
                    is_game=True,
                )

        return sorted(applications.values(), key=lambda a: a.name.casefold())

    def discover_epic_applications(
        self,
        finder: Callable[[], list[EpicAppManifest]] = discover_all_installed_epic_apps,
    ) -> list[Application]:
        """
        Discover Epic Games titles installed on Linux (Heroic, Legendary, Lutris)
        and convert them into Application entities.
        """
        epic_apps = finder()
        applications: list[Application] = []

        for app in epic_apps:
            applications.append(
                Application(
                    application_id=app.app_id,
                    name=app.title,
                    is_game=True,
                )
            )

        return sorted(applications, key=lambda a: a.name.casefold())

    def discover_desktop_applications(
        self,
        finder: Callable[..., list[Path]] = discover_desktop_entries,
        parser: Callable[[Path], DesktopEntry | None] = parse_desktop_entry,
    ) -> list[Application]:
        """
        Discover standard desktop applications via .desktop files
        and convert them into Application domain entities.
        """
        desktop_files = finder(self._desktop_dirs)
        apps_by_id: dict[str, Application] = {}

        for file_path in desktop_files:
            entry = parser(file_path)
            if entry is None or not entry.executable:
                continue

            exec_lower = entry.executable.casefold()
            if exec_lower in {"launcher.exe", "start.exe", "game.exe", "main.exe", "client.exe", "play.exe"}:
                desktop_stem = Path(file_path).stem.casefold()
                app_id = f"desktop:{desktop_stem}" if desktop_stem else f"desktop:{exec_lower}"
            else:
                app_id = f"desktop:{exec_lower}"
            if app_id not in apps_by_id:
                apps_by_id[app_id] = Application(
                    application_id=app_id,
                    name=entry.name,
                    is_game=entry.is_game,
                )

        return sorted(apps_by_id.values(), key=lambda a: a.name.casefold())

    def discover_all_applications(self, force_refresh: bool = False) -> tuple[Application, ...]:
        """
        Return the complete set of discovered applications (Steam + Epic Games + Desktop),
        deduplicated by application_id.
        """
        if not force_refresh and self._cached_all is not None:
            return self._cached_all

        steam_apps = self.discover_steam_applications()
        epic_apps = self.discover_epic_applications()
        desktop_apps = self.discover_desktop_applications()

        combined: dict[str, Application] = {}

        # 1. Prioritize Steam for Steam games
        for app in steam_apps:
            combined[app.application_id] = app

        # 2. Prioritize Epic Games
        for app in epic_apps:
            if app.application_id not in combined:
                combined[app.application_id] = app

        # 3. Desktop applications
        for app in desktop_apps:
            if app.application_id not in combined:
                combined[app.application_id] = app

        combined.pop("desktop:general", None)
        sorted_apps = sorted(combined.values(), key=lambda a: a.name.casefold())

        desktop_general = Application(
            application_id="desktop:general",
            name="Desktop / System",
        )
        result = (desktop_general, *sorted_apps)
        self._cached_all = result
        return result

    def get_application_by_id(self, application_id: str) -> Application | None:
        """
        Look up an installed application by its stable identifier.
        """
        if not isinstance(application_id, str) or not application_id.strip():
            return None

        target_id = application_id.strip().casefold()
        if target_id == "desktop:general":
            return Application(
                application_id="desktop:general",
                name="Desktop / System",
            )

        for app in self.discover_all_applications():
            if app.application_id.casefold() == target_id:
                return app

        return None
