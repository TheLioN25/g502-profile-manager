"""
Storage and persistence module for profiles.
"""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
import fcntl
import json
import logging
import os
from pathlib import Path
import shutil
import tempfile
import threading
import time
from typing import Protocol

logger = logging.getLogger("g502.storage")


class CorruptedProfileRepositoryError(RuntimeError):
    """Exception raised when the profiles file is corrupted and cannot be overwritten."""
    pass


class ProfileLockError(RuntimeError):
    """Error acquiring or releasing the profile repository file lock."""
    pass


class ProfileConflictError(RuntimeError):
    """The stored profile changed (or was deleted) after the caller read it."""
    pass

from domain import Action, Button, DpiConfiguration, Profile


class ProfileRepository(Protocol):
    """
    Base contract for profile repositories.
    """

    def save(self, profile: Profile, expected_updated_at: str | None = None) -> None:
        """Save or update a profile; with expected_updated_at, refuse if the stored one changed."""
        ...

    def get_by_id(self, profile_id: str) -> Profile | None:
        """Retrieve a profile by its unique ID."""
        ...

    def get_by_application(self, application_id: str) -> tuple[Profile, ...]:
        """Retrieve all profiles associated with an application."""
        ...

    def list_all(self) -> tuple[Profile, ...]:
        """List all saved profiles."""
        ...

    def get_default_profile_id(self, application_id: str) -> str | None:
        """Return the default profile ID for an application."""
        ...

    def set_default_profile_id(self, application_id: str, profile_id: str) -> None:
        """Set the default profile ID for an application."""
        ...

    def delete(self, profile_id: str) -> bool:
        """Delete a profile by its ID."""
        ...

    def export_data(self, application_id: str | None = None) -> dict:
        """Export profiles and defaults to a serializable dictionary."""
        ...

    def import_data(self, data: dict, overwrite: bool = False) -> tuple[int, int]:
        """Import profiles from a dictionary or JSON backup."""
        ...

    def get_notifications_enabled(self) -> bool:
        """Return whether OSD notifications are enabled."""
        ...

    def set_notifications_enabled(self, enabled: bool) -> None:
        """Set and persist whether OSD notifications are enabled."""
        ...

    def get_theme_accent(self) -> str:
        """Return the UI accent color ('crimson' or 'cyan')."""
        ...

    def set_theme_accent(self, accent: str) -> None:
        """Set and persist the UI accent color ('crimson' or 'cyan')."""
        ...


def get_default_profiles_file() -> Path:
    """Canonical dynamic source for the on-disk profiles file."""
    return Path.home() / ".config/g502-profiles.json"

# Deprecated / legacy compatibility: use get_default_profiles_file() dynamically
DEFAULT_PROFILES_FILE = get_default_profiles_file()


