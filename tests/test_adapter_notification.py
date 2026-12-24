"""
Unit tests for DesktopNotificationAdapter (OSD / Gaming Toast).
"""

from pathlib import Path
import subprocess
import sys
import time
import unittest
from unittest.mock import MagicMock

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from adapters.notification_adapter import DesktopNotificationAdapter
from domain import DEFAULT_VARIANT, DeviceVariant, DpiConfiguration, Profile
from engine import AutomationEngine
from services import ProfileManager
from storage import JsonProfileRepository


class TestDesktopNotificationAdapter(unittest.TestCase):
    def test_default_initialization(self):
        """Verify default values of the DesktopNotificationAdapter constructor."""
        adapter = DesktopNotificationAdapter()
        self.assertTrue(adapter.enabled)
        self.assertFalse(adapter._dbus_init_attempted)
        self.assertEqual(adapter._app_name, "G502 Profile Manager")
        self.assertEqual(adapter._icon, "io.github.thelion.G502ProfileManager")

    def test_dbus_init_attempted_transition_on_first_call(self):
        """Verify _dbus_init_attempted transitions from False to True after the first connection attempt."""
        adapter = DesktopNotificationAdapter()
        self.assertFalse(adapter._dbus_init_attempted)
        adapter._get_dbus_connection()
        self.assertTrue(adapter._dbus_init_attempted)

    def test_disabled_notification_returns_false(self):
        adapter = DesktopNotificationAdapter(enabled=False)
        self.assertFalse(adapter.enabled)
        result = adapter.send_notification("Title", "Body")
        self.assertFalse(result)

    def test_custom_dbus_call_success(self):
        calls = []

        def mock_dbus(title, body, icon, timeout, sync_id):
            calls.append((title, body, icon, timeout, sync_id))
            return ("mock_id",)

        adapter = DesktopNotificationAdapter(enabled=True, dbus_call_sync=mock_dbus)
        res = adapter.send_notification("Alert", "Test message", timeout_ms=1500)

        self.assertTrue(res)
        self.assertEqual(len(calls), 1)
        title, body, icon, timeout, sync_id = calls[0]
        self.assertEqual(title, "Alert")
        self.assertEqual(body, "Test message")
        self.assertEqual(timeout, 1500)
        self.assertEqual(sync_id, "g502-profile-change")

    def test_fallback_to_notify_send_on_dbus_error(self):
        def failing_dbus(*_args):
            raise RuntimeError("D-Bus unavailable")

        runner_calls = []

        def mock_runner(cmd, **_kwargs):
            runner_calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = DesktopNotificationAdapter(
            enabled=True,
            dbus_call_sync=failing_dbus,
            command_runner=mock_runner,
        )
        res = adapter.send_notification("Fallback Title", "Fallback Body", timeout_ms=2000)

        self.assertTrue(res)
        self.assertEqual(len(runner_calls), 1)
        cmd = runner_calls[0]
        self.assertIn("notify-send", cmd[0])
        self.assertIn("Fallback Title", cmd)
        self.assertIn("Fallback Body", cmd)
        self.assertIn("boolean:transient:true", cmd)

    def test_notify_send_timeout_expired_handled_gracefully(self):
        def failing_dbus(*_args):
            raise RuntimeError("D-Bus unavailable")

        runner_kwargs = []
        def timeout_runner(cmd, **kwargs):
            runner_kwargs.append(kwargs)
            raise subprocess.TimeoutExpired(cmd, 1.0)

        adapter = DesktopNotificationAdapter(
            enabled=True,
            dbus_call_sync=failing_dbus,
            command_runner=timeout_runner,
        )
        res = adapter.send_notification("Title", "Body")
        self.assertFalse(res)
        self.assertEqual(len(runner_kwargs), 1)
        self.assertEqual(runner_kwargs[0].get("timeout"), 1.0)

    def test_dbus_connection_retries_after_cooldown(self):
        from gi.repository import Gio
        fake_conn = MagicMock()
        with unittest.mock.patch.object(Gio, "bus_get_sync", side_effect=[RuntimeError("no bus"), fake_conn]) as mock_bus:
            runner_calls = []
            def mock_runner(cmd, **_kwargs):
                runner_calls.append(cmd)
                return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

            adapter = DesktopNotificationAdapter(enabled=True, command_runner=mock_runner)
            adapter._dbus_retry_cooldown_sec = 0.0

            # First attempt: Gio.bus_get_sync fails -> uses notify-send fallback
            res1 = adapter.send_notification("T1", "B1")
            self.assertTrue(res1)
            self.assertEqual(len(runner_calls), 1)

            # Second attempt: after cooldown (0.0s), Gio.bus_get_sync succeeds -> uses fake_conn
            res2 = adapter.send_notification("T2", "B2")
            self.assertTrue(res2)
            self.assertEqual(mock_bus.call_count, 2)
            self.assertEqual(fake_conn.call_sync.call_count, 1)

    def test_dbus_connection_respects_cooldown_on_persistent_failure(self):
        from gi.repository import Gio
        with unittest.mock.patch.object(Gio, "bus_get_sync", side_effect=RuntimeError("sin bus")) as mock_bus:
            adapter = DesktopNotificationAdapter(
                enabled=True,
                command_runner=lambda cmd, **_kwargs: subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr=""),
            )
            adapter._dbus_retry_cooldown_sec = 30.0

            # First attempt: fails and starts 30s cooldown
            adapter.send_notification("T1", "B1")
            self.assertEqual(mock_bus.call_count, 1)

            # Immediate second attempt: respects cooldown -> does not call bus_get_sync
            adapter.send_notification("T2", "B2")
            self.assertEqual(mock_bus.call_count, 1)

            # After cooldown expires: retries connection
            adapter._dbus_last_attempt = time.monotonic() - 35.0
            adapter.send_notification("T3", "B3")
            self.assertEqual(mock_bus.call_count, 2)

    def test_gio_path_builds_valid_notify_call(self):
        from gi.repository import Gio
        fake_conn = MagicMock()
        with unittest.mock.patch.object(Gio, "bus_get_sync", return_value=fake_conn):
            adapter = DesktopNotificationAdapter(enabled=True)
            self.assertTrue(adapter.send_notification("T", "B", timeout_ms=1800))

        args = fake_conn.call_sync.call_args.args
        self.assertEqual(args[0], "org.freedesktop.Notifications")
        self.assertEqual(args[1], "/org/freedesktop/Notifications")
        self.assertEqual(args[3], "Notify")
        self.assertEqual(args[7], 1000)
        params = args[4]
        self.assertEqual(params.get_type_string(), "(susssasa{sv}i)")
        hints = params.get_child_value(6)
        self.assertTrue(hints.lookup_value("transient", None).get_boolean())
        self.assertEqual(
            hints.lookup_value("x-canonical-private-synchronous", None).get_string(),
            "g502-profile-change",
        )

    def test_notify_profile_switched_formatting(self):
        sent = []

        def mock_dbus(title, body, icon, timeout, sync_id):
            sent.append((title, body, timeout, sync_id))
            return ("id_123",)

        adapter = DesktopNotificationAdapter(enabled=True, dbus_call_sync=mock_dbus)
        res = adapter.notify_profile_switched(
            app_name="Warframe",
            profile_name="Saryn DPS",
            dpi=1200,
        )

        self.assertTrue(res)
        self.assertEqual(len(sent), 1)
        title, body, timeout, sync_id = sent[0]
        self.assertIn("Warframe", title)
        self.assertIn("Saryn DPS", body)
        self.assertIn("1,200 DPI", body)
        self.assertEqual(timeout, 1800)
        self.assertEqual(sync_id, "g502-profile-change")

    def test_notify_desktop_restored_formatting(self):
        sent = []

        def mock_dbus(title, body, icon, timeout, sync_id):
            sent.append((title, body, timeout, sync_id))
            return ("id_456",)

        adapter = DesktopNotificationAdapter(enabled=True, dbus_call_sync=mock_dbus)
        res = adapter.notify_desktop_restored(dpi=800)

        self.assertTrue(res)
        self.assertEqual(len(sent), 1)
        title, body, timeout, sync_id = sent[0]
        self.assertTrue("Desktop" in title or "Escritorio" in title)
        self.assertIn("800 DPI", body)
        self.assertEqual(timeout, 1500)

    def test_notification_debouncing_suppresses_rapid_duplicates(self):
        sent = []

        def mock_dbus(title, body, icon, timeout, sync_id):
            sent.append((title, body))
            return ("id_1",)

        adapter = DesktopNotificationAdapter(
            enabled=True, dbus_call_sync=mock_dbus, debounce_window_sec=3.0
        )
        res1 = adapter.notify_profile_switched(
            app_name="Warframe", profile_name="Saryn DPS", dpi=1200
        )
        res2 = adapter.notify_profile_switched(
            app_name="Warframe", profile_name="Saryn DPS", dpi=1200
        )

        self.assertTrue(res1)
        self.assertTrue(res2)
        # Only 1 physical D-Bus call was dispatched due to debouncing
        self.assertEqual(len(sent), 1)

    def test_notification_force_bypasses_debounce(self):
        sent = []

        def mock_dbus(title, body, icon, timeout, sync_id):
            sent.append((title, body))
            return ("id_2",)

        adapter = DesktopNotificationAdapter(
            enabled=True, dbus_call_sync=mock_dbus, debounce_window_sec=3.0
        )
        adapter.notify_profile_switched(
            app_name="Warframe", profile_name="Saryn DPS", dpi=1200
        )
        adapter.notify_profile_switched(
            app_name="Warframe", profile_name="Saryn DPS", dpi=1200, force=True
        )

        self.assertEqual(len(sent), 2)

    def test_circuit_breaker_trips_on_excessive_bursts(self):
        sent = []

        def mock_dbus(title, body, icon, timeout, sync_id):
            sent.append((title, body))
            return ("id_burst",)

        # Configure circuit breaker: max 3 notifications within a 10s window
        adapter = DesktopNotificationAdapter(
            enabled=True,
            dbus_call_sync=mock_dbus,
            debounce_window_sec=0.0,  # Disable debounce to test bursts with distinct contents
            max_burst_count=3,
            burst_window_sec=10.0,
            circuit_cooldown_sec=15.0,
        )

        # 3 distinct notifications within window: must pass
        r1 = adapter.send_notification("App 1", "Msg 1")
        r2 = adapter.send_notification("App 2", "Msg 2")
        r3 = adapter.send_notification("App 3", "Msg 3")
        self.assertTrue(r1)
        self.assertTrue(r2)
        self.assertTrue(r3)
        self.assertEqual(len(sent), 3)

        # 4th notification in burst must trip circuit breaker and be suppressed
        r4 = adapter.send_notification("App 4", "Msg 4")
        self.assertFalse(r4)
        self.assertEqual(len(sent), 3)

        # With force=True it must bypass even with an open circuit breaker
        r_forced = adapter.send_notification("App 5", "Msg 5", force=True)
        self.assertTrue(r_forced)
        self.assertEqual(len(sent), 4)


