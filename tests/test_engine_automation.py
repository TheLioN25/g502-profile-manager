"""
Unit tests for AutomationEngine.
"""

import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from domain import Action, Button, DEFAULT_VARIANT, DeviceVariant, DpiConfiguration, Profile
from engine import AutomationEngine
from services import ProfileManager
from storage import JsonProfileRepository
from adapters import DesktopNotificationAdapter


class DummyDeviceAdapter:
    """Mocked device adapter for automation tests."""

    def __init__(self):
        self.device_id = "test-g502"
        self.applied_profiles: list[Profile] = []
        self.switched_slots: list[int] = []
        self.sent_dpi: int | None = None  # What the sensor accepts, if not the saved DPI

    def get_applied_dpi(self, device: str) -> int | None:
        return self.sent_dpi or self.applied_profiles[-1].dpi.dpi

    def find_device(self, target_name: str = "Logitech G502 HERO Gaming Mouse") -> str | None:
        return self.device_id

    def switch_profile_slot(self, device: str, slot: int) -> bool:
        self.switched_slots.append(slot)
        return True

    def apply_profile(self, device: str, profile: Profile, slot: int | None = None, **kwargs) -> bool:
        self.applied_profiles.append(profile)
        return True

    def get_active_profile_slot(self, device: str) -> int | None:
        return 0

    def detect_device_variant(self, device: str) -> DeviceVariant:
        return DEFAULT_VARIANT

    def get_cached_battery_level(self, device: str, ttl_seconds: float = 30.0) -> int | None:
        return None


class EmptyDiscoveryAdapter:
    """Finds no installed applications, so tests never scan the host or write presets."""

    def discover_all_applications(self, force_refresh: bool = False) -> tuple:
        return ()


