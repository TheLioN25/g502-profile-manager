"""
Unit tests for SystemdServiceAdapter.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from adapters.systemd_adapter import SystemdServiceAdapter


class TestSystemdServiceAdapter(unittest.TestCase):
    def test_is_installed_reflects_unit_file_presence(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            unit_dir = Path(tmpdir)
            adapter = SystemdServiceAdapter(unit_dir=unit_dir)
            self.assertFalse(adapter.is_installed())

            adapter.service_file.write_text("[Unit]\n", encoding="utf-8")
            self.assertTrue(adapter.is_installed())

    @patch("adapters.systemd_adapter.subprocess.run")
    def test_is_active_true_when_systemctl_reports_active(self, mock_run: MagicMock):
        mock_run.return_value = MagicMock(stdout="active\n")
        adapter = SystemdServiceAdapter()

        self.assertTrue(adapter.is_active())
        mock_run.assert_called_once_with(
            ["systemctl", "--user", "is-active", "g502-profile-manager.service"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10.0,
        )

    @patch("adapters.systemd_adapter.subprocess.run")
    def test_is_active_false_when_inactive_or_exception(self, mock_run: MagicMock):
        adapter = SystemdServiceAdapter()

        mock_run.return_value = MagicMock(stdout="inactive\n")
        self.assertFalse(adapter.is_active())

        mock_run.side_effect = OSError("systemctl not found")
        self.assertFalse(adapter.is_active())

    @patch("adapters.systemd_adapter.subprocess.run")
    def test_start_skips_when_not_installed_and_runs_when_installed(self, mock_run: MagicMock):
        with tempfile.TemporaryDirectory() as tmpdir:
            unit_dir = Path(tmpdir)
            adapter = SystemdServiceAdapter(unit_dir=unit_dir)

            self.assertFalse(adapter.start())
            mock_run.assert_not_called()

            adapter.service_file.write_text("[Unit]\n", encoding="utf-8")
            mock_run.return_value = MagicMock(returncode=0)
            self.assertTrue(adapter.start())
            mock_run.assert_called_once_with(
                ["systemctl", "--user", "start", "g502-profile-manager.service"],
                check=False,
                timeout=10.0,
            )

    @patch("adapters.systemd_adapter.subprocess.run")
    def test_stop_runs_systemctl_and_handles_exception(self, mock_run: MagicMock):
        adapter = SystemdServiceAdapter()

        mock_run.return_value = MagicMock(returncode=0)
        self.assertTrue(adapter.stop())
        mock_run.assert_called_once_with(
            ["systemctl", "--user", "stop", "g502-profile-manager.service"],
            check=False,
            timeout=10.0,
        )

        mock_run.side_effect = OSError("boom")
        self.assertFalse(adapter.stop())

    def test_async_helpers_invoke_start_and_stop(self):
        adapter = SystemdServiceAdapter()
        with patch.object(adapter, "start") as mock_start, patch.object(
            adapter, "stop"
        ) as mock_stop:
            with patch("adapters.systemd_adapter.threading.Thread") as mock_thread:
                adapter.start_async()
                adapter.stop_async()

                self.assertEqual(mock_thread.call_count, 2)
                mock_thread.assert_any_call(target=mock_start, daemon=True)
                mock_thread.assert_any_call(target=mock_stop, daemon=True)
                self.assertEqual(mock_thread.return_value.start.call_count, 2)


if __name__ == "__main__":
    unittest.main()
