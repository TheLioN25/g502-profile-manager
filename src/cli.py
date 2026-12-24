#!/usr/bin/env python3
"""
Unified command-line interface (CLI) for G502 Profile Manager.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

logger = logging.getLogger("g502.cli")

# Ensure relative imports resolve correctly
current_dir = Path(__file__).resolve().parent
if str(current_dir) not in sys.path:
    sys.path.insert(0, str(current_dir))

from adapters import (
    ApplicationDiscoveryAdapter,
    RatbagDeviceAdapter,
    normalize_key_to_input_code,
)
from domain import Action, Button, DpiConfiguration
from engine import AutomationEngine
from services import ActionCatalogService, ProfileManager
from storage import CorruptedProfileRepositoryError, JsonProfileRepository, ProfileLockError
from i18n import _, set_language


def get_services() -> tuple[
    JsonProfileRepository,
    ProfileManager,
    ApplicationDiscoveryAdapter,
    RatbagDeviceAdapter,
    ActionCatalogService,
]:
    repo = JsonProfileRepository()
    manager = ProfileManager(repo)
    discovery = ApplicationDiscoveryAdapter()
    adapter = RatbagDeviceAdapter()
    catalog = ActionCatalogService()
    return repo, manager, discovery, adapter, catalog


def cmd_list(args: argparse.Namespace) -> int:
    _repo, manager, discovery, _ad, catalog = get_services()

    print("\nDiscovering installed applications...")
    all_apps = discovery.discover_all_applications()

    print(f"Total applications detected: {len(all_apps)}\n")
    for app in all_apps:
        profiles = manager.get_profiles_for_application(app.application_id)
        has_preset = "✓ Presets available" if catalog.has_catalog(app.application_id) else "—"
        print(f"• [{app.application_id}] {app.name}")
        print(f"  Profiles: {len(profiles)} configured | {has_preset}")
        print()


def cmd_profiles(args: argparse.Namespace) -> int:
    repo, _mgr, _disc, _ad, _cat = get_services()
    profiles = repo.list_all()

    if not profiles:
        print("\nNo profiles configured.")
        print("Create a new one with: g502 create <app_id> <name>\n")
        return

    print(f"\nConfigured profiles ({len(profiles)}):")
    print("=========================================")
    for p in profiles:
        is_default = repo.get_default_profile_id(p.application_id) == p.id
        tag = " [DEFAULT]" if is_default else ""
        led = f" | LED: {p.led_color}" if p.led_color else ""
        print(f"• ID: {p.id}")
        print(f"  Name: '{p.name}'{tag}")
        print(f"  Application: {p.application_id}")
        print(f"  DPI: {p.dpi.dpi}{led}")
        print(f"  Assignments ({len(p.list_assignments())}):")
        for assign in p.list_assignments():
            print(f"    - {assign.button.button_id} ({assign.button.name}) -> {assign.action.name} [{assign.action.binding_value}]")
        print()


def cmd_create(args: argparse.Namespace) -> int:
    _repo, manager, _disc, _ad, catalog = get_services()

    dpi_config = DpiConfiguration(dpi=args.dpi, shift_dpi=args.shift_dpi)
    profile = manager.create_profile(
        name=args.name,
        application_id=args.app_id,
        dpi=dpi_config,
        led_color=args.led,
    )

    print(f"\nProfile '{profile.name}' created successfully.")
    print(f"ID: {profile.id}")
    print(f"Application: {profile.application_id}")
    print(f"DPI: {profile.dpi.dpi}")
    if profile.led_color:
        print(f"LED Color: {profile.led_color}")

    # Indicate whether the catalog loaded available actions
    actions = catalog.get_actions_for_application(args.app_id)
    if actions:
        categories = catalog.get_categories_for_application(args.app_id)
        print(f"\nAvailable catalog: {len(actions)} actions in {len(categories)} categories.")
        print(f"Use 'g502 presets {args.app_id}' to see all assignable actions.")
    return 0


def cmd_presets(args: argparse.Namespace) -> int:
    _repo, _mgr, discovery, _ad, catalog = get_services()

    # Sync catalog on the fly with installed Steam and Epic Games apps
    installed_apps = discovery.discover_all_applications()
    catalog.sync_with_installed_applications(installed_apps)
    installed_ids = {a.application_id for a in installed_apps}

    if not args.app_id or args.app_id.strip() == "list":
        # Show only applications with a catalog that are installed on this system
        catalogs = catalog.list_supported_applications(installed_app_ids=installed_ids)
        print("\nGames and applications with an action catalog (detected on your system):")
        print("==========================================================================")
        for cat in catalogs:
            print(f"• [{cat['application_id']}] {cat['name']} ({cat['action_count']} actions)")
            if cat['description']:
                print(f"  {cat['description']}")
        print("\nTo view details for a game: g502 presets <app_id>\n")
        return

    categories = catalog.get_categories_for_application(args.app_id)
    if not categories:
        print(f"No predefined catalog found for '{args.app_id}'.")
        print(f"You can add custom actions with: g502 add-action {args.app_id} <action_id> <name> <key>")
        return

    app_name = catalog.get_application_name(args.app_id) or args.app_id
    total_actions = sum(len(acts) for acts in categories.values())

    print(f"\nAction catalog for '{app_name}' ({args.app_id}) - {total_actions} actions:")
    print("================================================================================")
    for category_name, actions in categories.items():
        print(f"\n[{category_name.upper()}]")
        for a in actions:
            val = f"'{a.binding_value}'" if a.binding_value else "(unassigned)"
            desc = f" — {a.description}" if a.description else ""
            print(f"  • {a.action_id:<22} : {a.name:<25} -> {val:<15} ({a.binding_type}){desc}")
    print()


def cmd_add_action(args: argparse.Namespace) -> int:
    _repo, _mgr, _disc, _ad, catalog = get_services()

    if getattr(args, 'type', None) == 'key':
        try:
            normalize_key_to_input_code(args.key)
        except ValueError as e:
            print(f'Error: {e}')
            return 1

    action = Action(
        action_id=args.action_id,
        name=args.name,
        application_id=args.app_id,
        description=args.desc,
        binding_type=args.type,
        binding_value=args.key,
        category=args.category,
    )

    success = catalog.register_custom_action(
        application_id=args.app_id,
        action=action,
        persist_user_preset=True,
    )

    if success:
        print(f"\nCustom action '{action.name}' successfully added to '{args.app_id}'.")
        print(f"Category: {action.category} | Key: '{action.binding_value}' | Type: {action.binding_type}")
        print(f"Persisted in ~/.config/g502-profile-manager/presets/\n")
        return 0
    else:
        print("Error registering custom action.")
        return 1


def cmd_assign(args: argparse.Namespace) -> int:
    repo, manager, _disc, _ad, catalog = get_services()
    profile = manager.get_profile(args.profile_id)
    if not profile:
        # Search by ID prefix
        matching = [p for p in repo.list_all() if p.id.startswith(args.profile_id)]
        if len(matching) == 1:
            profile = matching[0]
        else:
            print(f"Error: Profile with ID '{args.profile_id}' not found.")
            return 1

    button = Button(button_id=args.button.upper(), name=f"Button {args.button.upper()}")

    # Check if it matches a preset
    presets = catalog.get_actions_for_application(profile.application_id)
    preset_match = next((p for p in presets if p.action_id == args.action_id), None)

    if preset_match:
        action = preset_match
    else:
        action_name = args.name or args.action_id
        action = Action(
            action_id=args.action_id,
            name=action_name,
            application_id=profile.application_id,
            binding_type="key",
            binding_value=args.key or args.action_id,
        )

    if action.binding_type == 'key':
        try:
            normalize_key_to_input_code(action.binding_value)
        except ValueError as e:
            print(f'Error: {e}')
            return 1

    manager.assign_button(profile.id, button, action)
    print(f"Assignment saved: {button.button_id} -> {action.name} ['{action.binding_value}'] in profile '{profile.name}'.")
    return 0


def cmd_reset(args: argparse.Namespace) -> int:
    repo, manager, *_rest = get_services()
    profile = manager.get_profile(args.profile_id)
    if not profile:
        matching = [p for p in repo.list_all() if p.id.startswith(args.profile_id)]
        if len(matching) == 1:
            profile = matching[0]
        else:
            print(f"Error: Profile with ID '{args.profile_id}' not found.")
            return 1

    manager.reset_profile(profile.id)
    print(f"Assignments for profile '{profile.name}' reset to a clean state.")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    import logging
    log_level = logging.DEBUG if getattr(args, "verbose", False) else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    repo, manager, discovery, adapter, catalog = get_services()
    engine = AutomationEngine(
        profile_manager=manager,
        device_adapter=adapter,
        discovery_adapter=discovery,
        catalog_service=catalog,
        check_interval=args.interval,
    )
    engine.run()


def cmd_export(args: argparse.Namespace) -> int:
    _repo, manager, *_rest = get_services()
    from datetime import datetime

    if args.file:
        dest_path = Path(args.file)
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest_path = Path(f"g502-profiles-backup-{timestamp}.json")

    try:
        count = manager.export_to_file(dest_path, application_id=args.app)
        print(f"\n✓ Successfully exported {count} profile(s) to:")
        print(f"  {dest_path.resolve()}\n")
        return 0
    except Exception as e:
        print(f"\nError exporting profiles: {e}\n")
        return 1


def cmd_import(args: argparse.Namespace) -> int:
    _repo, manager, *_rest = get_services()
    src_path = Path(args.file)

    if not src_path.exists():
        print(f"\nError: File '{src_path}' does not exist.\n")
        return 1

    try:
        imported, skipped = manager.import_from_file(src_path, overwrite=args.overwrite)
        print(f"\n✓ Import completed from {src_path.resolve()}:")
        print(f"  • Profiles imported/updated: {imported}")
        print(f"  • Profiles skipped:          {skipped}")
        if skipped > 0 and not args.overwrite:
            print("  (Tip: Use --overwrite if you want to replace existing profiles with the same ID)\n")
        else:
            print()
        return 0
    except Exception as e:
        print(f"\nError importing profiles: {e}\n")
        return 1


def create_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="g502",
        description="Automatic and manual profile manager for Logitech G502 family mice.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="g502 1.0.9",
    )
    parser.add_argument(
        "--lang",
        choices=["es", "en"],
        default=None,
        help="Force session language (es | en)",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    subparsers.add_parser("list", help="List installed applications and their configuration status.")

    # profiles
    subparsers.add_parser("profiles", help="List saved profiles and their assignments.")

    # create
    create_p = subparsers.add_parser("create", help="Create a new profile for an application.")
    create_p.add_argument("app_id", help="Application identifier (e.g. steam:230410).")
    create_p.add_argument("name", help="Profile name (e.g. 'Saryn DPS').")
    create_p.add_argument("--dpi", type=int, default=1200, help="Primary DPI sensitivity (e.g. 1200).")
    create_p.add_argument("--shift-dpi", type=int, default=None, help="DPI for sniper button.")
    create_p.add_argument("--led", default=None, help="LED color in hexadecimal (e.g. '#00E5FF').")

    # presets / catalog
    preset_p = subparsers.add_parser("presets", help="Show predefined actions for an application.")
    preset_p.add_argument("app_id", nargs="?", default="list", help="Application identifier, or leave empty to list all.")

    catalog_p = subparsers.add_parser("catalog", help="Alias for 'presets'.")
    catalog_p.add_argument("app_id", nargs="?", default="list", help="Application identifier, or leave empty to list all.")

    # add-action
    add_action_p = subparsers.add_parser("add-action", help="Add a custom action for an application.")
    add_action_p.add_argument("app_id", help="Application identifier (e.g. steam:230410).")
    add_action_p.add_argument("action_id", help="Unique action ID (e.g. my_shortcut).")
    add_action_p.add_argument("name", help="Descriptive name (e.g. 'Secondary Fire').")
    add_action_p.add_argument("key", help="Key or input code (e.g. 'e', 'space').")
    add_action_p.add_argument("--category", default="Custom", help="Action category (e.g. Combat).")
    add_action_p.add_argument("--desc", default="", help="Detailed action description.")
    add_action_p.add_argument("--type", default="key", choices=["key", "macro", "special"], help="Binding type.")

    # assign
    assign_p = subparsers.add_parser("assign", help="Assign an action to a mouse button.")
    assign_p.add_argument("profile_id", help="Profile ID or prefix.")
    assign_p.add_argument("button", help="Mouse button (G4, G5, SNIPER, G7, G8, G9, etc.).")
    assign_p.add_argument("action_id", help="Action or preset ID (e.g. wf_ability_1).")
    assign_p.add_argument("--key", default="", help="Key to send if it is a custom action.")
    assign_p.add_argument("--name", default="", help="Descriptive name of the custom action.")

    # reset
    reset_p = subparsers.add_parser("reset", help="Clear all assignments from a profile.")
    reset_p.add_argument("profile_id", help="Profile ID or prefix.")

    # run / engine
    run_p = subparsers.add_parser("run", help="Start the real-time automation engine.")
    run_p.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds.")
    run_p.add_argument("-v", "--verbose", action="store_true", help="Enable detailed debug logging (DEBUG).")

    engine_p = subparsers.add_parser("engine", help="Alias for 'run'.")
    engine_p.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds.")
    engine_p.add_argument("-v", "--verbose", action="store_true", help="Enable detailed debug logging (DEBUG).")

    # gui
    subparsers.add_parser("status", help="Show connected hardware and profile status.")
    subparsers.add_parser("gui", help="Launch the native graphical interface (GTK4 + Libadwaita).")

    # export / import portability
    export_p = subparsers.add_parser("export", help="Export profiles to a JSON file for backup or migration.")
    export_p.add_argument("file", nargs="?", default=None, help="Destination JSON file path (optional).")
    export_p.add_argument("--app", default=None, help="Filter by application ID (e.g. steam:230410).")

    import_p = subparsers.add_parser("import", help="Import profiles from an external JSON file.")
    import_p.add_argument("file", help="Path to the JSON file to import.")
    import_p.add_argument("--overwrite", action="store_true", help="Overwrite existing profiles if their IDs match.")

    # desktop integration
    subparsers.add_parser("install-desktop", help="Install the desktop entry and icon into the system application menu.")
    subparsers.add_parser("uninstall-desktop", help="Uninstall the desktop entry and icon from the system.")

    # systemd user service integration
    subparsers.add_parser("install-service", help="Install and enable the daemon as a systemd user service (--user).")
    subparsers.add_parser("uninstall-service", help="Stop and uninstall the systemd user service.")
    subparsers.add_parser("service-status", help="Show the status of the systemd user service.")
    # bin path integration
    subparsers.add_parser("install-bin", help="Install the 'g502' and 'g502-gui' executables into ~/.local/bin.")
    subparsers.add_parser("uninstall-bin", help="Uninstall the 'g502' and 'g502-gui' executables from ~/.local/bin.")

    return parser


def cmd_status(args: argparse.Namespace) -> int:
    repo, _manager, _discovery, adapter, _cat = get_services()
    device = adapter.find_device()
    print("\n=========================================")
    print(f"      G502 Profile Manager - {_('Status')}      ")
    print("=========================================")
    if device:
        variant = adapter.detect_device_variant(device)
        bat = adapter.get_battery_level(device) if variant.capabilities.has_battery else None
        bat_str = f" | {_('Battery')}: 🔋 {bat}%" if bat is not None else ""
        print(f"• {_('Hardware')}:     {variant.name}")
        print(f"  ID libratbag: {device}{bat_str}")
        print(f"  {_('Max Sensor')}:   {variant.capabilities.max_dpi:,} DPI")
        rgb_str = "RGB" if variant.capabilities.has_rgb else _('No RGB')
        print(f"  {_('Lighting')}:  {variant.capabilities.led_zones} {_('zone(s)')} ({rgb_str})")
        if variant.key != "g502_hero":
            print(f"  {_('Support')}:      {_('Experimental (report anomalies at:')} https://github.com/TheLioN25/g502-profile-manager/issues)")
    else:
        print(f"• {_('Hardware')}:     {_('No G502 mouse detected via libratbag.')}")
    profiles = repo.list_all()
    print(f"• {_('Repository')}:  {len(profiles)} {_('registered profile(s)')}")
    print("=========================================\n")


def cmd_gui(args: argparse.Namespace) -> int:
    try:
        from gi.repository import GLib
        GLib.set_prgname("io.github.thelion.G502ProfileManager")
        GLib.set_application_name("G502 Profile Manager")
    except Exception as exc:
        logger.debug("Could not set GLib prgname/application_name: %s", exc)
    try:
        from gui.app import G502Application
        app = G502Application()
        return app.run(sys.argv[:1])
    except ImportError as e:
        print(f"Error launching graphical interface: {e}")
        print("Make sure GTK4 and Libadwaita are installed (python-gi, libadwaita-1).")
        return 1


def cmd_install_desktop(args: argparse.Namespace) -> int:
    import shutil
    import subprocess

    repo_root = Path(__file__).resolve().parent.parent
    desktop_dest_dir = Path.home() / ".local/share/applications"
    hicolor_root = Path.home() / ".local/share/icons/hicolor"
    icons_dest_dir = hicolor_root / "scalable/apps"

    desktop_dest_dir.mkdir(parents=True, exist_ok=True)
    icons_dest_dir.mkdir(parents=True, exist_ok=True)

    # 1. Ensure index.theme exists in ~/.local/share/icons/hicolor so gtk-update-icon-cache does not fail
    hicolor_theme_file = hicolor_root / "index.theme"
    if not hicolor_theme_file.exists():
        system_index = Path("/usr/share/icons/hicolor/index.theme")
        if system_index.exists():
            shutil.copy2(system_index, hicolor_theme_file)
        else:
            hicolor_theme_file.write_text(
                "[Icon Theme]\nName=Hicolor\nComment=Fallback icon theme\nHidden=true\nDirectories=scalable/apps,16x16/apps,22x22/apps,24x24/apps,32x32/apps,48x48/apps,64x64/apps,128x128/apps,256x256/apps,512x512/apps\n",
                encoding="utf-8",
            )

    # 2. Install scalable SVG icon in scalable, ~/.local/share/icons, and pixmaps
    src_icon = repo_root / "data" / "icons" / "io.github.thelion.G502ProfileManager.svg"
    src_png_512 = repo_root / "data" / "icons" / "io.github.thelion.G502ProfileManager_512x512.png"
    dest_icon = icons_dest_dir / "io.github.thelion.G502ProfileManager.svg"
    loose_icons = Path.home() / ".local/share/icons"
    pixmaps_dir = Path.home() / ".local/share/pixmaps"
    loose_icons.mkdir(parents=True, exist_ok=True)
    pixmaps_dir.mkdir(parents=True, exist_ok=True)
    if src_icon.exists():
        shutil.copy2(src_icon, dest_icon)
        shutil.copy2(src_icon, loose_icons / "io.github.thelion.G502ProfileManager.svg")
        shutil.copy2(src_icon, pixmaps_dir / "io.github.thelion.G502ProfileManager.svg")
        print(f"• SVG icon installed: {dest_icon}")
    if src_png_512.exists():
        shutil.copy2(src_png_512, loose_icons / "io.github.thelion.G502ProfileManager.png")
        shutil.copy2(src_png_512, pixmaps_dir / "io.github.thelion.G502ProfileManager.png")

    # 3. Install multi-resolution PNG icons for taskbars (KDE Plasma, GNOME, XFCE)
    sizes = [16, 22, 24, 32, 48, 64, 128, 256, 512]
    for sz in sizes:
        png_src = repo_root / "data" / "icons" / f"io.github.thelion.G502ProfileManager_{sz}x{sz}.png"
        sz_dir = hicolor_root / f"{sz}x{sz}" / "apps"
        sz_dir.mkdir(parents=True, exist_ok=True)
        sz_dest = sz_dir / "io.github.thelion.G502ProfileManager.png"
        if png_src.exists():
            shutil.copy2(png_src, sz_dest)
        elif src_icon.exists():
            try:
                import cairo, gi
                gi.require_version("Rsvg", "2.0")
                from gi.repository import Rsvg
                handle = Rsvg.Handle.new_from_file(str(src_icon))
                surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, sz, sz)
                ctx = cairo.Context(surf)
                rect = Rsvg.Rectangle()
                rect.x, rect.y, rect.width, rect.height = 0, 0, sz, sz
                handle.render_document(ctx, rect)
                surf.write_to_png(str(sz_dest))
            except Exception as exc:
                logger.debug("Could not rasterize %sx%s SVG icon: %s", sz, sz, exc)

    desktop_content = f"""[Desktop Entry]