class TestAutomationEngine(unittest.TestCase):
    def setUp(self):
        # Every test writes user presets to a temporary directory, and tearDown
        # fails if one was written: an engine built without EmptyDiscoveryAdapter
        # would scan the host and save presets to the user's real config
        self.presets_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.presets_dir.cleanup)
        presets_patch = patch("services.action_catalog.DEFAULT_USER_DIR", Path(self.presets_dir.name))
        presets_patch.start()
        self.addCleanup(presets_patch.stop)

        self.temp_dir = tempfile.TemporaryDirectory()
        self.file_path = Path(self.temp_dir.name) / "profiles.json"
        self.repo = JsonProfileRepository(self.file_path)
        self.manager = ProfileManager(self.repo)
        self.adapter = DummyDeviceAdapter()

        self.logs: list[str] = []
        self.engine = AutomationEngine(
            profile_manager=self.manager,
            device_adapter=self.adapter,
            check_interval=1.0,
            target_device_name="Logitech G502 HERO Gaming Mouse",
            desktop_profile_slot=0,
            logger=lambda msg: self.logs.append(msg),
            discovery_adapter=EmptyDiscoveryAdapter(),
        )

        # Create profile for Warframe
        self.wf_profile = self.manager.create_profile(
            name="Saryn DPS",
            application_id="steam:230410",
            dpi=1600,
            led_color="#00E5FF",
        )

    def tearDown(self):
        self.temp_dir.cleanup()
        written = sorted(p.name for p in Path(self.presets_dir.name).iterdir())
        self.assertEqual(written, [], "the engine saved presets: pass discovery_adapter=EmptyDiscoveryAdapter()")

    def test_initialize_success(self):
        self.assertTrue(self.engine.initialize())
        self.assertEqual(self.engine._device_id, "test-g502")

    def test_restore_desktop(self):
        self.engine.initialize()
        self.engine.restore_desktop()
        self.assertIn(0, self.adapter.switched_slots)

    def test_restoring_only_the_slot_reports_no_dpi(self):
        notifier = MagicMock(spec=DesktopNotificationAdapter)
        notifier.enabled = True
        self.engine._notification_adapter = notifier
        self.engine.initialize()
        self.assertTrue(self.engine.restore_desktop())
        notifier.notify_desktop_restored.assert_called_once_with(dpi=None)

    def test_restore_desktop_with_desktop_profile(self):
        self.engine.initialize()
        desk_prof = self.manager.create_profile(
            name="Desktop / Navigation",
            application_id="desktop:general",
            dpi=1600,
            led_color="#00E5FF",
        )
        self.engine.restore_desktop()
        self.assertIn(desk_prof.id, [p.id for p in self.adapter.applied_profiles])

    def test_stop_engine_sets_event_and_restores_desktop(self):
        self.engine.initialize()
        self.assertFalse(self.engine._stop_event.is_set())
        self.engine.stop()
        self.assertTrue(self.engine._stop_event.is_set())
        self.assertIn(0, self.adapter.switched_slots)

    def test_stop_while_initializing_ends_run(self):
        initialize = self.engine.initialize

        def initialize_then_get_stopped() -> bool:
            ok = initialize()
            self.engine.stop(restore_desktop_profile=False)  # The window turns auto off meanwhile
            return ok

        with patch.object(self.engine, "initialize", side_effect=initialize_then_get_stopped), \
                patch.object(self.engine, "step") as step, \
                patch.object(self.engine, "restore_desktop") as restore:
            thread = threading.Thread(target=self.engine.run, daemon=True)
            thread.start()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        step.assert_not_called()
        restore.assert_not_called()  # The stop() call already chose not to restore

    def test_run_after_reset_stop_monitors_again(self):
        self.engine.stop(restore_desktop_profile=False)
        self.engine.reset_stop()
        with patch.object(self.engine, "step", side_effect=lambda: self.engine.stop(restore_desktop_profile=False)) as step:
            # In a thread: on the main thread run() would leave its SIGTERM handler in the test process
            thread = threading.Thread(target=self.engine.run, daemon=True)
            thread.start()
            thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        step.assert_called_once()

    def test_callbacks_on_profile_applied_and_desktop_restored(self):
        applied_events = []
        restored_events = []

        engine_with_callbacks = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            check_interval=0.1,
            on_profile_applied=lambda app, prof: applied_events.append((app, prof)),
            on_desktop_restored=lambda: restored_events.append(True),
            logger=lambda msg: None,
        )
        engine_with_callbacks.initialize()

        # Restoring desktop triggers the restore callback
        engine_with_callbacks.restore_desktop()
        self.assertEqual(len(restored_events), 1)


    def test_engine_detects_variant_and_battery(self):
        from domain import G502_VARIANTS

        class VariantBatteryAdapter(DummyDeviceAdapter):
            def detect_device_variant(self, device: str):
                return G502_VARIANTS["g502_lightspeed"]

            def get_cached_battery_level(self, device: str, ttl_seconds: float = 30.0):
                return 88

        bat_adapter = VariantBatteryAdapter()
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=bat_adapter,
            check_interval=1.0,
            logger=lambda msg: self.logs.append(msg),
        )
        self.assertTrue(engine.initialize())
        self.assertEqual(engine.device_variant, G502_VARIANTS["g502_lightspeed"])
        self.assertEqual(engine.battery_level, 88)
        self.assertTrue(any("88%" in log for log in self.logs))

    def test_apply_failure_backoff_throttles_retries(self):
        class FailingApplyAdapter(DummyDeviceAdapter):
            def __init__(self):
                super().__init__()
                self.apply_call_count = 0

            def apply_profile(self, device: str, profile: Profile, **kwargs) -> bool:
                self.apply_call_count += 1
                return False

        failing_adapter = FailingApplyAdapter()
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=failing_adapter,
            check_interval=0.1,
            logger=lambda _: None,
        )
        engine.initialize()

        from adapters.application_resolver import ActiveApplication
        game_app = ActiveApplication(
            name="Game Test",
            application_id=self.wf_profile.application_id,
            source="steam",
            executable="game.exe",
            desktop_files=(),
            process_ids=(999,),
            ambiguous=False,
        )

        with patch("engine.discover_processes", return_value=[]), \
             patch("engine.resolve_active_applications", return_value=[game_app]), \
             patch("engine.combine_active_applications", return_value=[game_app]):
            # 1. First cycle: must attempt apply and record failure
            engine.step()
            self.assertEqual(failing_adapter.apply_call_count, 1)
            self.assertEqual(engine._apply_failures, 1)

            # 2. Subsequent immediate cycles: must be skipped due to backoff
            engine.step()
            engine.step()
            self.assertEqual(failing_adapter.apply_call_count, 1)

            # 3. Once backoff window expires, must retry
            engine._next_apply_attempt = 0.0
            engine.step()
            self.assertEqual(failing_adapter.apply_call_count, 2)
            self.assertEqual(engine._apply_failures, 2)

    def test_apply_failure_backoff_isolated_by_target(self):
        class FailingApplyAdapter(DummyDeviceAdapter):
            def __init__(self):
                super().__init__()
                self.apply_call_count = 0

            def apply_profile(self, device: str, profile: Profile, **kwargs) -> bool:
                self.apply_call_count += 1
                return False

            def switch_profile_slot(self, device: str, slot: int) -> bool:
                return False

        failing_adapter = FailingApplyAdapter()
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=failing_adapter,
            check_interval=0.1,
            logger=lambda _: None,
        )
        engine.initialize()
        engine._current_profile_id = self.wf_profile.id

        # Simulate failure on desktop
        engine._register_apply_failure("desktop", "escritorio")
        self.assertEqual(engine._apply_failure_target, "desktop")

        # A different game profile must not inherit desktop backoff
        from adapters.application_resolver import ActiveApplication
        game_app = ActiveApplication(
            name="Game Test",
            application_id=self.wf_profile.application_id,
            source="steam",
            executable="game.exe",
            desktop_files=(),
            process_ids=(999,),
            ambiguous=False,
        )
        with patch("engine.discover_processes", return_value=[]), \
             patch("engine.resolve_active_applications", return_value=[game_app]), \
             patch("engine.combine_active_applications", return_value=[game_app]):
            engine.step()
            # Must have attempted to apply the game because target changed
            self.assertEqual(failing_adapter.apply_call_count, 1)
            self.assertEqual(engine._apply_failure_target, self.wf_profile.id)


    def test_restore_desktop_failure_does_not_notify_nor_clear_state(self):
        class FailingAdapter(DummyDeviceAdapter):
            def switch_profile_slot(self, device, slot):
                return False

        notifications = []
        notifier = MagicMock(spec=DesktopNotificationAdapter)
        notifier.enabled = True
        notifier.notify_desktop_restored.side_effect = lambda dpi=None: notifications.append(dpi)

        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=FailingAdapter(),
            notification_adapter=notifier,
            logger=lambda _: None,
        )
        engine.initialize()
        engine._current_profile_id = "p-x"

        self.assertFalse(engine.restore_desktop())
        self.assertEqual(notifications, [])
        self.assertEqual(engine._current_profile_id, "p-x")

    def test_restore_desktop_success_notifies_and_clears_state(self):
        notifications = []
        notifier = MagicMock(spec=DesktopNotificationAdapter)
        notifier.enabled = True
        notifier.notify_desktop_restored.side_effect = lambda dpi=None: notifications.append(dpi)

        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            notification_adapter=notifier,
            logger=lambda _: None,
        )
        engine.initialize()
        engine._current_profile_id = "p-x"

        self.assertTrue(engine.restore_desktop())
        self.assertEqual(len(notifications), 1)
        self.assertIsNone(engine._current_profile_id)

    def test_log_and_notifications_show_the_dpi_sent_to_the_mouse(self):
        from adapters.application_resolver import ActiveApplication

        self.adapter.sent_dpi = 21000
        self.manager.set_profile_dpi(self.wf_profile.id, 21126)
        desk = self.manager.create_profile(name="Desk", application_id="desktop:general", dpi=21126)
        notifier = MagicMock(spec=DesktopNotificationAdapter)
        notifier.enabled = True
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            notification_adapter=notifier,
            logger=self.logs.append,
        )
        engine.initialize()
        game = ActiveApplication(
            name="Warframe",
            application_id="steam:230410",
            source="steam",
            executable="Warframe.x64.exe",
            desktop_files=(),
            process_ids=(1234,),
            ambiguous=False,
        )
        with patch("engine.discover_processes", return_value=[]), \
             patch("engine.combine_active_applications", return_value=[game]):
            engine.step()
        self.assertEqual(notifier.notify_profile_switched.call_args.kwargs["dpi"], 21000)
        self.assertTrue(any("21000 DPI" in log for log in self.logs))
        self.assertFalse(any("21126" in log for log in self.logs))
        self.assertEqual(engine.sent_dpi(self.wf_profile.id), 21000)

        self.assertTrue(engine.restore_desktop())
        notifier.notify_desktop_restored.assert_called_once_with(dpi=21000)
        self.assertEqual(engine.sent_dpi(desk.id), 21000)
        self.assertIsNone(engine.sent_dpi(self.wf_profile.id))  # No longer on the mouse

    def test_engine_anti_flapping_transition_holds_profile_during_grace_period(self):
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            check_interval=0.1,
            logger=lambda _: None,
            profile_release_grace_seconds=2.0,
        )
        engine.initialize()
        engine._current_profile_id = self.wf_profile.id

        # Simulate 1 cycle with no active processes (launcher -> real binary transition)
        with patch("engine.discover_processes", return_value=[]), \
             patch("engine.resolve_active_applications", return_value=[]), \
             patch("engine.discover_active_steam_apps", return_value=[]), \
             patch("engine.discover_active_epic_apps", return_value=[]):
            engine.step()

            # Profile must NOT be cleared yet thanks to the anti-flapping window
            self.assertEqual(engine._current_profile_id, self.wf_profile.id)
            self.assertGreater(engine._profile_release_grace_until, 0.0)

            # Once time exceeds grace window, desktop is restored
            engine._profile_release_grace_until = 1.0  # time in the past
            engine.step()
            self.assertIsNone(engine._current_profile_id)
            self.assertEqual(engine._profile_release_grace_until, 0.0)

    def _step_with_warframe_running(self) -> None:
        from adapters.application_resolver import ActiveApplication

        warframe = ActiveApplication(
            name="Warframe",
            application_id="steam:230410",
            source="steam",
            executable="Warframe.x64.exe",
            desktop_files=(),
            process_ids=(1234,),
            ambiguous=False,
        )
        # Never send real desktop notifications from these tests
        self.engine._notification_adapter = MagicMock()
        with patch("engine.discover_processes", return_value=[]), \
             patch("engine.resolve_active_applications", return_value=[]), \
             patch("engine.discover_active_steam_apps", return_value=[]), \
             patch("engine.resolve_steam_applications", return_value=[warframe]), \
             patch("engine.discover_active_epic_apps", return_value=[]):
            self.engine.step()

    def _edit_profiles_file_by_hand(self, edit) -> None:
        """Change the stored profile without updating its 'updated_at'."""
        data = json.loads(self.file_path.read_text(encoding="utf-8"))
        edit(data["profiles"][0])
        previous_mtime = self.file_path.stat().st_mtime
        self.file_path.write_text(json.dumps(data), encoding="utf-8")
        os.utime(self.file_path, (previous_mtime + 1, previous_mtime + 1))

    def test_manual_dpi_edit_with_same_timestamp_is_applied(self) -> None:
        self.engine.initialize()
        self._step_with_warframe_running()

        self._edit_profiles_file_by_hand(lambda p: p["dpi"].update(active=3200))
        self._step_with_warframe_running()

        self.assertEqual([p.dpi.dpi for p in self.adapter.applied_profiles], [1600, 3200])

    def test_manual_button_edit_with_same_timestamp_is_applied(self) -> None:
        self.manager.assign_button(
            self.wf_profile.id,
            Button("G5", "G5"),
            Action("skill", "Skill", "steam:230410", binding_value="1"),
        )
        self.engine.initialize()
        self._step_with_warframe_running()

        self._edit_profiles_file_by_hand(
            lambda p: p["assignments"][0]["action"].update(binding_value="2")
        )
        self._step_with_warframe_running()

        self.assertEqual(len(self.adapter.applied_profiles), 2)

    def test_manual_led_edits_with_same_timestamp_are_applied(self) -> None:
        self.engine.initialize()
        self._step_with_warframe_running()

        edits = ({"led_color": "#FF0000"}, {"led_mode": "breathing"}, {"led_duration": 3000})
        for count, change in enumerate(edits, start=2):
            with self.subTest(change=change):
                self._edit_profiles_file_by_hand(lambda p: p.update(change))
                self._step_with_warframe_running()
                self.assertEqual(len(self.adapter.applied_profiles), count)

    def test_failed_edit_then_revert_rewrites_the_mouse(self) -> None:
        self.engine.initialize()
        self._step_with_warframe_running()

        self.manager.set_profile_dpi(self.wf_profile.id, 3200)
        with patch.object(self.adapter, "apply_profile", return_value=False):
            self._step_with_warframe_running()
        self.manager.set_profile_dpi(self.wf_profile.id, 1600)
        self.engine._next_apply_attempt = 0.0  # skip the retry backoff
        self._step_with_warframe_running()

        self.assertEqual([p.dpi.dpi for p in self.adapter.applied_profiles], [1600, 1600])

    def test_failed_desktop_restore_then_relaunch_rewrites_the_mouse(self) -> None:
        self.engine.initialize()
        self._step_with_warframe_running()

        with patch.object(self.adapter, "switch_profile_slot", return_value=False):
            self.assertFalse(self.engine.restore_desktop(force=True))
        self._step_with_warframe_running()

        self.assertEqual(len(self.adapter.applied_profiles), 2)

    def test_manual_rename_with_buttons_does_not_reapply_profile(self) -> None:
        self.manager.assign_button(
            self.wf_profile.id,
            Button("G5", "G5"),
            Action("skill", "Skill", "steam:230410", binding_value="1"),
        )
        self.engine.initialize()
        self._step_with_warframe_running()

        self._edit_profiles_file_by_hand(lambda p: p.update(name="Saryn Support"))
        self._step_with_warframe_running()

        self.assertEqual(len(self.adapter.applied_profiles), 1)

    def test_rename_does_not_reapply_profile(self) -> None:
        self.engine.initialize()
        self._step_with_warframe_running()

        self.manager.rename_profile(self.wf_profile.id, "Saryn Support")
        self._step_with_warframe_running()

        self.assertEqual(len(self.adapter.applied_profiles), 1)

    def test_unrelated_game_with_generic_launcher_does_not_receive_soulframe_profile(self) -> None:
        from adapters.application_resolver import ActiveApplication
        from adapters.process_discovery import ProcessInfo
        # Profile saved only for Soulframe
        soulframe_profile = self.manager.create_profile("Soulframe Profile", "desktop:soulframe")
        self.manager.set_default_profile("desktop:soulframe", soulframe_profile.id)

        # Unrelated process with generic launcher that resolved to its own identity
        unrelated_app = ActiveApplication(
            name="Other RPG",
            application_id="desktop:other_rpg",
            source="desktop",
            executable="Launcher.exe",
            desktop_files=("/path/to/other_rpg.desktop",),
            process_ids=(4321,),
            ambiguous=False,
        )

        with patch("engine.discover_processes", return_value=[ProcessInfo(4321, "Launcher.exe", "Launcher.exe", "Launcher.exe", "wine Launcher.exe")]), \
             patch("engine.resolve_active_applications", return_value=[unrelated_app]), \
             patch("engine.discover_active_steam_apps", return_value=[]), \
             patch("engine.discover_active_epic_apps", return_value=[]):
            self.engine.step()
            # Engine MUST NOT apply the Soulframe profile
            self.assertIsNone(self.engine._current_profile_id)

    def test_engine_prioritizes_populated_profile_over_empty_canonical_alias(self) -> None:
        """
        Verify that if multiple profiles exist for the same canonical game
        (one empty and one with assignments), the engine always picks the profile with buttons.
        """
        from adapters.application_resolver import ActiveApplication
        from adapters.process_discovery import ProcessInfo
        from domain import Action, Button

        # 1. Empty profile for launcher
        empty_prof = self.manager.create_profile("Empty Soulframe", "desktop:launcher.exe")

        # 2. Profile with buttons for Steam version
        populated_prof = self.manager.create_profile("Configured Soulframe", "steam:3519040750")
        btn = Button(button_id="G4", name="G4")
        act = Action(
            action_id="custom_c",
            name="C",
            application_id="steam:3519040750",
            description="Tecla C",
            binding_type="key",
            binding_value="c",
        )
        self.manager.assign_button(populated_prof.id, btn, act)

        # Mock catalog_service to resolve both to the 'soulframe' key
        mock_cat = MagicMock()
        mock_cat.get_alias_map.return_value = {}
        mock_cat.resolve_application_id.side_effect = (
            lambda app_id, exact_alias_only=False: "soulframe"
            if app_id in ("desktop:soulframe", "desktop:launcher.exe", "steam:3519040750")
            else None
        )
        self.engine._catalog_service = mock_cat

        # Simulate active process detected as desktop:soulframe
        active_app = ActiveApplication(
            name="Soulframe",
            application_id="desktop:soulframe",
            source="desktop",
            executable="Soulframe.x64.exe",
            desktop_files=(),
            process_ids=(229023,),
            ambiguous=False,
            is_game=True,
        )

        with patch("engine.discover_processes", return_value=[ProcessInfo(229023, "Soulframe.x64.exe", "Soulframe.x64.exe", "Soulframe.x64.exe", "Soulframe.x64.exe")]), \
             patch("engine.resolve_active_applications", return_value=[active_app]), \
             patch("engine.discover_active_steam_apps", return_value=[]), \
             patch("engine.discover_active_epic_apps", return_value=[]):
            self.engine.step()

            # Engine MUST apply the populated profile (populated_prof.id) and not the empty one
            self.assertEqual(self.engine._current_profile_id, populated_prof.id)
            self.assertIn(populated_prof.id, [p.id for p in self.adapter.applied_profiles])
            self.assertNotIn(empty_prof.id, [p.id for p in self.adapter.applied_profiles])

    def test_direct_profile_not_hijacked_by_fuzzy_substring_alias(self) -> None:
        """
        R-01: Verify that a direct exact profile (e.g. desktop:soulframe2)
        is not hijacked by an unrelated canonical profile just for containing the substring.
        """
        from adapters.application_resolver import ActiveApplication
        from adapters.process_discovery import ProcessInfo
        from domain import Action, Button
        from services.action_catalog import ActionCatalogService

        # 1. Direct profile for a different app whose name contains 'soulframe'
        direct_prof = self.manager.create_profile("Soulframe 2 Directo", "desktop:soulframe2", dpi=1600)
        self.manager.set_default_profile("desktop:soulframe2", direct_prof.id)

        # 2. Populated profile for original Soulframe
        sf_populated = self.manager.create_profile("Soulframe Original", "steam:3519040750")
        btn = Button(button_id="G4", name="G4")
        act = Action(
            action_id="custom_c",
            name="C",
            application_id="steam:3519040750",
            description="Tecla C",
            binding_type="key",
            binding_value="c",
        )
        self.manager.assign_button(sf_populated.id, btn, act)

        # Use real ActionCatalogService
        self.engine._catalog_service = ActionCatalogService()

        active_app = ActiveApplication(
            name="Soulframe 2",
            application_id="desktop:soulframe2",
            source="desktop",
            executable="soulframe2.exe",
            desktop_files=(),
            process_ids=(5555,),
            ambiguous=False,
            is_game=True,
        )

        with patch("engine.discover_processes", return_value=[ProcessInfo(5555, "soulframe2.exe", "soulframe2.exe", "soulframe2.exe", "soulframe2.exe")]), \
             patch("engine.resolve_active_applications", return_value=[active_app]), \
             patch("engine.discover_active_steam_apps", return_value=[]), \
             patch("engine.discover_active_epic_apps", return_value=[]):
            self.engine.step()

            # Engine MUST apply the direct soulframe2 profile and NOT the unrelated one
            self.assertEqual(self.engine._current_profile_id, direct_prof.id)
            self.assertIn(direct_prof.id, [p.id for p in self.adapter.applied_profiles])
            self.assertNotIn(sf_populated.id, [p.id for p in self.adapter.applied_profiles])

    def test_default_notification_adapter_enabled_by_default(self) -> None:
        """Verify that the default notification adapter is enabled (True)."""
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            notification_adapter=None,
        )
        self.assertTrue(engine._notification_adapter.enabled)

    def test_run_restores_desktop_on_stop_event_without_double_stop(self) -> None:
        import signal
        logs: list[str] = []
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            check_interval=0.01,
            logger=logs.append,
        )
        prev_sigterm = signal.getsignal(signal.SIGTERM)
        try:
            # Simulates SIGTERM setting _stop_event externally
            engine._device_id = "dummy-dev"
            engine._sent_profile_id = "active-game-profile"
            with patch.object(engine, "initialize", return_value=True), patch.object(
                engine, "step", side_effect=lambda: engine._stop_event.set()
            ):
                engine.run()

            self.assertEqual(logs.count("Engine stopped cleanly."), 1)
            self.assertIn(0, self.adapter.switched_slots)

            # External stop() followed by run() cleanup must not log stop twice
            logs.clear()
            engine.reset_stop()
            with patch.object(engine, "initialize", return_value=True), patch.object(
                engine, "step", side_effect=lambda: engine.stop(restore_desktop_profile=False)
            ):
                engine.run()

            self.assertEqual(logs.count("Engine stopped cleanly."), 1)
        finally:
            signal.signal(signal.SIGTERM, prev_sigterm)

    def test_stop_without_restore_does_not_block_on_slow_step(self) -> None:
        import threading
        import time as _time

        step_started = threading.Event()
        release_step = threading.Event()
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            check_interval=0.01,
            logger=lambda _m: None,
        )

        def slow_step() -> bool:
            step_started.set()
            release_step.wait(timeout=2.0)
            return True

        with patch.object(engine, "initialize", return_value=True), patch.object(
            engine, "step", side_effect=slow_step
        ):
            t = threading.Thread(target=engine.run, daemon=True)
            t.start()
            self.assertTrue(step_started.wait(timeout=1.0))

            t0 = _time.monotonic()
            engine.stop(restore_desktop_profile=False)
            elapsed = _time.monotonic() - t0

            release_step.set()
            t.join(timeout=2.0)

        self.assertLess(elapsed, 0.5)

    def test_apply_profile_to_device_forwards_force_slot_switch(self) -> None:
        mock_adapter = MagicMock()
        mock_adapter.apply_profile.return_value = True
        self.engine._device_adapter = mock_adapter
        self.engine._device_id = "dev-1"

        self.assertTrue(self.engine._apply_profile_to_device(self.wf_profile, diff_only=True, force_slot_switch=True))
        mock_adapter.apply_profile.assert_called_once_with(
            "dev-1", self.wf_profile, diff_only=True, force_slot_switch=True
        )

    def test_step_passes_catalog_alias_map_to_resolve_active_applications(self) -> None:
        expected_aliases = {"launcher.exe": "soulframe"}
        mock_catalog = MagicMock()
        mock_catalog.get_alias_map.return_value = expected_aliases
        self.engine._catalog_service = mock_catalog
        self.engine._device_id = "dev-1"

        with patch("engine.discover_processes", return_value=[]), patch(
            "engine.resolve_active_applications", return_value=[]
        ) as mock_resolve, patch("engine.discover_active_steam_apps", return_value=[]), patch(
            "engine.discover_active_epic_apps", return_value=[]
        ):
            self.engine.step()

        self.assertEqual(mock_resolve.call_args.kwargs.get("alias_map"), expected_aliases)

    def test_default_notification_adapter_respects_disabled_preference(self) -> None:
        self.repo.set_notifications_enabled(False)
        engine = AutomationEngine(
            discovery_adapter=EmptyDiscoveryAdapter(),
            profile_manager=self.manager,
            device_adapter=self.adapter,
            notification_adapter=None,
        )
        self.assertFalse(engine._notification_adapter.enabled)


if __name__ == "__main__":
    unittest.main()
