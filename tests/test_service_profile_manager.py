"""
Unit tests for ProfileManager.
"""

import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import MagicMock

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from domain import Action, Button
from services import ProfileManager
from storage import JsonProfileRepository


class TestProfileManager(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.file_path = Path(self.temp_dir.name) / "profiles.json"
        self.repo = JsonProfileRepository(self.file_path)
        self.manager = ProfileManager(self.repo)

        self.app_id = "steam:230410"
        self.btn_g4 = Button("G4", "Button G4")
        self.btn_g5 = Button("G5", "Button G5")
        self.action_1 = Action("ability_1", "Ability 1", self.app_id)
        self.action_2 = Action("ability_2", "Ability 2", self.app_id)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_create_profile_sets_first_as_default(self):
        profile1 = self.manager.create_profile("Perfil Uno", self.app_id, 1200)

        self.assertEqual(profile1.name, "Perfil Uno")
        self.assertEqual(profile1.application_id, self.app_id)
        self.assertEqual(profile1.dpi.dpi, 1200)

        # Must automatically be the default
        default_profile = self.manager.get_default_profile(self.app_id)
        self.assertIsNotNone(default_profile)
        self.assertEqual(default_profile.id, profile1.id)

        # The second profile does not overwrite the existing default
        profile2 = self.manager.create_profile("Perfil Dos", self.app_id, 1600)
        current_default = self.manager.get_default_profile(self.app_id)
        self.assertEqual(current_default.id, profile1.id)

    def test_rename_profile(self):
        profile = self.manager.create_profile("Original", self.app_id)
        updated = self.manager.rename_profile(profile.id, "Renombrado")

        self.assertEqual(updated.name, "Renombrado")

        # Verify persistence on disk
        saved = self.repo.get_by_id(profile.id)
        self.assertEqual(saved.name, "Renombrado")

    def test_set_profile_dpi(self):
        profile = self.manager.create_profile("Perfil DPI", self.app_id, 800)
        updated = self.manager.set_profile_dpi(profile.id, 2400)

        self.assertEqual(updated.dpi.dpi, 2400)
        saved = self.repo.get_by_id(profile.id)
        self.assertEqual(saved.dpi.dpi, 2400)

    def test_set_profile_led_color(self):
        profile = self.manager.create_profile("Perfil LED", self.app_id, 800, led_color="#FF0000")
        self.assertEqual(profile.led_color, "#FF0000")

        updated = self.manager.set_profile_led_color(profile.id, "#00FF00")
        self.assertEqual(updated.led_color, "#00FF00")
        saved = self.repo.get_by_id(profile.id)
        self.assertEqual(saved.led_color, "#00FF00")

    def test_assign_and_unassign_button(self):
        profile = self.manager.create_profile("Perfil Asignaciones", self.app_id)

        # Assign
        self.manager.assign_button(profile.id, self.btn_g5, self.action_1)
        saved = self.repo.get_by_id(profile.id)
        self.assertEqual(len(saved.list_assignments()), 1)
        self.assertEqual(saved.get_assignment_for_button(self.btn_g5).action, self.action_1)

        # Unassign
        self.manager.unassign_button(profile.id, self.btn_g5)
        saved = self.repo.get_by_id(profile.id)
        self.assertIsNone(saved.get_assignment_for_button(self.btn_g5))
        self.assertEqual(len(saved.list_assignments()), 0)

    def test_reset_profile(self):
        profile = self.manager.create_profile("Perfil Para Resetear", self.app_id)
        self.manager.assign_button(profile.id, self.btn_g4, self.action_1)
        self.manager.assign_button(profile.id, self.btn_g5, self.action_2)

        saved = self.repo.get_by_id(profile.id)
        self.assertEqual(len(saved.list_assignments()), 2)

        # Reset
        reset = self.manager.reset_profile(profile.id)
        self.assertEqual(len(reset.list_assignments()), 0)

        # Verify reset persistence
        saved_after_reset = self.repo.get_by_id(profile.id)
        self.assertEqual(len(saved_after_reset.list_assignments()), 0)
        # The profile still exists, only its assignments were cleared
        self.assertEqual(saved_after_reset.name, "Perfil Para Resetear")

    def test_get_active_profile_for_application(self):
        # Case 1: Application with no profiles
        self.assertIsNone(self.manager.get_active_profile_for_application("app:desconocida"))

        # Case 2: Application with profiles and explicit default
        p1 = self.manager.create_profile("P1", self.app_id)
        p2 = self.manager.create_profile("P2", self.app_id)

        self.manager.set_default_profile(self.app_id, p2.id)
        active = self.manager.get_active_profile_for_application(self.app_id)
        self.assertEqual(active.id, p2.id)

    def test_operations_on_non_existent_profile_raise_error(self):
        with self.assertRaises(KeyError):
            self.manager.rename_profile("id_inexistente", "Nuevo")
        with self.assertRaises(KeyError):
            self.manager.set_profile_dpi("id_inexistente", 1200)
        with self.assertRaises(KeyError):
            self.manager.reset_profile("id_inexistente")


    def test_duplicate_profile_copies_all_settings_and_assignments(self):
        original = self.manager.create_profile(
            "Original", self.app_id, 3200, led_color="#123456", led_mode="breathing", led_duration=2500
        )
        self.manager.assign_button(original.id, self.btn_g5, self.action_1)

        cloned = self.manager.duplicate_profile(self.manager.get_profile(original.id), "Copia de Original")

        self.assertNotEqual(cloned.id, original.id)
        self.assertEqual(cloned.name, "Copia de Original")
        self.assertEqual(cloned.application_id, self.app_id)
        self.assertEqual(cloned.dpi.dpi, 3200)
        self.assertEqual(cloned.led_color, "#123456")
        self.assertEqual(cloned.led_mode, "breathing")
        self.assertEqual(cloned.led_duration, 2500)
        self.assertEqual(len(cloned.list_assignments()), 1)
        self.assertEqual(cloned.get_assignment_for_button(self.btn_g5).action.action_id, "ability_1")

    def test_set_profile_led_mode(self):
        profile = self.manager.create_profile("Modo Test", self.app_id)
        self.assertEqual(profile.led_mode, "on")

        updated = self.manager.set_profile_led_mode(profile.id, "cycle", 3000)
        self.assertEqual(updated.led_mode, "cycle")
        self.assertEqual(updated.led_duration, 3000)

        saved = self.repo.get_by_id(profile.id)
        self.assertEqual(saved.led_mode, "cycle")
        self.assertEqual(saved.led_duration, 3000)

    def test_delete_profile_service(self):
        p = self.manager.create_profile("Por Eliminar", self.app_id)
        self.assertTrue(self.manager.delete_profile(p.id))
        self.assertIsNone(self.repo.get_by_id(p.id))

    def test_notifications_enabled_service(self):
        self.assertTrue(self.manager.get_notifications_enabled())
        self.manager.set_notifications_enabled(False)
        self.assertFalse(self.manager.get_notifications_enabled())
        self.manager.set_notifications_enabled(True)
        self.assertTrue(self.manager.get_notifications_enabled())

    def test_profile_manager_defaults_when_repository_lacks_features(self):
        """[M-01, M-02] Verify is_corrupted is False and get_notifications_enabled is True if the repo lacks them."""
        mock_repo = MagicMock(spec=["get_all", "get_by_id", "save", "delete"])
        mgr = ProfileManager(mock_repo)
        # M-01: getattr(self._repository, "is_corrupted", False)
        self.assertFalse(mgr.is_corrupted)
        # M-02: return True by default if the repo lacks get_notifications_enabled
        self.assertTrue(mgr.get_notifications_enabled())

    def test_get_target_profile_for_app_desktop_fallback_without_colon(self):
        """[M-03] Verify that an application_id without a colon resolves as desktop:<app>."""
        # Create profile for 'desktop:vlc'
        prof = self.manager.create_profile("VLC Profile", "desktop:vlc", 1600)
        self.manager.set_default_profile("desktop:vlc", prof.id)

        # Query using only "vlc" without a colon
        resolved = self.manager.get_active_profile_for_application("vlc")
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.id, prof.id)



if __name__ == "__main__":
    unittest.main()
