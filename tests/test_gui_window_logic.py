"""
Unit tests for GTK4 / Libadwaita GUI logic.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, call, patch

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from domain import Action, Application, Button, DpiConfiguration, Profile, G502_VARIANTS
from engine import AutomationEngine
from gui.app import G502Application
from gui.dialogs import ActionPickerDialog, NewProfileDialog
from gui.performance_panel import QUICK_DPIS
from gui.window import MainWindow, BUTTON_DEFINITIONS
from services.action_catalog import ActionCatalogService
from services.profile_manager import ProfileManager
from storage.profile_repository import JsonProfileRepository


class TestGuiLogic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Initialize Adw for test environment
        Adw.init()

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.profiles_path = Path(self.temp_dir.name) / "profiles.json"
        self.repo = JsonProfileRepository(self.profiles_path)
        self.profile_manager = ProfileManager(self.repo)
        self.catalog_service = ActionCatalogService()

        # Isolate i18n preferences file to avoid modifying user environment
        self.pref_file = Path(self.temp_dir.name) / "test-gui-preferences.json"
        from i18n import set_preferences_file, set_language
        set_preferences_file(self.pref_file)
        set_language("es", persist=False)

        # Mock discovery adapter
        self.mock_discovery = MagicMock()
        self.mock_discovery.discover_all_applications.return_value = [
            Application(application_id="steam:230410", name="Warframe"),
            Application(application_id="steam:1284210", name="Guild Wars 2"),
        ]

        # Mock ratbag adapter
        self.mock_ratbag = MagicMock()
        self.mock_ratbag.find_device.return_value = "warbling-mara"
        self.mock_ratbag.apply_profile.return_value = True
        self.mock_ratbag.get_supported_dpis.return_value = []

        self.app = G502Application()
        self._subp_patcher = patch('subprocess.run')
        self.mock_subp = self._subp_patcher.start()
        self.mock_subp.return_value.returncode = 0
        self.mock_subp.return_value.stdout = 'inactive'

        # Worker threads and GLib.idle_add run inline, so a new window shows its first mouse
        # read right away. Tests about the background read patch them again on their own.
        # A test that turns auto-detection on must inject a fake engine: inline, a real
        # engine's run() would loop forever.
        for inline_patch in self._run_threads_inline():
            inline_patch.start()
            self.addCleanup(inline_patch.stop)

    def tearDown(self):
        from i18n import get_default_preferences_file, set_preferences_file, set_language
        set_preferences_file(get_default_preferences_file())
        set_language("es", persist=False)
        self._subp_patcher.stop()
        self.temp_dir.cleanup()

    def test_application_instantiation(self):
        self.assertEqual(self.app.get_application_id(), "io.github.thelion.G502ProfileManager")

    def test_main_window_initialization(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        self.assertIsNotNone(window)
        self.assertEqual(window.get_title(), "G502 Profile Manager")
        self.assertEqual(len(window._app_rows), 2)
        # Verify G502 buttons are mapped
        self.assertIn("G5", window._button_rows)
        self.assertIn("G4", window._button_rows)
        self.assertIn("SNIPER", window._button_rows)
        self.assertIn("G7", window._button_rows)
        self.assertIn("G8", window._button_rows)

    def _window_with_warframe(self, dpi: int = 8000) -> MainWindow:
        self.mock_ratbag.get_supported_dpis.return_value = [1500, 8500, 9000, 9500, 21000]
        self.profile_manager.create_profile(name="WF", application_id="steam:230410", dpi=dpi)
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        window._select_application(Application(application_id="steam:230410", name="Warframe"))
        return window

    def _saved_dpi(self) -> int:
        return self.profile_manager.get_active_profile_for_application("steam:230410").dpi.dpi

    def test_typed_dpi_snaps_to_nearest_supported(self):
        window = self._window_with_warframe()
        window._dpi_entry.set_text("9094")
        window._dpi_entry.emit("activate")
        self.assertEqual(window._dpi_entry.get_text(), "9000")
        self.assertEqual(window._dpi_adjustment.get_value(), 9000)
        self.assertEqual(window._current_profile.dpi.dpi, 9000)

    def test_invalid_typed_dpi_is_discarded(self):
        window = self._window_with_warframe()
        window._dpi_entry.set_text("abc")
        window._dpi_entry.emit("activate")
        self.assertEqual(window._dpi_entry.get_text(), "8000")
        self.assertEqual(window._current_profile.dpi.dpi, 8000)

    def test_save_commits_pending_typed_dpi(self):
        window = self._window_with_warframe()
        window._dpi_entry.set_text("1490")
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 1500)

    def test_save_snaps_value_chosen_with_slider(self):
        window = self._window_with_warframe()
        window._dpi_adjustment.set_value(9400)
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 9500)

    def test_save_keeps_untouched_unsupported_dpi(self):
        window = self._window_with_warframe(dpi=21126)
        self.assertIn("21000", window._dpi_row.get_subtitle())
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 21126)

    def _rename_from_another_process(self, new_name: str) -> None:
        other = ProfileManager(JsonProfileRepository(self.profiles_path))
        profile_id = other.get_active_profile_for_application("steam:230410").id
        other.rename_profile(profile_id, new_name)

    def _save_with_conflict(self, window: MainWindow):
        """Click Save on a profile renamed outside; return the dialog's response handler."""
        self._rename_from_another_process("Renamed outside")
        window._dpi_adjustment.set_value(9000)
        with patch("gui.window.Adw.MessageDialog") as dialog_cls:
            window._on_save_profile_clicked(None)
        dialog_cls.return_value.present.assert_called_once()
        return dialog_cls.return_value.connect.call_args.args[1]

    def _stored_warframe(self) -> Profile:
        return self.profile_manager.get_active_profile_for_application("steam:230410")

    def test_cancelled_overwrite_keeps_external_change(self):
        window = self._window_with_warframe()
        on_response = self._save_with_conflict(window)
        on_response(None, "cancel")
        self.assertEqual(self._stored_warframe().name, "Renamed outside")
        self.assertEqual(self._stored_warframe().dpi.dpi, 8000)
        # The edit stays on screen
        self.assertEqual(window._current_profile.dpi.dpi, 9000)

    def test_confirmed_overwrite_saves_window_profile(self):
        window = self._window_with_warframe()
        on_response = self._save_with_conflict(window)
        on_response(None, "overwrite")
        self.assertEqual(self._stored_warframe().name, "WF")
        self.assertEqual(self._stored_warframe().dpi.dpi, 9000)
        # The overwrite becomes the new base: a second save needs no confirmation
        window._dpi_adjustment.set_value(1500)
        with patch.object(window, "_confirm_overwrite") as confirm:
            window._on_save_profile_clicked(None)
        confirm.assert_not_called()
        self.assertEqual(self._saved_dpi(), 1500)

    def test_overwrite_is_skipped_if_another_profile_was_loaded(self):
        window = self._window_with_warframe()
        on_response = self._save_with_conflict(window)
        # An auto-switch loads another game's profile while the dialog is open
        window._select_application(Application(application_id="steam:1284210", name="Guild Wars 2"))
        other_profile = window._current_profile
        on_response(None, "overwrite")
        self.assertEqual(self._stored_warframe().name, "Renamed outside")
        self.assertEqual(self._stored_warframe().dpi.dpi, 8000)
        self.assertIs(window._current_profile, other_profile)

    def test_loading_profile_does_not_modify_it(self):
        self.mock_ratbag.detect_device_variant.return_value = next(
            v for v in G502_VARIANTS.values() if v.capabilities.max_dpi == 12000
        )
        window = self._window_with_warframe(dpi=16000)
        profile = window._current_profile
        before = profile.updated_at
        window._load_profile_into_ui(profile)
        self.assertEqual(profile.dpi.dpi, 16000)
        self.assertEqual(profile.updated_at, before)

    def _window_above_mouse_max(self) -> MainWindow:
        self.mock_ratbag.detect_device_variant.return_value = next(
            v for v in G502_VARIANTS.values() if v.capabilities.max_dpi == 12000
        )
        window = self._window_with_warframe(dpi=16000)
        self.mock_ratbag.get_supported_dpis.return_value = [1500, 9000, 12000]
        window._refresh_mouse_status_in_background()
        return window

    def test_typing_mouse_maximum_replaces_higher_saved_dpi(self):
        window = self._window_above_mouse_max()
        window._dpi_entry.set_text("12000")
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 12000)

    def test_preset_above_mouse_maximum_replaces_higher_saved_dpi(self):
        window = self._window_above_mouse_max()
        window._make_quick_dpi_handler(15000)(None)
        self.assertEqual(window._dpi_entry.get_text(), "12000")
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 12000)

    def test_loading_profile_keeps_sniper_dpi(self):
        window = self._window_above_mouse_max()
        profile = Profile(name="S", application_id="steam:230410", dpi=DpiConfiguration(9000, 16000))
        before = profile.updated_at
        window._load_profile_into_ui(profile)
        self.assertEqual(profile.dpi.shift_dpi, 16000)
        self.assertEqual(profile.updated_at, before)

    def _switch_away_and_back(self, window: MainWindow, profile: Profile) -> None:
        window._load_profile_into_ui(Profile(name="O", application_id="steam:230410", dpi=1500))
        window._load_profile_into_ui(profile)

    def test_unsaved_dpi_is_snapped_after_switching_profiles(self):
        window = self._window_with_warframe()
        profile = window._current_profile
        window._dpi_adjustment.set_value(9400)
        self._switch_away_and_back(window, profile)
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 9500)

    def test_saved_dpi_can_be_changed_again(self):
        window = self._window_with_warframe()
        window._dpi_adjustment.set_value(9400)
        window._on_save_profile_clicked(None)
        window._dpi_adjustment.set_value(8000)
        window._on_save_profile_clicked(None)
        self.assertEqual(self._saved_dpi(), 8500)

    def test_new_profile_copies_a_supported_dpi(self):
        window = self._window_with_warframe()
        window._dpi_adjustment.set_value(9400)
        with patch("gui.window.NewProfileDialog") as dialog:
            window._on_new_profile_clicked(None)
        dialog.call_args.kwargs["on_profile_created"]("Copy")
        created = [p for p in self.repo.list_all() if p.name == "Copy"]
        self.assertEqual(created[0].dpi.dpi, 9500)

    def test_duplicate_profile_copies_a_supported_dpi(self):
        window = self._window_with_warframe()
        window._dpi_adjustment.set_value(9400)
        window._on_duplicate_profile_clicked(None)
        # The copy takes the edited DPI; the unsaved original stays as stored
        self.assertEqual([p.dpi.dpi for p in self.repo.list_all()], [8000, 9500])

    def test_auto_subtitle_and_tray_show_the_dpi_sent_to_the_mouse(self):
        window = self._window_with_warframe(dpi=21126)
        window._tray = MagicMock()
        window._on_auto_profile_applied("Warframe", window._current_profile)
        self.assertIn("21000 DPI", window._window_title.get_subtitle())
        self.assertEqual(window._tray.update_status.call_args.kwargs["dpi"], 21000)

    def _tray_dpi(self, window: MainWindow) -> int:
        return window._tray.update_status.call_args.kwargs["dpi"]

    def test_tray_uses_the_dpi_list_just_read(self):
        window = self._window_with_warframe(dpi=21126)
        window._tray = MagicMock()
        self.mock_ratbag.find_device.return_value = None
        window._refresh_mouse_status_in_background()
        self.assertEqual(self._tray_dpi(window), 21126)  # No mouse: only the saved DPI is known
        self.mock_ratbag.find_device.return_value = "warbling-mara"
        window._refresh_mouse_status_in_background()
        self.assertEqual(self._tray_dpi(window), 21000)

    def test_tray_is_limited_by_the_mouse_model_without_a_dpi_list(self):
        window = self._window_above_mouse_max()
        window._tray = MagicMock()
        self.mock_ratbag.get_supported_dpis.return_value = []
        window._refresh_mouse_status_in_background()
        self.assertEqual(self._tray_dpi(window), 12000)

    def _window_in_auto_mode(self, dpi: int, sent_dpi: int) -> MainWindow:
        """Window whose fake engine has just sent the open profile to the mouse."""
        window = self._window_with_warframe(dpi=dpi)
        window._tray = MagicMock()
        applied_id = window._current_profile.id
        engine = MagicMock()
        engine.sent_dpi.side_effect = lambda profile_id: sent_dpi if profile_id == applied_id else None
        window._automation_engine = engine
        with patch.object(window, "_start_automation"):
            window._auto_switch.set_active(True)
        return window

    def test_auto_subtitle_shows_the_dpi_sent_even_without_a_dpi_list(self):
        window = self._window_in_auto_mode(dpi=21126, sent_dpi=21000)
        window._supported_dpis = []  # The window last saw the mouse disconnected
        window._on_auto_profile_applied("Warframe", window._current_profile)
        self.assertIn("21000 DPI", window._window_title.get_subtitle())

    def test_tray_in_auto_mode_ignores_an_unsaved_dpi(self):
        window = self._window_in_auto_mode(dpi=8000, sent_dpi=8500)
        window._dpi_adjustment.set_value(9000)
        window._on_set_default_profile_clicked(None)
        self.assertEqual(window._dpi_entry.get_text(), "9000")
        self.assertEqual(self._tray_dpi(window), 8500)

    def test_set_default_warns_if_the_profile_was_deleted_outside(self):
        window = self._window_with_warframe()
        other = ProfileManager(JsonProfileRepository(self.profiles_path))
        other.delete_profile(window._current_profile.id)
        with patch.object(window, "_show_toast") as toast:
            window._on_set_default_profile_clicked(None)
        self.assertIn("WF", toast.call_args.args[0])
        self.assertEqual(window._current_profile.name, "WF")  # Still open, so it can be saved again

    def _select_in_dropdown(self, window: MainWindow, profile_id: str) -> None:
        ids = [p.id for p in window._current_app_profiles]
        window._profile_dropdown.set_selected(ids.index(profile_id))

    def test_set_default_keeps_unsaved_dpi(self):
        window = self._window_with_warframe()
        window._dpi_entry.set_text("9400")  # Typed, not confirmed with Enter
        window._on_set_default_profile_clicked(None)
        self.assertEqual(window._dpi_entry.get_text(), "9500")
        self.assertEqual(self._saved_dpi(), 8000)
        with patch.object(window, "_confirm_overwrite") as confirm:
            window._on_save_profile_clicked(None)
        confirm.assert_not_called()
        self.assertEqual(self._saved_dpi(), 9500)

    def test_new_profile_keeps_unsaved_dpi_of_the_original(self):
        window = self._window_with_warframe()
        original_id = window._current_profile.id
        window._dpi_adjustment.set_value(9000)
        with patch("gui.window.NewProfileDialog") as dialog:
            window._on_new_profile_clicked(None)
        dialog.call_args.kwargs["on_profile_created"]("Copy")
        self.assertEqual(window._current_profile.name, "Copy")
        self._select_in_dropdown(window, original_id)
        self.assertEqual(window._dpi_entry.get_text(), "9000")

    def test_duplicate_keeps_unsaved_dpi_of_the_original(self):
        window = self._window_with_warframe()
        original_id = window._current_profile.id
        window._dpi_adjustment.set_value(9000)
        window._on_duplicate_profile_clicked(None)
        self.assertNotEqual(window._current_profile.id, original_id)
        self._select_in_dropdown(window, original_id)
        self.assertEqual(window._dpi_entry.get_text(), "9000")

    def test_kept_edit_still_asks_before_overwriting_external_change(self):
        window = self._window_with_warframe()
        window._dpi_adjustment.set_value(9000)
        self._rename_from_another_process("Renamed outside")
        window._on_set_default_profile_clicked(None)
        with patch.object(window, "_confirm_overwrite") as confirm:
            window._on_save_profile_clicked(None)
        confirm.assert_called_once()
        self.assertEqual(self._stored_warframe().name, "Renamed outside")

    def test_set_default_reloads_a_profile_without_edits(self):
        window = self._window_with_warframe()
        self._rename_from_another_process("Renamed outside")
        window._on_set_default_profile_clicked(None)
        self.assertEqual(window._current_profile.name, "Renamed outside")

    def test_disconnected_mouse_clears_dpi_hint(self):
        window = self._window_with_warframe(dpi=21126)
        self.mock_ratbag.find_device.return_value = None
        window._refresh_mouse_status_in_background()
        self.assertEqual(window._dpi_row.get_subtitle(), "")

    def test_unavailable_ratbag_clears_dpi_hint(self):
        window = self._window_with_warframe(dpi=21126)
        self.mock_ratbag.find_device.side_effect = OSError("ratbagd down")
        window._refresh_mouse_status_in_background()
        self.assertEqual(window._dpi_row.get_subtitle(), "")

    def test_quick_dpi_presets(self):
        self.assertEqual(QUICK_DPIS, [1500, 2500, 3800, 5000, 7000, 8500, 9000, 15000])
        self.profile_manager.create_profile(name="WF", application_id="steam:230410", dpi=1500)
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        window._select_application(Application(application_id="steam:230410", name="Warframe"))
        window._make_quick_dpi_handler(5000)(None)
        self.assertEqual(int(window._dpi_adjustment.get_value()), 5000)
        self.assertEqual(window._current_profile.dpi.dpi, 5000)

    def test_main_window_select_application_and_save(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        app_warframe = Application(application_id="steam:230410", name="Warframe")
        window._select_application(app_warframe)

        self.assertEqual(window._selected_app.application_id, "steam:230410")
        self.assertIsNotNone(window._current_profile)

        # Modify DPI and color
        window._dpi_adjustment.set_value(8000)
        window._color_hex_entry.set_text("#00E5FF")

        # Assign action to G5
        action_h1 = Action(
            action_id="wf_ability_1",
            name="Ability 1",
            application_id="steam:230410",
            description="First ability",
            binding_type="key",
            binding_value="1",
        )
        window._current_profile.assign(Button(button_id="G5", name="Button G5"), action_h1)

        # Simulate clicking Save
        window._on_save_profile_clicked(None)

        saved = self.profile_manager.get_active_profile_for_application("steam:230410")
        self.assertIsNotNone(saved)
        self.assertEqual(saved.dpi.dpi, 8000)
        self.assertEqual(saved.led_color, "#00E5FF")
        assignment = saved.get_assignment_for_button("G5")
        self.assertIsNotNone(assignment)
        self.assertEqual(assignment.action.action_id, "wf_ability_1")

    def test_main_window_apply_to_mouse(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        app_warframe = Application(application_id="steam:230410", name="Warframe")
        window._select_application(app_warframe)

        with patch("threading.Thread") as mock_thread_cls:
            mock_thread_cls.side_effect = lambda target, daemon: MagicMock(start=target)
            window._on_apply_to_mouse_clicked(None)

        self.mock_ratbag.find_device.assert_called()
        self.mock_ratbag.apply_profile.assert_called_once()
        args, kwargs = self.mock_ratbag.apply_profile.call_args
        self.assertEqual(args[0], "warbling-mara")
        self.assertIsNot(args[1], window._current_profile)
        self.assertEqual(args[1].id, window._current_profile.id)
        self.assertEqual(args[1].dpi, window._current_profile.dpi)
        self.assertEqual(kwargs.get("variant"), window._current_variant)

    def _window_with_mouse_not_ready(self) -> MainWindow:
        self.mock_ratbag.find_device.return_value = None
        self.mock_ratbag.get_supported_dpis.return_value = [1500, 8500, 9000, 9500, 21000]
        self.profile_manager.create_profile(name="WF", application_id="steam:230410", dpi=21126)
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        window._select_application(Application(application_id="steam:230410", name="Warframe"))
        self.assertEqual(window._supported_dpis, [])
        self.assertEqual(window._mouse_status_label.get_text(), "○ Ratón Desconectado")
        self.mock_ratbag.find_device.return_value = "warbling-mara"
        # A wired mouse: a battery level from the adapter must not be shown
        self.mock_ratbag.get_cached_battery_level.return_value = 80
        return window

    def _assert_mouse_status_refreshed(self, window: MainWindow) -> None:
        self.assertEqual(window._mouse_status_label.get_text(), f"● {window._current_variant.short_name} Conectado")
        self.assertIn("21000", window._dpi_row.get_subtitle())
        window._dpi_entry.set_text("9094")
        window._dpi_entry.emit("activate")
        self.assertEqual(window._dpi_entry.get_text(), "9000")

    def _run_threads_inline(self):
        """Run worker threads and GLib.idle_add callbacks synchronously."""
        thread_patch = patch("threading.Thread", side_effect=lambda target, daemon: MagicMock(start=target))
        idle_patch = patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args))
        return thread_patch, idle_patch

    def test_mouse_status_refreshes_when_window_gets_focus(self):
        window = self._window_with_mouse_not_ready()
        with patch.object(window, "is_active", return_value=False):
            window.notify("is-active")
        self.assertEqual(window._supported_dpis, [])
        with patch.object(window, "is_active", return_value=True):
            window.notify("is-active")
        self._assert_mouse_status_refreshed(window)
        self.assertFalse(window._mouse_status_refreshing)

    def test_focus_refresh_reads_mouse_off_the_main_thread_once(self):
        window = self._window_with_mouse_not_ready()
        self.mock_ratbag.find_device.reset_mock()
        with patch("threading.Thread") as thread_cls, patch("gui.window.GLib.idle_add"):
            window._refresh_mouse_status_in_background()
            window._refresh_mouse_status_in_background()  # A second focus while the first read runs
        thread_cls.assert_called_once()
        # Daemon, so a hung ratbagctl never keeps the app from exiting
        self.assertTrue(thread_cls.call_args.kwargs["daemon"])
        self.mock_ratbag.find_device.assert_not_called()  # Nothing read on the main thread

    def test_focus_refresh_result_is_ignored_while_closing(self):
        window = self._window_with_mouse_not_ready()
        window._mouse_status_refreshing = True
        window._is_closing = True
        # False removes the GLib idle source, so the callback runs only once
        ticket = window._new_mouse_status_ticket()
        self.assertFalse(window._finish_mouse_status_refresh(window._read_mouse_status(), ticket))
        self.assertEqual(window._supported_dpis, [])
        self.assertFalse(window._mouse_status_refreshing)

    def test_stale_background_read_does_not_overwrite_newer_status(self):
        window = self._window_with_mouse_not_ready()
        self.mock_ratbag.find_device.return_value = None  # The background read sees no mouse yet
        with patch("threading.Thread") as thread_cls:
            window._refresh_mouse_status_in_background()
        worker = thread_cls.call_args.kwargs["target"]
        # Meanwhile a newer read (e.g. the apply's) finds the mouse
        self.mock_ratbag.find_device.return_value = "warbling-mara"
        window._show_mouse_status(window._read_mouse_status(), window._new_mouse_status_ticket())
        self.mock_ratbag.find_device.return_value = None
        with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args)):
            worker()
        self._assert_mouse_status_refreshed(window)
        self.assertFalse(window._mouse_status_refreshing)

    def test_background_read_error_shows_ratbagd_unavailable(self):
        window = self._window_with_mouse_not_ready()
        window._refresh_mouse_status_in_background()  # Connected first
        self.mock_ratbag.find_device.side_effect = OSError("ratbagd gone")
        with patch.object(window, "is_active", return_value=True):
            window.notify("is-active")
        label = window._mouse_status_label
        self.assertEqual(label.get_text(), "○ ratbagd no disponible")
        self.assertFalse(label.has_css_class("mouse-status-connected"))
        self.assertTrue(label.has_css_class("mouse-status-disconnected"))
        self.assertEqual(window._supported_dpis, [])

    def test_apply_result_is_not_shown_while_closing(self):
        window = self._window_with_mouse_not_ready()
        window._is_closing = True
        returned = []
        idle_patch = patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: returned.append(func(*args)))
        with idle_patch, patch.object(window, "_show_toast") as toast:
            window._on_apply_to_mouse_clicked(None)
        self.assertEqual(returned, [False])  # False removes the idle source: it runs only once
        self.mock_ratbag.apply_profile.assert_called_once()
        self.assertEqual(window._supported_dpis, [])
        toast.assert_not_called()
        self.assertFalse(window._apply_mouse_btn.get_sensitive())

    def test_focus_during_a_read_gets_one_more_read_afterwards(self):
        window = self._window_with_mouse_not_ready()
        self.mock_ratbag.find_device.return_value = None  # The running read misses the mouse
        with patch("threading.Thread") as thread_cls:
            window._refresh_mouse_status_in_background()
            window._refresh_mouse_status_in_background()  # The mouse is plugged in, focus again
            window._refresh_mouse_status_in_background()  # And again: still a single extra read
            thread_cls.assert_called_once()
            first_worker = thread_cls.call_args.kwargs["target"]
            with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args)):
                first_worker()
            self.assertEqual(thread_cls.call_count, 2)
            second_worker = thread_cls.call_args.kwargs["target"]
            self.mock_ratbag.find_device.return_value = "warbling-mara"
            with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args)):
                second_worker()
            self.assertEqual(thread_cls.call_count, 2)  # Nothing pending any more
        self._assert_mouse_status_refreshed(window)
        self.assertFalse(window._mouse_status_refreshing)

    def test_no_extra_read_is_started_while_closing(self):
        window = self._window_with_mouse_not_ready()
        with patch("threading.Thread") as thread_cls:
            window._refresh_mouse_status_in_background()
            window._refresh_mouse_status_in_background()
            window._is_closing = True
            with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args)):
                thread_cls.call_args.kwargs["target"]()
        thread_cls.assert_called_once()

    def test_header_shows_battery_of_wireless_mouse(self):
        window = self._window_with_mouse_not_ready()
        variant = G502_VARIANTS["g502_lightspeed"]
        self.mock_ratbag.detect_device_variant.return_value = variant
        self.mock_ratbag.get_cached_battery_level.return_value = 0  # 0 % is a level, not "unknown"
        window._refresh_mouse_status_in_background()
        self.assertEqual(window._mouse_status_label.get_text(), f"● {variant.short_name} Conectado (🔋 0%)")

    def test_apply_toast_names_the_mouse_read_by_the_apply(self):
        window = self._window_with_mouse_not_ready()
        variant = G502_VARIANTS["g502_x"]
        self.mock_ratbag.detect_device_variant.return_value = variant
        for success, expected in (
            (True, "¡Perfil aplicado con éxito al ratón {name}!"),
            (False, "Advertencia: No se pudo aplicar completamente al ratón {name}."),
        ):
            self.mock_ratbag.apply_profile.return_value = success
            window._current_variant = G502_VARIANTS["g502_hero"]  # The header still shows another model
            with patch.object(window, "_show_toast") as toast:
                window._on_apply_to_mouse_clicked(None)
            toast.assert_called_once_with(expected.format(name=variant.short_name))
            self.assertIs(self.mock_ratbag.apply_profile.call_args.kwargs["variant"], variant)

    def test_stale_apply_result_does_not_overwrite_newer_status(self):
        window = self._window_with_mouse_not_ready()
        self.mock_ratbag.find_device.return_value = None  # The apply reads no mouse yet
        with patch("threading.Thread") as thread_cls:
            window._on_apply_to_mouse_clicked(None)
        worker = thread_cls.call_args.kwargs["target"]
        self.mock_ratbag.find_device.return_value = "warbling-mara"
        window._show_mouse_status(window._read_mouse_status(), window._new_mouse_status_ticket())  # A newer read finds the mouse
        self.mock_ratbag.find_device.return_value = None
        with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args)):
            worker()
        self._assert_mouse_status_refreshed(window)

    def test_mouse_status_read_error_is_logged(self):
        window = self._window_with_mouse_not_ready()
        self.mock_ratbag.find_device.side_effect = OSError("ratbagd gone")
        with self.assertLogs("g502.gui", level="WARNING") as logs:
            window._refresh_mouse_status_in_background()  # The focus read
            window._on_apply_to_mouse_clicked(None)  # The apply's own read
        self.assertEqual(len(logs.records), 2)
        self.assertTrue(all("ratbagd gone" in r.getMessage() for r in logs.records))

    def test_later_read_wins_even_if_it_finishes_last(self):
        window = self._window_with_mouse_not_ready()
        with patch("threading.Thread") as thread_cls:
            window._refresh_mouse_status_in_background()  # Focus read starts first
            window._on_apply_to_mouse_clicked(None)  # Then the apply starts its own read
        focus_worker, apply_worker = (c.kwargs["target"] for c in thread_cls.call_args_list)
        with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: func(*args)):
            self.mock_ratbag.find_device.return_value = None
            focus_worker()  # The older read finishes first and is shown
            self.assertEqual(window._mouse_status_label.get_text(), "○ Ratón Desconectado")
            self.mock_ratbag.find_device.return_value = "warbling-mara"
            apply_worker()  # The newer read finishes last and still wins
        self._assert_mouse_status_refreshed(window)

    def test_apply_read_error_restores_button_and_reports_it(self):
        window = self._window_with_mouse_not_ready()
        window._refresh_mouse_status_in_background()  # Connected first
        self.mock_ratbag.find_device.side_effect = OSError("ratbagd gone")
        with patch.object(window, "_show_toast") as toast:
            window._on_apply_to_mouse_clicked(None)
        toast.assert_called_once_with("Error al comunicar con ratbagctl: ratbagd gone")
        self.assertTrue(window._apply_mouse_btn.get_sensitive())
        self.assertEqual(window._apply_mouse_btn.get_label(), "Aplicar al Ratón")
        self.assertEqual(window._mouse_status_label.get_text(), "○ ratbagd no disponible")
        self.mock_ratbag.apply_profile.assert_not_called()

    def test_mouse_status_refreshes_after_apply(self):
        window = self._window_with_mouse_not_ready()
        self.mock_ratbag.find_device.reset_mock()
        window._on_apply_to_mouse_clicked(None)
        self.mock_ratbag.find_device.assert_called_once()  # The apply reuses its own read
        self._assert_mouse_status_refreshed(window)

    def test_action_picker_dialog(self):
        parent_window = Gtk.Window()
        categories = {
            "Combat": [
                Action("act_melee", "Melee Attack", "steam:230410", "Quick strike", "key", "e", "Combat")
            ]
        }

        selected_action = None

        def callback(action):
            nonlocal selected_action
            selected_action = action

        dialog = ActionPickerDialog(
            parent_window=parent_window,
            button_id="SNIPER",
            button_name="Button SNIPER",
            app_id="steam:230410",
            app_name="Warframe",
            categories=categories,
            current_action=None,
            on_action_selected=callback,
        )

        self.assertIsNotNone(dialog)
        self.assertEqual(len(dialog._rows), 1)

        # [M-01] Validate dialog is modal to avoid state desynchronization
        self.assertTrue(dialog.get_modal())

        # [M-02] Validate search entry expands horizontally
        self.assertTrue(dialog._search_entry.get_hexpand())

        # [M-03, M-04] Validate scrollable container expands in both dimensions
        viewport = dialog._pref_page.get_parent()
        scrolled = viewport.get_parent() if isinstance(viewport, Gtk.Viewport) else viewport
        self.assertIsInstance(scrolled, Gtk.ScrolledWindow)
        self.assertTrue(scrolled.get_vexpand())
        self.assertTrue(scrolled.get_hexpand())

        # [M-05] Validate action row is activatable
        row, action_item = dialog._rows[0]
        self.assertTrue(row.get_activatable())

        # Test action selection via row activation ('activated' signal)
        row.emit("activated")
        self.assertIsNotNone(selected_action)
        self.assertEqual(selected_action.action_id, "act_melee")

        # Test action selection via direct button handler
        handler = dialog._make_select_handler(categories["Combat"][0])
        handler()
        self.assertEqual(selected_action.action_id, "act_melee")

        # Test clearing assignment
        dialog._on_clear_clicked(None)
        self.assertIsNone(selected_action)

    def test_new_profile_dialog(self):
        parent_window = Gtk.Window()
        created_name = None

        def callback(name: str):
            nonlocal created_name
            created_name = name

        dialog = NewProfileDialog(
            parent_window=parent_window,
            app_name="Warframe",
            on_profile_created=callback,
        )
        self.assertIsNotNone(dialog)
        # Preventive modality guard on creation dialog
        self.assertTrue(dialog.get_modal())

        # Simulate text change and clicking Create
        dialog._entry_row.set_text("Warframe Eidolon Hunt")
        dialog._on_create_clicked(None)
        self.assertEqual(created_name, "Warframe Eidolon Hunt")

    def test_main_window_multi_profile_dropdown_and_switching(self):
        # Create 2 initial profiles for Warframe
        p1 = self.profile_manager.create_profile("DPS Saryn", "steam:230410", 1200)
        p2 = self.profile_manager.create_profile("Volt Speed", "steam:230410", 2400)

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        app_warframe = Application(application_id="steam:230410", name="Warframe")
        window._select_application(app_warframe)

        self.assertEqual(len(window._current_app_profiles), 2)
        self.assertEqual(window._current_profile.id, p1.id)

        # Simulate changing dropdown selection to Volt Speed (index 1)
        window._profile_dropdown.set_selected(1)
        self.assertEqual(window._current_profile.id, p2.id)
        self.assertEqual(window._current_profile.dpi.dpi, 2400)

    def test_main_window_duplicate_and_set_default_and_delete(self):
        p1 = self.profile_manager.create_profile("Warframe Main", "steam:230410", 1600)

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        app_warframe = Application(application_id="steam:230410", name="Warframe")
        window._select_application(app_warframe)

        # 1. Duplicate profile
        window._on_duplicate_profile_clicked(None)
        self.assertEqual(len(window._current_app_profiles), 2)
        duplicated = window._current_profile
        self.assertIn("(Copia)", duplicated.name)

        # 2. Set as default
        window._on_set_default_profile_clicked(None)
        default_p = self.profile_manager.get_default_profile("steam:230410")
        self.assertEqual(default_p.id, duplicated.id)

        # 3. Delete duplicated profile
        window._on_delete_profile_clicked(None)
        self.assertEqual(len(window._current_app_profiles), 1)
        self.assertEqual(window._current_profile.id, p1.id)

        # 4. Attempting to delete the sole profile must not delete it
        window._on_delete_profile_clicked(None)
        self.assertEqual(len(window._current_app_profiles), 1)

    def test_main_window_configured_and_unconfigured_separation_and_search(self):
        # Create profile only for Warframe
        self.profile_manager.create_profile("Warframe Main", "steam:230410", 1600)

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        # Warframe must be in _configured_rows and Guild Wars 2 in _unconfigured_rows
        conf_ids = [app.application_id for _, app in window._configured_rows]
        unconf_ids = [app.application_id for _, app in window._unconfigured_rows]
        self.assertIn("steam:230410", conf_ids)
        self.assertIn("steam:1284210", unconf_ids)

        # Test search in unconfigured list
        window._app_search_entry.set_text("Guild")
        window._on_app_search_changed(window._app_search_entry)
        for row, app in window._unconfigured_rows:
            if app.application_id == "steam:1284210":
                self.assertTrue(row.get_visible())

        window._app_search_entry.set_text("ZzzNonExistent")
        window._on_app_search_changed(window._app_search_entry)
        for row, app in window._unconfigured_rows:
            if app.application_id == "steam:1284210":
                self.assertFalse(row.get_visible())

    def test_main_window_auto_detection_switch_and_lifecycle(self):
        mock_engine = MagicMock()
        mock_engine.sent_dpi.return_value = 1600

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            automation_engine=mock_engine,
        )

        self.assertIsNotNone(window._auto_switch)
        self.assertFalse(window._auto_switch.get_active())

        # 1. Enable switch
        window._auto_switch.set_active(True)
        self.assertTrue(window._auto_switch.get_active())
        self.assertIsNotNone(window._auto_thread)

        # Test applied profile callback
        test_prof = Profile(name="Saryn Test", application_id="steam:230410", dpi=1600, profile_id="p1")
        with patch.object(window, "_refresh_mouse_status_in_background") as refresh:
            window._on_auto_profile_applied("Warframe", test_prof)
            self.assertIn("Warframe", window._window_title.get_subtitle())
            self.assertIn("1600 DPI", window._window_title.get_subtitle())

            # Test desktop restored callback
            window._on_auto_desktop_restored()
            self.assertIn("steam:230410", window._window_title.get_subtitle())

            # 2. Disable switch
            window._auto_switch.set_active(False)
            self.assertFalse(window._auto_switch.get_active())
            mock_engine.stop.assert_called()
        # Each engine switch re-reads the mouse off the main thread (tray battery). Turning auto
        # off adds no read of its own: the view updates through the engine's restore callback.
        self.assertEqual(refresh.call_count, 2)

        # 3. Test _on_close_request when it was active
        mock_engine.reset_mock()
        window._auto_switch.set_active(True)
        window._on_close_request(window)
        self.assertFalse(window._auto_switch.get_active())
        mock_engine.stop.assert_called_once_with(restore_desktop_profile=False)
        mock_engine.restore_desktop.assert_not_called()  # Closing leaves the mouse as it is

    def _window_with_auto_on(self, engine: MagicMock) -> MainWindow:
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            automation_engine=engine,
        )
        window._auto_switch.set_active(True)
        # A stop left by a previous run is cleared before run()
        self.assertEqual([name for name, *_ in engine.method_calls], ["reset_stop", "run"])
        return window

    def test_engine_is_reset_before_its_thread_starts(self):
        engine = MagicMock()
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            automation_engine=engine,
        )
        reset_before_start = []
        with patch("threading.Thread") as thread_cls:
            thread_cls.return_value.start.side_effect = (
                lambda: reset_before_start.append(engine.reset_stop.called)
            )
            window._auto_switch.set_active(True)
        # Inside the thread, the reset could erase a switch-off made right after switching on
        self.assertEqual(reset_before_start, [True])

    def test_turning_auto_off_restores_desktop_off_the_main_thread(self):
        engine = MagicMock()
        window = self._window_with_auto_on(engine)
        order = MagicMock()
        window._auto_thread.join.side_effect = order.join_engine_thread
        lock_held = []

        def restore_desktop(force: bool) -> bool:
            order.restore_desktop(force=force)
            lock_held.append(window._mouse_write_lock.locked())
            return True

        engine.restore_desktop.side_effect = restore_desktop
        window._tray = MagicMock()
        with patch("threading.Thread") as thread_cls:
            window._auto_switch.set_active(False)
        # The tray shows auto-detection off before the restore ends
        self.assertFalse(window._tray.update_status.call_args.kwargs["auto_active"])
        engine.stop.assert_called_once_with(restore_desktop_profile=False)
        engine.restore_desktop.assert_not_called()  # Not on the main thread
        self.assertFalse(thread_cls.call_args.kwargs["daemon"])
        self.assertFalse(window._auto_switch.get_sensitive())
        self.assertFalse(window._apply_mouse_btn.get_sensitive())  # No apply during the restore either
        window._on_tray_toggle_auto()  # No restart while the desktop profile is being restored
        self.assertFalse(window._auto_switch.get_active())

        with patch.object(window, "_show_toast") as toast, \
                patch.object(window, "_on_auto_desktop_restored") as desktop_view, \
                patch.object(window, "_refresh_mouse_status_in_background") as refresh:
            thread_cls.call_args.kwargs["target"]()
        # The engine finishes the profile it was applying before the desktop one goes on
        self.assertEqual(order.mock_calls, [call.join_engine_thread(), call.restore_desktop(force=True)])
        self.assertEqual(lock_held, [True])  # An apply from the window can't mix with it
        self.assertFalse(window._mouse_write_lock.locked())
        self.assertTrue(window._auto_switch.get_sensitive())
        self.assertTrue(window._apply_mouse_btn.get_sensitive())
        toast.assert_called_once_with("Auto-detección desactivada: modo escritorio restaurado.")
        desktop_view.assert_not_called()  # The engine's own callback updates the view, only once
        refresh.assert_not_called()  # That callback also re-reads the mouse
        window._on_tray_toggle_auto()
        self.assertTrue(window._auto_switch.get_active())

    def test_failed_desktop_restore_is_reported_and_unlocks_the_switch(self):
        for failure in (False, OSError("ratbagctl missing")):
            with self.subTest(failure=failure):
                engine = MagicMock()
                if isinstance(failure, Exception):
                    engine.restore_desktop.side_effect = failure
                else:
                    engine.restore_desktop.return_value = failure
                window = self._window_with_auto_on(engine)
                window._tray = MagicMock()
                with self.assertLogs("g502.gui", level="WARNING") as logs, \
                        patch.object(window, "_show_toast") as toast, \
                        patch.object(window, "_on_auto_desktop_restored") as desktop_view, \
                        patch.object(window, "_refresh_mouse_status_in_background") as refresh:
                    window._auto_switch.set_active(False)
                self.assertIn("Could not restore the desktop profile", logs.output[0])
                if isinstance(failure, Exception):
                    self.assertIn("ratbagctl missing", logs.output[0])
                self.assertTrue(window._auto_switch.get_sensitive())  # Never left locked
                self.assertTrue(window._apply_mouse_btn.get_sensitive())
                self.assertFalse(window._tray.update_status.call_args.kwargs["auto_active"])
                self.assertFalse(window._mouse_write_lock.locked())
                toast.assert_called_once_with(
                    "Auto-detección desactivada, pero no se pudo restaurar el perfil de escritorio."
                )
                desktop_view.assert_not_called()  # The view doesn't claim desktop mode
                refresh.assert_called_once()  # The header and tray battery show the mouse as it is now

    def test_apply_finishing_during_the_restore_leaves_apply_off(self):
        window = self._window_with_auto_on(MagicMock())
        self.assertIsNotNone(window._current_profile)
        with patch("threading.Thread") as thread_cls:
            window._on_apply_to_mouse_clicked(None)  # An apply is running...
            window._auto_switch.set_active(False)  # ...when auto-detection is turned off
        self.assertEqual(thread_cls.call_count, 2)
        apply_worker, restore_worker = (c.kwargs["target"] for c in thread_cls.call_args_list)
        apply_worker()
        self.assertFalse(window._apply_mouse_btn.get_sensitive())  # The restore is still running
        self.assertEqual(window._apply_mouse_btn.get_label(), "Aplicar al Ratón")
        restore_worker()
        self.assertTrue(window._apply_mouse_btn.get_sensitive())

    def test_restore_finishing_during_an_apply_leaves_apply_off(self):
        window = self._window_with_auto_on(MagicMock())
        with patch("threading.Thread") as thread_cls:
            window._on_apply_to_mouse_clicked(None)  # An apply is running...
            window._auto_switch.set_active(False)  # ...when auto-detection is turned off
        self.assertEqual(thread_cls.call_count, 2)
        apply_worker, restore_worker = (c.kwargs["target"] for c in thread_cls.call_args_list)
        restore_worker()  # The restore finishes first
        self.assertTrue(window._auto_switch.get_sensitive())
        self.assertFalse(window._apply_mouse_btn.get_sensitive())  # The apply is still writing
        apply_worker()
        self.assertTrue(window._apply_mouse_btn.get_sensitive())
        self.assertEqual(window._apply_mouse_btn.get_label(), "Aplicar al Ratón")

    def test_turning_auto_off_updates_the_view_once_with_a_real_engine(self):
        from test_engine_automation import DummyDeviceAdapter, EmptyDiscoveryAdapter
        adapter = DummyDeviceAdapter()
        engine = AutomationEngine(
            profile_manager=self.profile_manager,
            device_adapter=adapter,
            catalog_service=self.catalog_service,
            discovery_adapter=EmptyDiscoveryAdapter(),
            logger=lambda msg: None,
        )
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            automation_engine=engine,
        )
        with patch("threading.Thread"):  # Inline, the engine loop would never end
            window._auto_switch.set_active(True)
        self.assertTrue(engine.initialize())  # What the engine thread does first
        with patch.object(window, "_on_auto_desktop_restored", return_value=False) as desktop_view, \
                patch.object(window, "_show_toast") as toast:
            window._auto_switch.set_active(False)
        self.assertTrue(adapter.switched_slots or adapter.applied_profiles)  # The desktop profile went on
        desktop_view.assert_called_once()  # Through the engine's callback only
        toast.assert_called_once_with("Auto-detección desactivada: modo escritorio restaurado.")

    def test_apply_writes_to_the_mouse_under_the_write_lock(self):
        window = self._window_with_mouse_not_ready()
        lock_held = []
        self.mock_ratbag.apply_profile.side_effect = (
            lambda *args, **kwargs: lock_held.append(window._mouse_write_lock.locked()) or True
        )
        window._on_apply_to_mouse_clicked(None)
        self.assertEqual(lock_held, [True])  # The desktop restore can't mix with it
        self.assertFalse(window._mouse_write_lock.locked())

    def test_engine_callbacks_do_nothing_while_closing(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        subtitle = window._window_title.get_subtitle()
        window._is_closing = True
        profile = Profile(name="Saryn Test", application_id="steam:230410", dpi=1600, profile_id="p1")
        with patch.object(window, "_refresh_mouse_status_in_background") as refresh:
            self.assertFalse(window._on_auto_profile_applied("Warframe", profile))
            self.assertFalse(window._on_auto_desktop_restored())
        refresh.assert_not_called()
        self.assertEqual(window._window_title.get_subtitle(), subtitle)

    def test_desktop_restore_result_is_not_shown_while_closing(self):
        engine = MagicMock()
        engine.restore_desktop.return_value = False  # The failure path is the one that re-reads the mouse
        window = self._window_with_auto_on(engine)
        with patch("threading.Thread") as thread_cls:
            window._auto_switch.set_active(False)
        window._is_closing = True
        returned = []
        with patch("gui.window.GLib.idle_add", side_effect=lambda func, *args: returned.append(func(*args))), \
                patch.object(window, "_show_toast") as toast, \
                patch.object(window, "_refresh_mouse_status_in_background") as refresh, \
                self.assertLogs("g502.gui", level="WARNING"):
            thread_cls.call_args.kwargs["target"]()
        engine.restore_desktop.assert_called_once_with(force=True)  # The restore itself still runs
        self.assertEqual(returned, [False])
        toast.assert_not_called()
        refresh.assert_not_called()  # Not while closing, and never from the worker thread

    def test_new_window_reads_the_mouse_off_the_main_thread(self):
        with patch("threading.Thread") as thread_cls:
            window = MainWindow(
                app=self.app,
                profile_manager=self.profile_manager,
                catalog_service=self.catalog_service,
                discovery_adapter=self.mock_discovery,
                ratbag_adapter=self.mock_ratbag,
            )
        self.mock_ratbag.find_device.assert_not_called()
        self.assertEqual(window._mouse_status_label.get_text(), "Buscando mouse...")
        thread_cls.assert_called_once()
        self.assertTrue(thread_cls.call_args.kwargs["daemon"])
        thread_cls.call_args.kwargs["target"]()
        self.assertEqual(window._mouse_status_label.get_text(), "● G502 HERO Conectado")

    def test_main_window_select_application_by_id(self):
        p_wf = self.profile_manager.create_profile("Warframe Main", "steam:230410", 1200)
        p_gw2 = self.profile_manager.create_profile("GW2 WvW", "steam:1284210", 2000)

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        # Initially on Warframe (first configured)
        self.assertEqual(window._selected_app.application_id, "steam:230410")
        self.assertEqual(window._current_profile.id, p_wf.id)

        # Select Guild Wars 2 by ID and load its specific profile
        res = window.select_application_by_id("steam:1284210", profile_id=p_gw2.id)
        self.assertTrue(res)
        self.assertEqual(window._selected_app.application_id, "steam:1284210")
        self.assertEqual(window._current_profile.id, p_gw2.id)
        self.assertEqual(window._current_profile.dpi.dpi, 2000)
        self.assertEqual(window._dpi_entry.get_text(), "2000")

        # Attempting to select a nonexistent ID must return False
        res_non = window.select_application_by_id("non_existent_app")
        self.assertFalse(res_non)

    def test_main_window_lighting_controls(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        app_warframe = Application(application_id="steam:230410", name="Warframe")
        window._select_application(app_warframe)

        # 1. Initial state
        self.assertEqual(window._led_mode_row.get_selected(), 0)  # 'on'
        self.assertTrue(window._color_row.get_sensitive())
        self.assertFalse(window._duration_row.get_sensitive())

        # 2. Switch to 'breathing' mode (index 1)
        window._led_mode_row.set_selected(1)
        self.assertEqual(window._current_profile.led_mode, "breathing")
        self.assertTrue(window._color_row.get_sensitive())
        self.assertTrue(window._duration_row.get_sensitive())

        # 3. Set effect duration to 3000 ms
        window._duration_adjustment.set_value(3000)
        self.assertEqual(window._current_profile.led_duration, 3000)
        self.assertIn("3000 ms", window._duration_display_label.get_text())

        # 4. Switch to 'cycle' mode (index 2)
        window._led_mode_row.set_selected(2)
        self.assertEqual(window._current_profile.led_mode, "cycle")
        self.assertFalse(window._color_row.get_sensitive())
        self.assertTrue(window._duration_row.get_sensitive())

        # 5. Switch to 'off' mode (index 3)
        window._led_mode_row.set_selected(3)
        self.assertEqual(window._current_profile.led_mode, "off")
        self.assertFalse(window._color_row.get_sensitive())
        self.assertFalse(window._duration_row.get_sensitive())

        # 6. Return to 'on' and select calibrated color (Royal Purple #5500DD)
        window._led_mode_row.set_selected(0)
        window._make_quick_color_handler("#5500DD")(None)
        self.assertEqual(window._current_profile.led_color, "#5500DD")
        self.assertEqual(window._color_hex_entry.get_text(), "#5500DD")

        # 7. Save profile and verify persistence
        window._on_save_profile_clicked(None)
        saved = self.profile_manager.get_active_profile_for_application("steam:230410")
        self.assertEqual(saved.led_color, "#5500DD")
        self.assertEqual(saved.led_mode, "on")


    def test_tray_shows_last_read_battery_without_querying_the_mouse(self):
        window = self._window_with_mouse_not_ready()
        window._tray = MagicMock()
        self.mock_ratbag.detect_device_variant.return_value = G502_VARIANTS["g502_lightspeed"]
        self.mock_ratbag.get_cached_battery_level.return_value = 92
        window._refresh_mouse_status_in_background()
        self.assertEqual(window._tray.update_status.call_args.kwargs["battery_level"], 92)

        self.mock_ratbag.reset_mock()
        window._sync_tray()  # e.g. after a profile switch
        self.mock_ratbag.find_device.assert_not_called()
        self.mock_ratbag.get_cached_battery_level.assert_not_called()
        self.assertEqual(window._tray.update_status.call_args.kwargs["battery_level"], 92)

        self.mock_ratbag.find_device.side_effect = RuntimeError("ratbagd down")  # No stale level either
        with self.assertLogs("g502.gui", level="WARNING"):
            window._refresh_mouse_status_in_background()
        self.assertIsNone(window._tray.update_status.call_args.kwargs["battery_level"])

        self.mock_ratbag.find_device.side_effect = None
        window._refresh_mouse_status_in_background()
        self.assertEqual(window._tray.update_status.call_args.kwargs["battery_level"], 92)
        self.mock_ratbag.find_device.return_value = None  # Unplugged: no stale level
        window._refresh_mouse_status_in_background()
        self.assertIsNone(window._tray.update_status.call_args.kwargs["battery_level"])

    def test_main_window_variant_adaptation_multi_models(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        # 1. Proteus Core variant (12,000 DPI max, monochrome blue)
        self.mock_ratbag.detect_device_variant.return_value = G502_VARIANTS["g502_proteus_core"]
        self.mock_ratbag.get_cached_battery_level.return_value = None
        window._refresh_mouse_status_in_background()

        self.assertIn("G502 Proteus Core Conectado", window._mouse_status_label.get_text())
        self.assertEqual(window._dpi_adjustment.get_upper(), 12000)
        self.assertFalse(window._color_row.get_sensitive())
        self.assertTrue(window._community_banner.get_revealed())

        # 2. LIGHTSPEED variant with battery
        self.mock_ratbag.detect_device_variant.return_value = G502_VARIANTS["g502_lightspeed"]
        self.mock_ratbag.get_cached_battery_level.return_value = 92
        window._refresh_mouse_status_in_background()

        self.assertIn("G502 LIGHTSPEED Conectado (🔋 92%)", window._mouse_status_label.get_text())
        self.assertEqual(window._dpi_adjustment.get_upper(), 25600)

        # 3. G502 X variant (no lighting)
        self.mock_ratbag.detect_device_variant.return_value = G502_VARIANTS["g502_x"]
        self.mock_ratbag.get_cached_battery_level.return_value = None
        window._refresh_mouse_status_in_background()

        self.assertIn("G502 X Conectado", window._mouse_status_label.get_text())
        self.assertFalse(window._led_mode_row.get_sensitive())
        self.assertFalse(window._color_row.get_sensitive())
        self.assertTrue(window._community_banner.get_revealed())

        # 4. G502 HERO variant (primary hardware, banner must stay hidden)
        self.mock_ratbag.detect_device_variant.return_value = G502_VARIANTS["g502_hero"]
        window._refresh_mouse_status_in_background()
        self.assertIn("G502 HERO Conectado", window._mouse_status_label.get_text())
        self.assertFalse(window._community_banner.get_revealed())



    def test_main_window_language_switching(self):
        from i18n import get_language, set_language

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        self.assertIsNotNone(window._lang_menu_btn)
        self.assertEqual(get_language(), "es")

        # 1. Switch to English via _on_change_language
        self.mock_ratbag.reset_mock()
        thread_patch, idle_patch = self._run_threads_inline()
        with thread_patch as threads, idle_patch:
            window._on_change_language("en")
        threads.assert_called_once()  # The mouse is re-read off the main thread
        self.mock_ratbag.find_device.assert_called_once()
        self.assertEqual(window._mouse_status_label.get_text(), "● G502 HERO Connected")  # Translated
        self.assertEqual(get_language(), "en")
        self.assertEqual(window._apply_mouse_btn.get_label(), "Apply to Mouse")
        self.assertEqual(window._save_btn.get_label(), "Save")
        self.assertEqual(window._auto_label.get_label(), "Auto-Profile")
        self.assertIn("My Games & Apps", window._sidebar_title.get_title())

        # 2. Switch back to Spanish
        with thread_patch, idle_patch:
            window._on_change_language("es")
        self.assertEqual(window._mouse_status_label.get_text(), "● G502 HERO Conectado")
        self.assertEqual(get_language(), "es")
        self.assertEqual(window._apply_mouse_btn.get_label(), "Aplicar al Ratón")
        self.assertEqual(window._save_btn.get_label(), "Guardar")
        self.assertEqual(window._auto_label.get_label(), "Auto-Perfil")
        self.assertIn("Mis Juegos y Apps", window._sidebar_title.get_title())


    def test_action_picker_dialog_and_window_full_english_i18n(self):
        from i18n import set_language
        from gui.dialogs import ActionPickerDialog
        from domain import Action

        set_language("en", persist=False)
        try:
            # 1. Test ActionPickerDialog in English
            categories = {
                "Clipboard": [
                    Action(action_id="gen_copy", name="Copy", application_id="desktop:general", description="Copy selection to clipboard (Ctrl+C)", binding_type="macro", binding_value="ctrl+c"),
                    Action(action_id="gen_paste", name="Paste", application_id="desktop:general", description="Paste content from clipboard (Ctrl+V)", binding_type="macro", binding_value="ctrl+v"),
                ],
                "Navigation": [
                    Action(action_id="gen_next_tab", name="Next Tab", application_id="desktop:general", description="Advance to next tab in browser or IDE (Ctrl+Tab)", binding_type="macro", binding_value="ctrl+tab"),
                ],
            }

            dialog = ActionPickerDialog(
                parent_window=Gtk.Window(),
                button_id="G5",
                button_name="Button G5 (Front Side)",
                app_id="desktop:general",
                app_name="Desktop",
                categories=categories,
                current_action=None,
                on_action_selected=lambda act: None,
            )

            # Verify translated title
            self.assertIn("Assign", dialog.get_title())
            self.assertIn("Button G5 (Front Side)", dialog.get_title())

            # Verify action rows and categories are translated
            row_titles = [row.get_title() for row, _ in dialog._rows]
            self.assertIn("Copy", row_titles)
            self.assertIn("Paste", row_titles)
            self.assertIn("Next Tab", row_titles)

            row_subtitles = [row.get_subtitle() for row, _ in dialog._rows]
            self.assertTrue(any("Copy selection to clipboard" in s for s in row_subtitles))

            # 2. Test MainWindow in English
            window = MainWindow(
                app=self.app,
                profile_manager=self.profile_manager,
                catalog_service=self.catalog_service,
                discovery_adapter=self.mock_discovery,
                ratbag_adapter=self.mock_ratbag,
            )

            # Search entry
            self.assertEqual(window._app_search_entry.get_placeholder_text(), "Search game or app...")

            # Buttons column
            group_titles = [grp.get_title() for grp, _ in window._button_pref_groups]
            self.assertIn("Side Buttons", group_titles)
            self.assertIn("Top Buttons", group_titles)
            self.assertIn("Scroll Wheel", group_titles)
            self.assertIn("Primary Clicks", group_titles)

            row_widget = window._button_row_widgets["G5"]
            self.assertEqual(row_widget[0].get_title(), "Button G5 (Front Side)")
            self.assertEqual(row_widget[1].get_text(), "Unassigned")
            self.assertEqual(row_widget[2].get_label(), "Change")

            # DPI tab
            self.assertEqual(window._dpi_group.get_title(), "HERO 25K Sensor Sensitivity")
            self.assertEqual(window._dpi_row.get_title(), "Primary Sensitivity")

            # Lighting tab
            self.assertEqual(window._led_group.get_title(), "LIGHTSYNC RGB Lighting")
            self.assertEqual(window._led_mode_row.get_title(), "Lighting Effect")
            self.assertEqual(window._color_row.get_title(), "Lighting Color")
            self.assertEqual(window._duration_row.get_title(), "Effect Speed")
        finally:
            set_language("es", persist=False)

    def test_main_window_handles_corrupted_repository_on_startup(self):
        import tempfile
        from storage.profile_repository import JsonProfileRepository

        with tempfile.NamedTemporaryFile(suffix=".json") as f:
            f.write(b"CORRUPTED JSON CONTENT {")
            f.flush()
            corrupt_repo = JsonProfileRepository(Path(f.name))
            corrupt_mgr = ProfileManager(corrupt_repo)

            # Must initialize without raising unhandled exceptions
            window = MainWindow(
                app=self.app,
                profile_manager=corrupt_mgr,
                catalog_service=self.catalog_service,
                discovery_adapter=self.mock_discovery,
                ratbag_adapter=self.mock_ratbag,
            )

            self.assertIsNotNone(window)
            self.assertTrue(window._corrupt_banner.get_revealed())
            self.assertFalse(window._save_btn.get_sensitive())
            self.assertFalse(window._new_profile_btn.get_sensitive())
            self.assertFalse(window._del_btn.get_sensitive())

            # Direct clicks must not crash the app
            window._on_save_profile_clicked(None)
            window._on_new_profile_clicked(None)
            window._on_delete_profile_clicked(None)
            window._on_set_default_profile_clicked(None)
            window._on_duplicate_profile_clicked(None)

    def test_app_do_activate_instantiates_window_with_start_auto(self):
        """
        [M-01] Verify do_activate instantiates MainWindow with start_auto=True
        and is idempotent on repeated activations.
        """
        app = G502Application()
        with patch("gui.app.MainWindow") as mock_window_cls:
            mock_win = MagicMock()
            mock_window_cls.return_value = mock_win

            # First activation: must create MainWindow with start_auto=True and present it
            app.do_activate()

            mock_window_cls.assert_called_once()
            _, kwargs = mock_window_cls.call_args
            self.assertIn("start_auto", kwargs)
            self.assertTrue(kwargs["start_auto"])
            mock_win.present.assert_called_once()

            # Second activation: must reuse window without re-instantiating
            app.do_activate()
            self.assertEqual(mock_window_cls.call_count, 1)
            self.assertEqual(mock_win.present.call_count, 2)

    def test_main_window_default_notifications_enabled_when_manager_lacks_method(self):
        """[M-01] Verify initial_notif defaults to True when profile_manager lacks get_notifications_enabled."""
        class NoNotifManager:
            def __init__(self, inner):
                self._inner = inner
            def __getattr__(self, name):
                if name == "get_notifications_enabled":
                    raise AttributeError(name)
                return getattr(self._inner, name)

        win = MainWindow(
            app=self.app,
            profile_manager=NoNotifManager(self.profile_manager),
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        self.assertTrue(win._notification_adapter.enabled)

    def test_save_non_default_profile_keeps_it_selected_and_preserves_saved_toast(self):
        p1 = self.profile_manager.create_profile(name="Default WF", application_id="steam:230410", dpi=1500)
        p2 = self.profile_manager.create_profile(name="Stealth WF", application_id="steam:230410", dpi=2500)
        self.profile_manager.set_default_profile(p1.application_id, p1.id)

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )

        app_warframe = Application(application_id="steam:230410", name="Warframe")
        window._select_application(app_warframe, select_profile_id=p2.id)
        self.assertEqual(window._current_profile.id, p2.id)

        toasts: list[str] = []
        window._show_toast = lambda msg: toasts.append(msg)

        p2.change_name("Stealth WF Edited")
        window._save_profile(p2, window._loaded_updated_at.get(p2.id))

        self.assertEqual(window._current_profile.id, p2.id)
        self.assertTrue(toasts)
        self.assertIn("Stealth WF Edited", toasts[-1])

    def test_close_request_waits_for_auto_thread_before_starting_systemd(self):
        events: list[str] = []
        mock_systemd = MagicMock()
        mock_systemd.is_active.return_value = False
        mock_systemd.start.side_effect = lambda: events.append("systemd_start")

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            systemd_adapter=mock_systemd,
        )
        fake_thread = MagicMock()
        fake_thread.join.side_effect = lambda: events.append("thread_join")
        window._auto_thread = fake_thread
        window._auto_switch = MagicMock()
        window._auto_switch.get_active.return_value = True

        with patch("threading.Thread") as mock_thread_cls:
            mock_thread_cls.side_effect = lambda target, daemon: MagicMock(start=target)
            window._on_close_request(window)

        self.assertEqual(events, ["thread_join", "systemd_start"])

    def test_systemd_handoff_stops_synchronously_and_invalidates_cache_before_run(self):
        events: list[str] = []
        mock_systemd = MagicMock()
        mock_systemd.is_active.return_value = False
        mock_systemd.is_installed.return_value = True
        mock_systemd.stop.side_effect = lambda: events.append("systemd_stop") or True
        self.mock_ratbag.invalidate_cache.side_effect = lambda: events.append("invalidate_cache")

        mock_engine = MagicMock()
        mock_engine.run.side_effect = lambda: events.append("engine_run")

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            automation_engine=mock_engine,
            systemd_adapter=mock_systemd,
        )
        window._auto_switch = MagicMock()
        mock_systemd.is_active.return_value = True

        window._check_systemd_service_status()
        mock_systemd.stop_async.assert_not_called()

        window._auto_switch.get_active.return_value = True
        with patch("threading.Thread") as mock_thread_cls:
            mock_thread_cls.side_effect = lambda target, daemon: MagicMock(start=target)
            window._on_auto_switch_toggled(window._auto_switch, None)

        self.assertEqual(events, ["systemd_stop", "invalidate_cache", "engine_run"])

    def test_load_applications_clears_pending_profile_when_target_app_missing(self):
        p_alt = self.profile_manager.create_profile(name="WF Alt", application_id="steam:230410", dpi=2500)
        p_default = self.profile_manager.create_profile(name="WF Default", application_id="steam:230410", dpi=1500)
        self.profile_manager.set_default_profile("steam:230410", p_default.id)

        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        window._load_applications(select_app_id="steam:missing-app", select_profile_id=p_alt.id)
        self.assertIsNone(window._pending_profile_id_to_select)
        self.assertIsNotNone(window._current_profile)
        self.assertEqual(window._current_profile.id, p_default.id)

    def test_systemd_handoff_failure_reverts_switch_and_skips_engine_run(self):
        mock_systemd = MagicMock()
        mock_systemd.is_active.return_value = False
        mock_systemd.is_installed.return_value = True
        mock_systemd.stop.return_value = False

        mock_engine = MagicMock()
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
            automation_engine=mock_engine,
            systemd_adapter=mock_systemd,
        )
        window._auto_switch = MagicMock()
        toasts: list[str] = []
        window._show_toast = lambda msg: toasts.append(msg)

        with patch("threading.Thread") as mock_thread_cls, patch("gui.window.GLib.idle_add") as mock_idle:
            mock_thread_cls.side_effect = lambda target, daemon: MagicMock(start=target)
            mock_idle.side_effect = lambda fn, *a: fn(*a)
            window._start_automation(stop_systemd_first=True)

        mock_systemd.stop.assert_called_once()
        mock_engine.run.assert_not_called()
        window._auto_switch.set_active.assert_called_with(False)
        self.assertTrue(toasts)

    def test_change_theme_accent_swaps_css_classes_and_persists(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        self.assertTrue(window.has_css_class("theme-crimson"))

        window._on_change_theme_accent("cyan")
        self.assertTrue(window.has_css_class("theme-cyan"))
        self.assertFalse(window.has_css_class("theme-crimson"))
        self.assertEqual(self.profile_manager.get_theme_accent(), "cyan")

        reloaded_window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        self.assertTrue(reloaded_window.has_css_class("theme-cyan"))
        self.assertFalse(reloaded_window.has_css_class("theme-crimson"))

        window._on_change_theme_accent("crimson")
        self.assertTrue(window.has_css_class("theme-crimson"))
        self.assertFalse(window.has_css_class("theme-cyan"))
        self.assertEqual(self.profile_manager.get_theme_accent(), "crimson")

    def test_notif_btn_toggled_persists_and_rolls_back_on_error(self):
        window = MainWindow(
            app=self.app,
            profile_manager=self.profile_manager,
            catalog_service=self.catalog_service,
            discovery_adapter=self.mock_discovery,
            ratbag_adapter=self.mock_ratbag,
        )
        window._automation_engine = MagicMock(notification_adapter=MagicMock())
        toasts: list[str] = []
        window._show_toast = lambda msg: toasts.append(msg)

        window._notif_btn.set_active(False)
        self.assertFalse(self.profile_manager.get_notifications_enabled())
        self.assertFalse(window._notification_adapter.enabled)
        self.assertFalse(window._automation_engine.notification_adapter.enabled)
        self.assertEqual(window._notif_btn.get_icon_name(), "notifications-disabled-symbolic")

        toasts.clear()
        with patch.object(self.profile_manager, "set_notifications_enabled", side_effect=OSError("disk full")):
            window._notif_btn.set_active(True)

        self.assertFalse(window._notif_btn.get_active())
        self.assertFalse(window._notification_adapter.enabled)
        self.assertEqual(window._notif_btn.get_icon_name(), "notifications-disabled-symbolic")
        self.assertTrue(toasts)

        window._notif_btn.set_active(True)
        self.assertTrue(self.profile_manager.get_notifications_enabled())
        self.assertTrue(window._notification_adapter.enabled)
        self.assertTrue(window._automation_engine.notification_adapter.enabled)
        self.assertEqual(window._notif_btn.get_icon_name(), "notifications-symbolic")


if __name__ == "__main__":
    unittest.main()
