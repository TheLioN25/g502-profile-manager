# Logitech G502 Family Profile Manager (Linux)

<p align="center">
  <a href="README.md"><b>🇺🇸 English</b></a> | <a href="README.es.md">🇪🇸 Español</a>
</p>

[![CI Pipeline](https://github.com/TheLioN25/g502-profile-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/TheLioN25/g502-profile-manager/actions/workflows/ci.yml)
[![Unit Tests](https://img.shields.io/badge/tests-429%20passed-brightgreen.svg)](tests/)
[![Python](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](pyproject.toml)

> **Looking for Logitech G HUB on Linux?** Logitech doesn't make G HUB for Linux. This is an unofficial, open-source alternative for the G502 family. Only the G502 HERO has been tested on real hardware; support for the other models relies on `libratbag`'s device specifications.

A profile manager for Logitech G502 mice on Linux that switches the mouse configuration on its own when you open a game.

You set up buttons, macros, DPI levels and LIGHTSYNC RGB lighting in a graphical editor, and the app writes them to the mouse through [`ratbagctl`](https://github.com/libratbag/libratbag) (`libratbag`). When a game or application starts, the app applies the profile you made for it.

<p align="center">
  <img src="docs/images/01_main_window.png?v=1.0.0" alt="Logitech G502 Family Profile Manager - GTK4 Neon Armor Interface" width="850" />
</p>

## How do I install Logitech's software on Linux?

The official software doesn't run on Linux. To set up this alternative instead:

1. Install the [dependencies](#system-requirements) (the Arch package installs them for you), then check that `ratbagctl list` shows your mouse.
2. [Install the application](#installation).

*This project is not affiliated with or endorsed by Logitech. Logitech and G HUB are trademarks of Logitech.*

## Screenshots

| Several profiles per game | Profile options and default profile |
| :---: | :---: |
| <img src="docs/images/02_multi_profiles.png?v=1.0.0" alt="Multi-Profile Support" width="400" /> | <img src="docs/images/03_profile_options.png?v=1.0.0" alt="Profile Management" width="400" /> |
| *One profile for each build, character or role.* | *Mark a profile with ⭐ to make it the one that loads when the game starts.* |
| Action picker and custom keys | Accent color switcher (Neon Armor theme) |
| <img src="docs/images/04_action_assignment.png?v=1.0.0" alt="Action Picker & Key Mapping" width="400" /> | <img src="docs/images/05_energy_accents.png?v=1.0.0" alt="Dual Energy Accent Switcher" width="400" /> |
| *Pick an action by category (Combat, Skills, Macros) or bind a key directly.* | *Switch the accent color between Crimson and Cyan.* |

## Features

### Interface (GTK4 + Libadwaita)

* A dark "Neon Armor" theme with blue metallic panels, glowing edges, 3D action panels and a glow when you hover over them.
* Two accent colors, Crimson and Cyan. Your choice is saved to disk (`settings.theme_accent`).
* The Plus Jakarta Sans font, with the system font as a fallback, and aligned section headers.
* A two-part sidebar: configured game profiles on top and installed applications below, with a divider you can drag (`Gtk.Paned`).
* An app icon with a crimson border, in every standard XDG and pixmap size.
* An auto-profile switch (⚡) in the header bar that turns game detection on and off. Detection runs in its own thread, so the window doesn't freeze, and the header shows the active title and DPI.
* A system tray icon (StatusNotifierItem) for KDE Plasma and GNOME. It talks to the session D-Bus directly instead of using GTK 3's `AppIndicator3`, which conflicts with GTK4. Its tooltip shows the active profile, the detected application, DPI, battery level and whether auto-profile is on, and clicking it brings the main window to the front.
* A mouse diagram drawn with Cairo. It follows the real button layout, takes the LED color of the active profile, and labels each button without crossing lines.
* Only the settings that changed are written to the mouse memory (EEPROM), so profiles switch almost instantly and the desktop doesn't freeze when the app closes.
* Several profiles per application: create, duplicate, rename, delete, and choose the default one.
* An action picker grouped by category (*Combat, Weapons, Skills, Movement, Productivity*), plus custom key binding.

### English and Spanish

* The interface, the CLI and the tray icon are available in English and Spanish.
* You can change the language from the header bar menu at any time; the texts and the diagram reload without restarting.
* On first launch, the app picks the language from `$LC_ALL`, `$LC_MESSAGES` or `$LANG`. The script `scripts/detect-locale.sh` does the same from a terminal.
* Detected desktop application names are shown in your language per the FreeDesktop / XDG standard (`Name[es]` vs. English `Name`).

### G502 models

* Supported models: G502 Proteus Core, G502 Proteus Spectrum, G502 HERO, G502 LIGHTSPEED, G502 X, and G502 X PLUS / Wireless.
* The app adapts to each model: the sensor limit (12,000 or 25,600 DPI), values clamped to that limit, the lighting zone controls, and the battery level of wireless models in the header bar and the tray.
* The G502 HERO is the only model tested on real hardware. Support for the others is based on `libratbag`'s specifications. If something behaves differently on your mouse, please report it in [GitHub Issues](https://github.com/TheLioN25/g502-profile-manager/issues) so the calibration can be adjusted.

### Automatic profile switching (`engine.py`)

* A light background process watches the programs you run. You start it from the CLI or with the switch in the window.
* It finds games and applications in several places:
  * Steam: installed games (`.acf` manifests) and non-Steam shortcuts, which it reads from `shortcuts.vdf` with its own parser for Valve's binary format (`shortcuts.vdf` -> `steam:<appid>`).
  * Wine, Proton and game launchers: it links the game's own process (for example `Soulframe.x64.exe`) to the launcher entry that started it. A 3-second grace period stops it from switching profiles back and forth, and rewriting the mouse memory, while a game is starting.
  * Epic Games: through Heroic Games Launcher, Legendary and Lutris.
  * The Linux desktop: standard `.desktop` files (XDG), searched recursively, including the Windows executables of Wine apps.
* When you close a game, stop the engine or turn the switch off, the app goes back to the "Desktop / System" profile (`desktop:general`).

### Background service (`systemd --user`)

* The app runs as a user service: it starts when you log in, restarts if it crashes, and you control it from the terminal or with the switch in the window.

### Hardware isolation and anti-cheat

* As G HUB does, the app doesn't leave one game's settings behind in the mouse memory.
* Buttons that a profile doesn't assign go back to their factory function (*Back, Forward, DPI Shift, Profile Cycle*), so game keys don't end up active on the desktop.
* Each button maps to one action. The app never generates timed or repeated clicks or any other synthetic input. That still doesn't guarantee that every game's anti-cheat will accept it.

### Presets (`presets/`)

* JSON presets for Warframe, Soulframe, Guild Wars 2 and AION 2 (including the profession keys F1 to F5 and custom actions), plus desktop shortcuts. You can add your own.

### Tests

* 429 unit tests, all passing (`python3 -m unittest discover -s tests`). They cover the domain logic, atomic file storage, the hardware adapters, the binary VDF parser, launcher resolution, the grace period during game startup, the window logic, the tray over D-Bus, translations, packaging in both languages, the desktop entry, and the systemd service.

## Project architecture

The code follows Domain-Driven Design (DDD) and Clean Architecture: business logic, hardware access and the interface live in separate layers.

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) has the C4 diagrams (context, containers, components), a description of each layer, and the architecture decision records ADR-001 to ADR-008.

```text
g502-profile-manager/
├── docs/                        # Architecture and technical documentation
│   └── ARCHITECTURE.md          # C4 diagrams, Clean Architecture, and ADRs
├── data/                        # Desktop entry and icons
│   ├── icons/                   # High-resolution icons (synced with canonical src/gui/icons/)
│   └── io.github.thelion.G502ProfileManager.desktop # Standard XDG desktop entry
├── presets/                     # Development presets (synced with canonical src/services/presets/)
│   ├── desktop_general.json
│   ├── soulframe.json
│   ├── steam_1284210_guildwars2.json
│   ├── steam_230410_warframe.json
│   └── steam_3393110_aion2.json
├── scripts/                     # System utility and installation scripts
│   ├── detect-locale.sh         # Regional language detection and configuration
│   ├── install.sh               # One-step installer for a cloned copy (option B)
│   ├── install-bin.sh           # Installs g502 and g502-gui launchers in user PATH
│   ├── uninstall-bin.sh         # Clean uninstall of binaries from ~/.local/bin
│   ├── install-desktop.sh       # Installs desktop launcher and SVG icon in system
│   ├── uninstall-desktop.sh     # Removes XDG launcher and icon
│   ├── install-service.sh       # Installs and starts systemd --user service
│   └── uninstall-service.sh     # Stops and removes systemd service
├── src/
│   ├── domain/                  # Pure domain entities (zero external dependencies)
│   │   ├── application.py       # Application entity & Action Value Object
│   │   ├── device.py            # Device variant definitions & hardware capabilities
│   │   └── profile.py           # Profile aggregate root and binding rules
│   ├── services/                # Application services and use cases
│   │   ├── presets/             # Canonical game presets (bundled in package wheel)
│   │   ├── action_catalog.py    # Catalog and preset orchestration
│   │   └── profile_manager.py   # Profile lifecycle and persistence use cases
│   ├── storage/                 # Infrastructure and persistence layer
│   │   └── profile_repository.py# Atomic JSON repository with dynamic reload
│   ├── adapters/                # External hardware and discovery adapters
│   │   ├── ratbag_adapter.py    # libratbag/ratbagctl communication & EEPROM isolation
│   │   ├── application_discovery_adapter.py # Unified app discovery
│   │   ├── steam_discovery.py   # Steam VDF / ACF library parser
│   │   ├── epic_discovery.py    # Epic Games launcher discovery (Heroic/Legendary)
│   │   ├── desktop_entries.py   # Linux .desktop parser with XDG localization
│   │   └── process_discovery.py # System process inspection
│   ├── gui/                     # GTK4 / Libadwaita presentation layer
│   │   ├── icons/               # Canonical application icons (bundled in package wheel)
│   │   ├── app.py               # Application entry point
│   │   ├── window.py            # Main window & reactive event controller
│   │   ├── lighting_panel.py    # Modular LIGHTSYNC RGB lighting panel
│   │   ├── performance_panel.py # Modular DPI and sensor performance panel
│   │   ├── tray.py              # System Tray indicator (D-Bus StatusNotifierItem)
│   │   ├── dialogs.py           # Modal dialogs (ActionPicker, NewProfile)
│   │   ├── mouse_diagram.py     # Interactive Cairo Canvas mouse diagram
│   │   └── style.css            # Custom Adwaita stylesheet
│   ├── i18n.py                  # Singleton i18n manager and translation catalog
│   ├── engine.py                # Real-time background automation daemon
│   └── cli.py                   # Command-line interface tool
└── tests/                       # Automated unit test suite
```

## Where to look when reviewing the code

| Area | Component or path | What to look at |
| :--- | :--- | :--- |
| Architecture and C4 | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Mermaid C4 diagrams (context, containers, components) and the Clean Architecture boundaries. |
| Design decisions (ADRs) | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#5-architecture-decision-records-adr) | Eight ADRs (ADR-001 to ADR-008): 1:1 anti-cheat mapping, D-Bus tray without GTK3, atomic storage, multiple G502 models, systemd, and others. |
| Domain layer (DDD) | [`src/domain/`](src/domain/) | Entities and value objects with no outside dependencies (`Profile`, `Button`, `Action`, `DpiConfiguration`). |
| Translations (i18n) | [`src/i18n.py`](src/i18n.py) | The `I18nManager` singleton, atomic storage in `~/.config/g502-preferences.json`, and language detection. |
| Atomic persistence | [`src/storage/profile_repository.py`](src/storage/profile_repository.py) | Two-step atomic write (`NamedTemporaryFile` + `replace`) and reloading by `mtime` when another process changes the file. |
| Hardware isolation | [`src/adapters/ratbag_adapter.py`](src/adapters/ratbag_adapter.py) | Clearing leftover settings from the mouse memory and restoring factory defaults, as G HUB does. |
| D-Bus system tray | [`src/gui/tray.py`](src/gui/tray.py) | StatusNotifierItem over `Gio.DBusConnection` alone, which avoids GTK3/GTK4 conflicts at runtime. |
| Concurrency in the window | [`src/gui/window.py`](src/gui/window.py) | Background monitoring in a `threading.Thread` and UI updates sent safely through `GLib.idle_add`. |
| Unit tests | [`tests/`](tests/) | Unit tests with test doubles (`python3 -m unittest discover -s tests`). |
| CI pipeline | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Tests on a headless display (`xvfb-run`), a check that the wheel includes its assets, and a PEP 517 build on `ubuntu-latest`. |

## Installation

### Option A: Arch Linux, Manjaro, CachyOS or EndeavourOS (native package)
Download the `.pkg.tar.zst` file from the [latest release](https://github.com/TheLioN25/g502-profile-manager/releases/latest) and install it. `pacman` installs the dependencies too:
```bash
sudo pacman -U ~/Downloads/g502-profile-manager-*-any.pkg.tar.zst
```
Check that the system sees your mouse:
```bash
ratbagctl list
```
For automatic profile switching in the background, enable the service:
```bash
systemctl --user enable --now g502-profile-manager.service
```
The package installs the `g502` and `g502-gui` commands, the menu entry and its icon, the presets, and the `systemd` user service. It doesn't update itself: to update, install the file from the newest release the same way.

If you installed with option B before, remove that copy's command, menu entry and service first, because they take priority over the package. From the cloned folder, run `python3 src/cli.py uninstall-service`, `python3 src/cli.py uninstall-desktop` and `python3 src/cli.py uninstall-bin`. Your profiles stay as they are.

To build the package yourself instead (it isn't on the AUR yet):
```bash
git clone https://github.com/TheLioN25/g502-profile-manager.git
cd g502-profile-manager/packaging/aur
makepkg -si
```

### Option B: any Linux distribution
First install the [dependencies](#system-requirements) for your distribution. Then:
```bash
git clone https://github.com/TheLioN25/g502-profile-manager.git
cd g502-profile-manager
./scripts/install.sh
```
The installer checks that the dependencies are there, installs the `g502` and `g502-gui` commands in `~/.local/bin` and the menu entry, asks whether you want the background service, and checks that `ratbagctl` sees your mouse. It doesn't install system packages: if one is missing, it tells you which to install. The individual scripts (`install-bin.sh`, `install-desktop.sh` and `install-service.sh`) still work on their own.

## System requirements

1. Linux with Python 3.10 or newer.
2. libratbag and `ratbagctl`, the service that configures gaming mice on Linux.
3. GTK4, Libadwaita and PyGObject for the interface.

### Installing the dependencies

* Debian, Ubuntu, Pop!_OS:
  ```bash
  sudo apt install libratbag-tools ratbagd python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cairo
  ```

* Arch Linux, Manjaro, CachyOS:
  ```bash
  sudo pacman -S libratbag python-gobject gtk4 libadwaita python-cairo
  ```

* Fedora:
  ```bash
  sudo dnf install libratbag-ratbagd python3-gobject gtk4 libadwaita python3-cairo
  ```

### Checking the mouse service
Check that the system sees your G502:
```bash
ratbagctl list
```
`ratbagd`, the service behind `ratbagctl`, starts on its own when something calls it. If your mouse doesn't show up, start it by hand and try again:
```bash
sudo systemctl enable --now ratbagd
```

## Usage

### 1. Graphical interface (recommended)
Open the window from your application menu, or with:
```bash
g502-gui
```
In a cloned copy without the commands installed, use `python3 src/gui/app.py` instead.
* Switch between English and Spanish from the header bar menu at any time.
* Configured titles are listed at the top. To set up a new one, find it with the search bar in the catalog below.
* The ⚡ switch turns on background detection, which changes the mouse profile when you open or close a game without freezing the window.
* Adjust the DPI levels and the LED color and effect, or click a button on the diagram to give it an action from the catalog or a custom key.
* "Apply to Mouse" writes the configuration to the mouse's on-board memory right away.

### 2. Menu entry (KDE Plasma, GNOME)
Add the app and its SVG icon to the application menu (Kickoff, KRunner, taskbar):
```bash
# Install launcher in ~/.local/share/applications/ and icon in ~/.local/share/icons/
./scripts/install-desktop.sh

# To uninstall launcher:
./scripts/uninstall-desktop.sh
```

### 3. Background service (`systemd --user`)
To run automatic detection in the background every time you log in:
```bash
# Install and start user systemd service
./scripts/install-service.sh

# Check service status:
g502 service-status

# View live logs via journalctl:
journalctl --user -u g502-profile-manager.service -f

# Stop and uninstall service:
./scripts/uninstall-service.sh
```

### 4. Detection engine from a terminal
Run automatic detection directly from a terminal or a script:
```bash
python3 src/engine.py
```

### 5. Command line (CLI)
Run the CLI with `python3 src/cli.py`, or install the `g502` and `g502-gui` commands in `~/.local/bin`:
```bash
# Run commands directly:
g502 list                       # List detected applications
g502 profiles                   # List configured profiles
g502 status                     # Hardware diagnostics, variant, and battery level
g502 export backup.json         # Export profiles to JSON
g502 --lang es status           # Run CLI in Spanish
g502-gui                        # Open graphical user interface
```

### 6. Backing up and sharing profiles (`export` / `import`)
Copy your profiles to another computer or keep a backup:
```bash
# Export all profiles to a JSON file:
g502 export my_backup.json

# Export profiles for a specific application:
g502 export warframe_profiles.json --app steam:230410

# Import profiles from file (safely skips duplicates):
g502 import my_backup.json

# Import overwriting existing profiles with matching IDs:
g502 import my_backup.json --overwrite
```

## Game compatibility (Steam, Proton, Wayland)

For Windows games played through Steam Play / Proton:
* Use a stable Proton version, such as Proton 10 or Proton Experimental.
* If the mouse key bindings don't work in a game under Wayland (for example on KDE Plasma or GNOME), add this launch option in the game's properties in Steam:
  ```bash
  PROTON_ENABLE_WAYLAND=0 %command%
  ```
  With MangoHud, use `PROTON_ENABLE_WAYLAND=0 mangohud %command%`. The game then runs through XWayland, where the key presses arrive reliably.

## Running the tests

To run all 429 unit tests:
```bash
python3 -m unittest discover -s tests -v
```
The run ends with `OK`. The tests check the domain rules, atomic file storage, profile import and export, the hardware commands (through test doubles), the binary VDF parser, process resolution, the grace period during game startup, translations, and the window logic. You don't need the mouse connected to run them.

## License

MIT License. See [LICENSE](LICENSE) or [pyproject.toml](pyproject.toml).
