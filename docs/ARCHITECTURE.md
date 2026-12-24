# Software Architecture and Design Decisions (ADR)
## Logitech G502 Family Profile Manager for Linux

> **Document Status:** Approved / Active  
> **Target Audience:** Senior / Staff Software Engineers, Linux Systems Developers, Infrastructure Designers  
> **Specification Version:** 1.2.0  
> **Repository:** [TheLioN25/g502-profile-manager](https://github.com/TheLioN25/g502-profile-manager)

---

## 1. Executive Summary & Problem Context

The **Logitech G502** gaming mouse family (Proteus Core, Proteus Spectrum, HERO, LIGHTSPEED, G502 X, and G502 X PLUS) is among the most popular high-end peripherals on the market, featuring optical sensors up to 25,600 DPI, 11 programmable physical buttons, internal non-volatile memory (EEPROM), and model-specific lighting zones.

On proprietary operating systems (Windows/macOS), managing this device relies on *Logitech G HUB*, a closed-source, heavy Electron-based suite with high RAM usage and active telemetry. On GNU/Linux, Logitech provides no official support. The open-source community offers [`libratbag`](https://github.com/libratbag/libratbag) and the [`ratbagd`](https://github.com/libratbag/libratbag) daemon, which interact directly with Logitech HID devices through the Linux kernel.

However, existing frontends (such as `piper`) have critical limitations for demanding users:
1. **Lack of automatic reactivity:** They do not automatically switch profiles when the active window or game changes.
2. **EEPROM memory contamination:** Writing profiles directly to hardware without sanitizing residual bindings causes unassigned buttons to erratically inherit actions from previous or factory profiles.
3. **Lack of native desktop integration:** They do not conform to modern Linux visual standards (GNOME Libadwaita / KDE Plasma Breeze) or provide background user services (`systemd --user`) with system tray indicators (*StatusNotifierItem*).

**G502 Profile Manager** solves these issues by building a decoupled, modular, and highly efficient system designed under **Clean Architecture** and **Domain-Driven Design (DDD)** principles, delivering real-time reactive automation, a native GTK4/Libadwaita GUI, and strict anti-cheat compliance.

---

## 2. C4 Architecture Diagrams

To provide a complete technical view across multiple levels of abstraction, the C4 model (*Context, Containers, Components*) is used.

### 2.1 C4 Level 1: System Context Diagram

Illustrates the relationship between the user, the G502 Profile Manager system, and its surrounding environment (display server, kernel subsystem, games, and system daemons).

```mermaid
C4Context
    title C4 Level 1: System Context - G502 Profile Manager

    Person(user, "User / Gamer", "Linux user playing Steam/Epic titles or using desktop applications.")
    
    System(g502_system, "G502 Profile Manager", "Manages profiles, button mappings, DPI, and lighting, and automatically switches based on the active process.")

    System_Ext(hardware, "Logitech G502 Family", "Physical USB/wireless mice with up to 25,600 DPI sensors and internal EEPROM memory.")
    System_Ext(ratbagd, "ratbagd (libratbag)", "Linux system daemon exposing D-Bus/CLI interfaces for HID devices.")
    System_Ext(desktop_env, "Desktop Environment", "KDE Plasma / GNOME / XFCE with tray support (StatusNotifierItem) and X11/Wayland.")
    System_Ext(steam_apps, "Steam / Proton / Wine", "Running games and applications (e.g., Warframe, Guild Wars 2).")

    Rel(user, g502_system, "Configures buttons, DPI, and profiles via GUI or CLI")
    Rel(user, hardware, "Operates physically")
    Rel(g502_system, ratbagd, "Invokes hardware commands and applies sanitized profiles")
    Rel(ratbagd, hardware, "Sends USB HID reports to EEPROM")
    Rel(g502_system, steam_apps, "Monitors active processes and inspects VDF/ACF manifests")
    Rel(g502_system, desktop_env, "Registers tray icon (D-Bus SNI) and notifies state changes")
```

---

### 2.2 C4 Level 2: Container Diagram

Details the independent executable units comprising the solution and their inter-process communication (IPC) mechanisms.

```mermaid
C4Container
    title C4 Level 2: Containers of G502 Profile Manager

    Person(user, "User", "Visual or terminal interaction")

    Container(gui_app, "GUI Application (g502-gui)", "Python 3, GTK4, Libadwaita, Cairo", "Modern graphical interface for visual profile management and interactive mouse canvas.")
    Container(tray_app, "Tray Indicator (TrayIndicator)", "Python 3, Gio.DBusConnection", "StatusNotifierItem service on the KDE/GNOME D-Bus session bus.")
    Container(cli_app, "Command Line (g502)", "Python 3 CLI", "Terminal tool for scripting, backups, and headless administration.")
    Container(engine_daemon, "Automation Engine (engine.py)", "Python 3, Threading", "Monitoring thread or background daemon polling system processes.")
    Container(systemd_svc, "User Service (systemd --user)", "systemd unit", "Lifecycle supervision of the engine on session startup.")
    
    ContainerDb(json_store, "Profile Store", "Atomic JSON (~/.config/g502-profiles.json)", "Profile persistence with two-phase atomic writes (tempfile + replace).")
    
    System_Ext(ratbagctl, "ratbagctl CLI / ratbagd", "System subprocess", "Low-level libratbag controller.")

    Rel(user, gui_app, "Manages visually")
    Rel(user, cli_app, "Executes commands")
    Rel(gui_app, tray_app, "Registers and syncs taskbar status")
    Rel(gui_app, engine_daemon, "Starts/stops reactive monitoring on worker thread")
    Rel(systemd_svc, engine_daemon, "Supervises startup and process restarts")
    
    Rel(gui_app, json_store, "Reads and writes profiles")
    Rel(cli_app, json_store, "Reads, exports, and imports profiles")
    Rel(engine_daemon, json_store, "Loads active profiles by process")
    
    Rel(gui_app, ratbagctl, "Applies configuration to hardware")
    Rel(engine_daemon, ratbagctl, "Applies profiles during reactive switching")
```

---

### 2.3 C4 Level 3: Component Diagram

Breaks down the internal code architecture (`src/`) showing adherence to **Clean Architecture** principles.

```mermaid
C4Component
    title C4 Level 3: Internal Components of G502 Profile Manager

    Container_Boundary(domain_b, "Domain Layer (Pure Python)")
        Component(profile_ent, "Profile (Aggregate)", "Profile entity encapsulating buttons, DPI, and business rules.")
        Component(button_vo, "Button & Action / Assignment (Value Objects)", "Frozen dataclass controls and bindings; the 11 G502 IDs are mapped in ratbag_adapter.py.")
        Component(dpi_vo, "DpiConfiguration (Value Object)", "Range validation (100–25,600 DPI) and sensitivity steps.")
        Component(app_ent, "Application (Entity)", "Unified identifier (steam:<id>, epic:<id>, desktop:<id>).")
    End

    Container_Boundary(services_b, "Application Layer (Use Cases)")
        Component(prof_mgr, "ProfileManager", "Orchestrates creation, duplication, switching, persistence, and import/export.")
        Component(action_cat, "ActionCatalogService", "Loads modular presets (JSON) and actions by game category.")
    End

    Container_Boundary(adapters_b, "Adapters & Infrastructure Layer")
        Component(repo_adapter, "JsonProfileRepository", "Implements ProfileRepository with atomic persistence and mtime sync.")
        Component(hw_adapter, "RatbagDeviceAdapter", "Wraps ratbagctl calls and guarantees EEPROM isolation.")
        Component(disc_adapter, "ApplicationDiscoveryAdapter", "Discovers installed games in Steam (VDF/ACF), Epic (Heroic/Lutris), and XDG .desktop.")
        Component(proc_adapter, "process_discovery", "Inspects system processes for reactive switching.")
        Component(tray_adapter, "TrayIndicator", "Exposes pure StatusNotifierItem interface via Gio.DBusConnection.")
    End

    Container_Boundary(ui_b, "Presentation Layer")
        Component(win_ctrl, "MainWindow (GTK4 / Libadwaita)", "Main window controller and event handling.")
        Component(canvas_view, "G502MouseDiagram (Cairo)", "Vector rendering of the mouse chassis and button markers.")
    End

    Rel(win_ctrl, prof_mgr, "Invokes profile operations")
    Rel(win_ctrl, canvas_view, "Updates visualization")
    Rel(win_ctrl, tray_adapter, "Syncs tooltip state and raises window")
    Rel(prof_mgr, repo_adapter, "Persists changes")
    Rel(win_ctrl, hw_adapter, "Applies profile configuration to hardware")
    Rel(prof_mgr, profile_ent, "Manipulates aggregates")
    Rel(repo_adapter, profile_ent, "Reconstitutes entities")
    Rel(hw_adapter, button_vo, "Reads bindings")
    Rel(hw_adapter, dpi_vo, "Reads sensitivities")
```

---

## 3. Clean Architecture & Domain-Driven Design (DDD) Principles

The solution strictly enforces the Clean Architecture dependency rule: **source code dependencies point exclusively inward, toward high-level policies (Domain)**.

```text
               +-------------------------------------------+
               |         Frameworks & Drivers              |
               |  (GTK4, Cairo, D-Bus, systemd, ratbagctl) |
               |   +-----------------------------------+   |
               |   |       Interface Adapters          |   |
               |   | (Repositories, CLI, Discovery)    |   |
               |   |   +---------------------------+   |   |
               |   |   |      Application          |   |   |
               |   |   |   (ProfileManager,        |   |   |
               |   |   |    ActionCatalogService)  |   |   |
               |   |   |   +-------------------+   |   |   |
               |   |   |   |   Domain Model    |   |   |   |
               |   |   |   | (Profile, Button, |   |   |   |
               |   |   |   | DpiConfiguration, |   |   |   |
               |   |   |   | Action)           |   |   |   |
               +---+---+---+-------------------+---+---+---+
```

### 3.1 Domain Layer (`src/domain/`)
- **Absolute independence:** Zero imports of external libraries or OS dependencies. Never imports `Gtk`, `subprocess`, `os`, or `json`.
- **Protected business invariants:**
  - `DpiConfiguration`: Guarantees integer DPI values stay within `[100, 25600]` (sensor-supported steps are snapped later by `nearest_supported_dpi`).
  - `Button`: Frozen dataclass identifying a physical control (non-empty `button_id` and `name`); the 11 G502 IDs (`LEFT`, `RIGHT`, `MIDDLE`, `WHEEL_LEFT`, `WHEEL_RIGHT`, `G4`, `G5`, `SNIPER`, `G8`, `G7`, `G9`) are mapped in `ratbag_adapter.py`.
  - `Profile`: Aggregate root ensuring consistency across name, associated application, button bindings, and DPI.

### 3.2 Application Layer (`src/services/`)
- Contains system use cases (`ProfileManager`, `ActionCatalogService`).
- Consumes the `ProfileRepository` contract (`typing.Protocol` defined in `src/storage/profile_repository.py`), decoupled from concrete JSON storage.
- Handles profile lifecycle and preset orchestration; `MainWindow` (`src/gui/window.py`) and `AutomationEngine` (`src/engine.py`) coordinate `ProfileManager` with `RatbagDeviceAdapter` to apply configurations to hardware.

### 3.3 Adapters & Infrastructure Layer (`src/adapters/`, `src/storage/`, `src/gui/`)
- Translates data between the format convenient for the domain and the format convenient for external agents (JSON files, terminal subprocesses, D-Bus calls, or GTK4 widgets).

---

## 4. Implemented Design Patterns

### 4.1 Repository Pattern with Atomic Writes
- **Location:** `src/storage/profile_repository.py` (`JsonProfileRepository`)
- **Problem:** On desktop systems, power loss or abrupt session crashes can corrupt JSON files if written directly with `open(path, "w")`. Additionally, CLI and GUI instances may run concurrently.
- **Solution:**
  1. **Two-phase atomic write:** Serialized state is first written to a temporary file on the same filesystem (`tempfile.NamedTemporaryFile`), followed by an atomic POSIX `os.replace`.
  2. **Concurrency detection via `mtime`:** The repository keeps the on-disk modification timestamp (`os.path.getmtime`) in memory. If another instance modified the file, it reloads dynamically before writing to avoid data loss.

### 4.2 Adapter Pattern with EEPROM Isolation
- **Location:** `src/adapters/ratbag_adapter.py` (`RatbagDeviceAdapter`)
- **Problem:** Physical mouse memory retains previously written button bindings. If a game profile does not explicitly assign `SNIPER` (DPI Shift button), it retains the previous game's action instead of reverting to default behavior.
- **Solution:** `RatbagDeviceAdapter` implements a strict factory mapping (`G502_DEFAULT_BUTTON_FALLBACKS`). Every button not explicitly mapped by the user is reprogrammed to its factory default before completing the write, faithfully reproducing Logitech G HUB's profile isolation.

### 4.3 Observer Pattern & Worker Thread (`Worker Thread + Main Loop Marshalling`)
- **Location:** `src/engine.py`, `src/gui/window.py`
- **Problem:** Linux process polling (`ps`, `/proc`) and `ratbagctl` hardware calls take 50 ms to 400 ms. Running them on GTK's main thread would freeze the UI, causing frame drops and visual stalls.
- **Solution:**
  - The automation engine runs on a `threading.Thread(daemon=True)`.
  - When a game switch is detected, UI updates are dispatched to the GTK main thread exclusively via `GLib.idle_add(callback, *args)`, guaranteeing thread safety per GTK4 specifications.

### 4.4 Native *StatusNotifierItem* over D-Bus (System Tray)
- **Location:** `src/gui/tray.py` (`TrayIndicator`)
- **Problem:** The legacy `AppIndicator3` library is tied to GTK 3.0. In Python, importing `AppIndicator3` in a GTK 4.0 application triggers a fatal GObject namespace collision (`Namespace Gtk 3.0 cannot be loaded when 4.0 is active`).
- **Solution:** Implemented a pure `Gio.DBusConnection`-based class that registers a D-Bus object with the standard `org.kde.StatusNotifierItem` XML introspection contract. This removes obsolete C dependencies and works natively on KDE Plasma and GNOME (via standard tray extensions).

---

## 5. Architecture Decision Records (ADR)

---

### ADR-001: Atomic JSON File Persistence vs Relational Database (SQLite)

* **Status:** Accepted
* **Context:**  
  The system needs to store the profile list, button mappings, DPI configurations, and LED colors. Profiles must persist across system reboots and user sessions.
* **Alternatives Evaluated:**
  1. *SQLite:* Powerful, transactional, standard for structured data.
  2. *Atomic JSON File:* Plain format at `~/.config/g502-profiles.json`.
* **Decision:**  
  Selected **atomic JSON** with safe file replacement (`tempfile.NamedTemporaryFile` + `os.replace`).
* **Rationale:**  
  - Data volume is small (typically 1 to 50 profiles, < 100 KB).
  - Linux users expect to inspect, manually edit, or version-control (`git`) their configurations in human-readable plain text.
  - Eliminates database engine dependencies and SQL schema migration complexity.
* **Consequences:**  
  - *Positive:* Maximum readability, trivial backups, instant in-memory performance.
  - *Negative:* Not suited for millions of records (irrelevant for this use case).

---

### ADR-002: GUI Concurrency via Worker Thread + `GLib.idle_add` vs AsyncIO

* **Status:** Accepted
* **Context:**  
  The GUI must maintain smooth frame rates (60+ FPS) while the auto-detection engine periodically inspects system processes and writes hardware configurations via `ratbagctl` (blocking I/O calls).
* **Alternatives Evaluated:**
  1. *Python `asyncio`:* Requires integrating the asyncio event loop with GLib (`gasyncio` or selector polling), which is fragile across PyGObject versions.
  2. *Worker Thread (`threading.Thread`) + `GLib.idle_add`:* Standard GNOME/GTK multithreading model.
* **Decision:**  
  Implemented **`threading.Thread(daemon=True)`** dispatching UI events through **`GLib.idle_add`**.
* **Rationale:**  
  - `ratbagctl` hardware operations are synchronous OS subprocesses (`subprocess.run`). `libratbag` offers no native async APIs.
  - `GLib.idle_add` is the idiomatic, robust way to communicate from worker threads to GTK4's rendering thread, guaranteeing zero UI freezes.
* **Consequences:**  
  - *Positive:* Simple, robust architecture without external libraries or event-loop hacks.
  - *Negative:* Requires strict discipline never to touch GTK widgets from the worker thread.

---

### ADR-003: Background Daemon via `systemd --user`

* **Status:** Accepted
* **Context:**  
  Users want automatic profile switching when launching games without keeping the GUI window open or manually starting a terminal process.
* **Alternatives Evaluated:**
  1. *System-wide service (`systemd /etc/systemd/system/`):* Requires root privileges (`sudo`), lacks user context and X11/Wayland session D-Bus access.
  2. *XDG Autostart (`~/.config/autostart/*.desktop`):* Only launches on login; provides no failure supervision, automatic restarts, or centralized logging.
  3. *systemd user unit (`systemd --user`):* Native service supervised by the user service manager (`~/.config/systemd/user/`).
* **Decision:**  
  Selected **`systemd --user`** with unit `g502-profile-manager.service`.
* **Rationale:**  
  - Zero superuser (`sudo`) privileges required for daily installation or execution.
  - Automatic restart on failure (`Restart=on-failure`, `RestartSec=5s`).
  - Native integration with `journalctl --user` for log inspection.
  - GUI and CLI can query and toggle service state via standard `systemctl --user` commands.
* **Consequences:**  
  - *Positive:* Production-grade reliability on any systemd-based Linux distro.
  - *Negative:* Assumes a systemd distro (standard on Fedora, Arch, Ubuntu, Debian, Pop!_OS, etc.).

---

### ADR-004: System Tray Integration via Native D-Bus SNI vs `AppIndicator3`

* **Status:** Accepted
* **Context:**  
  A system tray indicator (KDE Plasma and GNOME) was needed to display the active profile and current DPI, raise the main window, or toggle auto-detection.
* **Alternatives Evaluated:**
  1. *`libappindicator3` / `AppIndicator3`:* Traditional Linux tray library.
  2. *Direct D-Bus implementation over `org.kde.StatusNotifierItem` using `Gio.DBusConnection`:* Direct connection to the GLib session bus.
* **Decision:**  
  Selected **direct implementation over StatusNotifierItem via `Gio.DBusConnection`**.
* **Rationale:**  
  - `AppIndicator3` strictly depends on GTK 3.0. Importing `gi.repository.AppIndicator3` in modern GTK 4.0 apps throws a fatal runtime namespace conflict.
  - The *StatusNotifierItem* protocol (created by KDE and widely adopted on Linux) is an open D-Bus specification.
  - `Gio` is already part of the GTK4 runtime, adding zero external system dependencies.
* **Consequences:**  
  - *Positive:* Zero library conflicts, instant startup, native compatibility with KDE Plasma and GNOME (with standard AppIndicator extension). Graceful, silent degradation in headless environments.
  - *Negative:* Requires maintaining D-Bus XML introspection definitions for the SNI protocol.

---

### ADR-005: Strict 1:1 Mapping Policy & Anti-Cheat Compliance (Rejection of Automated Macros)

* **Status:** Accepted
* **Context:**  
  Many third-party peripheral suites allow timed delay macros, multi-key loops, or automated complex sequences.  
  However, modern competitive multiplayer anti-cheat systems (**Easy Anti-Cheat**, **BattlEye**, **Ricochet**, **Valve Anti-Cheat**, and terms of service for games like *Warframe* and *Guild Wars 2*) monitor peripheral inputs. Artificial timing patterns or automated firing ("1 physical press = multiple automated actions") risk **permanent account bans**.
* **Decision:**  
  Established an unbreakable architectural rule: **G502 Profile Manager strictly and exclusively implements 1:1 Hardware Mapping ("1 physical press = 1 hardware action or simultaneous key combination")**. Timed or automated background macro loops are formally prohibited.
* **Rationale:**  
  - **Absolute protection of user accounts:** The software acts as a legitimate hardware configuration orchestrator, not a synthetic input injector or bot.
  - Mapped actions are written directly to mouse memory registers (`libratbag`), so the Linux kernel and games receive them as legitimate hardware events emitted by the mouse microcontroller.
* **Consequences:**  
  - *Positive:* Complete peace of mind and safety in any online competitive title; conceptual simplicity in the action domain model.
  - *Negative:* Users seeking automation scripts ("autofire", "bhop scripts") must rely on external accessibility tools at their own risk.

---

### ADR-006: Configuration Philosophy Focused on Intentional User Creation

* **Status:** Accepted
* **Context:**  
  When designing game profile management, we considered adding bulk community profile import/export features inside the GUI or auto-sharing public profile repositories.
* **Decision:**  
  Decided that the **GUI focuses purely on intentional creation, exploration, and customization by the user themselves**. Export and import capabilities were encapsulated exclusively in the CLI (`g502 export` and `g502 import`) for personal backups and portability across a user's own machines.
* **Rationale:**  
  - Every player has distinct muscle memory, in-game keybindings, and DPI sensitivities (e.g., *palm*, *claw*, or *fingertip* grip). A profile imported from another user rarely matches local in-game keybindings.
  - Encourages a clean, uncluttered GUI experience.
  - Keeps technical portability accessible to advanced users via CLI.
* **Consequences:**  
  - *Positive:* Intuitive, clean, user-centric GUI; reduced support surface from misconfigured external profiles.
  - *Negative:* Sharing profiles with friends requires sending the JSON file and running `g502 import <file.json>`.

---

### ADR-007: Logitech G502 Family Multi-Variant Support & Two-Step Dynamic Detection

* **Status:** Accepted
* **Context:**  
  The Logitech G502 mouse family spans 6 main commercial variants (*Proteus Core*, *Proteus Spectrum*, *HERO*, *LIGHTSPEED*, *G502 X*, and *G502 X PLUS / Wireless*). While all share the same 11-button physical topology and operate over HID++ 2.0 (`Driver=hidpp20` in `libratbag`), they have critical hardware differences: 12,000 vs 25,600 DPI sensors, disparate lighting systems (monochrome blue, 2-zone RGB, no RGB, or 8-zone Lightform), and wireless battery power.
* **Decision:**  
  1. **Immutable Domain Catalog:** Introduced pure `DeviceCapabilities` and `DeviceVariant` entities covering the 6 canonical variants with transparent fallback to `G502 HERO`. Saved profiles remain 100% universal and hardware-agnostic without altering the pre-existing JSON schema.
  2. **Two-Step Detection Heuristic:** In `RatbagDeviceAdapter`, the name returned by `ratbagctl list` is inspected first. If generic or ambiguous (e.g., `Logitech Gaming Mouse G502`), `ratbagctl <dev> info` (LED count and sensor) is queried to disambiguate Proteus Core vs. Spectrum.
  3. **Dynamic Hardware Clamping:** Automatic sensitivity clamping (`min(dpi, variant.capabilities.max_dpi)`) is applied when building mouse commands, preventing out-of-range rejections.
  4. **Deferred Battery Cache:** For wireless devices, battery level is cached for a 30-second window, avoiding CLI subprocess saturation or waking suspended hardware on every cycle.
  5. **Conditional Community Feedback Banner:** Implemented a native `Adw.Banner` in the GUI that stays completely hidden when a G502 HERO (physically tested primary hardware) is connected, and appears exclusively for other models with a modal dialog linking to Reddit and GitHub Issues.
* **Consequences:**  
  - *Positive:* Universal extension across the entire G502 lineup without breaking pre-existing tests; full protection against `libratbag` rejections; accessible community feedback for Linux users.
  - *Negative:* Requires maintaining the capability matrix if Logitech releases new hardware revisions.

---

### ADR-008: Bilingual Internationalization (Spanish/English) with Decoupled Persistence

* **Status:** Accepted
* **Context:**  
  To maximize reach within the international Linux community and forums like Reddit (`r/G502MasterRace`), English support was essential while preserving native Spanish. A mechanism was needed to allow live language switching from GUI or CLI while persisting the preference without modifying `~/.config/g502-profiles.json`.
* **Decision:**  
  1. **Central `src/i18n.py` Module:** Compatible with standard GNU gettext `_("text")` convention, backed by a bilingual catalog and atomic persistence in `~/.config/g502-preferences.json`.
  2. **GUI Switcher:** Added a menu button in `HeaderBar` with `preferences-desktop-locale-symbolic` to hot-swap between Español (🇪🇸) and English (🇺🇸) without restarting.
  3. **Full Coverage:** Internationalization spans the main window, modal dialogs, feedback banner, Cairo vector diagrams, D-Bus tray indicator (StatusNotifierItem), and CLI commands (`src/cli.py`), with `--lang` to force session language.
* **Consequences:**  
  - *Positive:* Immediate international accessibility for English-speaking users; full decoupling between hardware/profile data and user preferences; zero extra runtime binary dependencies.
  - *Negative:* Requires keeping the `TRANSLATIONS_ES` catalog synchronized when adding new UI strings.

---

## 6. Quality, Testing & CI/CD Strategy

Project reliability is validated through a comprehensive unit test suite covering critical paths and edge cases without requiring physical hardware attached:

```text
       +---------------------------------------------+
       |     Continuous Integration (GitHub Actions) |
       |    CI Environment: ubuntu-latest (Py >=3.10)|
       |    Headless Display: Xvfb (Virtual Framebuf)|
       +---------------------------------------------+
                             |
       +---------------------------------------------+
       |                Unit Tests                   |
       |  - Pure domain (invariants, validations)    |
       |  - Atomic repository & persistence          |
       |  - Hardware isolation (ratbag mocks)        |
       |  - Discovery (Steam VDF, Epic, XDG)         |
       |  - GUI controllers & Cairo canvas           |
       |  - D-Bus tray indicator (SNI)               |
       +---------------------------------------------+
```

1. **Full Hardware Isolation:**
   - All `ratbagctl` calls are mocked at the subprocess or protocol level, verifying that generated hardware commands match specifications without touching the development mouse.
2. **Virtual Display Testing (Headless Testing):**
   - GTK4 and Libadwaita tests run in CI without a physical display server via `xvfb-run` (*X Virtual Framebuffer*), ensuring widgets, dialogs, and Cairo Canvas rendering run cleanly without errors.
3. **Continuous Integration Pipeline (CI):**
   - Configured in `.github/workflows/ci.yml`, running the full suite on every *push* and *pull request*, verifying unit tests, wheel resource integrity, and package builds on `ubuntu-latest` (Python >=3.10).