class DummyDeviceAdapter:
    def __init__(self):
        self.device_id = "test-g502"
        self.applied_profiles: list[Profile] = []

    def get_applied_dpi(self, device: str) -> int | None:
        return self.applied_profiles[-1].dpi.dpi

    def find_device(self, target_name: str = "Logitech G502 HERO Gaming Mouse") -> str | None:
        return self.device_id

    def switch_profile_slot(self, device: str, slot: int) -> bool:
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


class DummyDiscoveryAdapter:
    def discover_all_applications(self):
        return ()


class TestEngineNotificationIntegration(unittest.TestCase):
    def test_engine_dispatches_notifications_on_profile_and_desktop(self):
        repo = MagicMock(spec=JsonProfileRepository)
        profile_wf = Profile(
            name="Excalibur",
            application_id="steam:warframe",
            dpi=DpiConfiguration(dpi=1600),
            profile_id="p-wf",
        )
        desktop_prof = Profile(
            name="Normal",
            application_id="desktop:general",
            dpi=DpiConfiguration(dpi=800),
            profile_id="p-desk",
        )

        def mock_get_profile(app_id):
            if app_id == "steam:warframe":
                return profile_wf
            if app_id == "desktop:general":
                return desktop_prof
            return None

        manager = MagicMock(spec=ProfileManager)
        manager.get_active_profile_for_application.side_effect = mock_get_profile

        notifications = []
        mock_notifier = MagicMock(spec=DesktopNotificationAdapter)
        mock_notifier.enabled = True
        mock_notifier.notify_profile_switched.side_effect = lambda app_name, profile_name, dpi, led_color=None: notifications.append(("switch", app_name, profile_name, dpi))
        mock_notifier.notify_desktop_restored.side_effect = lambda dpi=None: notifications.append(("restore", dpi))

        engine = AutomationEngine(
            profile_manager=manager,
            device_adapter=DummyDeviceAdapter(),
            discovery_adapter=DummyDiscoveryAdapter(),
            notification_adapter=mock_notifier,
            check_interval=0.1,
            logger=lambda _: None,
            profile_release_grace_seconds=0.0,
        )
        engine.initialize()

        # Simulate profile application
        from adapters.application_resolver import ActiveApplication
        active_app = ActiveApplication(
            name="Warframe",
            application_id="steam:warframe",
            source="steam",
            executable="Warframe.x64.exe",
            desktop_files=(),
            process_ids=(1234,),
            ambiguous=False,
        )
        with unittest.mock.patch("engine.discover_processes", return_value=[]), \
             unittest.mock.patch("engine.resolve_active_applications", return_value=[active_app]), \
             unittest.mock.patch("engine.combine_active_applications", return_value=[active_app]):
            engine.step()

        self.assertEqual(len(notifications), 1)
        self.assertEqual(notifications[0], ("switch", "Warframe", "Excalibur", 1600))

        # Simulate returning to desktop
        with unittest.mock.patch("engine.discover_processes", return_value=[]), \
             unittest.mock.patch("engine.combine_active_applications", return_value=[]):
            engine.step()

        self.assertEqual(len(notifications), 2)
        self.assertEqual(notifications[1], ("restore", 800))

    def test_engine_hardware_drift_does_not_spam_notification(self):
        repo = MagicMock(spec=JsonProfileRepository)
        profile_wf = Profile(
            name="Excalibur",
            application_id="steam:warframe",
            dpi=DpiConfiguration(dpi=1600),
            profile_id="p-wf",
        )
        manager = MagicMock(spec=ProfileManager)
        manager.get_active_profile_for_application.return_value = profile_wf

        notifications = []
        mock_notifier = MagicMock(spec=DesktopNotificationAdapter)
        mock_notifier.enabled = True
        mock_notifier.notify_profile_switched.side_effect = lambda app_name, profile_name, dpi, led_color=None: notifications.append(("switch", app_name, profile_name, dpi))

        # Device that simulates drifting to slot 1 after activation
        current_slot_val = [0]
        class DriftingDeviceAdapter(DummyDeviceAdapter):
            def get_active_profile_slot(self, device: str) -> int | None:
                return current_slot_val[0]

        device_mock = DriftingDeviceAdapter()
        engine = AutomationEngine(
            profile_manager=manager,
            device_adapter=device_mock,
            discovery_adapter=DummyDiscoveryAdapter(),
            notification_adapter=mock_notifier,
            check_interval=0.1,
            logger=lambda _: None,
            profile_release_grace_seconds=0.0,
        )
        engine.initialize()

        from adapters.application_resolver import ActiveApplication
        active_app = ActiveApplication(
            name="Warframe",
            application_id="steam:warframe",
            source="steam",
            executable="Warframe.x64.exe",
            desktop_files=(),
            process_ids=(1234,),
            ambiguous=False,
        )
        with unittest.mock.patch("engine.discover_processes", return_value=[]), \
             unittest.mock.patch("engine.resolve_active_applications", return_value=[active_app]), \
             unittest.mock.patch("engine.combine_active_applications", return_value=[active_app]):
            # 1. First cycle: profile activation (must notify once)
            engine.step()
            self.assertEqual(len(notifications), 1)

            # 2. Simulate hardware drift on mouse (slot physically changed to 1)
            current_slot_val[0] = 1

            # Second cycle: must detect drift, apply correction, and NOT spam notification
            engine.step()
            self.assertEqual(len(notifications), 1)

            # Third cycle with drift still at 1: still must not notify
            engine.step()
            self.assertEqual(len(notifications), 1)
