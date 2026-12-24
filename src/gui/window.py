"""
Main window of the G502 Profile Manager GUI (GTK4 + Libadwaita).
"""

from __future__ import annotations

import copy
import logging
import threading
from typing import Sequence

logger = logging.getLogger("g502.gui")

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, GLib, GObject, Gtk, Pango

from adapters.application_discovery_adapter import ApplicationDiscoveryAdapter
from adapters.notification_adapter import DesktopNotificationAdapter
from adapters.ratbag_adapter import RatbagDeviceAdapter
from adapters.systemd_adapter import SystemdServiceAdapter
from domain import Action, Application, Button, DEFAULT_VARIANT, DeviceVariant, DpiConfiguration, Profile, nearest_supported_dpi
from i18n import _, get_language, set_language, get_available_languages

REDDIT_COMMUNITY_URL = "https://www.reddit.com/r/G502MasterRace/comments/1wwvyk5/i_built_a_native_gtk4_libadwaita_profile_manager/"
GITHUB_ISSUES_URL = "https://github.com/TheLioN25/g502-profile-manager/issues"

from engine import AutomationEngine
from gui.dialogs import ActionPickerDialog, NewProfileDialog
from gui.mouse_diagram import G502MouseDiagram
from gui.tray import TrayIndicator
from services.action_catalog import ActionCatalogService
from services.profile_manager import ProfileManager
from storage import CorruptedProfileRepositoryError, ProfileConflictError, ProfileLockError

# Device, variant, supported DPIs and battery level, as read from the adapter
MouseStatus = tuple[str | None, DeviceVariant, list[int], int | None]

BUTTON_DEFINITIONS = [
    ("Side Buttons", [
        ("G5", "Button G5 (Front Side)", "go-next-symbolic"),
        ("G4", "Button G4 (Rear Side)", "go-previous-symbolic"),
        ("SNIPER", "SNIPER Button (Thumb / DPI Shift)", "crosshairs-symbolic"),
    ]),
    ("Top Buttons", [
        ("G7", "Button G7 (DPI Down)", "go-down-symbolic"),
        ("G8", "Button G8 (DPI Up)", "go-up-symbolic"),
        ("G9", "Button G9 (Profile Switch / Top)", "preferences-system-symbolic"),
    ]),
    ("Scroll Wheel", [
        ("MIDDLE", "Middle Click (Wheel)", "input-mouse-symbolic"),
        ("WHEEL_LEFT", "Wheel Tilt Left", "pan-start-symbolic"),
        ("WHEEL_RIGHT", "Wheel Tilt Right", "pan-end-symbolic"),
    ]),
    ("Primary Clicks", [
        ("LEFT", "Left Click", "input-mouse-symbolic"),
        ("RIGHT", "Right Click", "input-mouse-symbolic"),
    ]),
]

QUICK_COLORS = [
    ("#00E5FF", "Neon Cyan"),
    ("#0022FF", "Pure Electric Blue"),
    ("#FF0033", "Fury Red"),
    ("#00FF66", "Logitech Green"),
    ("#5500DD", "Royal Purple"),
    ("#FFCC00", "Amber"),
    ("#FFE5C8", "Neutral White (Calibrated)"),
    ("#FFFFFF", "Cool White"),
    ("#000000", "Off"),
]

LED_MODE_OPTIONS = [
    ("on", "Static"),
    ("breathing", "Breathing (Pulse)"),
    ("cycle", "Spectrum Cycle (Rainbow)"),
    ("off", "Off"),
]

QUICK_DPIS = [1500, 2500, 3800, 5000, 7000, 8500, 9000, 15000]


