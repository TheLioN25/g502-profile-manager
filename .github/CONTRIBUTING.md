# Contributing to G502 Profile Manager

Thank you for your interest in contributing to **G502 Profile Manager**!

## Development Environment

- **OS:** Linux (X11 or Wayland)
- **Python:** 3.10+
- **Dependencies:** `PyGObject` (`python-gobject`), `PyCairo` (`python-cairo`), `GTK4`, `Libadwaita`, and `libratbag` (`ratbagd` / `ratbagctl`)

Clone the repository and run the unit test suite (all hardware/system dependencies are mocked in tests):

```bash
git clone https://github.com/TheLioN25/g502-profile-manager.git
cd g502-profile-manager
python3 -m unittest discover -s tests -v
```

## Architecture Overview

The project follows Clean Architecture with strict decoupling between layers:

- `src/domain/`: Pure entities and value objects (`Profile`, `Button`, `Action`, `DpiConfiguration`, `DeviceVariant`). No I/O or subprocess calls.
- `src/storage/`: Fault-tolerant atomic JSON persistence (`JsonProfileRepository`).
- `src/adapters/`: Hardware communication (`RatbagDeviceAdapter`), OSD notifications, and game/app auto-discovery (Steam VDF, Epic Games, XDG Desktop, `/proc`).
- `src/services/`: Application use cases (`ProfileManager`, `ActionCatalogService`).
- `src/gui/`: Native GTK4 / Libadwaita UI, Cairo vector diagram (`mouse_diagram.py`), and D-Bus `StatusNotifierItem` tray (`tray.py`).
- `src/engine.py`: Background monitoring thread for reactive profile switching.

## Coding Standards & Rules

1. **Strict 1:1 Hardware Mapping (Anti-Cheat Compliance):**
   Never implement timers, auto-clickers, or automated key-press loops. All bindings must map 1:1 to `libratbag` hardware actions/macros to remain safe under anti-cheat systems (EAC, BattlEye).
2. **Language & Typing:**
   - Use `from __future__ import annotations` and explicit type hints.
   - Keep code, identifiers, comments, docstrings, and tests in English.
3. **Internationalization (`i18n`):**
   - English is the source language for `_("...")` calls.
   - If you add or modify any `_("...")` string in `src/`, add its Spanish translation to `TRANSLATIONS_ES` in `src/i18n.py`. The AST test `test_all_source_i18n_keys_exist_in_translations_es` enforces this automatically.
4. **GTK4 Threading & System Tray:**
   - Dispatch UI updates from background threads exclusively via `GLib.idle_add(...)`.
   - Use native D-Bus (`Gio.DBusConnection`) for the tray; never import `AppIndicator3` (GTK3).
5. **Commits:**
   - Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`).

## Submitting a Pull Request

1. Fork the repository and create a feature/fix branch from `master`.
2. Make focused, minimal changes and add unit tests for new behavior.
3. Ensure `python3 -m unittest discover -s tests -v` finishes with `OK` and exit code `0`.
4. Open a Pull Request describing the motivation, changes, and verification results.
