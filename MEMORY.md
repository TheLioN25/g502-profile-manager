# MEMORY.md — Logitech G502 Family Profile Manager

Cross-session technical project memory (~45 lines). Consolidated state and architectural decisions.

## Current State
- **Official v1.0.0 Release: Stark Tech theme (sapphire chassis, laser dividers, persistent dual Crimson/Cyan accent), Plus Jakarta Sans typography, resizable sidebar pane, official crimson armor icon, 100% mutation-hardened across 28/28 modules, and 100% passing suite (`OK`, 287 tests).**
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
- **Automated unit test suite** passing 100% (`OK`, 287 tests) locally with 100% mutants killed in Layer 2 (Harness). All 28 modules hardened.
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
- **Hybrid `key` vs `macro` syntax in `ratbag_adapter`:**
  - Modifiers (`Shift`, `Ctrl`, `Alt`, `Meta`): `action set key <KEY>` due to HID++ 2.0 (`-22 EINVAL` in macros) and hold support.
  - Alphanumerics & symbols: `action set macro <KEY>` (`↕KEY`) for Wine/Proton/UE5. Strict `ValueError` rejection for unsupported symbols.

## Next Steps & Priority Roadmap
- Official community announcement of v1.0.0 on Reddit (`r/linux`, `r/linuxgaming`, `r/LogitechG`).
- Official packaging for Arch Linux (AUR) and Flatpak (`io.github.thelion.G502ProfileManager`).
- Request real `g502 status` diagnostics from G502 LIGHTSPEED and G502 X users in release notes.
