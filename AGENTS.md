# AGENTS.md — Logitech G502 Family Profile Manager

Advanced hardware profile manager and reactive automation engine for the Logitech G502 mouse family on Linux, built with Clean Architecture and a native GTK4 / Libadwaita GUI.

## Stack & Structure
- **Language & Environment:** Python 3.10+ on Linux (X11 and Wayland).
- **UI & Graphics:** GTK4, Libadwaita, PyGObject, and Cairo Canvas (interactive vector diagram).
- **System & Hardware:** `libratbag` (`ratbagctl`), D-Bus (`Gio.DBusConnection` for StatusNotifierItem), and `systemd` user daemon.
- **Key Structure:**
  - `src/domain/`: Pure decoupled Entities and Value Objects (`Profile`, `Button`, `Action`, `DpiConfiguration`).
  - `src/storage/`: Fault-tolerant atomic JSON persistence (`JsonProfileRepository`).
  - `src/adapters/`: Hardware communication (`RatbagDeviceAdapter`) and auto-discovery (Steam VDF, Epic, XDG Desktop).
  - `src/gui/`: Libadwaita window, Cairo diagram (`mouse_diagram.py`), and D-Bus tray (`tray.py`).
  - `src/engine.py`: Background monitoring thread for reactive profile switching.
  - `tests/`: Unit test suite with pure mocks.

## Commands
- **Run unit tests:** `python3 -m unittest discover -s tests -v`
- **Launch GUI:** `python3 src/cli.py gui`
- **Start CLI automation engine:** `python3 src/cli.py run` (alias: `engine`)
- **Check profile and mouse status:** `python3 src/cli.py status`
- **Inspect systemd service logs:** `journalctl --user -u g502-profile-manager.service -f`

## Conventions
- **Strict typing:** Always use `from __future__ import annotations` and type hints.
- **Decoupling:** The GUI and domain layers NEVER execute system commands directly; everything goes through injectable adapters.
- **Language:** Code, identifiers, comments, docstrings, and tests in English. Keep Spanish strictly for `i18n` user translations and `README.es.md`.

## Domain Rules / Known Pitfalls
1. **Key Mapping & Game Compatibility in `libratbag`:**
   - Modifier keys (`Shift`, `Ctrl`, `Alt`, `Meta`): Must use `button X action set key <KEY>`. HID++ 2.0 rejects modifiers inside macros with `-22 (EINVAL)`, and `key` enables holding (*hold*) for sprinting, dodging, or channeling skills.
   - Alphanumeric keys & symbols (`1`, `2`, `q`, `e`, `.`, etc.): Use `button X action set macro <KEY>`. This generates the full `↕KEY` sequence recognized by game engines (Unreal Engine in AION 2, Wine/Proton) and clears sticky residual modifiers in `libratbag 0.18`.
   - Complex macros (`binding_type == "macro"`): Use `button X action set macro <MACRO_VAL>`.
   - Symbols & punctuation (`.`, `,`, `-`, etc.): Always map to their `input-event-codes` identifier (`KEY_DOT`, `KEY_COMMA`, etc.) before calling `ratbagctl`.
2. **Concurrency & Threads in GTK4:**
   - The GTK4 event loop runs on the main thread. `AutomationEngine` runs on a secondary `threading.Thread`.
   - Any UI update triggered from the engine MUST be dispatched exclusively via `GLib.idle_add(...)`.
3. **Physical Memory Isolation (G-HUB Model):**
   - Any physical button not assigned in a profile must be explicitly restored to its factory default (`button 1..5`, `resolution-alternate`, etc.) to prevent key leakage between games.
4. **Anti-Cheat Compliance:**
   - Strict 1:1 hardware mapping. Never implement timers or automated key-press loops that could trigger anti-cheat bans (EAC, BattlEye).
5. **System Tray:**
   - Use native D-Bus (`org.kde.StatusNotifierItem`). NEVER import `AppIndicator3` (GTK3), as it collides with GTK4's memory context.

## Workflow
- **Think before coding:** State assumptions and expose trade-offs before modifying code.
- **Surgical changes:** Touch only the lines required for the requested goal. Do not refactor working adjacent code.
- **Simplicity:** Choose the cleanest, most direct solution without speculative over-engineering.
- **Continuous documentation maintenance:** When completing significant changes or resolving non-obvious technical bugs, update `MEMORY.md` (or `AGENTS.md` if rules changed), keeping it concise (~50 lines max) and free of redundancies.

## Boundaries
- 🟢 **Always:** Run the full test suite (`python3 -m unittest discover -s tests`, must finish with `OK` and exit code 0) before marking a task complete.
- ⚠️ **Ask first:** Modifying the JSON storage schema, changing Tray D-Bus definitions, or altering the auto-detection switch behavior.
- 🚫 **Never:** Write directly to `~/.config/g502-profiles.json` without using the atomic persistence layer; add heavy non-standard dependencies without authorization.

## Verification
- All changes must be validated by running the full test suite:
  `python3 -m unittest discover -s tests -v` (must conclude with `OK`, exit code 0, and 0 errors).
