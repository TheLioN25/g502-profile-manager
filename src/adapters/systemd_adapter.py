"""
Systemd user service adapter for managing the background daemon lifecycle.
"""

from __future__ import annotations

import logging
from pathlib import Path
import subprocess
import threading

logger = logging.getLogger("g502.systemd")

DEFAULT_SYSTEMD_SERVICE_NAME = "g502-profile-manager.service"
DEFAULT_SYSTEMD_TIMEOUT_SEC = 10.0
DEFAULT_SYSTEMD_ACTION_TIMEOUT_SEC = 20.0


class SystemdServiceAdapter:
    """Controls the systemd --user service for G502 Profile Manager."""

    def __init__(
        self,
        service_name: str = DEFAULT_SYSTEMD_SERVICE_NAME,
        unit_dir: Path | None = None,
        timeout: float = DEFAULT_SYSTEMD_TIMEOUT_SEC,
        action_timeout: float = DEFAULT_SYSTEMD_ACTION_TIMEOUT_SEC,
    ) -> None:
        self._service_name = service_name
        self._unit_dir = unit_dir or (Path.home() / ".config/systemd/user")
        self._timeout = timeout
        self._action_timeout = action_timeout

    @property
    def service_file(self) -> Path:
        return self._unit_dir / self._service_name

    def is_installed(self) -> bool:
        """Return True if the systemd user unit file exists."""
        return self.service_file.exists()

    def is_active(self) -> bool:
        """Return True if the systemd user service is currently active."""
        try:
            res = subprocess.run(
                ["systemctl", "--user", "is-active", self._service_name],
                capture_output=True,
                text=True,
                check=False,
                timeout=self._timeout,
            )
            return res.stdout.strip() == "active"
        except Exception as exc:
            logger.debug("Failed to check systemd user service status: %s", exc)
            return False

    def start(self) -> bool:
        """Start the systemd user service synchronously if installed."""
        if not self.is_installed():
            return False
        return self._run_action("start")

    def stop(self) -> bool:
        """Stop the systemd user service synchronously."""
        return self._run_action("stop")

    def start_async(self) -> None:
        """Start the systemd user service in a daemon thread if installed."""
        threading.Thread(target=self.start, daemon=True).start()

    def stop_async(self) -> None:
        """Stop the systemd user service in a daemon thread."""
        threading.Thread(target=self.stop, daemon=True).start()

    def _run_action(self, action: str) -> bool:
        try:
            res = subprocess.run(
                ["systemctl", "--user", action, self._service_name],
                check=False,
                timeout=self._action_timeout,
            )
            return res.returncode == 0
        except Exception as exc:
            logger.warning("Failed to %s systemd user service: %s", action, exc)
            return False
