"""
Profile domain module for G502 Profile Manager.

Contains entities and value objects related to user preferences
for a given application (Profile, Assignment, DpiConfiguration).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
import uuid

from .application import Action
from .device import Button


@dataclass(frozen=True)
class DpiConfiguration:
    """
    Value object representing sensitivity (DPI) configuration.

    Extensions:
    - dpi: Primary active sensitivity.
    - shift_dpi: Temporary sensitivity while holding the G502 sniper button.
    """

    dpi: int
    shift_dpi: int | None = None

    MIN_DPI: int = 100
    MAX_DPI: int = 25600

    def __post_init__(self) -> None:
        if not isinstance(self.dpi, int) or isinstance(self.dpi, bool):
            raise TypeError("DPI must be an integer.")
        if self.dpi < self.MIN_DPI or self.dpi > self.MAX_DPI:
            raise ValueError(
                f"DPI out of allowed range [{self.MIN_DPI}, {self.MAX_DPI}]: {self.dpi}"
            )

        if self.shift_dpi is not None:
            if not isinstance(self.shift_dpi, int) or isinstance(self.shift_dpi, bool):
                raise TypeError("shift_dpi must be an integer.")
            if self.shift_dpi < self.MIN_DPI or self.shift_dpi > self.MAX_DPI:
                raise ValueError(
                    f"shift_dpi out of allowed range [{self.MIN_DPI}, {self.MAX_DPI}]: {self.shift_dpi}"
                )


def nearest_supported_dpi(dpi: int, supported: list[int]) -> int:
    """
    Closest value the sensor accepts (the lower one on ties).
    Returns the value unchanged when the supported list is unknown.
    """
    return min(supported, key=lambda s: (abs(s - dpi), s), default=dpi)


@dataclass(frozen=True)
class Assignment:
    """
    Represents the binding between an Action and a Button inside a Profile.
    """

    button: Button
    action: Action

    def __post_init__(self) -> None:
        if not isinstance(self.button, Button):
            raise TypeError("button must be an instance of Button.")
        if not isinstance(self.action, Action):
            raise TypeError("action must be an instance of Action.")


VALID_LED_MODES: frozenset[str] = frozenset({"on", "breathing", "cycle", "off"})


class Profile:
    """
    Aggregate root representing user interaction preferences
    for a given application.

    Enforces business invariants:
    - 1 button can only have 1 action at a time.
    - 1 action can only be assigned to 1 button at a time within the same profile.
    - Independent of physical infrastructure or operating system.

    Extensions:
    - led_color: RGB color in hex format ('#RRGGBB') for hardware visual feedback.
    - led_mode: Lighting mode ('on', 'breathing', 'cycle', 'off').
    - led_duration: Effect duration/speed in ms (for 'breathing' and 'cycle').
    - created_at / updated_at: ISO timestamps for traceability.
    """

    def __init__(
        self,
        name: str,
        application_id: str,
        dpi: int | DpiConfiguration = 800,
        led_color: str | None = None,
        led_mode: str = "on",
        led_duration: int | None = None,
        profile_id: str | None = None,
        created_at: str | None = None,
    ) -> None:
        self._id: str = profile_id or str(uuid.uuid4())
        self._application_id: str = self._validate_application_id(application_id)
        self._name: str = ""
        self.change_name(name)

        self._dpi: DpiConfiguration = (
            dpi if isinstance(dpi, DpiConfiguration) else DpiConfiguration(dpi)
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        self._created_at: str = created_at or now_iso
        self._updated_at: str = now_iso

        self._led_color: str | None = None
        if led_color is not None:
            self.set_led_color(led_color)

        self._led_mode: str = "on"
        self._led_duration: int | None = None
        if led_mode is not None:
            self.set_led_mode(led_mode, led_duration)

        self._assignments: dict[str, Assignment] = {}

    def restore_updated_at(self, updated_at: str) -> None:
        """Restore the persisted modification timestamp after rebuilding a stored profile."""
        self._updated_at = updated_at

    @property
    def id(self) -> str:
        """Unique, immutable technical identifier of the profile."""
        return self._id

    @property
    def name(self) -> str:
        """Human-readable profile name."""
        return self._name

    @property
    def application_id(self) -> str:
        """Identifier of the application associated with this profile."""
        return self._application_id

    @property
    def dpi(self) -> DpiConfiguration:
        """Current DPI configuration of the profile."""
        return self._dpi

    @property
    def led_color(self) -> str | None:
        """RGB color in '#RRGGBB' format, or None if not configured."""
        return self._led_color

    @property
    def led_mode(self) -> str:
        """Lighting mode ('on', 'breathing', 'cycle', 'off')."""
        return self._led_mode

    @property
    def led_duration(self) -> int | None:
        """Effect duration/speed in milliseconds (for 'breathing' and 'cycle')."""
        return self._led_duration

    @property
    def created_at(self) -> str:
        """ISO creation timestamp of the profile."""
        return self._created_at

    @property
    def updated_at(self) -> str:
        """ISO timestamp of the last profile modification."""
        return self._updated_at

    def change_name(self, new_name: str) -> None:
        """
        Update the profile name, ensuring it is not empty.
        """
        if not isinstance(new_name, str) or not new_name.strip():
            raise ValueError("Profile name cannot be empty.")
        self._name = new_name.strip()
        self._touch()

    def set_dpi(self, dpi: int | DpiConfiguration) -> None:
        """
        Update the DPI value while validating allowed ranges.
        """
        if isinstance(dpi, DpiConfiguration):
            self._dpi = dpi
        else:
            self._dpi = DpiConfiguration(dpi)
        self._touch()

    def set_led_color(self, color: str | None) -> None:
        """
        Set the LED color in '#RRGGBB' format, or None to disable it.
        """
        if color is None:
            self._led_color = None
        else:
            if not isinstance(color, str):
                raise TypeError("led_color must be a string.")
            color_clean = color.strip()
            if not re.match(r"^#[0-9a-fA-F]{6}$", color_clean):
                raise ValueError(
                    f"Invalid color format: '{color}'. Must be hexadecimal '#RRGGBB' (e.g. '#00E5FF')."
                )
            self._led_color = color_clean.upper()

        self._touch()

    def set_led_mode(self, mode: str, duration: int | None = None) -> None:
        """
        Set the LED lighting mode and optional duration/speed.
        Valid modes: 'on', 'breathing', 'cycle', 'off'.
        """
        if not isinstance(mode, str):
            raise TypeError("led_mode must be a string.")
        mode_clean = mode.strip().lower()
        if mode_clean not in VALID_LED_MODES:
            raise ValueError(
                f"Unsupported lighting mode: '{mode}'. Valid modes: {sorted(VALID_LED_MODES)}"
            )
        self._led_mode = mode_clean

        if duration is not None:
            if not isinstance(duration, int) or isinstance(duration, bool):
                raise TypeError("led_duration must be an integer in milliseconds.")
            if duration <= 0:
                raise ValueError("led_duration must be a positive integer in milliseconds.")
            if mode_clean not in ("breathing", "cycle"):
                raise ValueError(f"led_duration is not applicable to mode '{mode_clean}'.")
            self._led_duration = duration
        elif mode_clean not in ("breathing", "cycle"):
            self._led_duration = None

        self._touch()

    def assign(self, button: Button, action: Action) -> None:
        """
        Assign an action to a button.

        Enforces invariants:
        1. If the action was already assigned to another button, that previous button is freed.
        2. If the button already had another action, it is replaced.
        3. The action must belong to the same application as the profile.
        """
        if not isinstance(button, Button):
            raise TypeError("button must be an instance of Button.")
        if not isinstance(action, Action):
            raise TypeError("action must be an instance of Action.")

        if action.application_id != self._application_id:
            raise ValueError(
                f"Cannot assign an action from '{action.application_id}' "
                f"to a profile belonging to '{self._application_id}'."
            )

        # Invariant 1: If the action was already on another button, free that button
        self.unassign_action(action)

        # Invariant 2: Assign to the new button (overwrites any previous action)
        self._assignments[button.button_id] = Assignment(button=button, action=action)
        self._touch()

    def unassign_button(self, button: Button | str) -> bool:
        """
        Unassign the current action from a button.
        Return True if an assignment existed and was removed, False otherwise.
        """
        button_id = button.button_id if isinstance(button, Button) else button
        if button_id in self._assignments:
            del self._assignments[button_id]
            self._touch()
            return True
        return False

    def unassign_action(self, action: Action | str) -> bool:
        """
        Unbind an action from any assigned button within this profile.
        Return True if it was assigned and freed, False otherwise.
        """
        action_id = action.action_id if isinstance(action, Action) else action
        target_button_id: str | None = None

        for b_id, assignment in self._assignments.items():
            if assignment.action.action_id == action_id:
                target_button_id = b_id
                break

        if target_button_id is not None:
            del self._assignments[target_button_id]
            self._touch()
            return True

        return False

    def get_assignment_for_button(self, button: Button | str) -> Assignment | None:
        """
        Return the current assignment of a button, or None if unassigned.
        """
        button_id = button.button_id if isinstance(button, Button) else button
        return self._assignments.get(button_id)

    def get_button_for_action(self, action: Action | str) -> Button | None:
        """
        Return the button assigned to an action, or None if unassigned.
        """
        action_id = action.action_id if isinstance(action, Action) else action
        for assignment in self._assignments.values():
            if assignment.action.action_id == action_id:
                return assignment.button
        return None

    def list_assignments(self) -> tuple[Assignment, ...]:
        """
        Return an immutable tuple of all active assignments.
        """
        return tuple(self._assignments.values())

    def clear_assignments(self) -> None:
        """
        Remove all active assignments from the profile, resetting it to a clean state.
        """
        self._assignments.clear()
        self._touch()

    def _touch(self) -> None:
        self._updated_at = datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _validate_application_id(application_id: str) -> str:
        if not isinstance(application_id, str) or not application_id.strip():
            raise ValueError("application_id cannot be empty.")
        return application_id.strip()