class JsonProfileRepository:
    """
    Local persistence implementation backed by JSON files.

    Guarantees atomic writes to prevent data corruption and cleanly
    serializes to and from pure domain entities.
    """

    def __init__(self, file_path: str | Path | None = None):
        if file_path is None:
            file_path = get_default_profiles_file()
        self._file_path = Path(file_path).expanduser().resolve()
        self._profiles: dict[str, Profile] = {}
        self._default_profiles: dict[str, str] = {}  # application_id -> profile_id
        self._settings: dict[str, Any] = {"notifications_enabled": True, "theme_accent": "crimson"}
        self._last_mtime: float = 0.0
        self._lock = threading.RLock()
        self._is_corrupted: bool = False
        self._corrupt_backup_path: Path | None = None
        self._load()

    @property
    def is_corrupted(self) -> bool:
        """Whether the on-disk profiles file is corrupted."""
        with self._lock:
            return self._is_corrupted

    @property
    def corrupt_backup_path(self) -> Path | None:
        """Path to the corrupted JSON backup file if one was created."""
        with self._lock:
            return self._corrupt_backup_path

    @contextmanager
    def _file_lock(self):
        """Exclusive file-level lock to coordinate CLI and GUI (inter-process).

        Implements Fail-Closed policy: if the lockfile cannot be opened or the
        exclusive fcntl lock cannot be acquired, raises ProfileLockError to protect integrity.
        """
        lock_path = self._file_path.with_name(f"{self._file_path.name}.lock")
        try:
            lock_path.parent.mkdir(parents=True, exist_ok=True)
            fd = open(lock_path, "a")
        except OSError as e:
            raise ProfileLockError(f"Could not open lock file '{lock_path}': {e}") from e

        try:
            try:
                fcntl.flock(fd.fileno(), fcntl.LOCK_EX)
            except OSError as e:
                raise ProfileLockError(f"Could not acquire exclusive lock on '{lock_path}': {e}") from e
            yield
        finally:
            try:
                fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
            except OSError as e:
                logger.warning(f"Failed to release lock on '{lock_path}': {e}")
            finally:
                try:
                    fd.close()
                except OSError:
                    pass

    @property
    def file_path(self) -> Path:
        """Path to the persistence JSON file."""
        return self._file_path

    def _handle_corrupted_file(self, err: Exception) -> None:
        ts = int(time.time())
        backup_path = self._file_path.with_name(f"{self._file_path.name}.corrupt-{ts}")
        backup_created = False
        try:
            shutil.copy2(self._file_path, backup_path)
            backup_created = True
        except OSError as copy_err:
            logger.warning(f"Could not back up corrupted file: {copy_err}")

        self._is_corrupted = True
        self._corrupt_backup_path = backup_path if backup_created else None
        if backup_created:
            logger.error(
                f"Profiles file '{self._file_path}' is corrupted ({err}). "
                f"A backup was created at '{backup_path}'. "
                "Save operations are blocked to prevent data loss."
            )
        else:
            logger.error(
                f"Profiles file '{self._file_path}' is corrupted ({err}). "
                "Automatic backup could not be created. "
                "Save operations are blocked to preserve the original file."
            )

    def _reload_if_needed(self) -> None:
        """Reload profiles from disk if another process modified the file."""
        if not self._file_path.exists():
            return
        try:
            mtime = self._file_path.stat().st_mtime
            if mtime > self._last_mtime:
                self._load()
        except OSError:
            pass

    def save(self, profile: Profile, expected_updated_at: str | None = None) -> None:
        """
        Save or update the profile in memory and atomically sync to disk.

        With expected_updated_at, raise ProfileConflictError if the stored profile
        no longer has that timestamp (changed or deleted by someone else).
        """
        if not isinstance(profile, Profile):
            raise TypeError("profile must be an instance of Profile.")

        with self._lock:
            with self._file_lock():
                self._reload_if_needed()
                if self._is_corrupted:
                    msg = (
                        f"The profiles file is corrupted and cannot be overwritten. "
                        f"The original file was preserved at '{self._corrupt_backup_path}'."
                        if self._corrupt_backup_path
                        else "The profiles file is corrupted and cannot be overwritten to preserve the original."
                    )
                    raise CorruptedProfileRepositoryError(msg)
                previous_profile = self._profiles.get(profile.id)
                if expected_updated_at is not None and (
                    previous_profile is None or previous_profile.updated_at != expected_updated_at
                ):
                    raise ProfileConflictError(
                        f"Profile '{profile.id}' changed on disk after it was read."
                    )
                # Store and hand out copies: an edit only reaches disk through save()
                self._profiles[profile.id] = deepcopy(profile)
                try:
                    self._flush()
                except Exception:
                    if previous_profile is not None:
                        self._profiles[profile.id] = previous_profile
                    else:
                        self._profiles.pop(profile.id, None)
                    raise

    def get_by_id(self, profile_id: str) -> Profile | None:
        """
        Fetch a profile by its ID.
        """
        if not isinstance(profile_id, str):
            return None
        with self._lock:
            self._reload_if_needed()
            return deepcopy(self._profiles.get(profile_id.strip()))

    def get_by_application(self, application_id: str) -> tuple[Profile, ...]:
        """
        Return all profiles associated with the given application.
        """
        if not isinstance(application_id, str):
            return ()

        with self._lock:
            self._reload_if_needed()
            app_id = application_id.strip().casefold()
            return tuple(
                deepcopy(p)
                for p in self._profiles.values()
                if p.application_id.casefold() == app_id
            )

    def list_all(self) -> tuple[Profile, ...]:
        """
        Return all stored profiles.
        """
        with self._lock:
            self._reload_if_needed()
            return tuple(deepcopy(p) for p in self._profiles.values())

    def get_default_profile_id(self, application_id: str) -> str | None:
        """
        Return the default profile ID for an application.
        """
        if not isinstance(application_id, str):
            return None
        with self._lock:
            self._reload_if_needed()
            return self._default_profiles.get(application_id.strip().casefold())

    def set_default_profile_id(self, application_id: str, profile_id: str) -> None:
        """
        Set the default profile ID for an application.
        """
        if not isinstance(application_id, str) or not application_id.strip():
            raise ValueError("application_id cannot be empty.")
        if not isinstance(profile_id, str) or not profile_id.strip():
            raise ValueError("profile_id cannot be empty.")

        with self._lock:
            with self._file_lock():
                self._reload_if_needed()
                if self._is_corrupted:
                    msg = (
                        f"The profiles file is corrupted and cannot be overwritten. "
                        f"The original file was preserved at '{self._corrupt_backup_path}'."
                        if self._corrupt_backup_path
                        else "The profiles file is corrupted and cannot be overwritten to preserve the original."
                    )
                    raise CorruptedProfileRepositoryError(msg)
                app_id = application_id.strip().casefold()
                p_id = profile_id.strip()

                # Validate that the profile exists and belongs to the application
                profile = self.get_by_id(p_id)
                if profile is None:
                    raise ValueError(f"Profile with ID '{p_id}' does not exist in the repository.")
                if profile.application_id.casefold() != app_id:
                    raise ValueError(
                        f"Profile '{p_id}' belongs to '{profile.application_id}', "
                        f"not '{application_id}'."
                    )

                old_def = self._default_profiles.get(app_id)
                self._default_profiles[app_id] = p_id
                try:
                    self._flush()
                except Exception:
                    if old_def is not None:
                        self._default_profiles[app_id] = old_def
                    else:
                        self._default_profiles.pop(app_id, None)
                    raise

    def delete(self, profile_id: str) -> bool:
        """
        Delete a profile by its unique ID and atomically update the file.
        """
        if not isinstance(profile_id, str):
            return False

        with self._lock:
            with self._file_lock():
                self._reload_if_needed()
                if self._is_corrupted:
                    msg = (
                        f"The profiles file is corrupted and cannot be overwritten. "
                        f"The original file was preserved at '{self._corrupt_backup_path}'."
                        if self._corrupt_backup_path
                        else "The profiles file is corrupted and cannot be overwritten to preserve the original."
                    )
                    raise CorruptedProfileRepositoryError(msg)
                clean_id = profile_id.strip()
                if clean_id not in self._profiles:
                    return False

                old_profile = self._profiles[clean_id]
                old_defaults = dict(self._default_profiles)

                del self._profiles[clean_id]
                for app_id, def_id in list(self._default_profiles.items()):
                    if def_id == clean_id:
                        del self._default_profiles[app_id]

                try:
                    self._flush()
                    return True
                except Exception:
                    self._profiles[clean_id] = old_profile
                    self._default_profiles = old_defaults
                    raise

    def export_data(self, application_id: str | None = None) -> dict:
        """
        Export profiles and default mappings to a serializable dictionary.
        If application_id is specified, filters to that application only.
        """
        with self._lock:
            self._reload_if_needed()
            if application_id is not None:
                clean_app_id = application_id.strip().casefold()
                profiles = [
                    self._serialize_profile(p)
                    for p in self._profiles.values()
                    if p.application_id.casefold() == clean_app_id
                ]
                defaults = {
                    app_id: prof_id
                    for app_id, prof_id in self._default_profiles.items()
                    if app_id.casefold() == clean_app_id
                }
            else:
                profiles = [self._serialize_profile(p) for p in self._profiles.values()]
                defaults = dict(self._default_profiles)

            return {
                "version": 1,
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "default_profiles": defaults,
                "profiles": profiles,
            }

    def import_data(self, data: dict | list, overwrite: bool = False) -> tuple[int, int]:
        """
        Import profiles from an exported data structure.
        """
        if isinstance(data, list):
            profiles_raw = data
            defaults_map = {}
        elif isinstance(data, dict):
            profiles_raw = data.get("profiles", [])
            defaults_map = data.get("default_profiles", {})
        else:
            raise ValueError("Data to import must be a valid JSON dictionary or list.")

        if not isinstance(profiles_raw, list):
            raise ValueError("Invalid import format: 'profiles' must be a list.")

        with self._lock:
            with self._file_lock():
                self._reload_if_needed()
                if self._is_corrupted:
                    msg = f"The profiles file is corrupted and cannot be overwritten. The original file was preserved at '{self._corrupt_backup_path or self._file_path}'."
                    raise CorruptedProfileRepositoryError(msg)

                prev_profiles = dict(self._profiles)
                prev_defaults = dict(self._default_profiles)
                imported = 0
                skipped = 0

                for item in profiles_raw:
                    if not isinstance(item, dict):
                        skipped += 1
                        continue
                    try:
                        profile = self._deserialize_profile(item)
                    except Exception:
                        skipped += 1
                        continue

                    if profile.id in self._profiles and not overwrite:
                        skipped += 1
                        continue

                    self._profiles[profile.id] = profile
                    imported += 1

                if isinstance(defaults_map, dict):
                    for app_id, prof_id in defaults_map.items():
                        if isinstance(app_id, str) and isinstance(prof_id, str):
                            clean_app = app_id.strip().casefold()
                            clean_prof = prof_id.strip()
                            if clean_prof in self._profiles:
                                if overwrite or clean_app not in self._default_profiles:
                                    self._default_profiles[clean_app] = clean_prof

                if imported > 0:
                    try:
                        self._flush()
                    except Exception:
                        self._profiles = prev_profiles
                        self._default_profiles = prev_defaults
                        raise

                return (imported, skipped)

    def _load(self) -> None:
        """
        Load data from the JSON file if it exists.
        Preserves and backs up the original file on corruption or syntax errors.
        """
        if not self._file_path.exists():
            return

        try:
            if self._file_path.stat().st_size == 0:
                return
        except OSError:
            return

        try:
            self._last_mtime = self._file_path.stat().st_mtime
            with open(self._file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (json.JSONDecodeError, OSError) as err:
            self._handle_corrupted_file(err)
            return

        if not isinstance(data, dict):
            self._handle_corrupted_file(ValueError("The JSON file must contain a root dict object."))
            return

        self._is_corrupted = False
        self._corrupt_backup_path = None
        self._profiles.clear()
        self._default_profiles.clear()

        # Load profiles
        profiles_list = data.get("profiles", [])
        if isinstance(profiles_list, list):
            for item in profiles_list:
                try:
                    profile = self._deserialize_profile(item)
                    self._profiles[profile.id] = profile
                except (KeyError, ValueError, TypeError):
                    continue

        # Load defaults
        defaults_map = data.get("default_profiles", {})
        if isinstance(defaults_map, dict):
            for app_id, prof_id in defaults_map.items():
                if isinstance(app_id, str) and isinstance(prof_id, str):
                    self._default_profiles[app_id.casefold()] = prof_id

        # Load global settings (OSD notifications, theme accent, etc.)
        settings = data.get("settings", {})
        if isinstance(settings, dict):
            self._settings = {
                "notifications_enabled": bool(settings.get("notifications_enabled", True)),
                "theme_accent": "cyan" if str(settings.get("theme_accent", "crimson")).lower() == "cyan" else "crimson",
            }
        else:
            self._settings = {"notifications_enabled": True, "theme_accent": "crimson"}

    def get_notifications_enabled(self) -> bool:
        """Return whether OSD notifications are enabled in settings."""
        with self._lock:
            self._reload_if_needed()
            return bool(self._settings.get("notifications_enabled", True))

    def set_notifications_enabled(self, enabled: bool) -> None:
        """Set and persist whether OSD notifications are enabled."""
        with self._lock:
            with self._file_lock():
                self._reload_if_needed()
                if self._is_corrupted:
                    msg = (
                        f"The profiles file is corrupted and cannot be overwritten. "
                        f"The original file was preserved at '{self._corrupt_backup_path}'."
                        if self._corrupt_backup_path
                        else "The profiles file is corrupted and cannot be overwritten to preserve the original."
                    )
                    raise CorruptedProfileRepositoryError(msg)
                previous = self._settings.get("notifications_enabled", True)
                self._settings["notifications_enabled"] = bool(enabled)
                try:
                    self._flush()
                except Exception:
                    self._settings["notifications_enabled"] = previous
                    raise

    def get_theme_accent(self) -> str:
        """Return the UI accent color ('crimson' or 'cyan')."""
        with self._lock:
            self._reload_if_needed()
            val = str(self._settings.get("theme_accent", "crimson")).lower()
            return "cyan" if val == "cyan" else "crimson"

    def set_theme_accent(self, accent: str) -> None:
        """Set and persist the UI accent color ('crimson' or 'cyan')."""
        clean_accent = "cyan" if str(accent).lower() == "cyan" else "crimson"
        with self._lock:
            with self._file_lock():
                self._reload_if_needed()
                if self._is_corrupted:
                    msg = (
                        f"The profiles file is corrupted and cannot be overwritten. "
                        f"The original file was preserved at '{self._corrupt_backup_path}'."
                        if self._corrupt_backup_path
                        else "The profiles file is corrupted and cannot be overwritten to preserve the original."
                    )
                    raise CorruptedProfileRepositoryError(msg)
                previous = self._settings.get("theme_accent", "crimson")
                self._settings["theme_accent"] = clean_accent
                try:
                    self._flush()
                except Exception:
                    self._settings["theme_accent"] = previous
                    raise

    def _flush(self) -> None:
        """
        Atomically write the current state to the JSON file.
        Raises CorruptedProfileRepositoryError if the original file was corrupted.
        """
        if self._is_corrupted:
            msg = (
                f"Operation aborted: file '{self._file_path}' is corrupted. "
                f"The original file was preserved at '{self._corrupt_backup_path}'."
                if self._corrupt_backup_path
                else f"Operation aborted: file '{self._file_path}' is corrupted to preserve the original."
            )
            raise CorruptedProfileRepositoryError(msg)

        data = {
            "version": 1,
            "settings": self._settings,
            "default_profiles": self._default_profiles,
            "profiles": [
                self._serialize_profile(p) for p in self._profiles.values()
            ],
        }

        self._file_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self._file_path.parent,
                prefix=f"{self._file_path.name}.tmp.",
                delete=False,
            ) as tmp:
                tmp_path = Path(tmp.name)
                json.dump(data, tmp, indent=4, ensure_ascii=False)

            tmp_path.replace(self._file_path)
            tmp_path = None
        except Exception:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        try:
            self._last_mtime = self._file_path.stat().st_mtime
        except OSError:
            pass

    @staticmethod
    def _serialize_profile(profile: Profile) -> dict:
        return {
            "id": profile.id,
            "name": profile.name,
            "application_id": profile.application_id,
            "dpi": {
                "active": profile.dpi.dpi,
                "shift": profile.dpi.shift_dpi,
            },
            "led_color": profile.led_color,
            "led_mode": profile.led_mode,
            "led_duration": profile.led_duration,
            "created_at": profile.created_at,
            "updated_at": profile.updated_at,
            "assignments": [
                {
                    "button": {
                        "button_id": assignment.button.button_id,
                        "name": assignment.button.name,
                    },
                    "action": {
                        "action_id": assignment.action.action_id,
                        "name": assignment.action.name,
                        "application_id": assignment.action.application_id,
                        "description": assignment.action.description,
                        "binding_type": assignment.action.binding_type,
                        "binding_value": assignment.action.binding_value,
                    },
                }
                for assignment in profile.list_assignments()
            ],
        }

    @staticmethod
    def _deserialize_profile(item: dict) -> Profile:
        dpi_raw = item["dpi"]
        if isinstance(dpi_raw, int):
            dpi_config = DpiConfiguration(dpi=dpi_raw)
        elif isinstance(dpi_raw, dict):
            dpi_config = DpiConfiguration(
                dpi=dpi_raw.get("active", 800),
                shift_dpi=dpi_raw.get("shift"),
            )
        else:
            dpi_config = DpiConfiguration(800)

        profile = Profile(
            name=item["name"],
            application_id=item["application_id"],
            dpi=dpi_config,
            led_color=item.get("led_color"),
            led_mode=item.get("led_mode", "on"),
            led_duration=item.get("led_duration"),
            profile_id=item["id"],
            created_at=item.get("created_at"),
        )

        for assign_data in item.get("assignments", []):
            btn_data = assign_data["button"]
            act_data = assign_data["action"]

            button = Button(
                button_id=btn_data["button_id"],
                name=btn_data["name"],
            )
            action = Action(
                action_id=act_data["action_id"],
                name=act_data["name"],
                application_id=act_data["application_id"],
                description=act_data.get("description", ""),
                binding_type=act_data.get("binding_type", "key"),
                binding_value=act_data.get("binding_value", ""),
            )
            profile.assign(button, action)

        # Restored after assign(), which touches the timestamp. Non-text values would
        # break the engine's ordering of candidate profiles.
        updated_at = item.get("updated_at")
        if isinstance(updated_at, str) and updated_at:
            profile.restore_updated_at(updated_at)

        return profile
