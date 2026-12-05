"""
Unit tests for the Profile domain layer and its invariants.
"""

from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

# Ensure 'src' is in Python's path
src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from domain import Action, Assignment, Button, DpiConfiguration, Profile, nearest_supported_dpi


class TestDomainButton(unittest.TestCase):
    def test_valid_button_creation(self):
        btn = Button(button_id="G5", name="Side Button G5")
        self.assertEqual(btn.button_id, "G5")
        self.assertEqual(btn.name, "Side Button G5")

    def test_invalid_button_raises_error(self):
        with self.assertRaises(ValueError):
            Button(button_id="", name="Valid")
        with self.assertRaises(ValueError):
            Button(button_id="G5", name="   ")


class TestDomainAction(unittest.TestCase):
    def test_valid_action_creation(self):
        act = Action(
            action_id="ability_1",
            name="Ability 1",
            application_id="steam:230410",
            description="Cast first ability",
        )
        self.assertEqual(act.action_id, "ability_1")
        self.assertEqual(act.name, "Ability 1")
        self.assertEqual(act.application_id, "steam:230410")
        self.assertEqual(act.description, "Cast first ability")

    def test_invalid_action_raises_error(self):
        with self.assertRaises(ValueError):
            Action(action_id="", name="Action", application_id="app_1")
        with self.assertRaises(ValueError):
            Action(action_id="act_1", name="   ", application_id="app_1")
        with self.assertRaises(ValueError):
            Action(action_id="act_1", name="Action", application_id="")


class TestDomainDpiConfiguration(unittest.TestCase):
    def test_valid_dpi(self):
        dpi = DpiConfiguration(1600)
        self.assertEqual(dpi.dpi, 1600)
        self.assertIsNone(dpi.shift_dpi)

    def test_valid_dpi_with_shift(self):
        dpi = DpiConfiguration(1600, shift_dpi=400)
        self.assertEqual(dpi.dpi, 1600)
        self.assertEqual(dpi.shift_dpi, 400)

    def test_dpi_out_of_bounds(self):
        with self.assertRaises(ValueError):
            DpiConfiguration(50)  # less than 100
        with self.assertRaises(ValueError):
            DpiConfiguration(30000)  # greater than 25600

    def test_shift_dpi_out_of_bounds(self):
        with self.assertRaises(ValueError):
            DpiConfiguration(1600, shift_dpi=50)
        with self.assertRaises(TypeError):
            DpiConfiguration(1600, shift_dpi="400")  # type: ignore

    def test_dpi_invalid_type(self):
        with self.assertRaises(TypeError):
            DpiConfiguration("1600")  # type: ignore
        with self.assertRaises(TypeError):
            DpiConfiguration(True)  # type: ignore

    def test_dpi_configuration_is_immutable(self) -> None:
        """[M-01] Verify that DpiConfiguration is an immutable dataclass (frozen=True)."""
        dpi = DpiConfiguration(1600, shift_dpi=400)
        with self.assertRaises(FrozenInstanceError):
            dpi.dpi = 800  # type: ignore
        with self.assertRaises(FrozenInstanceError):
            dpi.shift_dpi = 200  # type: ignore


class TestDomainAssignment(unittest.TestCase):
    def test_valid_assignment_creation(self):
        btn = Button(button_id="G5", name="G5")
        act = Action(action_id="act_1", name="Act 1", application_id="app_1")
        assignment = Assignment(button=btn, action=act)
        self.assertEqual(assignment.button, btn)
        self.assertEqual(assignment.action, act)

    def test_assignment_invalid_types_raise_error(self):
        btn = Button(button_id="G5", name="G5")
        act = Action(action_id="act_1", name="Act 1", application_id="app_1")
        with self.assertRaises(TypeError):
            Assignment(button="no_es_un_boton", action=act)  # type: ignore
        with self.assertRaises(TypeError):
            Assignment(button=btn, action="no_es_una_accion")  # type: ignore

    def test_assignment_is_immutable(self) -> None:
        """Verify that Assignment is an immutable dataclass (frozen=True)."""
        btn = Button(button_id="G5", name="G5")
        act = Action(action_id="act_1", name="Act 1", application_id="app_1")
        assignment = Assignment(button=btn, action=act)
        with self.assertRaises(FrozenInstanceError):
            assignment.button = Button(button_id="G4", name="G4")  # type: ignore
        with self.assertRaises(FrozenInstanceError):
            assignment.action = Action(action_id="act_2", name="Act 2", application_id="app_1")  # type: ignore