class MainWindow(Adw.ApplicationWindow):
    """
    Main profile configuration window for the Logitech G502 mouse family.
    """

    def __init__(
        self,
        app: Adw.Application,
        profile_manager: ProfileManager,
        catalog_service: ActionCatalogService,
        discovery_adapter: ApplicationDiscoveryAdapter,
        ratbag_adapter: RatbagDeviceAdapter | None = None,
        automation_engine: AutomationEngine | None = None,
        notification_adapter: DesktopNotificationAdapter | None = None,
        start_auto: bool = False,
        preview_hero_banner: bool = False,
        systemd_adapter: SystemdServiceAdapter | None = None,
    ):
        super().__init__(
            application=app,
            title="G502 Profile Manager",
            default_width=1240,
            default_height=780,
        )
        self.set_icon_name("io.github.thelion.G502ProfileManager")
        self.set_size_request(880, 560)

        self._profile_manager = profile_manager
        self._catalog_service = catalog_service
        self._discovery_adapter = discovery_adapter
        self._ratbag_adapter = ratbag_adapter or RatbagDeviceAdapter()
        self._systemd_adapter = systemd_adapter or SystemdServiceAdapter()
        initial_notif = True
        if hasattr(self._profile_manager, "get_notifications_enabled"):
            initial_notif = self._profile_manager.get_notifications_enabled()
        self._notification_adapter = notification_adapter or DesktopNotificationAdapter(
            enabled=initial_notif
        )
        self._preview_hero_banner: bool = preview_hero_banner
        self._current_variant: DeviceVariant = DEFAULT_VARIANT
        self._automation_engine: AutomationEngine | None = automation_engine
        self._auto_thread: threading.Thread | None = None
        # Apply and the desktop restore write to the mouse from their own threads: one at a time
        self._mouse_write_lock = threading.Lock()
        self._apply_running: bool = False  # Main thread only: an apply hasn't reported back yet
        self._mouse_status_refreshing: bool = False
        self._mouse_status_refresh_again: bool = False  # A focus arrived while a read was running
        # Every mouse read gets a ticket when it starts; only a newer ticket than the
        # one on screen is shown, so a slow read never overwrites a later one
        self._mouse_status_requested: int = 0
        self._mouse_status_shown: int = 0
        self._battery_level: int | None = None  # From the last mouse read shown; the tray reuses it
        self.connect("close-request", self._on_close_request)
        # The mouse may not be ready at startup: check again when the user comes back
        self.connect("notify::is-active", self._on_active_changed)

        self._selected_app: Application | None = None
        self._current_profile: Profile | None = None
        self._current_app_profiles: list[Profile] = []
        self._is_closing: bool = False
        self._updating_profile_dropdown: bool = False
        self._updating_lighting_ui: bool = False
        self._supported_dpis: list[int] = []
        self._dpi_before_edit: dict[str, int] = {}  # By profile id, until saved
        self._loaded_updated_at: dict[str, str] = {}  # By profile id, as read from storage
        self._app_rows: list[tuple[Gtk.ListBoxRow, Application]] = []
        self._configured_rows: list[tuple[Gtk.ListBoxRow, Application]] = []
        self._unconfigured_rows: list[tuple[Gtk.ListBoxRow, Application]] = []
        self._button_rows: dict[str, tuple[Adw.ActionRow, Gtk.Label]] = {}
        self._button_pref_groups: list[tuple[Adw.PreferencesGroup, str]] = []
        self._button_row_widgets: dict[str, tuple[Adw.ActionRow, Gtk.Label, Gtk.Button, str]] = {}

        # Initialize UI accent (Crimson / Cyan)
        self._current_theme_accent: str = "crimson"
        if hasattr(self._profile_manager, "get_theme_accent"):
            self._current_theme_accent = self._profile_manager.get_theme_accent()
        if self._current_theme_accent == "cyan":
            self.add_css_class("theme-cyan")
        else:
            self.add_css_class("theme-crimson")

        # Initialize system tray indicator
        try:
            self._tray = TrayIndicator(
                on_activate=self._on_tray_activate,
                on_toggle_auto=self._on_tray_toggle_auto,
            )
        except Exception as exc:
            logger.warning("Failed to initialize system tray indicator: %s", exc)
            self._tray = None

        # Toast container for visual notifications
        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        # Horizontal split structure (left and right panels)
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_position(320)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        self._toast_overlay.set_child(paned)

        # Build left panel (search bar and games list)
        left_panel = self._build_sidebar()
        paned.set_start_child(left_panel)

        # Build right panel (header, tabs, and configuration)
        right_panel = self._build_main_content()
        paned.set_end_child(right_panel)

        # Load initial data
        self._load_applications()
        self._refresh_mouse_status_in_background()  # The header says "Searching for mouse..." until it ends
        self._check_systemd_service_status()
        if start_auto and not self._auto_switch.get_active():
            self._auto_switch.set_active(True)

    # -------------------------------------------------------------------------
    # Left Panel: Games Sidebar
    # -------------------------------------------------------------------------
    def _build_sidebar(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.set_size_request(300, -1)

        # Sidebar header (without residual blue border)
        sidebar_header = Adw.HeaderBar()
        sidebar_header.add_css_class("sidebar-header")
        sidebar_header.set_show_end_title_buttons(False)
        self._sidebar_title = Adw.WindowTitle(title=_('My Games & Apps'), subtitle=_('Installed on system'))
        title = self._sidebar_title
        sidebar_header.set_title_widget(title)

        self._sidebar_refresh_btn = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text=_('Refresh library'))
        refresh_btn = self._sidebar_refresh_btn
        refresh_btn.connect("clicked", lambda _: self._load_applications(force_refresh=True))
        sidebar_header.pack_start(refresh_btn)
        box.append(sidebar_header)

        # Laser divider line above the games list (above Desktop / System)
        sidebar_top_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        sidebar_top_sep.add_css_class("laser-divider")
        box.append(sidebar_top_sep)

        # Interactive vertical paned divider to resize the configured games box
        sidebar_paned = Gtk.Paned(orientation=Gtk.Orientation.VERTICAL)
        sidebar_paned.set_vexpand(True)
        sidebar_paned.set_hexpand(True)
        sidebar_paned.set_position(260)  # Comfortable initial position, freely draggable via the red line
        sidebar_paned.set_shrink_start_child(False)
        sidebar_paned.set_shrink_end_child(False)
        sidebar_paned.set_resize_start_child(True)
        sidebar_paned.set_resize_end_child(True)

        # 1. Top Section: Configured Profiles (resizable top child)
        configured_scrolled = Gtk.ScrolledWindow()
        configured_scrolled.set_vexpand(True)
        configured_scrolled.set_hexpand(True)

        self._configured_list_box = Gtk.ListBox()
        self._configured_list_box.add_css_class("navigation-sidebar")
        self._configured_list_box.connect("row-selected", self._on_configured_row_selected)
        configured_scrolled.set_child(self._configured_list_box)
        sidebar_paned.set_start_child(configured_scrolled)

        # 2. Bottom Section: Search bar and unconfigured applications
        lower_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        # 3. Search bar for available applications
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        search_box.set_margin_start(12)
        search_box.set_margin_end(12)
        search_box.set_margin_top(6)
        search_box.set_margin_bottom(6)

        self._app_search_entry = Gtk.SearchEntry(placeholder_text=_('Search game or app...'))
        self._app_search_entry.set_hexpand(True)
        self._app_search_entry.connect("search-changed", self._on_app_search_changed)
        search_box.append(self._app_search_entry)
        lower_box.append(search_box)

        # 4. Bottom Section: Unconfigured applications
        unconfigured_scrolled = Gtk.ScrolledWindow()
        unconfigured_scrolled.set_vexpand(True)
        unconfigured_scrolled.set_hexpand(True)

        self._unconfigured_list_box = Gtk.ListBox()
        self._unconfigured_list_box.add_css_class("navigation-sidebar")
        self._unconfigured_list_box.connect("row-selected", self._on_unconfigured_row_selected)
        unconfigured_scrolled.set_child(self._unconfigured_list_box)
        lower_box.append(unconfigured_scrolled)

        sidebar_paned.set_end_child(lower_box)
        box.append(sidebar_paned)

        # Keep reference for compatibility
        self._app_list_box = self._configured_list_box

        return box

    # -------------------------------------------------------------------------
    # Right Panel: Main Content
    # -------------------------------------------------------------------------
    def _build_main_content(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)

        # Main panel HeaderBar
        self._main_header = Adw.HeaderBar()
        self._window_title = Adw.WindowTitle(title=_("G502 Profile Manager"), subtitle=_('Select an application'))
        self._main_header.set_title_widget(self._window_title)

        # Mouse status indicator
        self._mouse_status_label = Gtk.Label(label=_('Searching for mouse...'))
        self._mouse_status_label.set_margin_end(8)
        self._main_header.pack_start(self._mouse_status_label)

        # Visual separator
        header_sep = Gtk.Separator(orientation=Gtk.Orientation.VERTICAL)
        header_sep.set_margin_start(4)
        header_sep.set_margin_end(6)
        self._main_header.pack_start(header_sep)

        # Game Auto-Detection Switch
        self._auto_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._auto_box.add_css_class("auto-switch-box")
        self._auto_box.set_tooltip_text(_('Automatic profile switching based on active game or application'))

        auto_icon = Gtk.Image.new_from_icon_name("media-flash-symbolic")
        self._auto_box.append(auto_icon)

        self._auto_label = Gtk.Label(label=_('Auto-Profile'))
        auto_label = self._auto_label
        auto_label.add_css_class("auto-switch-label")
        self._auto_box.append(auto_label)

        self._auto_switch = Gtk.Switch()
        self._auto_switch.set_valign(Gtk.Align.CENTER)
        self._auto_switch.connect("notify::active", self._on_auto_switch_toggled)
        self._auto_box.append(self._auto_switch)

        self._main_header.pack_start(self._auto_box)

        # Apply to Mouse button
        self._apply_mouse_btn = Gtk.Button(label=_('Apply to Mouse'), tooltip_text=_('Write profile directly to mouse hardware'))
        self._apply_mouse_btn.add_css_class("suggested-action")
        self._apply_mouse_btn.connect("clicked", self._on_apply_to_mouse_clicked)

        # Save button
        self._save_btn = Gtk.Button(label=_('Save'), tooltip_text=_('Save profile changes'))
        self._save_btn.connect("clicked", self._on_save_profile_clicked)

        # Profile Management Controls
        profile_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        profile_controls.set_margin_end(6)

        self._profile_string_list = Gtk.StringList.new([])
        self._profile_dropdown = Gtk.DropDown.new(self._profile_string_list, None)
        self._profile_dropdown.set_tooltip_text(_('Select profile for this game'))
        self._profile_dropdown.connect("notify::selected", self._on_profile_dropdown_changed)
        profile_controls.append(self._profile_dropdown)

        self._new_profile_btn = Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_('Create new profile'))
        self._new_profile_btn.connect("clicked", self._on_new_profile_clicked)
        profile_controls.append(self._new_profile_btn)

        self._profile_menu_btn = Gtk.MenuButton(icon_name="view-more-symbolic", tooltip_text=_('Profile options'))
        self._profile_popover = Gtk.Popover()
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pop_box.set_margin_top(6)
        pop_box.set_margin_bottom(6)
        pop_box.set_margin_start(6)
        pop_box.set_margin_end(6)

        self._set_def_btn = Gtk.Button(label=_('⭐ Set as Default'))
        set_def_btn = self._set_def_btn
        set_def_btn.add_css_class("flat")
        set_def_btn.connect("clicked", self._on_set_default_profile_clicked)
        pop_box.append(set_def_btn)

        self._dup_btn = Gtk.Button(label=_('📋 Duplicate Profile'))
        dup_btn = self._dup_btn
        dup_btn.add_css_class("flat")
        dup_btn.connect("clicked", self._on_duplicate_profile_clicked)
        pop_box.append(dup_btn)

        self._del_btn = Gtk.Button(label=_('🗑️ Delete Profile'))
        del_btn = self._del_btn
        del_btn.add_css_class("flat")
        del_btn.add_css_class("destructive-action")
        del_btn.connect("clicked", self._on_delete_profile_clicked)
        pop_box.append(del_btn)

        self._profile_popover.set_child(pop_box)
        self._profile_menu_btn.set_popover(self._profile_popover)
        profile_controls.append(self._profile_menu_btn)

        # Language selector (ES / EN)
        self._lang_menu_btn = Gtk.MenuButton(
            icon_name="preferences-desktop-locale-symbolic",
            tooltip_text=_('Change language'),
        )
        self._lang_popover = Gtk.Popover()
        lang_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        lang_box.set_margin_top(6)
        lang_box.set_margin_bottom(6)
        lang_box.set_margin_start(6)
        lang_box.set_margin_end(6)

        lang_es_btn = Gtk.Button(label="🇪🇸 Español")
        lang_es_btn.add_css_class("flat")
        lang_es_btn.connect("clicked", lambda _: self._on_change_language("es"))
        lang_box.append(lang_es_btn)

        lang_en_btn = Gtk.Button(label="🇺🇸 English")
        lang_en_btn.add_css_class("flat")
        lang_en_btn.connect("clicked", lambda _: self._on_change_language("en"))
        lang_box.append(lang_en_btn)

        self._lang_popover.set_child(lang_box)
        self._lang_menu_btn.set_popover(self._lang_popover)

        # Theme / UI Accent selector (Crimson / Cyan)
        self._theme_menu_btn = Gtk.MenuButton(
            icon_name="color-select-symbolic",
            tooltip_text=_('Interface / Energy Accent'),
        )
        self._theme_popover = Gtk.Popover()
        theme_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        theme_box.set_margin_top(6)
        theme_box.set_margin_bottom(6)
        theme_box.set_margin_start(6)
        theme_box.set_margin_end(6)

        crimson_btn = Gtk.Button(label=_('🔴 Crimson'))
        crimson_btn.add_css_class("flat")
        crimson_btn.connect("clicked", lambda _: self._on_change_theme_accent("crimson"))
        theme_box.append(crimson_btn)

        cyan_btn = Gtk.Button(label=_('🌐 Cyan'))
        cyan_btn.add_css_class("flat")
        cyan_btn.connect("clicked", lambda _: self._on_change_theme_accent("cyan"))
        theme_box.append(cyan_btn)

        self._theme_popover.set_child(theme_box)
        self._theme_menu_btn.set_popover(self._theme_popover)

        # OSD Notifications button (Enable / Mute)
        self._notif_btn = Gtk.ToggleButton()
        self._notif_btn.add_css_class("flat")
        initial_notif_active = self._notification_adapter.enabled
        self._notif_btn.set_active(initial_notif_active)
        self._update_notif_btn_state(initial_notif_active)
        self._notif_btn.connect("toggled", self._on_notif_btn_toggled)

        self._main_header.pack_end(self._lang_menu_btn)
        self._main_header.pack_end(self._theme_menu_btn)
        self._main_header.pack_end(self._notif_btn)
        self._main_header.pack_end(self._apply_mouse_btn)
        self._main_header.pack_end(self._save_btn)
        self._main_header.pack_end(profile_controls)

        box.append(self._main_header)

        # Corrupted repository banner (persistent alert)
        self._corrupt_banner = Adw.Banner(title="", revealed=False)
        box.append(self._corrupt_banner)

        # View switcher bar (ViewSwitcher)
        self._view_stack = Adw.ViewStack()
        self._view_stack.set_vexpand(True)

        switcher_bar = Adw.ViewSwitcher(
            stack=self._view_stack,
            policy=Adw.ViewSwitcherPolicy.WIDE,
        )
        switcher_bar.set_margin_top(6)
        switcher_bar.set_margin_bottom(6)
        box.append(switcher_bar)

        # Horizontal laser divider below the tabs block
        switcher_sep = Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL)
        switcher_sep.add_css_class("laser-divider")
        box.append(switcher_sep)

        # 1. Buttons View
        buttons_view = self._build_buttons_view()
        self._buttons_stack_page = self._view_stack.add_titled_with_icon(
            buttons_view,
            "buttons",
            _('Buttons'),
            "input-mouse-symbolic",
        )

        # 2. Performance (DPI) View
        perf_view = self._build_performance_view()
        self._perf_stack_page = self._view_stack.add_titled_with_icon(
            perf_view,
            "performance",
            _('Performance (DPI)'),
            "speedometer-symbolic",
        )

        # 3. Lighting (RGB LED) View
        lighting_view = self._build_lighting_view()
        self._lighting_stack_page = self._view_stack.add_titled_with_icon(
            lighting_view,
            "lighting",
            _('LED Lighting'),
            "weather-clear-symbolic",
        )

        box.append(self._view_stack)
        return box

    # -------------------------------------------------------------------------
    # Content Views: Buttons (Visual Diagram + Preferences List)
    # -------------------------------------------------------------------------
    def _build_buttons_view(self) -> Gtk.Widget:
        paned = Gtk.Paned(orientation=Gtk.Orientation.HORIZONTAL)
        paned.set_margin_start(16)
        paned.set_margin_end(16)
        paned.set_margin_top(12)
        paned.set_margin_bottom(12)
        paned.set_position(520)
        paned.set_shrink_start_child(False)
        paned.set_shrink_end_child(False)
        paned.set_resize_start_child(True)
        paned.set_resize_end_child(True)

        # Left Column: Logitech G502 HERO Visual Diagram
        diagram_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        diagram_box.set_size_request(380, -1)
        diagram_box.set_hexpand(True)
        diagram_box.set_vexpand(True)
        diagram_box.add_css_class("card")

        diagram_header = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        diagram_header.set_margin_start(16)
        diagram_header.set_margin_end(16)
        diagram_header.set_margin_top(12)
        diagram_header.set_margin_bottom(4)

        self._diagram_title = Gtk.Label(label=_('Interactive G502 Diagram'), xalign=0)
        diagram_title = self._diagram_title
        diagram_title.add_css_class("heading")
        self._diagram_subtitle = Gtk.Label(label=_('Click any mouse button to assign an action'), xalign=0)
        diagram_subtitle = self._diagram_subtitle
        diagram_subtitle.add_css_class("caption")
        diagram_subtitle.add_css_class("dim-label")

        diagram_header.append(diagram_title)
        diagram_header.append(diagram_subtitle)
        diagram_box.append(diagram_header)

        self._mouse_diagram = G502MouseDiagram(on_button_clicked=self._open_assign_dialog)
        self._mouse_diagram.set_hexpand(True)
        self._mouse_diagram.set_vexpand(True)
        diagram_box.append(self._mouse_diagram)
        paned.set_start_child(diagram_box)

        # Right Column: Button Preferences List
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        scrolled.set_min_content_width(360)
        scrolled.set_margin_start(12)

        pref_page = Adw.PreferencesPage()
        scrolled.set_child(pref_page)

        self._button_pref_groups.clear()
        self._button_row_widgets.clear()

        for group_title, buttons in BUTTON_DEFINITIONS:
            group = Adw.PreferencesGroup(title=_(group_title))
            self._button_pref_groups.append((group, group_title))
            pref_page.add(group)

            for btn_id, btn_name, icon_name in buttons:
                row = Adw.ActionRow(title=_(btn_name), subtitle=f"ID: {btn_id}")
                row.set_title_lines(1)
                row.set_subtitle_lines(1)
                row.add_prefix(Gtk.Image.new_from_icon_name(icon_name))

                # Hovering over the row highlights the button on the mouse diagram
                motion = Gtk.EventControllerMotion()
                motion.connect("enter", lambda _c, _x, _y, bid=btn_id: self._mouse_diagram.highlight_button(bid))
                motion.connect("leave", lambda _c, bid=btn_id: self._mouse_diagram.highlight_button(None))
                row.add_controller(motion)

                # Chip showing the assigned action
                chip = Gtk.Label(label=_('Unassigned'))
                chip.add_css_class("action-chip-empty")
                chip.set_valign(Gtk.Align.CENTER)
                chip.set_ellipsize(Pango.EllipsizeMode.END)
                chip.set_max_width_chars(18)
                row.add_suffix(chip)

                # Button to assign/change
                assign_btn = Gtk.Button(label=_('Change'))
                assign_btn.set_valign(Gtk.Align.CENTER)
                assign_btn.connect("clicked", lambda _b, bid=btn_id, bname=btn_name: self._open_assign_dialog(bid, bname))
                row.add_suffix(assign_btn)

                group.add(row)
                self._button_rows[btn_id] = (row, chip)
                self._button_row_widgets[btn_id] = (row, chip, assign_btn, btn_name)

        # Community Support Banner / Card for the Logitech family
        self._community_group = Adw.PreferencesGroup()
        self._community_group.set_title(_('Community and Calibration'))
        self._community_group.set_margin_top(24)
        self._community_group.set_margin_bottom(12)

        self._community_banner = Adw.Banner(
            title=_('Experimental support: Help us calibrate this model by reporting any anomalies.')
        )
        self._community_banner.set_button_label(_('Give Feedback / Report'))
        self._community_banner.connect("button-clicked", self._on_report_community_issue)
        self._community_banner.add_css_class("community-banner-card")
        self._community_banner.set_revealed(False)
        self._community_group.add(self._community_banner)
        self._community_group.set_visible(False)
        pref_page.add(self._community_group)

        paned.set_end_child(scrolled)
        return paned

    # -------------------------------------------------------------------------
    # Content Views: Performance (DPI)
    # -------------------------------------------------------------------------
    def _build_performance_view(self) -> Gtk.Widget:
        scrolled = Gtk.ScrolledWindow()
        pref_page = Adw.PreferencesPage()
        scrolled.set_child(pref_page)

        self._dpi_group = Adw.PreferencesGroup(
            title=_('HERO 25K Sensor Sensitivity'),
            description=_('Adjust dots per inch (DPI) for precise aiming'),
        )
        dpi_group = self._dpi_group
        pref_page.add(dpi_group)

        # Row with large current value
        self._dpi_row = Adw.ActionRow(title=_('Primary Sensitivity'))
        dpi_row = self._dpi_row
        self._dpi_entry = Gtk.Entry(text="8000", max_length=5, width_chars=5, max_width_chars=5, xalign=1.0)
        self._dpi_entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self._dpi_entry.add_css_class("dpi-value-label")
        self._dpi_entry.set_valign(Gtk.Align.CENTER)
        self._dpi_entry.connect("activate", lambda _entry: self._commit_dpi_entry())
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _controller: self._commit_dpi_entry())
        self._dpi_entry.add_controller(focus)
        dpi_row.add_suffix(self._dpi_entry)
        dpi_unit_label = Gtk.Label(label="DPI")
        dpi_unit_label.add_css_class("dpi-value-label")
        dpi_row.add_suffix(dpi_unit_label)
        dpi_group.add(dpi_row)

        # DPI Slider
        slider_row = Adw.PreferencesRow()
        slider_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        slider_box.set_margin_start(16)
        slider_box.set_margin_end(16)
        slider_box.set_margin_top(12)
        slider_box.set_margin_bottom(12)

        self._dpi_adjustment = Gtk.Adjustment(value=8000, lower=100, upper=25600, step_increment=50, page_increment=500)
        self._dpi_scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self._dpi_adjustment)
        self._dpi_scale.set_digits(0)
        self._dpi_scale.set_hexpand(True)
        self._dpi_scale.connect("value-changed", self._on_dpi_slider_changed)
        slider_box.append(self._dpi_scale)

        # Quick DPI preset buttons
        preset_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        preset_box.set_halign(Gtk.Align.CENTER)
        for dpi in QUICK_DPIS:
            btn = Gtk.Button(label=f"{dpi}")
            btn.connect("clicked", self._make_quick_dpi_handler(dpi))
            preset_box.append(btn)
        slider_box.append(preset_box)

        slider_row.set_child(slider_box)
        dpi_group.add(slider_row)

        # DPI Shift / Sniper
        self._shift_group = Adw.PreferencesGroup(
            title=_('Sniper Button Sensitivity (DPI Shift)'),
            description=_('Temporary sensitivity activated while holding the thumb button'),
        )
        shift_group = self._shift_group
        pref_page.add(shift_group)

        self._shift_row = Adw.ActionRow(title=_('Sniper DPI'))
        shift_row = self._shift_row
        self._shift_dpi_adjustment = Gtk.Adjustment(value=400, lower=100, upper=25600, step_increment=50)
        self._shift_dpi_spin = Gtk.SpinButton(adjustment=self._shift_dpi_adjustment)
        self._shift_dpi_spin.set_valign(Gtk.Align.CENTER)
        self._shift_dpi_spin.connect("value-changed", self._on_shift_dpi_changed)
        shift_row.add_suffix(self._shift_dpi_spin)
        shift_group.add(shift_row)

        return scrolled

    # -------------------------------------------------------------------------
    # Content Views: LED Lighting
    # -------------------------------------------------------------------------
    def _build_lighting_view(self) -> Gtk.Widget:
        scrolled = Gtk.ScrolledWindow()
        pref_page = Adw.PreferencesPage()
        scrolled.set_child(pref_page)

        led_group = Adw.PreferencesGroup(
            title=_('LIGHTSYNC RGB Lighting'),
            description=_('Customize the mode, color, and effects of the G logo and DPI indicator'),
        )
        self._led_group = led_group
        pref_page.add(led_group)

        # 1. Lighting Mode Selector
        self._led_mode_row = Adw.ComboRow(title=_('Lighting Effect'))
        mode_strings = [_(name) for _mid, name in LED_MODE_OPTIONS]
        self._led_mode_row.set_model(Gtk.StringList.new(mode_strings))
        self._led_mode_row.connect("notify::selected", self._on_led_mode_row_changed)
        led_group.add(self._led_mode_row)

        # 2. Current color row and interactive picker
        self._color_row = Adw.ActionRow(
            title=_('Lighting Color'),
            subtitle=_('Click the sample to open the palette or enter the hex code'),
        )

        self._color_dialog = Gtk.ColorDialog()
        self._color_dialog.set_with_alpha(False)
        self._color_dialog_btn = Gtk.ColorDialogButton(dialog=self._color_dialog)
        self._color_dialog_btn.set_valign(Gtk.Align.CENTER)
        self._color_dialog_btn.set_tooltip_text(_('Interactive color picker'))
        self._color_dialog_btn.connect("notify::rgba", self._on_color_dialog_rgba_changed)
        self._color_row.add_suffix(self._color_dialog_btn)
        self._color_preview = self._color_dialog_btn

        self._color_hex_entry = Gtk.Entry(text="#00E5FF", max_length=7, width_chars=9)
        self._color_hex_entry.set_valign(Gtk.Align.CENTER)
        self._color_hex_entry.connect("changed", self._on_color_hex_changed)
        self._color_row.add_suffix(self._color_hex_entry)
        led_group.add(self._color_row)

        # 3. Quick color presets (calibrated for G502 HERO)
        self._palette_row = Adw.PreferencesRow()
        palette_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        palette_box.set_margin_start(16)
        palette_box.set_margin_end(16)
        palette_box.set_margin_top(12)
        palette_box.set_margin_bottom(12)

        self._palette_label = Gtk.Label(label=_('Calibrated G502 Colors:'), xalign=0)
        self._palette_label.add_css_class("dim-label")
        palette_box.append(self._palette_label)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_box.set_halign(Gtk.Align.START)
        for hex_code, name in QUICK_COLORS:
            btn = Gtk.Button(tooltip_text=f"{_(name)} ({hex_code})")
            btn.add_css_class("quick-color-btn")

            # Colored swatch inside the button
            swatch = Gtk.Box()
            swatch.set_size_request(24, 24)
            self._apply_box_background(swatch, hex_code)
            btn.set_child(swatch)

            btn.connect("clicked", self._make_quick_color_handler(hex_code))
            btn_box.append(btn)

        palette_box.append(btn_box)
        self._palette_row.set_child(palette_box)
        led_group.add(self._palette_row)

        # 4. Effect Speed / Duration (for Breathing and Color Cycle)
        self._duration_row = Adw.ActionRow(
            title=_('Effect Speed'),
            subtitle=_('Duration of each pulse or color cycle'),
        )
        self._duration_display_label = Gtk.Label(label="2.0 s (2000 ms)")
        self._duration_display_label.set_valign(Gtk.Align.CENTER)
        self._duration_display_label.add_css_class("dim-label")
        self._duration_row.add_suffix(self._duration_display_label)
        led_group.add(self._duration_row)

        self._duration_slider_row = Adw.PreferencesRow()
        duration_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        duration_box.set_margin_start(16)
        duration_box.set_margin_end(16)
        duration_box.set_margin_top(12)
        duration_box.set_margin_bottom(12)

        self._duration_adjustment = Gtk.Adjustment(
            value=2000,
            lower=500,
            upper=10000,
            step_increment=100,
            page_increment=500,
        )
        self._duration_scale = Gtk.Scale(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self._duration_adjustment,
        )
        self._duration_scale.set_digits(0)
        self._duration_scale.set_hexpand(True)
        self._duration_scale.connect("value-changed", self._on_duration_slider_changed)
        duration_box.append(self._duration_scale)

        # Speed preset buttons
        duration_presets_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        duration_presets_box.set_halign(Gtk.Align.CENTER)
        self._duration_preset_buttons = []
        speed_presets = [
            (1000, "1s (Fast)"),
            (2000, "2s (Normal)"),
            (3000, "3s (Smooth)"),
            (5000, "5s (Slow)"),
            (10000, "10s (Relax)"),
        ]
        for ms, label_text in speed_presets:
            d_btn = Gtk.Button(label=_(label_text))
            d_btn.connect("clicked", self._make_quick_duration_handler(ms))
            duration_presets_box.append(d_btn)
            self._duration_preset_buttons.append((d_btn, label_text))
        duration_box.append(duration_presets_box)

        self._duration_slider_row.set_child(duration_box)
        led_group.add(self._duration_slider_row)

        self._update_color_preview("#00E5FF")
        self._update_lighting_sensitivity("on")
        return scrolled

    # -------------------------------------------------------------------------
    # Data and Event Logic
    # -------------------------------------------------------------------------
    def _create_app_row(self, app: Application, is_configured: bool) -> Gtk.ListBoxRow:
        row = Gtk.ListBoxRow()
        hbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hbox.set_margin_start(12)
        hbox.set_margin_end(12)
        hbox.set_margin_top(8)
        hbox.set_margin_bottom(8)

        icon_name = (
            "user-desktop-symbolic"
            if app.application_id == "desktop:general"
            else "application-x-executable-symbolic"
        )
        icon = Gtk.Image.new_from_icon_name(icon_name)
        hbox.append(icon)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        display_name = _(app.name) if app.application_id == "desktop:general" else app.name
        name_label = Gtk.Label(label=display_name, xalign=0)
        name_label.set_ellipsize(3)  # PANGO_ELLIPSIZE_END
        name_label.add_css_class("heading")
        vbox.append(name_label)

        id_label = Gtk.Label(label=app.application_id, xalign=0)
        id_label.add_css_class("caption")
        id_label.add_css_class("dim-label")
        vbox.append(id_label)
        hbox.append(vbox)

        if is_configured:
            badge = Gtk.Label(label=_('Configured'))
            badge.add_css_class("app-badge-preset")
            badge.set_valign(Gtk.Align.CENTER)
            badge.set_hexpand(True)
            badge.set_halign(Gtk.Align.END)
            hbox.append(badge)

        row.set_child(hbox)
        return row

    def _check_corrupted_repository_status(self) -> bool:
        """Checks whether the profile repository is corrupted and updates the GUI state."""
        is_corrupt = getattr(self._profile_manager, "is_corrupted", False)
        if is_corrupt:
            backup_path = getattr(self._profile_manager, "corrupt_backup_path", None)
            if backup_path:
                msg = _('Profiles file corrupted. Read-only mode enabled. Backup at: {path}').format(path=backup_path)
            else:
                msg = _('Profiles file corrupted. Read-only mode enabled.')
            self._corrupt_banner.set_title(msg)
            self._corrupt_banner.set_revealed(True)
            self._save_btn.set_sensitive(False)
            self._new_profile_btn.set_sensitive(False)
            self._set_def_btn.set_sensitive(False)
            self._dup_btn.set_sensitive(False)
            self._del_btn.set_sensitive(False)
        return is_corrupt

    def _load_applications(
        self,
        select_app_id: str | None = None,
        force_refresh: bool = False,
        select_profile_id: str | None = None,
        show_sync_toast: bool = True,
    ):
        """Discovers installed games and organizes configured (top) and unconfigured (bottom) sections."""
        self._check_corrupted_repository_status()
        while child := self._configured_list_box.get_first_child():
            self._configured_list_box.remove(child)
        while child := self._unconfigured_list_box.get_first_child():
            self._unconfigured_list_box.remove(child)

        self._app_rows.clear()
        self._configured_rows.clear()
        self._unconfigured_rows.clear()

        apps = self._discovery_adapter.discover_all_applications(force_refresh=force_refresh)
        self._catalog_service.sync_with_installed_applications(apps)

        selected_row_to_activate = None
        first_configured_row = None
        first_unconfigured_row = None

        for app in apps:
            existing = self._profile_manager.get_active_profile_for_application(app.application_id)
            is_configured = existing is not None or app.application_id == "desktop:general"

            row = self._create_app_row(app, is_configured=is_configured)

            if is_configured:
                self._configured_list_box.append(row)
                self._configured_rows.append((row, app))
                if first_configured_row is None:
                    first_configured_row = row
            else:
                self._unconfigured_list_box.append(row)
                self._unconfigured_rows.append((row, app))
                if first_unconfigured_row is None:
                    first_unconfigured_row = row

            self._app_rows.append((row, app))

            if select_app_id and app.application_id == select_app_id:
                selected_row_to_activate = (row, is_configured)

        self._pending_profile_id_to_select = select_profile_id if selected_row_to_activate else None
        try:
            if selected_row_to_activate:
                row, is_conf = selected_row_to_activate
                if is_conf:
                    self._configured_list_box.select_row(row)
                else:
                    self._unconfigured_list_box.select_row(row)
            elif first_configured_row:
                self._configured_list_box.select_row(first_configured_row)
            elif first_unconfigured_row:
                self._unconfigured_list_box.select_row(first_unconfigured_row)
        finally:
            self._pending_profile_id_to_select = None

        if show_sync_toast:
            self._show_toast(_('Application library synchronized'))

    def _on_configured_row_selected(self, _box, row: Gtk.ListBoxRow | None):
        if not row:
            return
        self._unconfigured_list_box.unselect_all()
        for r, app in self._configured_rows:
            if r == row:
                pending_pid = getattr(self, "_pending_profile_id_to_select", None)
                self._select_application(app, select_profile_id=pending_pid)
                break

    def _on_unconfigured_row_selected(self, _box, row: Gtk.ListBoxRow | None):
        if not row:
            return
        self._configured_list_box.unselect_all()
        for r, app in self._unconfigured_rows:
            if r == row:
                pending_pid = getattr(self, "_pending_profile_id_to_select", None)
                self._select_application(app, select_profile_id=pending_pid)
                break

    def _on_app_row_selected(self, _box, row: Gtk.ListBoxRow | None):
        if not row:
            return
        for r, app in self._app_rows:
            if r == row:
                self._select_application(app)
                break

    def _select_application(self, app: Application, select_profile_id: str | None = None):
        self._selected_app = app
        display_name = _(app.name) if app.application_id == "desktop:general" else app.name
        self._window_title.set_title(display_name)
        self._window_title.set_subtitle(f"ID: {app.application_id}")
        self._populate_profiles_dropdown(app.application_id, select_profile_id=select_profile_id)

    def select_application_by_id(self, app_id: str, profile_id: str | None = None) -> bool:
        """Selects an application by ID in the sidebar and loads its profile into the UI."""
        target_row = None
        target_app = None
        is_configured = False

        for row, app in self._configured_rows:
            if app.application_id == app_id:
                target_row = row
                target_app = app
                is_configured = True
                break

        if not target_app:
            for row, app in self._unconfigured_rows:
                if app.application_id == app_id:
                    target_row = row
                    target_app = app
                    is_configured = False
                    break

        if not target_app:
            return False

        self._pending_profile_id_to_select = profile_id

        if is_configured:
            self._unconfigured_list_box.unselect_all()
            self._configured_list_box.select_row(target_row)
        else:
            self._configured_list_box.unselect_all()
            self._unconfigured_list_box.select_row(target_row)

        if not self._selected_app or self._selected_app.application_id != app_id or (profile_id and self._current_profile and self._current_profile.id != profile_id):
            self._select_application(target_app, select_profile_id=profile_id)

        self._pending_profile_id_to_select = None
        return True

    def _populate_profiles_dropdown(
        self, application_id: str, select_profile_id: str | None = None, keep_edits: bool = False
    ):
        """Populates the profiles dropdown associated with the application.

        With keep_edits, profiles edited in the window stay as they are instead of
        being replaced by the stored ones.
        """
        self._updating_profile_dropdown = True
        try:
            profiles = list(self._profile_manager.get_profiles_for_application(application_id))
            if not profiles:
                if getattr(self._profile_manager, "is_corrupted", False):
                    self._current_app_profiles = []
                    string_list = Gtk.StringList.new([_('Corrupted repository (Read-only)')])
                    self._profile_dropdown.set_model(string_list)
                    self._profile_dropdown.set_selected(0)
                    return
                app_label = _(self._selected_app.name) if self._selected_app and self._selected_app.application_id == "desktop:general" else (self._selected_app.name if self._selected_app else _('Game'))
                default_name = f"{app_label} {_('Profile')}"
                new_p = self._profile_manager.create_profile(
                    name=default_name,
                    application_id=application_id,
                    dpi=8000,
                    led_color="#00E5FF",
                    led_mode="on",
                    led_duration=None,
                )
                profiles = [new_p]

            loaded_updated_at = {p.id: p.updated_at for p in profiles}
            if keep_edits:
                edited = {
                    p.id: p
                    for p in self._current_app_profiles
                    if p.id in loaded_updated_at and p.updated_at != self._loaded_updated_at[p.id]
                }
                profiles = [edited.get(p.id, p) for p in profiles]
                # Keep the timestamp they were read with, so saving still detects outside changes
                loaded_updated_at.update({pid: self._loaded_updated_at[pid] for pid in edited})

            self._current_app_profiles = profiles
            self._loaded_updated_at = loaded_updated_at
            default_p = self._profile_manager.get_default_profile(application_id)
            default_id = default_p.id if default_p else profiles[0].id

            string_list = Gtk.StringList.new([])
            target_id = select_profile_id or default_id
            selected_idx = 0

            for idx, p in enumerate(profiles):
                is_default = (p.id == default_id)
                display_name = f"⭐ {p.name}" if is_default else p.name
                string_list.append(display_name)
                if p.id == target_id:
                    selected_idx = idx

            self._profile_dropdown.set_model(string_list)
            self._profile_dropdown.set_selected(selected_idx)

            active_profile = profiles[selected_idx]
            self._load_profile_into_ui(active_profile)
        finally:
            self._updating_profile_dropdown = False

    def _load_profile_into_ui(self, profile: Profile):
        """Loads a profile's data into all UI widgets."""
        # Update UI fields. DPI controls are moved while no profile is current, so that
        # loading never rewrites the stored values (or the modification timestamp)
        self._current_profile = None
        self._dpi_adjustment.set_value(profile.dpi.dpi)
        if profile.dpi.shift_dpi:
            self._shift_dpi_adjustment.set_value(profile.dpi.shift_dpi)
        self._current_profile = profile
        self._dpi_entry.set_text(str(profile.dpi.dpi))
        self._update_dpi_hint()

        self._updating_lighting_ui = True
        try:
            mode = getattr(profile, "led_mode", "on")
            mode_idx = 0
            for idx, (m, _mname) in enumerate(LED_MODE_OPTIONS):
                if m == mode:
                    mode_idx = idx
                    break
            self._led_mode_row.set_selected(mode_idx)

            duration = getattr(profile, "led_duration", None) or 2000
            self._duration_adjustment.set_value(duration)
            self._duration_display_label.set_text(f"{duration/1000:.1f} s ({int(duration)} ms)")

            if profile.led_color:
                self._color_hex_entry.set_text(profile.led_color)
                self._update_color_preview(profile.led_color)

            self._update_lighting_sensitivity(mode)
        finally:
            self._updating_lighting_ui = False

        # Update buttons and vector diagram
        self._refresh_button_assignments()
        self._sync_tray()

    def _refresh_button_assignments(self):
        if not self._current_profile:
            return

        for btn_id, (_row, chip) in self._button_rows.items():
            assignment = self._current_profile.get_assignment_for_button(btn_id)
            if assignment:
                action = assignment.action
                text = f"{action.name} [{action.binding_value}]"
                chip.set_text(text)
                chip.set_tooltip_text(text)
                chip.remove_css_class("action-chip-empty")
                chip.add_css_class("action-chip")
            else:
                chip.set_text(_('Unassigned'))
                chip.set_tooltip_text(_('No action assigned'))
                chip.remove_css_class("action-chip")
                chip.add_css_class("action-chip-empty")

        if hasattr(self, "_mouse_diagram"):
            self._mouse_diagram.set_profile(self._current_profile)

    def _open_assign_dialog(self, btn_id: str, btn_name: str):
        if not self._selected_app or not self._current_profile:
            return

        categories = self._catalog_service.get_categories_for_application(self._selected_app.application_id)
        assignment = self._current_profile.get_assignment_for_button(btn_id)
        current_action = assignment.action if assignment else None

        def on_action_selected(action: Action | None):
            if action:
                self._current_profile.assign(Button(button_id=btn_id, name=btn_name), action)
                self._show_toast(_("Assigned '{action}' to {button}").format(action=action.name, button=_(btn_name)))
            else:
                self._current_profile.unassign_button(btn_id)
                self._show_toast(_('Removed assignment from {button}').format(button=_(btn_name)))
            self._refresh_button_assignments()

        dialog = ActionPickerDialog(
            parent_window=self,
            button_id=btn_id,
            button_name=_(btn_name),
            app_id=self._selected_app.application_id,
            app_name=self._selected_app.name,
            categories=categories,
            current_action=current_action,
            on_action_selected=on_action_selected,
        )
        dialog.present()

    def _on_dpi_slider_changed(self, adjustment: Gtk.Adjustment):
        val = int(adjustment.get_value())
        self._dpi_entry.set_text(str(val))
        if self._current_profile:
            self._dpi_before_edit.setdefault(self._current_profile.id, self._current_profile.dpi.dpi)
            self._current_profile.set_dpi(DpiConfiguration(val, self._current_profile.dpi.shift_dpi))
            self._update_dpi_hint()

    def _usable_dpis(self) -> list[int]:
        upper = self._dpi_adjustment.get_upper()
        return [dpi for dpi in self._supported_dpis if dpi <= upper]

    def _dpi_on_mouse(self, profile: Profile) -> int:
        """DPI the engine sent for this profile in auto mode, or the one the mouse would use."""
        if self._automation_engine and self._auto_switch.get_active():
            sent_dpi = self._automation_engine.sent_dpi(profile.id)
            if sent_dpi is not None:
                return sent_dpi
        return nearest_supported_dpi(min(profile.dpi.dpi, int(self._dpi_adjustment.get_upper())), self._usable_dpis())

    def _set_supported_dpi(self, requested: int) -> None:
        """Sets the closest DPI the connected mouse accepts, telling the user if it differs."""
        lower, upper = self._dpi_adjustment.get_lower(), self._dpi_adjustment.get_upper()
        target = nearest_supported_dpi(int(min(max(requested, lower), upper)), self._usable_dpis())
        self._dpi_adjustment.set_value(target)
        self._dpi_entry.set_text(str(target))
        # The slider emits nothing if it already shows the target (a saved DPI
        # above this mouse's maximum), so store the choice explicitly
        profile = self._current_profile
        if profile and profile.dpi.dpi != target:
            profile.set_dpi(DpiConfiguration(target, profile.dpi.shift_dpi))
            self._update_dpi_hint()
        if target != requested:
            self._show_toast(
                _('{value} DPI is not supported by this mouse; using {nearest}.').format(
                    value=requested, nearest=target
                )
            )

    def _commit_dpi_entry(self) -> None:
        """Applies a typed DPI. An unchanged saved value is left as it is."""
        if not self._current_profile:
            return
        text = self._dpi_entry.get_text().strip()
        if not text.isdecimal():
            self._dpi_entry.set_text(str(self._current_profile.dpi.dpi))
        elif int(text) != self._current_profile.dpi.dpi:
            self._set_supported_dpi(int(text))

    def _finish_dpi_edit(self) -> None:
        """Before saving or applying: commits typed text and adjusts a DPI chosen by the user."""
        self._commit_dpi_entry()
        profile = self._current_profile
        if profile and profile.dpi.dpi != self._dpi_before_edit.get(profile.id, profile.dpi.dpi):
            self._set_supported_dpi(profile.dpi.dpi)

    def _forget_supported_dpis(self) -> None:
        """Without a mouse there is no supported list, nor a hint based on it."""
        self._supported_dpis = []
        self._dpi_row.set_subtitle("")

    def _update_dpi_hint(self) -> None:
        """Shows which DPI the mouse will receive when the profile value is not supported."""
        if not self._current_profile:
            return
        value = self._current_profile.dpi.dpi
        nearest = nearest_supported_dpi(value, self._usable_dpis())
        hint = "" if nearest == value else _('Your mouse will use {nearest} DPI').format(nearest=nearest)
        self._dpi_row.set_subtitle(hint)

    def _make_quick_dpi_handler(self, dpi: int):
        def handler(_btn):
            self._set_supported_dpi(dpi)
        return handler

    def _on_shift_dpi_changed(self, spin: Gtk.SpinButton):
        val = int(spin.get_value())
        if self._current_profile:
            self._current_profile.set_dpi(DpiConfiguration(self._current_profile.dpi.dpi, val))

    def _adapt_ui_to_variant(self, variant: DeviceVariant):
        self._current_variant = variant
        max_dpi = variant.capabilities.max_dpi
        if hasattr(self, "_dpi_adjustment"):
            self._dpi_adjustment.set_upper(max_dpi)
        if hasattr(self, "_shift_dpi_adjustment"):
            self._shift_dpi_adjustment.set_upper(max_dpi)

        if hasattr(self, "_led_group"):
            if not variant.capabilities.has_lighting:
                self._led_group.set_description(
                    _('Lighting not available on {short_name} (model without RGB lighting)').format(
                        short_name=variant.short_name
                    )
                )
            elif not variant.capabilities.has_rgb:
                self._led_group.set_description(
                    _('Monochrome blue lighting (1 zone) on {short_name}').format(
                        short_name=variant.short_name
                    )
                )
            else:
                self._led_group.set_description(
                    _('Customize mode, color and effects of the G logo and DPI indicators ({zones} zones)').format(
                        zones=variant.capabilities.led_zones
                    )
                )

        if hasattr(self, "_led_mode_row"):
            selected_idx = self._led_mode_row.get_selected()
            mode = LED_MODE_OPTIONS[selected_idx][0] if selected_idx < len(LED_MODE_OPTIONS) else "on"
            self._update_lighting_sensitivity(mode)

        # Enable experimental support banner only if not G502 HERO (or local preview mode)
        if hasattr(self, "_community_banner"):
            show_banner = (variant.key != "g502_hero") or getattr(self, "_preview_hero_banner", False)
            if show_banner:
                self._community_banner.set_title(
                    _('Experimental support for {short_name}: Help us calibrate it by reporting any issues.').format(
                        short_name=variant.short_name
                    )
                )
                self._community_banner.set_revealed(True)
                if hasattr(self, "_community_group"):
                    self._community_group.set_visible(True)
            else:
                self._community_banner.set_revealed(False)
                if hasattr(self, "_community_group"):
                    self._community_group.set_visible(False)

    def _update_lighting_sensitivity(self, mode: str):
        if hasattr(self, "_current_variant"):
            if not self._current_variant.capabilities.has_lighting:
                self._led_mode_row.set_sensitive(False)
                self._color_row.set_sensitive(False)
                self._palette_row.set_sensitive(False)
                if hasattr(self, "_duration_row"):
                    self._duration_row.set_sensitive(False)
                if hasattr(self, "_duration_slider_row"):
                    self._duration_slider_row.set_sensitive(False)
                return
            elif not self._current_variant.capabilities.has_rgb:
                self._led_mode_row.set_sensitive(True)
                self._color_row.set_sensitive(False)
                self._palette_row.set_sensitive(False)
                has_duration = (mode in ("breathing", "cycle"))
                if hasattr(self, "_duration_row"):
                    self._duration_row.set_sensitive(has_duration)
                if hasattr(self, "_duration_slider_row"):
                    self._duration_slider_row.set_sensitive(has_duration)
                return

        is_off = (mode == "off")
        is_cycle = (mode == "cycle")
        has_duration = (mode in ("breathing", "cycle"))

        color_sensitive = not (is_off or is_cycle)
        self._color_row.set_sensitive(color_sensitive)
        self._palette_row.set_sensitive(color_sensitive)

        self._duration_row.set_sensitive(has_duration)
        self._duration_slider_row.set_sensitive(has_duration)

    def _on_led_mode_row_changed(self, row: Adw.ComboRow, _pspec):
        if getattr(self, "_updating_lighting_ui", False):
            return
        selected_idx = row.get_selected()
        if 0 <= selected_idx < len(LED_MODE_OPTIONS):
            mode = LED_MODE_OPTIONS[selected_idx][0]
        else:
            mode = "on"

        self._update_lighting_sensitivity(mode)
        if self._current_profile:
            duration = int(self._duration_adjustment.get_value()) if mode in ("breathing", "cycle") else None
            self._current_profile.set_led_mode(mode, duration)

    def _on_duration_slider_changed(self, adjustment: Gtk.Adjustment):
        val = int(adjustment.get_value())
        self._duration_display_label.set_text(f"{val/1000:.1f} s ({val} ms)")
        if getattr(self, "_updating_lighting_ui", False):
            return
        if self._current_profile:
            mode = getattr(self._current_profile, "led_mode", "on")
            if mode in ("breathing", "cycle"):
                self._current_profile.set_led_mode(mode, val)

    def _make_quick_duration_handler(self, ms: int):
        def handler(_btn):
            self._duration_adjustment.set_value(ms)
        return handler

    def _on_color_dialog_rgba_changed(self, btn: Gtk.ColorDialogButton, _pspec):
        if getattr(self, "_updating_lighting_ui", False):
            return
        rgba = btn.get_rgba()
        r = int(round(rgba.red * 255))
        g = int(round(rgba.green * 255))
        b = int(round(rgba.blue * 255))
        hex_code = f"#{r:02X}{g:02X}{b:02X}"

        self._updating_lighting_ui = True
        try:
            self._color_hex_entry.set_text(hex_code)
        finally:
            self._updating_lighting_ui = False

        self._update_color_preview(hex_code, update_dialog=False)
        if self._current_profile:
            self._current_profile.set_led_color(hex_code)

    def _on_color_hex_changed(self, entry: Gtk.Entry):
        if getattr(self, "_updating_lighting_ui", False):
            return
        text = entry.get_text().strip().upper()
        if len(text) == 7 and text.startswith("#"):
            try:
                self._update_color_preview(text, update_dialog=True)
                if self._current_profile:
                    self._current_profile.set_led_color(text)
            except Exception as exc:
                logger.debug("Invalid hex color input '%s': %s", text, exc)

    def _make_quick_color_handler(self, hex_code: str):
        def handler(_btn):
            self._updating_lighting_ui = True
            try:
                self._color_hex_entry.set_text(hex_code)
            finally:
                self._updating_lighting_ui = False
            self._update_color_preview(hex_code, update_dialog=True)
            if self._current_profile:
                self._current_profile.set_led_color(hex_code)
        return handler

    def _update_color_preview(self, hex_code: str, update_dialog: bool = True):
        if update_dialog and hasattr(self, "_color_dialog_btn"):
            try:
                rgba = Gdk.RGBA()
                if rgba.parse(hex_code):
                    self._updating_lighting_ui = True
                    try:
                        self._color_dialog_btn.set_rgba(rgba)
                    finally:
                        self._updating_lighting_ui = False
            except Exception as exc:
                logger.debug("Could not update color dialog preview for '%s': %s", hex_code, exc)

        if hasattr(self, "_mouse_diagram"):
            self._mouse_diagram.set_led_color(hex_code)

    def _apply_box_background(self, widget: Gtk.Widget, hex_code: str):
        safe_class = f"color-swatch-{hex_code.replace('#', '').lower()}"
        swatch_rules: dict[str, str] | None = getattr(self, "_swatch_css_rules", None)
        if swatch_rules is None:
            swatch_rules = {}
            self._swatch_css_rules = swatch_rules

        if safe_class not in swatch_rules:
            swatch_rules[safe_class] = (
                f".{safe_class} {{ background-color: {hex_code}; border-radius: 6px; }}"
            )
            css_provider = getattr(self, "_swatch_css_provider", None)
            if css_provider is None:
                css_provider = Gtk.CssProvider()
                self._swatch_css_provider = css_provider
                display = Gdk.Display.get_default()
                if display:
                    Gtk.StyleContext.add_provider_for_display(
                        display,
                        css_provider,
                        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                    )
            css_provider.load_from_string("\n".join(swatch_rules.values()))

        widget.set_css_classes([safe_class, "color-preview-box"])

    def _on_profile_dropdown_changed(self, dropdown, _param):
        if self._updating_profile_dropdown:
            return

        idx = dropdown.get_selected()
        if 0 <= idx < len(self._current_app_profiles):
            selected_profile = self._current_app_profiles[idx]
            self._load_profile_into_ui(selected_profile)
            self._show_toast(_('Active profile: {name}').format(name=selected_profile.name))

    def _on_new_profile_clicked(self, _btn):
        if not self._selected_app:
            return
        if getattr(self._profile_manager, "is_corrupted", False):
            self._show_toast(_('Operation blocked: the profiles file is corrupted.'))
            return

        def on_created(name: str):
            self._finish_dpi_edit()  # The new profile copies the current DPI
            try:
                new_p = self._profile_manager.create_profile(
                    name=name,
                    application_id=self._selected_app.application_id,
                    dpi=self._current_profile.dpi.dpi if self._current_profile else 8000,
                    led_color=self._current_profile.led_color if self._current_profile else "#00E5FF",
                    led_mode=self._current_profile.led_mode if self._current_profile else "on",
                    led_duration=self._current_profile.led_duration if self._current_profile else None,
                )
                self._populate_profiles_dropdown(
                    self._selected_app.application_id, select_profile_id=new_p.id, keep_edits=True
                )
                self._show_toast(_("Profile '{name}' created.").format(name=name))
            except (CorruptedProfileRepositoryError, ProfileLockError) as e:
                self._show_toast(str(e))

        dialog = NewProfileDialog(
            parent_window=self,
            app_name=self._selected_app.name,
            on_profile_created=on_created,
        )
        dialog.present()

    def _on_set_default_profile_clicked(self, _btn):
        if not self._selected_app or not self._current_profile:
            return

        self._profile_popover.popdown()
        self._finish_dpi_edit()  # Reloading the dropdown would discard a typed DPI
        try:
            self._profile_manager.set_default_profile(self._selected_app.application_id, self._current_profile.id)
            self._populate_profiles_dropdown(
                self._selected_app.application_id, select_profile_id=self._current_profile.id, keep_edits=True
            )
            self._show_toast(_("'{name}' marked as default ⭐").format(name=self._current_profile.name))
        except (CorruptedProfileRepositoryError, ProfileLockError) as e:
            self._show_toast(str(e))
        except ValueError:  # The stored profile is gone; the one on screen can still be saved
            self._show_toast(
                _("'{name}' was deleted outside the app. Save it before marking it as default.").format(
                    name=self._current_profile.name
                )
            )

    def _on_duplicate_profile_clicked(self, _btn):
        if not self._selected_app or not self._current_profile:
            return

        self._profile_popover.popdown()
        self._finish_dpi_edit()  # The copy takes the current DPI
        try:
            cloned = self._profile_manager.duplicate_profile(
                self._current_profile,
                _("{name} (Copy)").format(name=self._current_profile.name),
            )
            self._populate_profiles_dropdown(
                self._selected_app.application_id, select_profile_id=cloned.id, keep_edits=True
            )
            self._show_toast(_("Duplicated profile: '{name}'").format(name=cloned.name))
        except (CorruptedProfileRepositoryError, ProfileLockError) as e:
            self._show_toast(str(e))

    def _on_delete_profile_clicked(self, _btn):
        if not self._selected_app or not self._current_profile:
            return

        self._profile_popover.popdown()
        if len(self._current_app_profiles) <= 1:
            self._show_toast(_('You cannot delete the only profile for this game.'))
            return

        deleted_name = self._current_profile.name
        try:
            self._profile_manager.delete_profile(self._current_profile.id)
            self._current_profile = None
            self._populate_profiles_dropdown(self._selected_app.application_id)
            self._load_applications(
                select_app_id=self._selected_app.application_id,
                show_sync_toast=False,
            )
            self._show_toast(_("Profile '{name}' deleted.").format(name=deleted_name))
        except (CorruptedProfileRepositoryError, ProfileLockError) as e:
            self._show_toast(str(e))

    def _on_save_profile_clicked(self, _btn):
        if not self._selected_app or not self._current_profile:
            return

        self._finish_dpi_edit()
        profile = self._current_profile
        self._save_profile(profile, self._loaded_updated_at.get(profile.id))

    def _save_profile(self, profile: Profile, expected_updated_at: str | None) -> None:
        """Save the profile; if it changed outside the window, ask before overwriting."""
        try:
            saved_profile = self._profile_manager.save_profile(profile, expected_updated_at=expected_updated_at)
            self._dpi_before_edit.pop(saved_profile.id, None)
            self._populate_profiles_dropdown(self._selected_app.application_id, select_profile_id=saved_profile.id)
            self._load_applications(
                select_app_id=self._selected_app.application_id,
                select_profile_id=saved_profile.id,
                show_sync_toast=False,
            )
            self._show_toast(_("Profile '{name}' saved.").format(name=saved_profile.name))
        except ProfileConflictError:
            self._confirm_overwrite(profile)
        except (CorruptedProfileRepositoryError, ProfileLockError) as e:
            self._show_toast(str(e))

    def _confirm_overwrite(self, profile: Profile) -> None:
        """Ask whether to overwrite a profile that changed outside the window."""
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=_('Profile changed outside the app'),
            body=_(
                "'{name}' was changed or deleted elsewhere (for example, from the terminal or the tray) after you opened it. Overwrite it with what you see here?"
            ).format(name=profile.name),
        )
        dialog.add_response("cancel", _('Cancel'))
        dialog.add_response("overwrite", _('Overwrite'))
        dialog.set_response_appearance("overwrite", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(_d, response_id):
            if response_id != "overwrite":
                return
            # The window may have loaded another profile meanwhile (e.g. auto-switch)
            if self._current_profile is not profile:
                self._show_toast(_("'{name}' was not saved: another profile is now open.").format(name=profile.name))
                return
            self._save_profile(profile, None)

        dialog.connect("response", on_response)
        dialog.present()

    def _on_report_community_issue(self, _banner):
        variant_name = getattr(self._current_variant, "short_name", "G502")
        dialog = Adw.MessageDialog(
            transient_for=self,
            heading=_('Help Us Improve and Calibrate Your Mouse'),
            body=_(
                'You have connected a {variant_name}. Support for this model is based on libratbag specifications and your real-world experience is key to perfecting it.\n\nWhere would you like to share your feedback or report an issue?\n\n• Reddit: Ideal for quick community discussion without development background.\n• GitHub: Recommended for detailed technical reports and bug tracking.'
            ).format(variant_name=variant_name),
        )
        dialog.add_response("cancel", _('Cancel'))
        dialog.add_response("github", "🐙 GitHub Issues")
        dialog.add_response("reddit", _('💬 Open in Reddit'))
        dialog.set_response_appearance("reddit", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("reddit")

        def on_response(_d, response_id):
            if response_id == "reddit":
                try:
                    Gtk.show_uri(self, REDDIT_COMMUNITY_URL, Gdk.CURRENT_TIME)
                except Exception as exc:
                    logger.warning("Failed to open Reddit community URL: %s", exc)
            elif response_id == "github":
                try:
                    Gtk.show_uri(self, GITHUB_ISSUES_URL, Gdk.CURRENT_TIME)
                except Exception as exc:
                    logger.warning("Failed to open GitHub issues URL: %s", exc)

        dialog.connect("response", on_response)
        dialog.present()

    def _on_apply_to_mouse_clicked(self, _btn):
        if not self._current_profile:
            return

        self._finish_dpi_edit()

        target_profile = copy.deepcopy(self._current_profile)
        ticket = self._new_mouse_status_ticket()
        self._apply_running = True
        self._apply_mouse_btn.set_sensitive(False)
        self._apply_mouse_btn.set_label(_('Applying...'))

        def worker() -> None:
            msg = _('Profile applied successfully to mouse!')
            status = None
            try:
                status = self._read_mouse_status()
                device, variant = status[0], status[1]
                if not device:
                    msg = _('Error: No G502 family mouse detected.')
                else:
                    # Reuse the model just read instead of detecting it again
                    with self._mouse_write_lock:
                        success = self._ratbag_adapter.apply_profile(device, target_profile, variant=variant)
                    if not success:
                        msg = _('Warning: Could not completely apply to mouse {variant_name}.').format(variant_name=variant.short_name)
                    else:
                        msg = _('Profile successfully applied to mouse {variant_name}!').format(variant_name=variant.short_name)
            except Exception as e:
                logger.warning("Could not apply profile to mouse: %s", e)
                msg = _('Error communicating with ratbagctl: {error}').format(error=e)

            def on_done() -> bool:
                if self._is_closing:
                    return False
                self._apply_running = False
                # An insensitive auto switch means the desktop profile is still being restored
                self._apply_mouse_btn.set_sensitive(self._auto_switch.get_sensitive())
                self._apply_mouse_btn.set_label(_('Apply to Mouse'))
                self._show_toast(msg)
                self._show_mouse_status(status, ticket)
                return False

            GLib.idle_add(on_done)

        threading.Thread(target=worker, daemon=True).start()

    def _on_active_changed(self, _window: Gtk.Window, _param: GObject.ParamSpec) -> None:
        if self.is_active():
            self._refresh_mouse_status_in_background()

    def _refresh_mouse_status_in_background(self) -> None:
        """Query the mouse off the main thread so the window never freezes on ratbagctl."""
        if self._mouse_status_refreshing:
            # One read at a time; the latest focus still gets its own read afterwards
            self._mouse_status_refresh_again = True
            return
        self._mouse_status_refreshing = True
        ticket = self._new_mouse_status_ticket()

        def worker() -> None:
            try:
                status = self._read_mouse_status()
            except Exception as e:
                logger.warning("Could not read mouse status: %s", e)
                status = None
            GLib.idle_add(self._finish_mouse_status_refresh, status, ticket)

        threading.Thread(target=worker, daemon=True).start()

    def _finish_mouse_status_refresh(self, status: MouseStatus | None, ticket: int) -> bool:
        self._mouse_status_refreshing = False
        self._show_mouse_status(status, ticket)
        if self._mouse_status_refresh_again and not self._is_closing:
            self._mouse_status_refresh_again = False
            self._refresh_mouse_status_in_background()
        return False

    def _new_mouse_status_ticket(self) -> int:
        """Number a mouse read as it starts (main thread only)."""
        self._mouse_status_requested += 1
        return self._mouse_status_requested

    def _read_mouse_status(self) -> MouseStatus:
        """Device, variant, supported DPIs and battery level, read through the adapter.

        Touches no widgets, so it can run on a worker thread.
        """
        device = self._ratbag_adapter.find_device()
        if not device:
            return None, DEFAULT_VARIANT, [], None
        variant = None
        if hasattr(self._ratbag_adapter, "detect_device_variant"):
            res = self._ratbag_adapter.detect_device_variant(device)
            if isinstance(res, DeviceVariant):
                variant = res
        if variant is None:
            variant = DEFAULT_VARIANT
        supported_dpis = self._ratbag_adapter.get_supported_dpis(device)
        battery = None
        if variant.capabilities.has_battery and hasattr(self._ratbag_adapter, "get_cached_battery_level"):
            bat = self._ratbag_adapter.get_cached_battery_level(device, ttl_seconds=30.0)
            if isinstance(bat, int):
                battery = bat
        return device, variant, supported_dpis, battery

    def _show_mouse_status(self, status: MouseStatus | None, ticket: int) -> None:
        """Update the header and DPI data from _read_mouse_status (None: ratbagd failed).

        Skipped while closing, or if a read that started later is already shown.
        """
        if self._is_closing or ticket <= self._mouse_status_shown:
            return
        self._mouse_status_shown = ticket
        self._battery_level = status[3] if status is not None else None  # None without a mouse
        self._update_mouse_view(status)
        self._sync_tray()  # Last: its DPI depends on the model and the DPI list just read

    def _update_mouse_view(self, status: MouseStatus | None) -> None:
        if status is None:
            self._mouse_status_label.set_text(_('○ ratbagd not available'))
            self._mouse_status_label.remove_css_class("mouse-status-connected")
            self._mouse_status_label.add_css_class("mouse-status-disconnected")
            self._forget_supported_dpis()
            return
        device, variant, supported_dpis, battery = status
        if not device:
            self._mouse_status_label.set_text(_('○ Mouse Disconnected'))
            self._mouse_status_label.remove_css_class("mouse-status-connected")
            self._mouse_status_label.add_css_class("mouse-status-disconnected")
            self._forget_supported_dpis()
            return

        self._current_variant = variant
        self._supported_dpis = supported_dpis
        bat_text = f" (🔋 {battery}%)" if battery is not None else ""
        self._mouse_status_label.set_text(f"● {variant.short_name} {_('Connected')}{bat_text}")
        self._mouse_status_label.remove_css_class("mouse-status-disconnected")
        self._mouse_status_label.add_css_class("mouse-status-connected")
        self._adapt_ui_to_variant(variant)
        self._update_dpi_hint()


    def _update_notif_btn_state(self, active: bool) -> None:
        if not hasattr(self, "_notif_btn"):
            return
        if active:
            self._notif_btn.set_icon_name("notifications-symbolic")
            self._notif_btn.set_tooltip_text(_('OSD Notifications enabled (click to mute)'))
        else:
            self._notif_btn.set_icon_name("notifications-disabled-symbolic")
            self._notif_btn.set_tooltip_text(_('OSD Notifications muted (click to enable)'))

    def _on_notif_btn_toggled(self, btn) -> None:
        active = btn.get_active()
        if hasattr(self._profile_manager, "set_notifications_enabled"):
            try:
                self._profile_manager.set_notifications_enabled(active)
            except (CorruptedProfileRepositoryError, ProfileLockError, OSError) as err:
                btn.handler_block_by_func(self._on_notif_btn_toggled)
                btn.set_active(not active)
                btn.handler_unblock_by_func(self._on_notif_btn_toggled)
                self._update_notif_btn_state(not active)
                self._show_toast(_('Could not save notification preference.'))
                logger.error("No se pudo persistir la preferencia de notificaciones: %s", err)
                return
        self._notification_adapter.enabled = active
        if self._automation_engine and self._automation_engine.notification_adapter:
            self._automation_engine.notification_adapter.enabled = active
        self._update_notif_btn_state(active)
        if active:
            self._show_toast(_('🔔 OSD Notifications enabled'))
        else:
            self._show_toast(_('🔕 OSD Notifications muted'))

    def _on_change_language(self, lang_code: str) -> None:
        if hasattr(self, "_lang_popover") and self._lang_popover:
            self._lang_popover.popdown()
        if get_language() == lang_code:
            return
        set_language(lang_code, persist=True)
        if hasattr(self, "_selected_app") and self._selected_app:
            self._load_applications(select_app_id=self._selected_app.application_id)
        else:
            self._load_applications(select_app_id="desktop:general")
        self._update_ui_texts()
        self._show_toast(_('Language changed successfully.'))

    def _on_change_theme_accent(self, accent: str) -> None:
        """Hot-swaps the UI color accent and persists it."""
        if hasattr(self, "_theme_popover") and self._theme_popover:
            self._theme_popover.popdown()
        clean_accent = "cyan" if accent == "cyan" else "crimson"
        if self._current_theme_accent == clean_accent:
            return

        self._current_theme_accent = clean_accent
        if clean_accent == "cyan":
            self.remove_css_class("theme-crimson")
            self.add_css_class("theme-cyan")
            self._show_toast(_('Energy accent: Cyan'))
        else:
            self.remove_css_class("theme-cyan")
            self.add_css_class("theme-crimson")
            self._show_toast(_('Energy accent: Crimson'))

        if hasattr(self._profile_manager, "set_theme_accent"):
            try:
                self._profile_manager.set_theme_accent(clean_accent)
            except Exception as e:
                logger.warning(f"No se pudo persistir el acento de interfaz: {e}")

    def _update_ui_texts(self) -> None:
        # Window and header titles
        if hasattr(self, "_window_title"):
            self._window_title.set_title(_("G502 Profile Manager"))
            if not self._selected_app:
                self._window_title.set_subtitle(_('Select an application'))

        if hasattr(self, "_auto_box"):
            self._auto_box.set_tooltip_text(_('Automatic profile switching based on active game or application'))
        if hasattr(self, "_auto_label"):
            self._auto_label.set_label(_('Auto-Profile'))

        if hasattr(self, "_apply_mouse_btn"):
            self._apply_mouse_btn.set_label(_('Apply to Mouse'))
            self._apply_mouse_btn.set_tooltip_text(_('Write profile directly to mouse hardware'))
        if hasattr(self, "_save_btn"):
            self._save_btn.set_label(_('Save'))
            self._save_btn.set_tooltip_text(_('Save profile changes'))

        if hasattr(self, "_profile_dropdown"):
            self._profile_dropdown.set_tooltip_text(_('Select profile for this game'))
        if hasattr(self, "_new_profile_btn"):
            self._new_profile_btn.set_tooltip_text(_('Create new profile'))
        if hasattr(self, "_profile_menu_btn"):
            self._profile_menu_btn.set_tooltip_text(_('Profile options'))

        if hasattr(self, "_set_def_btn"):
            self._set_def_btn.set_label(_('⭐ Set as Default'))
        if hasattr(self, "_dup_btn"):
            self._dup_btn.set_label(_('📋 Duplicate Profile'))
        if hasattr(self, "_del_btn"):
            self._del_btn.set_label(_('🗑️ Delete Profile'))

        if hasattr(self, "_lang_menu_btn"):
            self._lang_menu_btn.set_tooltip_text(_('Change language'))

        if hasattr(self, "_notif_btn"):
            self._update_notif_btn_state(self._notif_btn.get_active())

        if hasattr(self, "_community_group"):
            self._community_group.set_title(_('Community and Calibration'))

        if hasattr(self, "_community_banner"):
            variant_name = getattr(self._current_variant, "short_name", "G502")
            if hasattr(self, "_current_variant") and (self._current_variant.key != "g502_hero" or getattr(self, "_preview_hero_banner", False)):
                self._community_banner.set_title(
                    _('Experimental support for {short_name}: Help us calibrate it by reporting any issues.').format(
                        short_name=variant_name
                    )
                )
            else:
                self._community_banner.set_title(_('Experimental support: Help us calibrate this model by reporting any anomalies.'))
            self._community_banner.set_button_label(_('Give Feedback / Report'))

        # ViewStack Tabs
        if hasattr(self, "_buttons_stack_page"):
            self._buttons_stack_page.set_title(_('Buttons'))
        if hasattr(self, "_perf_stack_page"):
            self._perf_stack_page.set_title(_('Performance (DPI)'))
        if hasattr(self, "_lighting_stack_page"):
            self._lighting_stack_page.set_title(_('LED Lighting'))

        # Sidebar and search
        if hasattr(self, "_sidebar_title"):
            self._sidebar_title.set_title(_('My Games & Apps'))
            self._sidebar_title.set_subtitle(_('Installed on system'))
        if hasattr(self, "_sidebar_refresh_btn"):
            self._sidebar_refresh_btn.set_tooltip_text(_('Refresh library'))
        if hasattr(self, "_app_search_entry"):
            self._app_search_entry.set_placeholder_text(_('Search game or app...'))

        # Diagram and labels
        if hasattr(self, "_diagram_title"):
            self._diagram_title.set_label(_('Interactive G502 Diagram'))
        if hasattr(self, "_diagram_subtitle"):
            self._diagram_subtitle.set_label(_('Click any mouse button to assign an action'))

        # Update button column groups and rows
        if hasattr(self, "_button_pref_groups"):
            for grp, gtitle in self._button_pref_groups:
                grp.set_title(_(gtitle))
        if hasattr(self, "_button_row_widgets"):
            for btn_id, (row, chip, assign_btn, btn_name) in self._button_row_widgets.items():
                row.set_title(_(btn_name))
                assign_btn.set_label(_('Change'))
        self._refresh_button_assignments()

        # Update DPI view
        if hasattr(self, "_dpi_group"):
            self._dpi_group.set_title(_('HERO 25K Sensor Sensitivity'))
            self._dpi_group.set_description(_('Adjust dots per inch (DPI) for precise aiming'))
        if hasattr(self, "_dpi_row"):
            self._dpi_row.set_title(_('Primary Sensitivity'))
        if hasattr(self, "_shift_group"):
            self._shift_group.set_title(_('Sniper Button Sensitivity (DPI Shift)'))
            self._shift_group.set_description(_('Temporary sensitivity activated while holding the thumb button'))
        if hasattr(self, "_shift_row"):
            self._shift_row.set_title(_('Sniper DPI'))

        # Update LED Lighting view
        if hasattr(self, "_led_group"):
            self._led_group.set_title(_('LIGHTSYNC RGB Lighting'))
            self._led_group.set_description(_('Customize the mode, color, and effects of the G logo and DPI indicator'))
        if hasattr(self, "_led_mode_row"):
            self._led_mode_row.set_title(_('Lighting Effect'))
            curr_sel = self._led_mode_row.get_selected()
            self._updating_lighting_ui = True
            try:
                self._led_mode_row.set_model(Gtk.StringList.new([_(name) for _mid, name in LED_MODE_OPTIONS]))
                self._led_mode_row.set_selected(curr_sel)
            finally:
                self._updating_lighting_ui = False
        if hasattr(self, "_color_row"):
            self._color_row.set_title(_('Lighting Color'))
            self._color_row.set_subtitle(_('Click the sample to open the palette or enter the hex code'))
        if hasattr(self, "_duration_row"):
            self._duration_row.set_title(_('Effect Speed'))
            self._duration_row.set_subtitle(_('Duration of each pulse or color cycle'))

        # Update calibrated palette and speed buttons
        if hasattr(self, "_palette_label"):
            self._palette_label.set_label(_('Calibrated G502 Colors:'))
        if hasattr(self, "_color_dialog_btn"):
            self._color_dialog_btn.set_tooltip_text(_('Interactive color picker'))
        if hasattr(self, "_duration_preset_buttons"):
            for d_btn, label_text in self._duration_preset_buttons:
                d_btn.set_label(_(label_text))
        if hasattr(self, "_current_variant") and self._current_variant:
            self._adapt_ui_to_variant(self._current_variant)

        # Redraw vector diagram
        if hasattr(self, "_mouse_diagram"):
            self._mouse_diagram.queue_draw()

        # Refresh sidebar (for Configured / Configurado badges)
        self._load_applications()

        # Re-read the mouse off the main thread so a hung ratbagd can't freeze the language switch
        self._refresh_mouse_status_in_background()

    def _on_app_search_changed(self, entry: Gtk.SearchEntry):
        query = entry.get_text().strip().casefold()
        for row, app in self._unconfigured_rows:
            if not query:
                row.set_visible(True)
            else:
                matches = query in app.name.casefold() or query in app.application_id.casefold()
                row.set_visible(matches)

    def _show_toast(self, message: str):
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self._toast_overlay.add_toast(toast)

    def _get_systemd_adapter(self) -> SystemdServiceAdapter:
        adapter = getattr(self, "_systemd_adapter", None)
        if adapter is None:
            adapter = SystemdServiceAdapter()
            self._systemd_adapter = adapter
        return adapter

    def _is_systemd_service_active(self) -> bool:
        return self._get_systemd_adapter().is_active()

    def _check_systemd_service_status(self):
        if self._is_systemd_service_active():
            self._systemd_was_active = True
            self._pending_systemd_stop = True
            self._auto_box.set_tooltip_text(_("Auto-detection active with real-time sync"))
            self._auto_box.add_css_class("auto-switch-active")
            self._auto_switch.set_active(True)

    def _on_auto_switch_toggled(self, switch: Gtk.Switch, _pspec):
        if getattr(self, "_reverting_failed_handoff", False):
            return
        systemd_adapter = self._get_systemd_adapter()
        pending_stop = getattr(self, "_pending_systemd_stop", False)
        self._pending_systemd_stop = False

        if switch.get_active():
            stop_systemd_first = pending_stop or (
                systemd_adapter.is_installed() and self._is_systemd_service_active()
            )
            self._start_automation(stop_systemd_first=stop_systemd_first)
        else:
            self._systemd_was_active = False
            self._stop_automation()
            if systemd_adapter.is_installed() and self._is_systemd_service_active():
                systemd_adapter.stop_async()

    def _start_automation(self, stop_systemd_first: bool = False):
        self._auto_box.add_css_class("auto-switch-active")
        if self._automation_engine is None:
            self._automation_engine = AutomationEngine(
                profile_manager=self._profile_manager,
                device_adapter=self._ratbag_adapter,
                catalog_service=self._catalog_service,
                discovery_adapter=self._discovery_adapter,
                notification_adapter=self._notification_adapter,
                check_interval=2.0,
                on_profile_applied=lambda app_name, prof: GLib.idle_add(self._on_auto_profile_applied, app_name, prof),
                on_desktop_restored=lambda: GLib.idle_add(self._on_auto_desktop_restored),
                logger=lambda msg: None,
            )
        else:
            self._automation_engine._on_profile_applied = lambda app_name, prof: GLib.idle_add(self._on_auto_profile_applied, app_name, prof)
            self._automation_engine._on_desktop_restored = lambda: GLib.idle_add(self._on_auto_desktop_restored)

        def run_worker():
            if stop_systemd_first:
                if not self._get_systemd_adapter().stop():
                    logger.warning("Could not stop systemd user service before starting GUI automation")

                    def on_systemd_stop_failed() -> bool:
                        if self._is_closing:
                            return False
                        self._auto_thread = None
                        self._auto_box.remove_css_class("auto-switch-active")
                        self._reverting_failed_handoff = True
                        try:
                            self._auto_switch.set_active(False)
                        finally:
                            self._reverting_failed_handoff = False
                        self._show_toast(_("Could not stop background service; keeping it running."))
                        return False

                    GLib.idle_add(on_systemd_stop_failed)
                    return
                self._ratbag_adapter.invalidate_cache()
            if self._automation_engine:
                self._automation_engine.run()

        self._automation_engine.reset_stop()  # Before the thread, so a quick switch-off still counts
        self._auto_thread = threading.Thread(target=run_worker, daemon=True)
        self._auto_thread.start()
        self._show_toast(_('⚡ Auto-detection enabled: monitoring processes...'))

    def _stop_automation(self):
        self._auto_box.remove_css_class("auto-switch-active")
        engine, engine_thread = self._automation_engine, self._auto_thread
        self._auto_thread = None
        if engine is None:
            return  # Never started: nothing to stop or restore
        engine.stop(restore_desktop_profile=False)  # Only ends the loop; the mouse is restored below
        if self._is_closing:
            return
        self._sync_tray()  # Shows auto-detection off right away, whatever the restore does
        # Restoring writes to the mouse, so it runs off the main thread. The switch and Apply
        # stay off until it ends, so neither a restart nor an apply can race with the restore.
        self._auto_switch.set_sensitive(False)
        self._apply_mouse_btn.set_sensitive(False)

        def worker() -> None:
            restored = False
            try:
                if engine_thread is not None:
                    engine_thread.join()  # A profile being applied finishes before the desktop one
                with self._mouse_write_lock:
                    restored = bool(engine.restore_desktop(force=True))
                if not restored:
                    logger.warning("Could not restore the desktop profile when stopping auto-detection")
            except Exception as e:
                logger.warning("Could not restore the desktop profile when stopping auto-detection: %s", e)
            GLib.idle_add(on_done, restored)  # Always, or the switch would stay locked

        def on_done(restored: bool) -> bool:
            if self._is_closing:
                return False
            self._auto_switch.set_sensitive(True)
            self._apply_mouse_btn.set_sensitive(not self._apply_running)  # An apply may still be writing
            if restored:
                # The engine already updated the view through its on_desktop_restored callback
                self._show_toast(_('Auto-detection disabled: desktop mode restored.'))
            else:
                self._show_toast(_('Auto-detection disabled, but the desktop profile could not be restored.'))
                self._refresh_mouse_status_in_background()  # The header and tray battery may be stale
            return False

        # Not a daemon: closing the app right after must not cut the restore halfway
        threading.Thread(target=worker, daemon=False).start()

    def _on_auto_profile_applied(self, app_name: str, profile: Profile):
        if self._is_closing:
            return False
        self.select_application_by_id(profile.application_id, profile.id)
        self._window_title.set_subtitle(f"⚡ Auto: {app_name} ({profile.name} · {self._dpi_on_mouse(profile)} DPI)")
        self._sync_tray()
        self._refresh_mouse_status_in_background()  # Re-read off the main thread so the tray battery updates on each switch
        return False

    def _on_auto_desktop_restored(self):
        if self._is_closing:
            return False
        if not self.select_application_by_id("desktop:general"):
            if self._selected_app:
                self._window_title.set_subtitle(f"ID: {self._selected_app.application_id}")
            else:
                self._window_title.set_subtitle(_('Select an application'))
        else:
            self._window_title.set_subtitle(_('⚡ Desktop Mode (Default profile)'))
        self._sync_tray()
        self._refresh_mouse_status_in_background()
        return False

    def _on_tray_activate(self):
        self.present()

    def _on_tray_toggle_auto(self):
        # An insensitive switch means the desktop profile is still being restored
        if hasattr(self, "_auto_switch") and self._auto_switch.get_sensitive():
            self._auto_switch.set_active(not self._auto_switch.get_active())

    def _sync_tray(self):
        if not hasattr(self, "_tray") or self._tray is None:
            return
        prof_name = self._current_profile.name if self._current_profile else _('Desktop')
        app_name = _(self._selected_app.name) if self._selected_app and self._selected_app.application_id == "desktop:general" else (self._selected_app.name if self._selected_app else _('System'))
        dpi = self._dpi_on_mouse(self._current_profile) if self._current_profile else 1200
        auto_active = self._auto_switch.get_active() if hasattr(self, "_auto_switch") else False
        # No mouse query here: this runs on the main thread, so it reuses the last read
        self._tray.update_status(
            profile_name=prof_name,
            app_name=app_name,
            dpi=dpi,
            auto_active=auto_active,
            battery_level=self._battery_level,
        )

    def _on_close_request(self, _window) -> bool:
        self._is_closing = True
        if hasattr(self, "_tray") and self._tray:
            try:
                self._tray.destroy()
                self._tray = None
            except Exception as exc:
                logger.debug("Failed to destroy system tray indicator on close: %s", exc)

        auto_was_active = hasattr(self, "_auto_switch") and self._auto_switch.get_active()
        engine_thread = self._auto_thread
        if engine_thread is not None and hasattr(self, "_auto_switch"):
            self._auto_switch.set_active(False)

        if auto_was_active or getattr(self, "_systemd_was_active", False):
            systemd_adapter = self._get_systemd_adapter()

            def handoff_to_systemd() -> None:
                if engine_thread is not None:
                    engine_thread.join()
                systemd_adapter.start()

            # Non-daemon so a fast exit waits for any in-flight ratbagctl write before starting systemd
            threading.Thread(target=handoff_to_systemd, daemon=False).start()

        return False
