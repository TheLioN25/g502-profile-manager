"""
Action preset catalog module for games and applications.

Provides preconfigured action libraries with real keys and bindings
for popular games and productivity contexts.
"""

from __future__ import annotations

from domain import Action, Application


PRESETS: dict[str, list[dict[str, str]]] = {
    # Warframe (Steam AppID 230410)
    "steam:230410": [
        {
            "action_id": "wf_ability_1",
            "name": "Ability 1",
            "description": "Cast the first Warframe ability",
            "binding_type": "key",
            "binding_value": "1",
        },
        {
            "action_id": "wf_ability_2",
            "name": "Ability 2",
            "description": "Cast the second Warframe ability",
            "binding_type": "key",
            "binding_value": "2",
        },
        {
            "action_id": "wf_ability_3",
            "name": "Ability 3",
            "description": "Cast the third Warframe ability",
            "binding_type": "key",
            "binding_value": "3",
        },
        {
            "action_id": "wf_ability_4",
            "name": "Ability 4 (Ultimate)",
            "description": "Cast the ultimate ability",
            "binding_type": "key",
            "binding_value": "4",
        },
        {
            "action_id": "wf_melee",
            "name": "Melee Attack",
            "description": "Quick melee attack",
            "binding_type": "key",
            "binding_value": "e",
        },
        {
            "action_id": "wf_crouch",
            "name": "Crouch / Slide",
            "description": "Crouch or start sliding",
            "binding_type": "key",
            "binding_value": "leftctrl",
        },
        {
            "action_id": "wf_interact",
            "name": "Context / Interact",
            "description": "Open doors, hack, or interact",
            "binding_type": "key",
            "binding_value": "x",
        },
    ],
    # Guild Wars 2 (Steam AppID 1284210)
    "steam:1284210": [
        {
            "action_id": "gw2_skill_1",
            "name": "Skill 1 (Auto-attack)",
            "description": "First weapon skill",
            "binding_type": "key",
            "binding_value": "1",
        },
        {
            "action_id": "gw2_skill_2",
            "name": "Skill 2",
            "description": "Second weapon skill",
            "binding_type": "key",
            "binding_value": "2",
        },
        {
            "action_id": "gw2_skill_3",
            "name": "Skill 3",
            "description": "Third weapon skill",
            "binding_type": "key",
            "binding_value": "3",
        },
        {
            "action_id": "gw2_dodge",
            "name": "Dodge",
            "description": "Evade roll",
            "binding_type": "key",
            "binding_value": "v",
        },
        {
            "action_id": "gw2_heal",
            "name": "Healing",
            "description": "Emergency healing skill (Slot 6)",
            "binding_type": "key",
            "binding_value": "6",
        },
        {
            "action_id": "gw2_elite",
            "name": "Elite Skill",
            "description": "Elite skill (Slot 0)",
            "binding_type": "key",
            "binding_value": "0",
        },
    ],
    # Desktop / General / Productivity
    "desktop:general": [
        {
            "action_id": "gen_copy",
            "name": "Copy",
            "description": "Copy to clipboard (Ctrl+C)",
            "binding_type": "macro",
            "binding_value": "ctrl+c",
        },
        {
            "action_id": "gen_paste",
            "name": "Paste",
            "description": "Paste from clipboard (Ctrl+V)",
            "binding_type": "macro",
            "binding_value": "ctrl+v",
        },
        {
            "action_id": "gen_undo",
            "name": "Undo",
            "description": "Undo last action (Ctrl+Z)",
            "binding_type": "macro",
            "binding_value": "ctrl+z",
        },
    ],
}


from services.action_catalog import ActionCatalogService

_catalog_service = ActionCatalogService()


def get_preset_actions_for_application(application_id: str) -> tuple[Action, ...]:
    """
    Return predefined actions available for an application.
    Queries the modular JSON preset and catalog service.
    """
    if not isinstance(application_id, str):
        return ()

    actions = _catalog_service.get_actions_for_application(application_id)
    if actions:
        return actions

    app_key = application_id.strip().casefold()
    raw_actions = PRESETS.get(app_key, [])

    result = []
    for item in raw_actions:
        result.append(
            Action(
                action_id=item["action_id"],
                name=item["name"],
                application_id=application_id.strip(),
                description=item.get("description", ""),
                binding_type=item.get("binding_type", "key"),
                binding_value=item.get("binding_value", ""),
                category=item.get("category", "General"),
            )
        )

    return tuple(result)


def populate_application_actions(application: Application) -> int:
    """
    Populate an Application instance with its corresponding predefined actions.
    Return the number of added actions.
    """
    if not isinstance(application, Application):
        raise TypeError("application must be an instance of Application.")

    return _catalog_service.populate_application_actions(application)
