"""
Domain module for applications and actions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Action:
    """
    Represents an available capability or action within the context of an Application.

    Actions belong to an Application and can be referenced by multiple
    profiles associated with it.

    Extensions:
    - binding_type: Hardware binding type (e.g., 'key', 'macro', 'special').
    - binding_value: Value or physical key to send (e.g., '1', 'ctrl', 'alt+f4').
    """

    action_id: str
    name: str
    application_id: str
    description: str = ""
    binding_type: str = "key"
    binding_value: str = ""
    category: str = "General"

    def __post_init__(self):
        if not isinstance(self.action_id, str) or not self.action_id.strip():
            raise ValueError("action_id no puede estar vacío.")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("name no puede estar vacío.")
        if not isinstance(self.application_id, str) or not self.application_id.strip():
            raise ValueError("application_id no puede estar vacío.")

        b_type = (
            self.binding_type.strip()
            if isinstance(self.binding_type, str) and self.binding_type.strip()
            else "key"
        )
        b_val = (
            self.binding_value.strip()
            if isinstance(self.binding_value, str)
            else ""
        )
        cat = (
            self.category.strip()
            if isinstance(self.category, str) and self.category.strip()
            else "General"
        )

        object.__setattr__(self, "action_id", self.action_id.strip())
        object.__setattr__(self, "name", self.name.strip())
        object.__setattr__(self, "application_id", self.application_id.strip())
        object.__setattr__(self, "description", self.description.strip())
        object.__setattr__(self, "binding_type", b_type)
        object.__setattr__(self, "binding_value", b_val)
        object.__setattr__(self, "category", cat)


class Application:
    """
    Represents an application or video game serving as a usage context.

    Owns the catalog of actions available within its environment.
    Can exist independently without any associated profile.
    """

    def __init__(
        self,
        application_id: str,
        name: str,
        actions: Iterable[Action] | None = None,
        is_game: bool = False,
    ):
        if not isinstance(application_id, str) or not application_id.strip():
            raise ValueError("application_id no puede estar vacío.")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name no puede estar vacío.")

        self._application_id: str = application_id.strip()
        self._name: str = name.strip()
        self._is_game: bool = bool(is_game)
        self._actions: dict[str, Action] = {}

        if actions:
            for action in actions:
                self.add_action(action)

    @property
    def is_game(self) -> bool:
        """Whether the application is identified as a video game."""
        return self._is_game

    @property
    def application_id(self) -> str:
        """Unique context identifier (e.g., 'steam:230410')."""
        return self._application_id

    @property
    def name(self) -> str:
        """Human-friendly application name (e.g., 'Warframe')."""
        return self._name

    def change_name(self, new_name: str) -> None:
        """Update the human-readable application name."""
        if not isinstance(new_name, str) or not new_name.strip():
            raise ValueError("El nombre no puede estar vacío.")
        self._name = new_name.strip()

    def add_action(self, action: Action) -> None:
        """
        Register an available action on this application.

        Ensures the action belongs to the same context.
        """
        if not isinstance(action, Action):
            raise TypeError("action debe ser una instancia de Action.")
        if action.application_id != self._application_id:
            raise ValueError(
                f"No se puede agregar una acción perteneciente a '{action.application_id}' "
                f"en la aplicación '{self._application_id}'."
            )
        self._actions[action.action_id] = action

    def get_action(self, action_id: str) -> Action | None:
        """Look up an action by its ID."""
        if not isinstance(action_id, str):
            return None
        return self._actions.get(action_id.strip())

    def has_action(self, action_id: str) -> bool:
        """Return True if an action is registered."""
        if not isinstance(action_id, str):
            return False
        return action_id.strip() in self._actions

    def list_actions(self) -> tuple[Action, ...]:
        """Return an immutable tuple of all registered actions."""
        return tuple(self._actions.values())
