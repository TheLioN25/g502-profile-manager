"""
Real-time automation engine for G502 Profile Manager.

Monitors system processes, detects game and application launches, and
automatically applies interaction preferences to the Logitech G502 HERO
mouse via the domain layer and hardware adapters.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import threading
import time
from typing import Callable

logger_engine = logging.getLogger("g502.engine")

from adapters import (
    DESKTOP_DIRECTORIES,
    ActiveApplication,
    ApplicationDiscoveryAdapter,
    DesktopNotificationAdapter,
    RatbagDeviceAdapter,
    combine_active_applications,
    discover_active_epic_apps,
    discover_active_steam_apps,
    discover_desktop_entries,
    discover_processes,
    parse_desktop_entry,
    resolve_active_applications,
    resolve_epic_applications,
    resolve_steam_applications,
)
from domain import DEFAULT_VARIANT, DeviceVariant, Profile
from services import ActionCatalogService, ProfileManager
from storage import JsonProfileRepository


DEFAULT_STEAM_LIBRARYFOLDERS_FILE = (
    Path.home() / ".local/share/Steam/steamapps/libraryfolders.vdf"
)


def _profile_signature(profile: Profile) -> tuple:
    """Profile content that affects the mouse; used to detect real changes."""
    return (
        profile.dpi,
        profile.led_color,
        profile.led_mode,
        profile.led_duration,
        frozenset(
            (a.button.button_id, a.action.binding_type, a.action.binding_value)
            for a in profile.list_assignments()
        ),
    )


class AutomationEngine:
    """
    Reactive engine that monitors system processes and switches profiles.
    Supports Steam, Epic Games, and Linux desktop applications.
    """

    def __init__(
        self,
        profile_manager: ProfileManager,
        device_adapter: RatbagDeviceAdapter,
        check_interval: float = 2.0,
        steam_libraryfolders_file: Path | str = DEFAULT_STEAM_LIBRARYFOLDERS_FILE,
        target_device_name: str = "Logitech G502 HERO Gaming Mouse",
        desktop_profile_slot: int = 0,
        catalog_service: ActionCatalogService | None = None,
        discovery_adapter: ApplicationDiscoveryAdapter | None = None,
        notification_adapter: DesktopNotificationAdapter | None = None,
        logger: Callable[[str], None] | None = None,
        on_profile_applied: Callable[[str, Profile], None] | None = None,
        on_desktop_restored: Callable[[], None] | None = None,
        profile_release_grace_seconds: float = 3.0,
    ):
        self._profile_manager = profile_manager
        self._device_adapter = device_adapter
        self._check_interval = check_interval
        self._steam_file = Path(steam_libraryfolders_file).expanduser().resolve()
        self._target_device_name = target_device_name
        self._desktop_profile_slot = desktop_profile_slot
        self._catalog_service = catalog_service or ActionCatalogService()
        self._discovery = discovery_adapter or ApplicationDiscoveryAdapter(steam_libraryfolders_file=self._steam_file)
        if notification_adapter is not None:
            self._notification_adapter = notification_adapter
        else:
            notif_enabled = True
            if hasattr(self._profile_manager, "get_notifications_enabled"):
                notif_enabled = self._profile_manager.get_notifications_enabled()
            self._notification_adapter = DesktopNotificationAdapter(enabled=notif_enabled)
        self._log = logger if logger is not None else logger_engine.info
        self._on_profile_applied = on_profile_applied
        self._on_desktop_restored = on_desktop_restored
        self._profile_release_grace_seconds = profile_release_grace_seconds
        self._stop_event = threading.Event()
        self._state_lock = threading.RLock()
        self._external_stop_requested: bool = False
        self._stopped_logged: bool = False

        self._device_id: str | None = None
        self._device_variant: DeviceVariant = DEFAULT_VARIANT
        self._battery_level: int | None = None
        self._current_profile_id: str | None = None
        self._current_profile_signature: tuple | None = None
        self._sent_profile_id: str | None = None  # Last profile written, desktop included
        self._desktop_entries_cache = None
        self._tick_counter: int = 0
        self._apply_failures: int = 0
        self._apply_failure_target: str | None = None
        self._next_apply_attempt: float = 0.0
        self._profile_release_grace_until: float = 0.0

    def _should_attempt(self, target_key: str) -> bool:
        """Return True if a write should be attempted, without inheriting another target's backoff.

        A failure restoring the desktop profile must not block applying a newly
        launched game's profile, and vice versa.
        """
        if target_key != self._apply_failure_target:
            self._apply_failures = 0
            self._next_apply_attempt = 0.0
        return time.monotonic() >= self._next_apply_attempt

    def _reset_apply_backoff(self) -> None:
        """Reset the write failure counter and backoff timer."""
        self._apply_failures = 0
        self._apply_failure_target = None
        self._next_apply_attempt = 0.0

    def _register_apply_failure(self, target_key: str, label: str) -> None:
        """Schedule the next attempt with exponential backoff to avoid hammering EEPROM."""
        # A failed write may be partial: forget what the mouse holds so it is rewritten.
        self._current_profile_signature = None
        self._apply_failure_target = target_key
        self._apply_failures += 1
        delay = min(60.0, float(2 ** min(self._apply_failures, 6)))
        self._next_apply_attempt = time.monotonic() + delay
        self._log(
            f"         WARNING: failed to apply {label}. "
            f"Retrying in {delay:.0f}s (attempt {self._apply_failures})."
        )

    @property
    def current_profile_id(self) -> str | None:
        """ID of the domain profile currently applied to the mouse, or None when on desktop."""
        return self._current_profile_id

    def sent_dpi(self, profile_id: str) -> int | None:
        """DPI the mouse received, or None if the profile isn't the last one the engine applied."""
        if not self._device_id or profile_id != self._sent_profile_id:
            return None
        return self._device_adapter.get_applied_dpi(self._device_id)

    @property
    def device_variant(self) -> DeviceVariant:
        """Currently detected G502 hardware variant."""
        return self._device_variant

    @property
    def battery_level(self) -> int | None:
        """Current battery level percentage (0..100), or None if not applicable."""
        return self._battery_level

    @property
    def notification_adapter(self) -> DesktopNotificationAdapter | None:
        """OSD notification adapter associated with the engine."""
        return self._notification_adapter

    def initialize(self) -> bool:
        """
        Verify mouse hardware connection, synchronize catalogs with installed
        titles, and cache desktop entries.
        """
        # If target_device_name is the generic default, dynamically search for any variant
        if self._target_device_name == "Logitech G502 HERO Gaming Mouse":
            self._device_id = self._device_adapter.find_device()
        else:
            self._device_id = self._device_adapter.find_device(self._target_device_name)

        if not self._device_id:
            self._log(f"Error: Device '{self._target_device_name}' not found with ratbagctl.")
            return False

        if hasattr(self._device_adapter, "detect_device_variant"):
            self._device_variant = self._device_adapter.detect_device_variant(self._device_id)
        else:
            self._device_variant = DEFAULT_VARIANT

        if self._device_variant.capabilities.has_battery and hasattr(self._device_adapter, "get_cached_battery_level"):
            self._battery_level = self._device_adapter.get_cached_battery_level(self._device_id, ttl_seconds=30.0)

        bat_str = f" [Battery: 🔋 {self._battery_level}%]" if self._battery_level is not None else ""
        self._log(f"Detected device: '{self._device_variant.name}' (libratbag ID: {self._device_id}){bat_str}")

        # Cache desktop entries
        self._desktop_entries_cache = [
            entry
            for desktop_file in discover_desktop_entries()
            if (entry := parse_desktop_entry(desktop_file)) is not None
        ]

        # Synchronize catalog with installed applications (Steam and Epic Games)
        self._sync_catalogs_with_installed()

        return True

    def _sync_catalogs_with_installed(self) -> None:
        """Check and initialize catalogs on the fly for newly installed games."""
        all_apps = self._discovery.discover_all_applications()
        new_catalogs = self._catalog_service.sync_with_installed_applications(all_apps)
        for app_id in new_catalogs:
            self._log(f"[CATALOG] New installed game detected. Catalog generated on the fly for '{app_id}'.")

    def _apply_profile_to_device(
        self, profile: Profile, diff_only: bool = True, force_slot_switch: bool = False
    ) -> bool:
        """Apply the profile to hardware through the device adapter."""
        if not self._device_id:
            return False
        if hasattr(self._device_adapter, "apply_profile"):
            try:
                return self._device_adapter.apply_profile(
                    self._device_id, profile, diff_only=diff_only, force_slot_switch=force_slot_switch
                )
            except TypeError:
                return self._device_adapter.apply_profile(self._device_id, profile, diff_only=diff_only)
        return False

    def _resolve_target_profile_for_app(self, app: ActiveApplication) -> Profile | None:
        """
        Resolve the best profile for an active application by evaluating
        assignments, exact match, and canonical catalog equivalences.
        """
        all_profiles = (
            self._profile_manager.list_all_profiles()
            if hasattr(self._profile_manager, "list_all_profiles")
            else ()
        )
        canonical = None
        if self._catalog_service:
            try:
                canonical = self._catalog_service.resolve_application_id(
                    app.application_id, exact_alias_only=True
                )
            except TypeError:
                canonical = self._catalog_service.resolve_application_id(app.application_id)

        default_by_app: dict[str, Profile | None] = {}
        candidates: list[tuple[tuple, Profile]] = []

        for p in all_profiles:
            p_canon = None
            if self._catalog_service:
                try:
                    p_canon = self._catalog_service.resolve_application_id(
                        p.application_id, exact_alias_only=True
                    )
                except TypeError:
                    p_canon = self._catalog_service.resolve_application_id(p.application_id)

            is_direct = (p.application_id.casefold() == app.application_id.casefold())
            is_canonical = (canonical is not None and p_canon is not None and p_canon == canonical)

            if is_direct or is_canonical:
                assignments_count = len(p.list_assignments())
                if p.application_id not in default_by_app:
                    default_by_app[p.application_id] = self._profile_manager.get_default_profile(p.application_id)
                def_p = default_by_app[p.application_id]
                is_default = (def_p is not None and def_p.id == p.id)

                score = (
                    is_direct and assignments_count > 0,  # 1. Direct profile with configured buttons
                    assignments_count > 0,                # 2. Profile with buttons (exact canonical alias)
                    is_direct,                            # 3. Own direct profile (e.g., DPI/LED only)
                    is_default,                           # 4. Default profile
                    assignments_count,                    # 5. Assignment count
                    p.updated_at or "",                   # 6. Most recently modified
                )
                candidates.append((score, p))

        if candidates:
            candidates.sort(key=lambda c: c[0], reverse=True)
            return candidates[0][1]

        return self._profile_manager.get_active_profile_for_application(app.application_id)

    def step(self) -> bool:
        """
        Inspection and reaction cycle:
        1. Periodically check for newly installed applications/games.
        2. Detect active processes (Steam, Epic Games, Desktop).
        3. Apply or restore the appropriate profile on the G502 HERO mouse.
        Return True if the iteration completed successfully.
        """
        if not self._device_id:
            if self._target_device_name == "Logitech G502 HERO Gaming Mouse":
                self._device_id = self._device_adapter.find_device()
            else:
                self._device_id = self._device_adapter.find_device(self._target_device_name)
            if not self._device_id:
                return False
            if hasattr(self._device_adapter, "detect_device_variant"):
                self._device_variant = self._device_adapter.detect_device_variant(self._device_id)
            else:
                self._device_variant = DEFAULT_VARIANT

        if self._device_variant.capabilities.has_battery and hasattr(self._device_adapter, "get_cached_battery_level"):
            self._battery_level = self._device_adapter.get_cached_battery_level(self._device_id, ttl_seconds=30.0)

        # Every 15 cycles (~30s), check if a newly downloaded game finished installing
        self._tick_counter += 1
        if self._tick_counter % 15 == 0:
            self._sync_catalogs_with_installed()

        processes = discover_processes()

        # 1. Resolve desktop applications with aliases and child binaries
        alias_map = (
            self._catalog_service.get_alias_map()
            if hasattr(self._catalog_service, "get_alias_map")
            else getattr(self._catalog_service, "_alias_map", None)
        )
        desktop_apps = resolve_active_applications(
            processes,
            self._desktop_entries_cache or [],
            alias_map=alias_map,
        )

        # 2. Resolve Steam games
        steam_active = discover_active_steam_apps(processes, self._steam_file)
        steam_apps = resolve_steam_applications(steam_active)

        # 3. Resolve Epic Games titles
        epic_active = discover_active_epic_apps(processes)
        epic_apps = resolve_epic_applications(epic_active)

        # 4. Combine active identities (prioritizing games and platforms)
        active_applications = combine_active_applications((steam_apps, epic_apps, desktop_apps))

        # 5. Check if any active application has a configured profile
        target_profile: Profile | None = None
        detected_app_name: str = "Desktop"

        for app in active_applications:
            prof = self._resolve_target_profile_for_app(app)
            if prof is not None:
                target_profile = prof
                detected_app_name = app.name
                break

        # 5. Apply or restore accordingly
        if target_profile is not None:
            self._profile_release_grace_until = 0.0
            current_slot = self._device_adapter.get_active_profile_slot(self._device_id)
            hardware_drifted = (current_slot is not None and current_slot != 0)
            signature = _profile_signature(target_profile)
            is_new_profile = (
                self._current_profile_id != target_profile.id
                or self._current_profile_signature != signature
            )

            needs_apply = is_new_profile or hardware_drifted
            if needs_apply and self._should_attempt(target_profile.id):
                if is_new_profile:
                    self._log(f"\n[ACTIVE] Detected: {detected_app_name} ({target_profile.application_id})")
                    self._log(f"         Applying profile: '{target_profile.name}' | LED: {target_profile.led_color or 'N/A'}")
                else:
                    self._log(f"         [DRIFT] Physical slot drifted (slot {current_slot}). Restoring slot 0...")

                success = self._apply_profile_to_device(
                    target_profile, diff_only=True, force_slot_switch=hardware_drifted
                )
                if success:
                    self._reset_apply_backoff()
                    if is_new_profile:
                        self._sent_profile_id = target_profile.id
                        sent_dpi = self.sent_dpi(target_profile.id)
                        self._log(f"         Profile applied to mouse successfully ({sent_dpi} DPI).")
                        self._current_profile_id = target_profile.id
                        self._current_profile_signature = signature
                        if self._notification_adapter and self._notification_adapter.enabled:
                            self._notification_adapter.notify_profile_switched(
                                app_name=detected_app_name,
                                profile_name=target_profile.name,
                                dpi=sent_dpi,
                                led_color=target_profile.led_color,
                            )
                        if self._on_profile_applied:
                            self._on_profile_applied(detected_app_name, target_profile)
                    else:
                        self._log("         Hardware slot successfully reset to 0.")
                else:
                    self._register_apply_failure(target_profile.id, f"profile '{target_profile.name}'")
        else:
            # Return to desktop profile if another profile was active
            if self._current_profile_id is not None:
                # Anti-flapping: When transitioning from a game to None, wait a grace window
                # to tolerate the handoff from launcher to real binary (Soulframe.x64.exe)
                if self._profile_release_grace_seconds > 0.0:
                    now = time.monotonic()
                    if self._profile_release_grace_until == 0.0:
                        self._profile_release_grace_until = now + self._profile_release_grace_seconds
                        return True
                    elif now < self._profile_release_grace_until:
                        return True

                self._profile_release_grace_until = 0.0
                if self._should_attempt("desktop"):
                    self._log("\n[DESK] Returning to desktop mode...")
                    self.restore_desktop()

        return True

    def stop(self, restore_desktop_profile: bool = True) -> None:
        """Stop the monitoring loop and optionally restore the desktop profile."""
        self._external_stop_requested = True
        self._stop_event.set()
        if restore_desktop_profile:
            with self._state_lock:
                if not self.restore_desktop(force=True):
                    self._log("       WARNING: could not restore desktop profile when stopping the engine.")
                if not self._stopped_logged:
                    self._stopped_logged = True
                    self._log("Engine stopped cleanly.")
            return
        if not self._stopped_logged:
            self._stopped_logged = True
            self._log("Engine stopped cleanly.")

    def reset_stop(self) -> None:
        """Clear the stop request of a previous run, before starting run() again.

        Call it before the thread that runs the engine starts: clearing it inside
        run() would erase a stop() made while initialize() was still running.
        """
        self._external_stop_requested = False
        self._stopped_logged = False
        self._stop_event.clear()

    def run(self) -> None:
        """
        Continuous monitoring loop.
        """
        if not self.initialize():
            return
        if self._stop_event.is_set():
            return  # stop() came while initializing and already decided whether to restore

        self._log(f"Engine started with {self._check_interval}s interval.")
        self._log("Press Ctrl+C or call stop() to stop and restore the desktop profile.\n")

        try:
            import signal
            if threading.current_thread() is threading.main_thread():
                signal.signal(signal.SIGTERM, lambda *_: self._stop_event.set())
        except (ValueError, AttributeError):
            pass

        stopped_by_keyboard = False
        try:
            while not self._stop_event.is_set():
                try:
                    with self._state_lock:
                        if self._stop_event.is_set():
                            break
                        self.step()
                except Exception as ex:
                    self._log(f"Warning in monitoring loop: {ex}")
                if self._stop_event.wait(timeout=self._check_interval):
                    break

        except KeyboardInterrupt:
            self._log("\nStopping engine via keyboard interrupt...")
            stopped_by_keyboard = True
            self.stop(restore_desktop_profile=True)
            return
        finally:
            if not stopped_by_keyboard and not self._external_stop_requested:
                self.stop(restore_desktop_profile=True)

    def restore_desktop(self, force: bool = False) -> bool:
        """Restore the desktop profile on the mouse hardware.

        Returns True only if hardware accepted the restoration. On failure, keeps
        `_current_profile_id` to retry on the next cycle instead of claiming a
        success that never happened. `force=True` bypasses the C-07 backoff
        (used on shutdown, where a final attempt is desirable).
        """
        if not self._device_id:
            return False
        if not force and not self._should_attempt("desktop"):
            return False

        desktop_prof = self._profile_manager.get_active_profile_for_application("desktop:general")
        if desktop_prof is not None:
            restored = self._apply_profile_to_device(desktop_prof, diff_only=True, force_slot_switch=True)
            label = "'desktop:general'"
        else:
            restored = self._device_adapter.switch_profile_slot(self._device_id, self._desktop_profile_slot)
            label = f"slot {self._desktop_profile_slot}"

        if not restored:
            self._register_apply_failure("desktop", f"desktop profile ({label})")
            return False

        self._reset_apply_backoff()
        self._log(f"       Desktop profile ({label}) restored.")
        self._current_profile_id = None
        self._current_profile_signature = None
        self._sent_profile_id = desktop_prof.id if desktop_prof is not None else None
        self._profile_release_grace_until = 0.0
        if self._notification_adapter and self._notification_adapter.enabled:
            self._notification_adapter.notify_desktop_restored(
                dpi=self.sent_dpi(desktop_prof.id) if desktop_prof is not None else None
            )
        if self._on_desktop_restored:
            self._on_desktop_restored()
        return True


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    repo = JsonProfileRepository()
    manager = ProfileManager(repo)
    adapter = RatbagDeviceAdapter()

    engine = AutomationEngine(
        profile_manager=manager,
        device_adapter=adapter,
        check_interval=2.0,
    )
    engine.run()


if __name__ == "__main__":
    main()
