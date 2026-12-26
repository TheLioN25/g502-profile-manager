"""
LED lighting configuration panel for the G502 Profile Manager GUI (GTK4 + Libadwaita).
"""

from __future__ import annotations

import logging
import re
from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gtk

from domain import DeviceVariant, Profile
from i18n import _

logger = logging.getLogger("g502.gui")

_HEX_COLOR_RE = re.compile(r"^#[0-9A-F]{6}$")
_DEFAULT_LED_COLOR = "#00E5FF"

QUICK_COLORS: list[tuple[str, str]] = [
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

LED_MODE_OPTIONS: list[tuple[str, str]] = [
    ("on", "Static"),
    ("breathing", "Breathing (Pulse)"),
    ("cycle", "Spectrum Cycle (Rainbow)"),
    ("off", "Off"),
]

SPEED_PRESETS: list[tuple[int, str]] = [
    (1000, "1s (Fast)"),
    (2000, "2s (Normal)"),
    (3000, "3s (Smooth)"),
    (5000, "5s (Slow)"),
    (10000, "10s (Relax)"),
]


class LightingPanel(Gtk.ScrolledWindow):
    """Scrollable preferences panel managing G502 LIGHTSYNC RGB lighting controls."""

    def __init__(
        self,
        get_profile: Callable[[], Profile | None],
        on_color_preview: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._get_profile = get_profile
        self._on_color_preview = on_color_preview
        self._updating_ui: bool = False
        self._current_variant: DeviceVariant | None = None
        self._swatch_css_rules: dict[str, str] = {}
        self._swatch_css_provider: Gtk.CssProvider | None = None
        self._palette_buttons: list[tuple[Gtk.Button, str, str]] = []
        self._duration_preset_buttons: list[tuple[Gtk.Button, str]] = []

        self._build_ui()
        self._update_color_preview(_DEFAULT_LED_COLOR)
        self.update_sensitivity("on")

    def _build_ui(self) -> None:
        pref_page = Adw.PreferencesPage()
        self.set_child(pref_page)

        self.led_group = Adw.PreferencesGroup(
            title=_('LIGHTSYNC RGB Lighting'),
            description=_('Customize the mode, color, and effects of the G logo and DPI indicator'),
        )
        pref_page.add(self.led_group)

        # 1. Lighting Mode Selector
        self.led_mode_row = Adw.ComboRow(title=_('Lighting Effect'))
        mode_strings = [_(name) for _mid, name in LED_MODE_OPTIONS]
        self.led_mode_row.set_model(Gtk.StringList.new(mode_strings))
        self.led_mode_row.connect("notify::selected", self._on_led_mode_row_changed)
        self.led_group.add(self.led_mode_row)

        # 2. Current color row and interactive picker
        self.color_row = Adw.ActionRow(
            title=_('Lighting Color'),
            subtitle=_('Click the sample to open the palette or enter the hex code'),
        )

        self.color_dialog = Gtk.ColorDialog()
        self.color_dialog.set_with_alpha(False)
        self.color_dialog_btn = Gtk.ColorDialogButton(dialog=self.color_dialog)
        self.color_dialog_btn.set_valign(Gtk.Align.CENTER)
        self.color_dialog_btn.set_tooltip_text(_('Interactive color picker'))
        self.color_dialog_btn.connect("notify::rgba", self._on_color_dialog_rgba_changed)
        self.color_row.add_suffix(self.color_dialog_btn)

        self.color_hex_entry = Gtk.Entry(text=_DEFAULT_LED_COLOR, max_length=7, width_chars=9)
        self.color_hex_entry.set_valign(Gtk.Align.CENTER)
        self.color_hex_entry.connect("changed", self._on_color_hex_changed)
        self.color_row.add_suffix(self.color_hex_entry)
        self.led_group.add(self.color_row)

        # 3. Quick color presets (calibrated for G502 HERO)
        self.palette_row = Adw.PreferencesRow()
        palette_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        palette_box.set_margin_start(16)
        palette_box.set_margin_end(16)
        palette_box.set_margin_top(12)
        palette_box.set_margin_bottom(12)

        self.palette_label = Gtk.Label(label=_('Calibrated G502 Colors:'), xalign=0)
        self.palette_label.add_css_class("dim-label")
        palette_box.append(self.palette_label)

        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        btn_box.set_halign(Gtk.Align.START)
        for hex_code, name in QUICK_COLORS:
            btn = Gtk.Button(tooltip_text=f"{_(name)} ({hex_code})")
            btn.add_css_class("quick-color-btn")

            swatch = Gtk.Box()
            swatch.set_size_request(24, 24)
            self._apply_box_background(swatch, hex_code)
            btn.set_child(swatch)

            btn.connect("clicked", self.make_quick_color_handler(hex_code))
            btn_box.append(btn)
            self._palette_buttons.append((btn, hex_code, name))

        palette_box.append(btn_box)
        self.palette_row.set_child(palette_box)
        self.led_group.add(self.palette_row)

        # 4. Effect Speed / Duration (for Breathing and Color Cycle)
        self.duration_row = Adw.ActionRow(
            title=_('Effect Speed'),
            subtitle=_('Duration of each pulse or color cycle'),
        )
        self.duration_display_label = Gtk.Label(label="2.0 s (2000 ms)")
        self.duration_display_label.set_valign(Gtk.Align.CENTER)
        self.duration_display_label.add_css_class("dim-label")
        self.duration_row.add_suffix(self.duration_display_label)
        self.led_group.add(self.duration_row)

        self.duration_slider_row = Adw.PreferencesRow()
        duration_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        duration_box.set_margin_start(16)
        duration_box.set_margin_end(16)
        duration_box.set_margin_top(12)
        duration_box.set_margin_bottom(12)

        self.duration_adjustment = Gtk.Adjustment(
            value=2000,
            lower=500,
            upper=10000,
            step_increment=100,
            page_increment=500,
        )
        self.duration_scale = Gtk.Scale(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self.duration_adjustment,
        )
        self.duration_scale.set_digits(0)
        self.duration_scale.set_hexpand(True)
        self.duration_scale.connect("value-changed", self._on_duration_slider_changed)
        duration_box.append(self.duration_scale)

        duration_presets_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        duration_presets_box.set_halign(Gtk.Align.CENTER)
        for ms, label_text in SPEED_PRESETS:
            d_btn = Gtk.Button(label=_(label_text))
            d_btn.connect("clicked", self.make_quick_duration_handler(ms))
            duration_presets_box.append(d_btn)
            self._duration_preset_buttons.append((d_btn, label_text))
        duration_box.append(duration_presets_box)

        self.duration_slider_row.set_child(duration_box)
        self.led_group.add(self.duration_slider_row)

    def _selected_mode(self) -> str:
        selected_idx = self.led_mode_row.get_selected()
        if 0 <= selected_idx < len(LED_MODE_OPTIONS):
            return LED_MODE_OPTIONS[selected_idx][0]
        return "on"

    def load_profile(self, profile: Profile) -> None:
        """Populate lighting controls from the given profile without mutating it."""
        self._updating_ui = True
        try:
            mode = getattr(profile, "led_mode", "on")
            mode_idx = 0
            for idx, (m, _mname) in enumerate(LED_MODE_OPTIONS):
                if m == mode:
                    mode_idx = idx
                    break
            self.led_mode_row.set_selected(mode_idx)

            duration = getattr(profile, "led_duration", None) or 2000
            self.duration_adjustment.set_value(duration)
            self.duration_display_label.set_text(f"{duration / 1000:.1f} s ({int(duration)} ms)")

            visual_color = profile.led_color or _DEFAULT_LED_COLOR
            self.color_hex_entry.set_text(visual_color)
            self._update_color_preview(visual_color)

            self.update_sensitivity(mode)
        finally:
            self._updating_ui = False

    def adapt_to_variant(self, variant: DeviceVariant) -> None:
        """Adjust lighting group description and control sensitivity to match hardware capabilities."""
        self._current_variant = variant
        if not variant.capabilities.has_lighting:
            self.led_group.set_description(
                _('Lighting not available on {short_name} (model without RGB lighting)').format(
                    short_name=variant.short_name
                )
            )
        elif not variant.capabilities.has_rgb:
            self.led_group.set_description(
                _('Monochrome blue lighting (1 zone) on {short_name}').format(
                    short_name=variant.short_name
                )
            )
        else:
            self.led_group.set_description(
                _('Customize mode, color and effects of the G logo and DPI indicators ({zones} zones)').format(
                    zones=variant.capabilities.led_zones
                )
            )
        self.update_sensitivity(self._selected_mode())

    def update_sensitivity(self, mode: str) -> None:
        """Enable or disable LED controls based on hardware capabilities and active mode."""
        variant = self._current_variant
        has_lighting = variant.capabilities.has_lighting if variant is not None else True
        has_rgb = variant.capabilities.has_rgb if variant is not None else True

        mode_sensitive = has_lighting
        color_sensitive = has_lighting and has_rgb and mode not in ("off", "cycle")
        duration_sensitive = has_lighting and mode in ("breathing", "cycle")

        self.led_mode_row.set_sensitive(mode_sensitive)
        self.color_row.set_sensitive(color_sensitive)
        self.palette_row.set_sensitive(color_sensitive)
        self.duration_row.set_sensitive(duration_sensitive)
        self.duration_slider_row.set_sensitive(duration_sensitive)

    def update_texts(self) -> None:
        """Refresh all translatable lighting labels, subtitles, and combo entries."""
        self.led_group.set_title(_('LIGHTSYNC RGB Lighting'))
        self.led_group.set_description(
            _('Customize the mode, color, and effects of the G logo and DPI indicator')
        )

        curr_sel = self.led_mode_row.get_selected()
        self.led_mode_row.set_title(_('Lighting Effect'))
        self._updating_ui = True
        try:
            self.led_mode_row.set_model(Gtk.StringList.new([_(name) for _mid, name in LED_MODE_OPTIONS]))
            self.led_mode_row.set_selected(curr_sel)
        finally:
            self._updating_ui = False

        self.color_row.set_title(_('Lighting Color'))
        self.color_row.set_subtitle(_('Click the sample to open the palette or enter the hex code'))
        self.duration_row.set_title(_('Effect Speed'))
        self.duration_row.set_subtitle(_('Duration of each pulse or color cycle'))
        self.palette_label.set_label(_('Calibrated G502 Colors:'))
        self.color_dialog_btn.set_tooltip_text(_('Interactive color picker'))
        for btn, hex_code, name in self._palette_buttons:
            btn.set_tooltip_text(f"{_(name)} ({hex_code})")
        for d_btn, label_text in self._duration_preset_buttons:
            d_btn.set_label(_(label_text))

        if self._current_variant is not None:
            self.adapt_to_variant(self._current_variant)

    def make_quick_color_handler(self, hex_code: str) -> Callable[[object], None]:
        """Return a click handler that applies a calibrated quick color preset."""
        def handler(_btn: object) -> None:
            self._apply_selected_color(hex_code, update_entry=True, update_dialog=True)
        return handler

    def make_quick_duration_handler(self, ms: int) -> Callable[[object], None]:
        """Return a click handler that sets the lighting effect duration in milliseconds."""
        def handler(_btn: object) -> None:
            self.duration_adjustment.set_value(ms)
        return handler

    def _on_led_mode_row_changed(self, _row: Adw.ComboRow, _pspec: object) -> None:
        if self._updating_ui:
            return
        mode = self._selected_mode()
        self.update_sensitivity(mode)
        profile = self._get_profile()
        if profile is not None:
            duration = int(self.duration_adjustment.get_value()) if mode in ("breathing", "cycle") else None
            profile.set_led_mode(mode, duration)

    def _on_duration_slider_changed(self, adjustment: Gtk.Adjustment) -> None:
        val = int(adjustment.get_value())
        self.duration_display_label.set_text(f"{val / 1000:.1f} s ({val} ms)")
        if self._updating_ui:
            return
        profile = self._get_profile()
        if profile is not None:
            mode = getattr(profile, "led_mode", "on")
            if mode in ("breathing", "cycle"):
                profile.set_led_mode(mode, val)

    def _on_color_dialog_rgba_changed(self, btn: Gtk.ColorDialogButton, _pspec: object) -> None:
        if self._updating_ui:
            return
        rgba = btn.get_rgba()
        r = int(round(rgba.red * 255))
        g = int(round(rgba.green * 255))
        b = int(round(rgba.blue * 255))
        hex_code = f"#{r:02X}{g:02X}{b:02X}"
        self._apply_selected_color(hex_code, update_entry=True, update_dialog=False)

    def _on_color_hex_changed(self, entry: Gtk.Entry) -> None:
        if self._updating_ui:
            return
        text = entry.get_text().strip().upper()
        if _HEX_COLOR_RE.fullmatch(text):
            self._apply_selected_color(text, update_entry=False, update_dialog=True)
        elif len(text) == 7 and text.startswith("#"):
            logger.debug("Ignoring malformed 7-char hex color input '%s'", text)

    def _apply_selected_color(self, hex_code: str, *, update_entry: bool, update_dialog: bool) -> None:
        if update_entry:
            self._updating_ui = True
            try:
                self.color_hex_entry.set_text(hex_code)
            finally:
                self._updating_ui = False

        self._update_color_preview(hex_code, update_dialog=update_dialog)
        profile = self._get_profile()
        if profile is not None:
            profile.set_led_color(hex_code)

    def _update_color_preview(self, hex_code: str, update_dialog: bool = True) -> None:
        if update_dialog:
            try:
                rgba = Gdk.RGBA()
                if rgba.parse(hex_code):
                    was_updating = self._updating_ui
                    self._updating_ui = True
                    try:
                        self.color_dialog_btn.set_rgba(rgba)
                    finally:
                        self._updating_ui = was_updating
            except Exception as exc:
                logger.debug("Could not update color dialog preview for '%s': %s", hex_code, exc)

        if self._on_color_preview is not None:
            self._on_color_preview(hex_code)

    def _apply_box_background(self, widget: Gtk.Widget, hex_code: str) -> None:
        safe_class = f"color-swatch-{hex_code.replace('#', '').lower()}"
        if safe_class not in self._swatch_css_rules:
            self._swatch_css_rules[safe_class] = (
                f".{safe_class} {{ background-color: {hex_code}; border-radius: 6px; }}"
            )
            if self._swatch_css_provider is None:
                display = Gdk.Display.get_default()
                if display is not None:
                    self._swatch_css_provider = Gtk.CssProvider()
                    Gtk.StyleContext.add_provider_for_display(
                        display,
                        self._swatch_css_provider,
                        Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
                    )
            if self._swatch_css_provider is not None:
                self._swatch_css_provider.load_from_string("\n".join(self._swatch_css_rules.values()))

        widget.set_css_classes([safe_class, "color-preview-box"])