Name=G502 Profile Manager
GenericName=Logitech G502 Mouse Manager
Comment=Native profile, macro, DPI, and lighting manager for Logitech G502 family mice on Linux
Exec={sys.executable} {repo_root / 'src/cli.py'} gui
Icon=io.github.thelion.G502ProfileManager
Terminal=false
Type=Application
Categories=Settings;HardwareSettings;Game;Utility;
Keywords=Logitech;G502;G HUB;Mouse;Profile;Gaming;RGB;DPI;Warframe;GuildWars2;Heroic;Steam;
StartupNotify=true
StartupWMClass=io.github.thelion.G502ProfileManager
"""
    dest_desktop = desktop_dest_dir / "io.github.thelion.G502ProfileManager.desktop"
    dest_desktop.write_text(desktop_content, encoding="utf-8")
    dest_desktop.chmod(0o755)
    print(f"• Desktop entry installed: {dest_desktop}")

    # Update desktop environment databases and icon cache
    for cmd in [
        ["update-desktop-database", str(desktop_dest_dir)],
        ["kbuildsycoca6", "--noincremental"],
        ["gtk-update-icon-cache", "-q", "-t", "-f", str(hicolor_root)],
    ]:
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except FileNotFoundError:
            pass

    print("\n✓ Desktop entry and icons installed successfully on the system!")
    print("  You can now search for 'G502 Profile Manager' in the KDE Plasma menu or KRunner.\n")


def cmd_uninstall_desktop(args: argparse.Namespace) -> int:
    import subprocess

    desktop_file = Path.home() / ".local/share/applications/io.github.thelion.G502ProfileManager.desktop"
    icon_file = Path.home() / ".local/share/icons/hicolor/scalable/apps/io.github.thelion.G502ProfileManager.svg"
    loose_icon = Path.home() / ".local/share/icons/io.github.thelion.G502ProfileManager.svg"
    loose_png = Path.home() / ".local/share/icons/io.github.thelion.G502ProfileManager.png"
    pixmaps_icon = Path.home() / ".local/share/pixmaps/io.github.thelion.G502ProfileManager.svg"
    pixmaps_png = Path.home() / ".local/share/pixmaps/io.github.thelion.G502ProfileManager.png"

    removed = False
    if desktop_file.exists():
        desktop_file.unlink()
        print(f"• Removed: {desktop_file}")
        removed = True
    if icon_file.exists():
        icon_file.unlink()
        print(f"• Removed: {icon_file}")
        removed = True
    if loose_icon.exists():
        loose_icon.unlink()
        removed = True
    if loose_png.exists():
        loose_png.unlink()
        removed = True
    if pixmaps_icon.exists():
        pixmaps_icon.unlink()
        removed = True
    if pixmaps_png.exists():
        pixmaps_png.unlink()
        removed = True

    # Remove rasterized PNG icons
    hicolor_root = Path.home() / ".local/share/icons/hicolor"
    sizes = [16, 22, 24, 32, 48, 64, 128, 256, 512]
    for sz in sizes:
        sz_icon = hicolor_root / f"{sz}x{sz}" / "apps" / "io.github.thelion.G502ProfileManager.png"
        if sz_icon.exists():
            sz_icon.unlink()
            removed = True

    # Refresh caches after uninstallation
    for cmd in [
        ["update-desktop-database", str(Path.home() / ".local/share/applications")],
        ["kbuildsycoca6", "--noincremental"],
        ["gtk-update-icon-cache", "-q", "-t", "-f", str(hicolor_root)],
    ]:
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        except FileNotFoundError:
            pass

    if removed:
        print("\n✓ Desktop entry and icons uninstalled successfully!\n")
    else:
        print("\nNo installed desktop entries or icons found.\n")


def cmd_install_service(args: argparse.Namespace) -> int:
    import shutil
    import subprocess

    launcher_path = shutil.which("g502")
    launcher = Path(launcher_path) if launcher_path else (Path.home() / ".local/bin/g502")
    if not launcher.exists():
        print("'g502' not found. Run scripts/install-bin.sh first.")
        return 1

    systemd_user_dir = Path.home() / ".config/systemd/user"
    systemd_user_dir.mkdir(parents=True, exist_ok=True)

    service_content = f"""[Unit]
