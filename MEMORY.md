# MEMORY.md — Logitech G502 Family Profile Manager

Cross-session technical project memory (~45 lines). Consolidated state and architectural decisions.

## Current State
- **Release v1.1.1:** Modularized GUI panels (`LightingPanel` PR #52, `PerformancePanel` PR #53; `window.py` reduced from 2,191 to 1,701 lines), fixed G502 X → HERO LED recovery, invalid hex preview guard, and non-mutating visual resets for unconfigured `led_color` and `shift_dpi`. Passing suite (`OK`, 430 tests). Hardware-tested on G502 HERO only.
- **Release v1.1.0:** Completed 3-block audit & cleanup (PR #46–#49): fixed non-default profile save selection/toast, `deepcopy` apply snapshot, `SIGTERM` desktop restore, `_state_lock` concurrency, `get_applied_dpi` active-slot lookup, `import_data` rollback, `SystemdServiceAdapter` timeouts, dead code/i18n pruning, `AGENTS.md`/`ARCHITECTURE.md` sync, and removed mock-only `hasattr`/`TypeError` fallbacks from `engine.py`. Passing suite (`OK`, 407 tests).
- **Release v1.0.9** (Neon Armor theme): Set as default, New and Duplicate keep unsaved edits, and the log, notifications, tray and auto subtitle show the DPI adjusted to what the sensor accepts (`get_applied_dpi` returns what `apply_profile` last sent, without querying the mouse). Accents are named Crimson and Cyan. v1.0.8 had the fixes from #34 to #38: unsaved edits stay off disk, Save asks before overwriting a profile changed elsewhere, the mouse status is re-read in the background, and a hung ratbagd can't freeze the window. With auto-detection on, unsaved DPI edits no longer reach the mouse; Apply writes them, and Save lets the engine apply the saved profile. v1.0.7 added the one-step installer for cloned copies (`scripts/install.sh`), install/upgrade/removal notes in the Arch package and a working `g502 service-status`. ratbagd is D-Bus activated, so the docs check the mouse with `ratbagctl list` instead of asking for `systemctl enable`. v1.0.6 added the prebuilt Arch package and the G502 family metadata.
- **Persistence & Concurrency Robustness (R-02, R-04, C-08):**
  - `updated_at` survives reload: `_deserialize_profile` restores it (text values only) after setters and `assign()` call `_touch()`.
  - The engine detects profile changes by content (`_profile_signature`), not by `updated_at`: manual JSON edits apply, renames do not rewrite.
  - Automatic `.corrupt-<timestamp>` backup and overwrite lock on corrupted files (`CorruptedProfileRepositoryError`).
  - Dual locking: `threading.RLock` (internal threads) and `fcntl.flock` on `.lock` (concurrent GUI/CLI processes).
  - In-memory rollback of notification preferences if `_flush()` fails on I/O; toggle reversion and toast in GUI.
- **Hardware, Anti-Loop & EEPROM Protection (C-01, C-02, C-07):**
  - Sensors silently ignore unsupported DPI: `apply_profile` sends the nearest value from `ratbagctl <dev> dpi get-all` (stored profiles are not rewritten).
  - GUI DPI is typed or dragged; values the user changes are snapped to that list. Loading a profile never modifies it.
  - Exponential backoff (`_register_apply_failure` 2s→4s→8s…60s) on hardware failures, isolated by `target_key`.
  - `restore_desktop` verifies hardware confirmation before notifying and preserves state on failure.
  - Conservative LED zone detection (`_probe_led_count`) on the G502 X family: never writes non-existent zones and skips caching if `info` does not respond.
- **OSD Notifications & Resilient D-Bus (C-03, C-04, C-05, C-06, R-23):**
  - Gio D-Bus session retry after a real 30s cooldown (`_dbus_retry_cooldown_sec`).
  - `notify-send` fallback bounded to 1.0s with canonical boolean hint (`boolean:transient:true`).
  - Verified formal contract for D-Bus `Notify` call and persistent kill-switch in HeaderBar.
- **Mutation testing:** 2026-12-07 audit of `src/` (fixed harness, `--max-per-file 10`) killed 163/220 mutants (74.1%), 57 survivors. It sampled only the first 10 mutants of each file (220 of ~813 possible), so later code is unaudited.
- **Reactive profile resolution:** Prioritizes profiles with bindings over empty ones in canonical resolution (`_resolve_target_profile_for_app`), prevents fuzzy substring hijacking, and ranks games ahead of background utilities (`ActiveApplication.is_game`).
- **Non-Steam & Wine/Proton Game Support (Milestones 1, 2, and 3):**
  - Pure binary Valve `shortcuts.vdf` decoding in `steam_discovery.py` with path quote sanitization.
  - Dynamic process and child binary resolution (`Soulframe.x64.exe`) via `alias_map` and subtree heuristics in `application_resolver.py`.
  - Anti-flapping protection in `engine.py` with configurable grace window (3s) during launcher-to-game-binary transitions.
- **Supported variants:** *G502 Proteus Core*, *G502 Proteus Spectrum*, *G502 HERO*, *G502 LIGHTSPEED*, *G502 X*, and *G502 X PLUS / Wireless*.

## Architectural Decisions (and Why)
- **Atomic, resilient persistence:** Canonical path resolved dynamically via `get_default_profiles_file()` (`~/.config/g502-profiles.json`). Zero JSON schema changes.
- **Double concurrency lock:** In-memory `RLock` for engine/threads and file `flock` for concurrent CLI commands.
- **Direct StatusNotifierItem over D-Bus (`Gio.DBusConnection`):** Native D-Bus without `AppIndicator3` (GTK3 crashes inside GTK4).
- **Flash wear protection:** On driver error, backoff throttles continuous rewrites down to 1 attempt/min.
- **Mouse writes from the GUI:** never on the main thread (ratbagctl can hang up to 30 s). Apply and the desktop restore after turning auto-detection off take `MainWindow._mouse_write_lock`, so they never interleave; the running engine writes from its own thread without it. `AutomationEngine.run()` does not clear its stop flag: a caller that reuses an engine calls `reset_stop()` before starting its thread, or a `stop()` during `initialize()` would be lost.
- **Hybrid `key` vs `macro` syntax in `ratbag_adapter`:**
  - Modifiers (`Shift`, `Ctrl`, `Alt`, `Meta`): `action set key <KEY>` due to HID++ 2.0 (`-22 EINVAL` in macros) and hold support.
  - Alphanumerics & symbols: `action set macro <KEY>` (`↕KEY`) for Wine/Proton/UE5. Strict `ValueError` rejection for unsupported symbols.

## Next Steps & Priority Roadmap
- Official community announcement on Reddit (`r/linux`, `r/linuxgaming`, `r/LogitechG`).
- Arch Linux: a prebuilt package is attached to every release since v1.0.6. Publishing on the AUR waits until AUR account registration reopens; the AUR repo needs `PKGBUILD`, `.SRCINFO` and `g502-profile-manager.install`. Flathub is not a target.
- Release flow: bump version, tag, then update `packaging/aur` (`PKGBUILD`, `.SRCINFO`) with the tag tarball sha256. Then build the package from a copy of `PKGBUILD` and `g502-profile-manager.install` outside the repo, run `namcap`, test install and removal in a clean Arch container, and attach the `.pkg.tar.zst` and its sha256 to the GitHub release.
- Request real `g502 status` diagnostics from G502 LIGHTSPEED and G502 X users in release notes.