class TestDomainProfile(unittest.TestCase):
    def setUp(self):
        self.app_id = "steam:230410"
        self.profile = Profile(
            name="Saryn Principal",
            application_id=self.app_id,
            dpi=1200,
        )
        self.btn_g4 = Button(button_id="G4", name="G4")
        self.btn_g5 = Button(button_id="G5", name="G5")
        self.btn_g6 = Button(button_id="G6", name="G6")

        self.action_1 = Action(
            action_id="habilidad_1",
            name="Habilidad 1",
            application_id=self.app_id,
        )
        self.action_2 = Action(
            action_id="habilidad_2",
            name="Habilidad 2",
            application_id=self.app_id,
        )

    def test_profile_initial_state(self):
        self.assertEqual(self.profile.name, "Saryn Principal")
        self.assertEqual(self.profile.application_id, self.app_id)
        self.assertEqual(self.profile.dpi.dpi, 1200)
        self.assertIsNotNone(self.profile.id)
        self.assertEqual(len(self.profile.list_assignments()), 0)

    def test_change_name_validation(self):
        self.profile.change_name("Nuevo Nombre")
        self.assertEqual(self.profile.name, "Nuevo Nombre")

        with self.assertRaises(ValueError):
            self.profile.change_name("")
        with self.assertRaises(ValueError):
            self.profile.change_name("    ")

    def test_set_dpi(self):
        self.profile.set_dpi(2400)
        self.assertEqual(self.profile.dpi.dpi, 2400)

        with self.assertRaises(ValueError):
            self.profile.set_dpi(90)

    def test_assign_action_to_button(self):
        self.profile.assign(self.btn_g5, self.action_1)

        assignment = self.profile.get_assignment_for_button(self.btn_g5)
        self.assertIsNotNone(assignment)
        self.assertEqual(assignment.button, self.btn_g5)
        self.assertEqual(assignment.action, self.action_1)
        self.assertEqual(self.profile.get_button_for_action(self.action_1), self.btn_g5)

    def test_invariant_button_has_only_one_action(self):
        """If another action is assigned to the same button, the previous one is replaced."""
        self.profile.assign(self.btn_g5, self.action_1)
        self.profile.assign(self.btn_g5, self.action_2)

        assignment = self.profile.get_assignment_for_button(self.btn_g5)
        self.assertEqual(assignment.action, self.action_2)
        # Action 1 no longer has an assigned button
        self.assertIsNone(self.profile.get_button_for_action(self.action_1))
        self.assertEqual(len(self.profile.list_assignments()), 1)

    def test_invariant_action_assigned_to_only_one_button(self):
        """If an action is assigned to a new button, the previous button becomes free."""
        self.profile.assign(self.btn_g5, self.action_1)
        # Move action 1 from G5 to G6
        self.profile.assign(self.btn_g6, self.action_1)

        # G5 is now free
        self.assertIsNone(self.profile.get_assignment_for_button(self.btn_g5))
        # G6 has action 1
        assignment_g6 = self.profile.get_assignment_for_button(self.btn_g6)
        self.assertIsNotNone(assignment_g6)
        self.assertEqual(assignment_g6.action, self.action_1)
        self.assertEqual(len(self.profile.list_assignments()), 1)

    def test_cannot_assign_action_from_different_application(self):
        """Cannot assign an action from another game to this profile."""
        blender_action = Action(
            action_id="extrude",
            name="Extruir",
            application_id="desktop:blender",
        )
        with self.assertRaises(ValueError):
            self.profile.assign(self.btn_g4, blender_action)

    def test_unassign_button(self):
        self.profile.assign(self.btn_g5, self.action_1)
        self.assertTrue(self.profile.unassign_button(self.btn_g5))
        self.assertIsNone(self.profile.get_assignment_for_button(self.btn_g5))
        self.assertIsNone(self.profile.get_button_for_action(self.action_1))
        # Unassigning an already free button returns False
        self.assertFalse(self.profile.unassign_button(self.btn_g5))

    def test_unassign_action(self):
        self.profile.assign(self.btn_g5, self.action_1)
        self.assertTrue(self.profile.unassign_action(self.action_1))
        self.assertIsNone(self.profile.get_assignment_for_button(self.btn_g5))
        self.assertIsNone(self.profile.get_button_for_action(self.action_1))
        # Unassigning an already free action returns False
        self.assertFalse(self.profile.unassign_action(self.action_1))

    def test_list_assignments_immutability(self):
        self.profile.assign(self.btn_g4, self.action_1)
        self.profile.assign(self.btn_g5, self.action_2)

        assignments = self.profile.list_assignments()
        self.assertEqual(len(assignments), 2)
        self.assertIsInstance(assignments, tuple)

    def test_led_color_validation(self):
        self.assertIsNone(self.profile.led_color)

        self.profile.set_led_color("#00e5ff")
        self.assertEqual(self.profile.led_color, "#00E5FF")

        self.profile.set_led_color(None)
        self.assertIsNone(self.profile.led_color)

        with self.assertRaises(ValueError):
            self.profile.set_led_color("rojo")
        with self.assertRaises(ValueError):
            self.profile.set_led_color("#FFF")
        with self.assertRaises(TypeError):
            self.profile.set_led_color(12345)  # type: ignore

    def test_led_mode_default_and_custom(self):
        self.assertEqual(self.profile.led_mode, "on")
        self.assertIsNone(self.profile.led_duration)

        self.profile.set_led_mode("breathing", 2000)
        self.assertEqual(self.profile.led_mode, "breathing")
        self.assertEqual(self.profile.led_duration, 2000)

        self.profile.set_led_mode("cycle", 3500)
        self.assertEqual(self.profile.led_mode, "cycle")
        self.assertEqual(self.profile.led_duration, 3500)

        self.profile.set_led_mode("off")
        self.assertEqual(self.profile.led_mode, "off")
        self.assertIsNone(self.profile.led_duration)

        self.profile.set_led_mode("on")
        self.assertEqual(self.profile.led_mode, "on")
        self.assertIsNone(self.profile.led_duration)

    def test_led_mode_validation(self):
        with self.assertRaises(ValueError):
            self.profile.set_led_mode("rainbow")  # unknown mode

        with self.assertRaises(ValueError):
            self.profile.set_led_mode("on", duration=1500)  # duration not allowed in 'on'

        with self.assertRaises(ValueError):
            self.profile.set_led_mode("off", duration=1000)  # duration not allowed in 'off'

        with self.assertRaises(ValueError):
            self.profile.set_led_mode("breathing", duration=-100)  # duration <= 0

        with self.assertRaises(TypeError):
            self.profile.set_led_mode("cycle", duration="fast")  # type: ignore


    def test_timestamps_present_and_update(self):
        self.assertIsNotNone(self.profile.created_at)
        self.assertIsNotNone(self.profile.updated_at)

        original_updated = self.profile.updated_at
        self.profile.change_name("Nuevo Saryn")
        self.assertGreaterEqual(self.profile.updated_at, original_updated)


class TestNearestSupportedDpi(unittest.TestCase):
    SUPPORTED = [8500, 9000, 9500, 12000]

    def test_returns_supported_value_unchanged(self):
        self.assertEqual(nearest_supported_dpi(9000, self.SUPPORTED), 9000)

    def test_picks_closest_value(self):
        self.assertEqual(nearest_supported_dpi(9094, self.SUPPORTED), 9000)
        self.assertEqual(nearest_supported_dpi(9400, self.SUPPORTED), 9500)
        self.assertEqual(nearest_supported_dpi(30000, self.SUPPORTED), 12000)

    def test_tie_picks_lower_value(self):
        self.assertEqual(nearest_supported_dpi(9250, [9500, 9000]), 9000)

    def test_unknown_list_keeps_value(self):
        self.assertEqual(nearest_supported_dpi(9094, []), 9094)


if __name__ == "__main__":
    unittest.main()
