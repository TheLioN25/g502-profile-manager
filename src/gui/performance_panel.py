"""
DPI and sensor performance configuration panel for the G502 Profile Manager GUI (GTK4 + Libadwaita).
"""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from domain import DeviceVariant, DpiConfiguration, Profile, nearest_supported_dpi
from i18n import _

QUICK_DPIS: list[int] = [1500, 2500, 3800, 5000, 7000, 8500, 9000, 15000]
_DEFAULT_SHIFT_DPI = 400


class PerformancePanel(Gtk.ScrolledWindow):
    """Scrollable preferences panel managing primary and sniper DPI settings."""

    def __init__(
        self,
        get_profile: Callable[[], Profile | None],
        on_show_toast: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._get_profile = get_profile
        self._on_show_toast = on_show_toast
        self.supported_dpis: list[int] = []
        self._dpi_before_edit: dict[str, int] = {}
        self._loading_profile: bool = False
        self.quick_dpi_buttons: dict[int, Gtk.Button] = {}

        self._build_ui()

    def _build_ui(self) -> None:
        pref_page = Adw.PreferencesPage()
        self.set_child(pref_page)

        self.dpi_group = Adw.PreferencesGroup(
            title=_('HERO 25K Sensor Sensitivity'),
            description=_('Adjust dots per inch (DPI) for precise aiming'),
        )
        pref_page.add(self.dpi_group)

        # Row with large current value
        self.dpi_row = Adw.ActionRow(title=_('Primary Sensitivity'))
        self.dpi_entry = Gtk.Entry(
            text="8000",
            max_length=5,
            width_chars=5,
            max_width_chars=5,
            xalign=1.0,
        )
        self.dpi_entry.set_input_purpose(Gtk.InputPurpose.DIGITS)
        self.dpi_entry.add_css_class("dpi-value-label")
        self.dpi_entry.set_valign(Gtk.Align.CENTER)
        self.dpi_entry.connect("activate", lambda _entry: self.commit_dpi_entry())
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda _controller: self.commit_dpi_entry())
        self.dpi_entry.add_controller(focus)
        self.dpi_row.add_suffix(self.dpi_entry)
        dpi_unit_label = Gtk.Label(label="DPI")
        dpi_unit_label.add_css_class("dpi-value-label")
        self.dpi_row.add_suffix(dpi_unit_label)
        self.dpi_group.add(self.dpi_row)

        # DPI Slider
        slider_row = Adw.PreferencesRow()
        slider_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        slider_box.set_margin_start(16)
        slider_box.set_margin_end(16)
        slider_box.set_margin_top(12)
        slider_box.set_margin_bottom(12)

        self.dpi_adjustment = Gtk.Adjustment(
            value=8000,
            lower=100,
            upper=25600,
            step_increment=50,
            page_increment=500,
        )
        self.dpi_scale = Gtk.Scale(
            orientation=Gtk.Orientation.HORIZONTAL,
            adjustment=self.dpi_adjustment,
        )
        self.dpi_scale.set_digits(0)
        self.dpi_scale.set_hexpand(True)
        self.dpi_scale.connect("value-changed", self._on_dpi_slider_changed)
        slider_box.append(self.dpi_scale)

        # Quick DPI preset buttons
        preset_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        preset_box.set_halign(Gtk.Align.CENTER)
        for dpi in QUICK_DPIS:
            btn = Gtk.Button(label=f"{dpi}")
            btn.connect("clicked", self.make_quick_dpi_handler(dpi))
            preset_box.append(btn)
            self.quick_dpi_buttons[dpi] = btn
        slider_box.append(preset_box)

        slider_row.set_child(slider_box)
        self.dpi_group.add(slider_row)

        # DPI Shift / Sniper
        self.shift_group = Adw.PreferencesGroup(
            title=_('Sniper Button Sensitivity (DPI Shift)'),
            description=_('Temporary sensitivity activated while holding the thumb button'),
        )
        pref_page.add(self.shift_group)

        self.shift_row = Adw.ActionRow(title=_('Sniper DPI'))
        self.shift_dpi_adjustment = Gtk.Adjustment(
            value=_DEFAULT_SHIFT_DPI,
            lower=100,
            upper=25600,
            step_increment=50,
        )
        self.shift_dpi_spin = Gtk.SpinButton(adjustment=self.shift_dpi_adjustment)
        self.shift_dpi_spin.set_valign(Gtk.Align.CENTER)
        self.shift_dpi_spin.connect("value-changed", self._on_shift_dpi_changed)
        self.shift_row.add_suffix(self.shift_dpi_spin)
        self.shift_group.add(self.shift_row)

    def load_profile(self, profile: Profile) -> None:
        """Populate DPI controls from the given profile without mutating it."""
        self._loading_profile = True
        try:
            self.dpi_adjustment.set_value(profile.dpi.dpi)
            self.shift_dpi_adjustment.set_value(profile.dpi.shift_dpi or _DEFAULT_SHIFT_DPI)
            self.dpi_entry.set_text(str(profile.dpi.dpi))
            self.update_hint()
        finally:
            self._loading_profile = False

    def adapt_to_variant(self, variant: DeviceVariant) -> None:
        """Clamp slider upper bounds to match the active mouse sensor limit."""
        max_dpi = variant.capabilities.max_dpi
        self.dpi_adjustment.set_upper(max_dpi)
        self.shift_dpi_adjustment.set_upper(max_dpi)

    def usable_dpis(self) -> list[int]:
        """Return mouse-supported DPI steps within the active sensor ceiling."""
        upper = self.dpi_adjustment.get_upper()
        return [dpi for dpi in self.supported_dpis if dpi <= upper]

    def effective_dpi(self, profile: Profile) -> int:
        """Return the nearest supported DPI the mouse will actually use for this profile."""
        return nearest_supported_dpi(
            min(profile.dpi.dpi, int(self.dpi_adjustment.get_upper())),
            self.usable_dpis(),
        )

    def set_supported_dpi(self, requested: int) -> None:
        """Apply the closest DPI accepted by the connected mouse, notifying if snapped."""
        lower, upper = self.dpi_adjustment.get_lower(), self.dpi_adjustment.get_upper()
        target = nearest_supported_dpi(int(min(max(requested, lower), upper)), self.usable_dpis())
        self.dpi_adjustment.set_value(target)
        self.dpi_entry.set_text(str(target))
        # The slider emits nothing if it already shows target (e.g. saved DPI above max_dpi)
        profile = self._get_profile()
        if profile is not None and profile.dpi.dpi != target:
            self._dpi_before_edit.setdefault(profile.id, profile.dpi.dpi)
            profile.set_dpi(DpiConfiguration(target, profile.dpi.shift_dpi))
            self.update_hint()
        if target != requested and self._on_show_toast is not None:
            self._on_show_toast(
                _('{value} DPI is not supported by this mouse; using {nearest}.').format(
                    value=requested, nearest=target
                )
            )

    def commit_dpi_entry(self) -> None:
        """Apply a manually typed DPI value; revert invalid text and skip unchanged values."""
        profile = self._get_profile()
        if profile is None:
            return
        text = self.dpi_entry.get_text().strip()
        if not text.isdecimal():
            self.dpi_entry.set_text(str(profile.dpi.dpi))
        elif int(text) != profile.dpi.dpi:
            self.set_supported_dpi(int(text))

    def finish_dpi_edit(self) -> None:
        """Commit pending text input and snap user-modified DPI before saving or applying."""
        self.commit_dpi_entry()
        profile = self._get_profile()
        if profile is not None and profile.dpi.dpi != self._dpi_before_edit.get(profile.id, profile.dpi.dpi):
            self.set_supported_dpi(profile.dpi.dpi)

    def clear_edit_tracking(self, profile_id: str) -> None:
        """Forget the pre-edit baseline DPI once a profile has been saved."""
        self._dpi_before_edit.pop(profile_id, None)

    def forget_supported_dpis(self) -> None:
        """Clear sensor DPI steps and any hardware-specific hint when no mouse is available."""
        self.supported_dpis = []
        self.dpi_row.set_subtitle("")

    def update_hint(self) -> None:
        """Show the snapped hardware DPI when the saved value is not directly supported."""
        profile = self._get_profile()
        if profile is None:
            return
        value = profile.dpi.dpi
        nearest = nearest_supported_dpi(value, self.usable_dpis())
        hint = "" if nearest == value else _('Your mouse will use {nearest} DPI').format(nearest=nearest)
        self.dpi_row.set_subtitle(hint)

    def make_quick_dpi_handler(self, dpi: int) -> Callable[[object], None]:
        """Return a click handler that applies one of the quick DPI presets."""
        def handler(_btn: object) -> None:
            self.set_supported_dpi(dpi)
        return handler

    def update_texts(self) -> None:
        """Refresh all translatable DPI group titles, descriptions, and active hints."""
        self.dpi_group.set_title(_('HERO 25K Sensor Sensitivity'))
        self.dpi_group.set_description(_('Adjust dots per inch (DPI) for precise aiming'))
        self.dpi_row.set_title(_('Primary Sensitivity'))
        self.shift_group.set_title(_('Sniper Button Sensitivity (DPI Shift)'))
        self.shift_group.set_description(_('Temporary sensitivity activated while holding the thumb button'))
        self.shift_row.set_title(_('Sniper DPI'))
        self.update_hint()

    def _on_dpi_slider_changed(self, adjustment: Gtk.Adjustment) -> None:
        val = int(adjustment.get_value())
        self.dpi_entry.set_text(str(val))
        if self._loading_profile:
            return
        profile = self._get_profile()
        if profile is not None:
            self._dpi_before_edit.setdefault(profile.id, profile.dpi.dpi)
            profile.set_dpi(DpiConfiguration(val, profile.dpi.shift_dpi))
            self.update_hint()

    def _on_shift_dpi_changed(self, spin: Gtk.SpinButton) -> None:
        if self._loading_profile:
            return
        val = int(spin.get_value())
        profile = self._get_profile()
        if profile is not None:
            profile.set_dpi(DpiConfiguration(profile.dpi.dpi, val))
