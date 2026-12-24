"""
Main GTK4 / Libadwaita application for G502 Profile Manager.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

logger = logging.getLogger("g502.app")

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk

# Set canonical program identifier for Wayland/X11 and window managers (KDE Plasma / GNOME)
try:
    GLib.set_prgname("io.github.thelion.G502ProfileManager")
    GLib.set_application_name("G502 Profile Manager")
except Exception as exc:
    logger.debug("Could not set GLib prgname/application_name: %s", exc)

from adapters.application_discovery_adapter import ApplicationDiscoveryAdapter
from adapters.ratbag_adapter import RatbagDeviceAdapter
from gui.window import MainWindow
from services.action_catalog import ActionCatalogService
from services.profile_manager import ProfileManager
from storage import JsonProfileRepository


class G502Application(Adw.Application):
    """
    Libadwaita desktop application controller for the G502 profile manager.
    """

    def __init__(self) -> None:
        flags = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", Gio.ApplicationFlags.FLAGS_NONE)
        super().__init__(
            application_id="io.github.thelion.G502ProfileManager",
            flags=flags,
        )
        self._window: MainWindow | None = None

    def do_startup(self):
        Adw.Application.do_startup(self)

        # Force modern Libadwaita / GNOME dark theme
        style_manager = Adw.StyleManager.get_default()
        style_manager.set_color_scheme(Adw.ColorScheme.PREFER_DARK)

        # Set default GTK window icon
        Gtk.Window.set_default_icon_name("io.github.thelion.G502ProfileManager")

        # Load custom CSS styles
        css_path = Path(__file__).parent / "style.css"
        if css_path.exists():
            css_provider = Gtk.CssProvider()
            css_provider.load_from_path(str(css_path))
            display = Gdk.Display.get_default()
            if display:
                Gtk.StyleContext.add_provider_for_display(
                    display,
                    css_provider,
                    Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                )

        # Register icon directories: package (wheel), development, and user
        icons_dirs: list[Path] = []
        try:
            import importlib.resources as pkg_resources
            pkg_icons = Path(str(pkg_resources.files("gui").joinpath("icons")))
            if pkg_icons.exists():
                icons_dirs.append(pkg_icons)
        except Exception as exc:
            logger.debug("Package icon directory unavailable via importlib.resources: %s", exc)

        dev_icons = Path(__file__).resolve().parent.parent.parent / "data" / "icons"
        if dev_icons.exists():
            icons_dirs.append(dev_icons)

        sys_icons = Path("/usr/share/g502-profile-manager/data/icons")
        if sys_icons.exists():
            icons_dirs.append(sys_icons)

        user_icons_dir = Path.home() / ".local/share/icons/hicolor"
        if user_icons_dir.exists():
            icons_dirs.append(user_icons_dir)

        display = Gdk.Display.get_default()
        if display:
            icon_theme = Gtk.IconTheme.get_for_display(display)
            for idir in icons_dirs:
                icon_theme.add_search_path(str(idir))

    def do_activate(self):
        if not self._window:
            repository = JsonProfileRepository()
            profile_manager = ProfileManager(repository=repository)
            catalog_service = ActionCatalogService()
            discovery_adapter = ApplicationDiscoveryAdapter()
            ratbag_adapter = RatbagDeviceAdapter()

            self._window = MainWindow(
                app=self,
                profile_manager=profile_manager,
                catalog_service=catalog_service,
                discovery_adapter=discovery_adapter,
                ratbag_adapter=ratbag_adapter,
                start_auto=True,
            )

        self._window.present()


def main():
    app = G502Application()
    return app.run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