Description=G502 Profile Manager - Background automation daemon
Documentation=https://github.com/TheLioN25/g502-profile-manager
After=default.target

[Service]
Type=simple
ExecStart={launcher} run
Restart=on-failure
RestartSec=5s
TimeoutStopSec=15s
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=default.target
"""
    service_file = systemd_user_dir / "g502-profile-manager.service"
    service_file.write_text(service_content, encoding="utf-8")
    print(f"• Service file created: {service_file}")

    # Reload systemd and enable/start service
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "--user", "enable", "--now", "g502-profile-manager.service"], check=False)

    status_res = subprocess.run(
        ["systemctl", "--user", "is-active", "g502-profile-manager.service"],
        capture_output=True,
        text=True,
        check=False,
    )
    is_active = status_res.stdout.strip() == "active"

    if is_active:
        print("\n✓ systemd --user service installed and running successfully!")
    else:
        print(f"\n• Service installed. Current status: {status_res.stdout.strip()}")

    print("  Useful commands:")
    print("  - View live logs: journalctl --user -u g502-profile-manager.service -f")
    print("  - Check status:   systemctl --user status g502-profile-manager.service")
    print("  - Stop service:   systemctl --user stop g502-profile-manager.service\n")


def cmd_uninstall_service(args: argparse.Namespace) -> int:
    import subprocess

    service_file = Path.home() / ".config/systemd/user/g502-profile-manager.service"

    # Stop and disable
    subprocess.run(["systemctl", "--user", "stop", "g502-profile-manager.service"], check=False)
    subprocess.run(["systemctl", "--user", "disable", "g502-profile-manager.service"], check=False)

    removed = False
    if service_file.exists():
        service_file.unlink()
        print(f"• Removed: {service_file}")
        removed = True

    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
    subprocess.run(["systemctl", "--user", "reset-failed"], check=False)

    if removed:
        print("\n✓ systemd --user service uninstalled successfully.\n")
    else:
        print("\nNo installed service file found.\n")


def cmd_service_status(args: argparse.Namespace) -> int:
    import subprocess

    return subprocess.run(["systemctl", "--user", "status", "g502-profile-manager.service"]).returncode


def cmd_install_bin(args: argparse.Namespace) -> int:
    import subprocess
    repo_root = Path(__file__).resolve().parent.parent
    script = repo_root / "scripts" / "install-bin.sh"
    if script.exists():
        subprocess.run([str(script)], check=False)


def cmd_uninstall_bin(args: argparse.Namespace) -> int:
    import subprocess
    repo_root = Path(__file__).resolve().parent.parent
    script = repo_root / "scripts" / "uninstall-bin.sh"
    if script.exists():
        subprocess.run([str(script)], check=False)


COMMAND_HANDLERS = {
    "list": cmd_list,
    "profiles": cmd_profiles,
    "create": cmd_create,
    "presets": cmd_presets,
    "catalog": cmd_presets,
    "add-action": cmd_add_action,
    "assign": cmd_assign,
    "reset": cmd_reset,
    "run": cmd_run,
    "engine": cmd_run,
    "status": cmd_status,
    "gui": cmd_gui,
    "export": cmd_export,
    "import": cmd_import,
    "install-desktop": cmd_install_desktop,
    "uninstall-desktop": cmd_uninstall_desktop,
    "install-service": cmd_install_service,
    "uninstall-service": cmd_uninstall_service,
    "service-status": cmd_service_status,
    "install-bin": cmd_install_bin,
    "uninstall-bin": cmd_uninstall_bin,
}


def main() -> int:
    parser = create_parser()
    args = parser.parse_args()
    if getattr(args, "lang", None):
        set_language(args.lang, persist=False)

    handler = COMMAND_HANDLERS.get(args.command)
    if not handler:
        parser.print_help()
        return 1

    try:
        ret = handler(args)
        return ret if isinstance(ret, int) else 0
    except (CorruptedProfileRepositoryError, ProfileLockError) as e:
        sys.stderr.write(f"Error: {e}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())