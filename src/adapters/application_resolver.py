"""
Active application resolution for G502 Profile Manager.

This module correlates running processes with installed applications
discovered via .desktop files, known aliases, and subtree heuristics.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shlex
from typing import Mapping

from .desktop_entries import DesktopEntry
from .process_discovery import ProcessInfo, extract_executable_name


@dataclass(frozen=True)
class ActiveApplication:
    name: str
    application_id: str
    source: str
    executable: str
    desktop_files: tuple[str, ...]
    process_ids: tuple[int, ...]
    ambiguous: bool
    is_game: bool = False


def build_desktop_entry_index(desktop_entries, alias_map=None):
    """
    Group DesktopEntry instances by executable name, window class (StartupWMClass),
    and known aliases or child binaries (e.g., Soulframe.x64.exe).

    A single executable or StartupWMClass can belong to multiple .desktop entries.
    """
    entries_by_executable = {}

    # Build inverted map of canonical_key -> set of aliases
    canonical_to_aliases: dict[str, set[str]] = {}
    if alias_map and isinstance(alias_map, dict):
        for alias, target in alias_map.items():
            if isinstance(target, str):
                canonical_to_aliases.setdefault(target.casefold(), set()).add(alias.casefold())

    for entry in desktop_entries:
        if not isinstance(entry, DesktopEntry):
            raise TypeError(
                "desktop_entries debe contener instancias de DesktopEntry."
            )

        key = entry.executable.casefold()
        entries_by_executable.setdefault(key, []).append(entry)

        if entry.startup_wm_class:
            wm_key = entry.startup_wm_class.casefold()
            if wm_key != key:
                entries_by_executable.setdefault(wm_key, []).append(entry)

        # Link aliases and child binaries associated with this entry
        if alias_map and canonical_to_aliases:
            candidates = [key, f"desktop:{key}"]
            if entry.startup_wm_class:
                candidates.extend([entry.startup_wm_class.casefold(), f"desktop:{entry.startup_wm_class.casefold()}"])

            GENERIC_LAUNCHER_NAMES = {"launcher.exe", "desktop:launcher.exe", "start.exe", "game.exe"}

            for cand in candidates:
                canonical = alias_map.get(cand)
                if canonical and canonical.casefold() in canonical_to_aliases:
                    cand_lower = cand.casefold()
                    if cand_lower in GENERIC_LAUNCHER_NAMES:
                        context = f"{entry.name} {entry.desktop_file} {entry.exec_value}".casefold()
                        if canonical.casefold() not in context:
                            continue

                    for related_alias in canonical_to_aliases[canonical.casefold()]:
                        clean_alias = related_alias.replace("desktop:", "").replace("steam:", "").strip()
                        if clean_alias and clean_alias != key:
                            entries = entries_by_executable.setdefault(clean_alias, [])
                            if entry not in entries:
                                entries.append(entry)
                    break

    return entries_by_executable


def resolve_active_applications(processes, desktop_entries, alias_map=None):
    """
    Correlate running processes with .desktop entries.

    Groups all processes sharing an executable and preserves matching
    .desktop entries using direct match, secondary aliases, and install-subtree heuristics.
    """
    entries_by_executable = build_desktop_entry_index(desktop_entries, alias_map=alias_map)
    processes_by_executable = {}

    for process in processes:
        if not isinstance(process, ProcessInfo):
            raise TypeError(
                "processes debe contener instancias de ProcessInfo."
            )

        executable = extract_executable_name(process)
        key = executable.casefold()

        processes_by_executable.setdefault(
            key,
            {
                "executable": executable,
                "processes": [],
            },
        )

        processes_by_executable[key]["processes"].append(process)

    # Identify known game install trees for subtree heuristics
    GENERIC_CONTAINER_NAMES = {
        "program files",
        "program files (x86)",
        "drive_c",
        "windows",
        "system32",
        "users",
        "appdata",
        "games",
        "steamapps",
        "common",
        "wine",
        "pfx",
        "prefix",
        "compatdata",
        "dosdevices",
    }

    game_install_trees: list[tuple[str, DesktopEntry]] = []
    for entry in desktop_entries:
        if getattr(entry, "is_game", False) and entry.exec_value:
            try:
                tokens = shlex.split(entry.exec_value)
            except ValueError:
                tokens = entry.exec_value.split()

            for tok in tokens:
                clean = tok.replace("\\", "/").strip().strip('"').strip("'")
                if clean.lower().endswith((".exe", ".bin", ".lnk", ".sh")) and "/" in clean:
                    exe_dir = clean.rsplit("/", 1)[0].casefold()
                    base_dir_name = exe_dir.rsplit("/", 1)[-1] if "/" in exe_dir else exe_dir
                    if len(exe_dir) >= 8 and base_dir_name not in GENERIC_CONTAINER_NAMES:
                        if (exe_dir, entry) not in game_install_trees:
                            game_install_trees.append((exe_dir, entry))

    active_applications = []

    for key, process_group in processes_by_executable.items():
        matched_entries = list(entries_by_executable.get(key, []))

        # If no match was found by executable or alias, apply subtree heuristic
        if not matched_entries and game_install_trees:
            for proc in process_group["processes"]:
                full_cmd = f"{proc.executable_path} {proc.command}".replace("\\", "/").casefold()
                for tree_dir, entry in game_install_trees:
                    if tree_dir in full_cmd and entry not in matched_entries:
                        matched_entries.append(entry)

        if not matched_entries:
            continue

        names = tuple(
            sorted({
                entry.name
                for entry in matched_entries
            })
        )

        desktop_files = tuple(
            sorted({
                entry.desktop_file
                for entry in matched_entries
            })
        )

        process_ids = tuple(
            sorted({
                process.pid
                for process in process_group["processes"]
            })
        )

        primary_entry = matched_entries[0]
        is_game_app = any(getattr(entry, "is_game", False) for entry in matched_entries)
        exec_lower = primary_entry.executable.casefold() if primary_entry.executable else ""
        if exec_lower in {"launcher.exe", "start.exe", "game.exe", "main.exe", "client.exe", "play.exe"}:
            desktop_stem = Path(primary_entry.desktop_file).stem.casefold() if primary_entry.desktop_file else ""
            app_id = f"desktop:{desktop_stem}" if desktop_stem else f"desktop:{exec_lower}"
        else:
            app_id = f"desktop:{exec_lower}" if exec_lower else process_group["executable"]

        active_applications.append(
            ActiveApplication(
                name=" / ".join(names),
                application_id=app_id,
                source="desktop",
                executable=process_group["executable"],
                desktop_files=desktop_files,
                process_ids=process_ids,
                ambiguous=len(names) > 1,
                is_game=is_game_app,
            )
        )

    return sorted(
        active_applications,
        key=lambda application: (
            application.name.casefold(),
            application.executable.casefold(),
        ),
    )


def resolve_steam_applications(steam_applications):
    """
    Convert active Steam applications to the ActiveApplication model.
    """

    from .steam_discovery import ActiveSteamApplication

    active_applications = []

    for steam_application in steam_applications:
        if not isinstance(steam_application, ActiveSteamApplication):
            raise TypeError(
                "steam_applications debe contener instancias "
                "de ActiveSteamApplication."
            )

        launch = steam_application.launch
        manifest = steam_application.manifest

        active_applications.append(
            ActiveApplication(
                name=manifest.name,
                application_id=f"steam:{manifest.app_id}",
                source="steam",
                executable="",
                desktop_files=(),
                process_ids=(launch.supervisor_pid,),
                ambiguous=False,
                is_game=True,
            )
        )

    return sorted(
        active_applications,
        key=lambda application: (
            application.name.casefold(),
            application.application_id.casefold(),
        ),
    )


def combine_active_applications(application_groups):
    """
    Combine active applications from different sources.

    Keep a single application per source + application_id.
    """

    applications_by_identity = {}

    for application_group in application_groups:
        for application in application_group:
            if not isinstance(application, ActiveApplication):
                raise TypeError(
                    "application_groups debe contener instancias "
                    "de ActiveApplication."
                )

            key = (
                application.source.casefold(),
                application.application_id.casefold(),
            )

            applications_by_identity.setdefault(
                key,
                application,
            )

    return sorted(
        applications_by_identity.values(),
        key=lambda application: (
            0 if application.is_game else 1,
            0 if application.source.casefold() == "steam" else (1 if application.source.casefold() == "epic" else 2),
            application.name.casefold(),
            application.application_id.casefold(),
        ),
    )
