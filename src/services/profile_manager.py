"""
Profile management service module (ProfileManager).
"""

from __future__ import annotations

import json
from pathlib import Path

from domain import Action, Button, DpiConfiguration, Profile
from storage.profile_repository import ProfileRepository


class ProfileManager:
    """
    Application service for orchestrating and managing profile lifecycles.

    Coordinates creation, modification, control assignment, reset, and
    active/default profile selection for each usage context.
    """

    def __init__(self, repository: ProfileRepository) -> None:
        self._repository = repository

    @property
    def is_corrupted(self) -> bool:
        """Whether the underlying repository is in a corrupted state."""
        return getattr(self._repository, "is_corrupted", False)

    @property
    def corrupt_backup_path(self) -> Path | None:
        """Path to the corrupted file backup if one was created."""
        return getattr(self._repository, "corrupt_backup_path", None)

    def get_notifications_enabled(self) -> bool:
        """Query whether OSD notifications are enabled in persistence."""
        if hasattr(self._repository, "get_notifications_enabled"):
            return self._repository.get_notifications_enabled()
        return True

    def set_notifications_enabled(self, enabled: bool) -> None:
        """Persist the OSD notification enabled preference."""
        if hasattr(self._repository, "set_notifications_enabled"):
            self._repository.set_notifications_enabled(enabled)

    def get_theme_accent(self) -> str:
        """Query the UI accent color from persistence."""
        if hasattr(self._repository, "get_theme_accent"):
            return self._repository.get_theme_accent()
        return "crimson"

    def set_theme_accent(self, accent: str) -> None:
        """Persist the UI accent color preference."""
        if hasattr(self._repository, "set_theme_accent"):
            self._repository.set_theme_accent(accent)

    def create_profile(
        self,
        name: str,
        application_id: str,
        dpi: int | DpiConfiguration = 800,
        led_color: str | None = None,
        led_mode: str = "on",
        led_duration: int | None = None,
    ) -> Profile:
        """
        Create a new profile, persist it, and automatically set it as
        default if it is the first profile associated with the application.
        """
        profile = Profile(
            name=name,
            application_id=application_id,
            dpi=dpi,
            led_color=led_color,
            led_mode=led_mode,
            led_duration=led_duration,
        )

        self._repository.save(profile)

        # If there was no default profile for this application, set this one as default
        current_default = self._repository.get_default_profile_id(application_id)
        if current_default is None:
            self._repository.set_default_profile_id(application_id, profile.id)

        return profile

    def save_profile(self, profile: Profile, expected_updated_at: str | None = None) -> Profile:
        """
        Persist a profile (new or modified) in the repository and set it
        as default if none was configured previously.

        With expected_updated_at, raise ProfileConflictError if the stored
        profile changed since it was read.
        """
        self._repository.save(profile, expected_updated_at=expected_updated_at)
        current_default = self._repository.get_default_profile_id(profile.application_id)
        if current_default is None:
            self._repository.set_default_profile_id(profile.application_id, profile.id)
        return profile

    def get_profile(self, profile_id: str) -> Profile | None:
        """
        Fetch a profile by its unique ID.
        """
        return self._repository.get_by_id(profile_id)

    def get_profiles_for_application(
        self, application_id: str
    ) -> tuple[Profile, ...]:
        """
        Return all profiles associated with an application.
        """
        return self._repository.get_by_application(application_id)

    def rename_profile(self, profile_id: str, new_name: str) -> Profile:
        """
        Change the human-readable name of a profile and persist the change.
        """
        profile = self._get_required_profile(profile_id)
        profile.change_name(new_name)
        self._repository.save(profile)
        return profile

    def set_profile_dpi(
        self, profile_id: str, dpi: int | DpiConfiguration
    ) -> Profile:
        """
        Update a profile's DPI and persist the change.
        """
        profile = self._get_required_profile(profile_id)
        profile.set_dpi(dpi)
        self._repository.save(profile)
        return profile

    def set_profile_led_color(
        self, profile_id: str, color: str | None
    ) -> Profile:
        """
        Set the profile LED color in '#RRGGBB' format or None.
        """
        profile = self._get_required_profile(profile_id)
        profile.set_led_color(color)
        self._repository.save(profile)
        return profile

    def set_profile_led_mode(
        self, profile_id: str, mode: str, duration: int | None = None
    ) -> Profile:
        """
        Configure the LED lighting mode ('on', 'breathing', 'cycle', 'off')
        and its optional duration/speed.
        """
        profile = self._get_required_profile(profile_id)
        profile.set_led_mode(mode, duration)
        self._repository.save(profile)
        return profile

    def assign_button(
        self, profile_id: str, button: Button, action: Action
    ) -> Profile:
        """
        Assign an action to a button inside a profile and persist the change.
        """
        profile = self._get_required_profile(profile_id)
        profile.assign(button, action)
        self._repository.save(profile)
        return profile

    def unassign_button(
        self, profile_id: str, button: Button | str
    ) -> Profile:
        """
        Unassign the current binding from a button and persist the change.
        """
        profile = self._get_required_profile(profile_id)
        profile.unassign_button(button)
        self._repository.save(profile)
        return profile

    def unassign_action(
        self, profile_id: str, action: Action | str
    ) -> Profile:
        """
        Unbind an action from any button inside the profile and persist the change.
        """
        profile = self._get_required_profile(profile_id)
        profile.unassign_action(action)
        self._repository.save(profile)
        return profile

    def reset_profile(self, profile_id: str) -> Profile:
        """
        Reset the profile by clearing all its assignments (cleanup instead of deletion).
        """
        profile = self._get_required_profile(profile_id)
        profile.clear_assignments()
        self._repository.save(profile)
        return profile

    def duplicate_profile(self, source: Profile, new_name: str) -> Profile:
        """
        Create an identical copy of the given profile, unsaved edits included, with a new name.
        """
        clone = Profile(
            name=new_name,
            application_id=source.application_id,
            dpi=DpiConfiguration(source.dpi.dpi, source.dpi.shift_dpi),
            led_color=source.led_color,
            led_mode=source.led_mode,
            led_duration=source.led_duration,
        )
        for assignment in source.list_assignments():
            clone.assign(assignment.button, assignment.action)

        self._repository.save(clone)
        return clone

    def delete_profile(self, profile_id: str) -> bool:
        """
        Permanently delete a profile.
        """
        return self._repository.delete(profile_id)

    def set_default_profile(self, application_id: str, profile_id: str) -> None:
        """
        Explicitly set the default profile for an application.
        """
        self._repository.set_default_profile_id(application_id, profile_id)

    def get_default_profile(self, application_id: str) -> Profile | None:
        """
        Return the Profile entity marked as default for the application, or None.
        """
        default_id = self._repository.get_default_profile_id(application_id)
        if default_id is None:
            return None
        return self._repository.get_by_id(default_id)

    def list_all_profiles(self) -> tuple[Profile, ...]:
        """Return all profiles registered in the repository."""
        return self._repository.list_all()

    def get_active_profile_for_application(
        self, application_id: str
    ) -> Profile | None:
        """
        Selection rule: determine which profile should activate for an application.

        1. If a configured default profile exists, return it.
        2. If no explicit default exists but profiles are configured, return the first one.
        3. Tolerate variants with/without 'desktop:' prefix for direct executable matching.
        4. If the application has no profiles, return None.
        """
        default_profile = self.get_default_profile(application_id)
        if default_profile is not None:
            return default_profile

        profiles = self.get_profiles_for_application(application_id)
        if profiles:
            return profiles[0]

        alt_id = None
        if application_id.startswith("desktop:"):
            alt_id = application_id[8:]
        elif ":" not in application_id:
            alt_id = f"desktop:{application_id.casefold()}"

        if alt_id:
            default_profile = self.get_default_profile(alt_id)
            if default_profile is not None:
                return default_profile
            profiles = self.get_profiles_for_application(alt_id)
            if profiles:
                return profiles[0]

        return None

    def _get_required_profile(self, profile_id: str) -> Profile:
        profile = self._repository.get_by_id(profile_id)
        if profile is None:
            raise KeyError(f"Profile with ID '{profile_id}' not found.")
        return profile

    def export_to_file(
        self, file_path: str | Path, application_id: str | None = None
    ) -> int:
        """
        Export profiles to a JSON file. Return the number of exported profiles.
        """
        path = Path(file_path).expanduser().resolve()
        data = self._repository.export_data(application_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4, ensure_ascii=False)
        return len(data.get("profiles", []))

    def import_from_file(
        self, file_path: str | Path, overwrite: bool = False
    ) -> tuple[int, int]:
        """
        Import profiles from a JSON file. Return (imported_or_updated, skipped).
        """
        path = Path(file_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"File '{path}' does not exist or is not a regular file.")
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return self._repository.import_data(data, overwrite=overwrite)
