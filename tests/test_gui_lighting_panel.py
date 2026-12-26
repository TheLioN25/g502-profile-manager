"""
Unit tests for the modular LED lighting panel component (LightingPanel).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk

from domain import DpiConfiguration, G502_VARIANTS, Profile
from gui.lighting_panel import LED_MODE_OPTIONS, QUICK_COLORS, SPEED_PRESETS, LightingPanel
from i18n import TRANSLATIONS_ES, get_language, set_language


class TestLightingPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()

    def setUp(self) -> None:
        original_lang = get_language()
        self.addCleanup(set_language, original_lang, persist=False)
        set_language("en", persist=False)

        self.profile: Profile | None = Profile(
            profile_id="p-led",
            name="LED Test",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=1600),
            led_color="#00E5FF",
            led_mode="on",
            led_duration=None,
        )
        self.preview_colors: list[str] = []
        self.panel = LightingPanel(
            get_profile=lambda: self.profile,
            on_color_preview=self.preview_colors.append,
        )

    def _assert_dialog_rgba(self, expected_r: float, expected_g: float, expected_b: float) -> None:
        rgba = self.panel.color_dialog_btn.get_rgba()
        self.assertAlmostEqual(rgba.red, expected_r, places=2)
        self.assertAlmostEqual(rgba.green, expected_g, places=2)
        self.assertAlmostEqual(rgba.blue, expected_b, places=2)

    def test_initial_state_and_load_profile_without_mutation(self) -> None:
        self.assertEqual(self.panel.led_mode_row.get_selected(), 0)
        self.assertEqual(self.panel.color_hex_entry.get_text(), "#00E5FF")
        self._assert_dialog_rgba(0.0, 229 / 255, 1.0)
        self.assertTrue(self.panel.led_mode_row.get_sensitive())
        self.assertTrue(self.panel.color_row.get_sensitive())
        self.assertTrue(self.panel.palette_row.get_sensitive())
        self.assertFalse(self.panel.duration_row.get_sensitive())
        self.assertFalse(self.panel.duration_slider_row.get_sensitive())

        target = Profile(
            profile_id="p-breath",
            name="Breathing",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=2400),
            led_color="#FF0033",
            led_mode="breathing",
            led_duration=3500,
        )
        original_updated_at = target.updated_at
        self.profile = target
        self.preview_colors.clear()

        self.panel.load_profile(target)

        self.assertEqual(self.panel.led_mode_row.get_selected(), 1)
        self.assertEqual(self.panel.color_hex_entry.get_text(), "#FF0033")
        self._assert_dialog_rgba(1.0, 0.0, 51 / 255)
        self.assertEqual(int(self.panel.duration_adjustment.get_value()), 3500)
        self.assertEqual(self.panel.duration_display_label.get_text(), "3.5 s (3500 ms)")
        self.assertTrue(self.panel.color_row.get_sensitive())
        self.assertTrue(self.panel.duration_row.get_sensitive())
        self.assertEqual(self.preview_colors, ["#FF0033"])
        self.assertEqual(target.updated_at, original_updated_at)

    def test_load_profile_without_color_resets_visual_preview_without_mutation(self) -> None:
        colored = Profile(
            profile_id="p-colored",
            name="Colored",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=1600),
            led_color="#FF0033",
        )
        uncolored = Profile(
            profile_id="p-none",
            name="Uncolored",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=1600),
            led_color=None,
        )
        uncolored_updated_at = uncolored.updated_at

        self.profile = colored
        self.panel.load_profile(colored)
        self.assertEqual(self.panel.color_hex_entry.get_text(), "#FF0033")

        self.preview_colors.clear()
        self.profile = uncolored
        self.panel.load_profile(uncolored)

        self.assertEqual(self.panel.color_hex_entry.get_text(), "#00E5FF")
        self._assert_dialog_rgba(0.0, 229 / 255, 1.0)
        self.assertEqual(self.preview_colors, ["#00E5FF"])
        self.assertIsNone(uncolored.led_color)
        self.assertEqual(uncolored.updated_at, uncolored_updated_at)

    def test_mode_transitions_update_sensitivity_and_profile(self) -> None:
        assert self.profile is not None

        self.panel.led_mode_row.set_selected(1)  # breathing
        self.assertEqual(self.profile.led_mode, "breathing")
        self.assertEqual(self.profile.led_duration, 2000)
        self.assertTrue(self.panel.color_row.get_sensitive())
        self.assertTrue(self.panel.palette_row.get_sensitive())
        self.assertTrue(self.panel.duration_row.get_sensitive())
        self.assertTrue(self.panel.duration_slider_row.get_sensitive())

        self.panel.led_mode_row.set_selected(2)  # cycle
        self.assertEqual(self.profile.led_mode, "cycle")
        self.assertFalse(self.panel.color_row.get_sensitive())
        self.assertFalse(self.panel.palette_row.get_sensitive())
        self.assertTrue(self.panel.duration_row.get_sensitive())

        self.panel.led_mode_row.set_selected(3)  # off
        self.assertEqual(self.profile.led_mode, "off")
        self.assertIsNone(self.profile.led_duration)
        self.assertFalse(self.panel.color_row.get_sensitive())
        self.assertFalse(self.panel.palette_row.get_sensitive())
        self.assertFalse(self.panel.duration_row.get_sensitive())
        self.assertFalse(self.panel.duration_slider_row.get_sensitive())

    def test_hex_entry_rgba_picker_and_quick_color_presets(self) -> None:
        assert self.profile is not None
        self.preview_colors.clear()

        # Valid lowercase hex is normalized and synchronized to the RGBA picker
        self.panel.color_hex_entry.set_text("#00ff66")
        self.assertEqual(self.profile.led_color, "#00FF66")
        self.assertEqual(self.preview_colors[-1], "#00FF66")
        self._assert_dialog_rgba(0.0, 1.0, 102 / 255)

        # Invalid 7-char hex must be ignored cleanly without crashing or updating preview
        count_before = len(self.preview_colors)
        with self.assertLogs("g502.gui", level="DEBUG"):
            self.panel.color_hex_entry.set_text("#GGGGGG")
        self.assertEqual(self.profile.led_color, "#00FF66")
        self.assertEqual(len(self.preview_colors), count_before)

        # RGBA picker updates hex entry and profile
        rgba = Gdk.RGBA()
        self.assertTrue(rgba.parse("#FFCC00"))
        self.panel.color_dialog_btn.set_rgba(rgba)
        self.assertEqual(self.panel.color_hex_entry.get_text(), "#FFCC00")
        self.assertEqual(self.profile.led_color, "#FFCC00")
        self.assertEqual(self.preview_colors[-1], "#FFCC00")

        # Quick color preset handler updates UI, picker, preview, and profile
        self.panel.make_quick_color_handler("#5500DD")(None)
        self.assertEqual(self.panel.color_hex_entry.get_text(), "#5500DD")
        self.assertEqual(self.profile.led_color, "#5500DD")
        self.assertEqual(self.preview_colors[-1], "#5500DD")
        self._assert_dialog_rgba(85 / 255, 0.0, 221 / 255)

    def test_valid_hex_propagates_unexpected_callback_error(self) -> None:
        def broken_preview(_hex_code: str) -> None:
            raise RuntimeError("diagram exploded")

        self.panel._updating_ui = True
        try:
            self.panel.color_hex_entry.set_text("#FF0033")
        finally:
            self.panel._updating_ui = False

        self.panel._on_color_preview = broken_preview
        with self.assertRaisesRegex(RuntimeError, "diagram exploded"):
            self.panel._on_color_hex_changed(self.panel.color_hex_entry)

    def test_duration_slider_and_quick_presets(self) -> None:
        assert self.profile is not None

        # Moving slider in static mode updates visual label without illegal duration on 'on'
        self.panel.make_quick_duration_handler(5000)(None)
        self.assertEqual(self.panel.duration_display_label.get_text(), "5.0 s (5000 ms)")
        self.assertEqual(self.profile.led_mode, "on")
        self.assertIsNone(self.profile.led_duration)

        # In breathing mode, quick duration presets update profile duration
        self.panel.led_mode_row.set_selected(1)
        self.panel.make_quick_duration_handler(3000)(None)
        self.assertEqual(self.profile.led_duration, 3000)
        self.assertEqual(self.panel.duration_display_label.get_text(), "3.0 s (3000 ms)")

    def test_adapt_to_variant_updates_descriptions_and_recovers_rgb(self) -> None:
        # G502 X (no lighting) -> direct jump back to G502 HERO must re-enable mode & RGB controls
        self.panel.adapt_to_variant(G502_VARIANTS["g502_x"])
        self.assertFalse(self.panel.led_mode_row.get_sensitive())
        self.assertFalse(self.panel.color_row.get_sensitive())
        self.assertFalse(self.panel.palette_row.get_sensitive())
        self.assertFalse(self.panel.duration_row.get_sensitive())
        self.assertFalse(self.panel.duration_slider_row.get_sensitive())
        self.assertIn("G502 X", self.panel.led_group.get_description())

        self.panel.adapt_to_variant(G502_VARIANTS["g502_hero"])
        self.assertTrue(self.panel.led_mode_row.get_sensitive())
        self.assertTrue(self.panel.color_row.get_sensitive())
        self.assertTrue(self.panel.palette_row.get_sensitive())
        self.assertIn("2", self.panel.led_group.get_description())

        # G502 Proteus Core (monochrome blue, breathing mode enables duration only)
        self.panel.led_mode_row.set_selected(1)
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])
        self.assertTrue(self.panel.led_mode_row.get_sensitive())
        self.assertFalse(self.panel.color_row.get_sensitive())
        self.assertFalse(self.panel.palette_row.get_sensitive())
        self.assertTrue(self.panel.duration_row.get_sensitive())
        self.assertIn("1", self.panel.led_group.get_description())
        self.assertIn("G502 Proteus Core", self.panel.led_group.get_description())

    def test_update_texts_switches_languages_and_preserves_state(self) -> None:
        assert self.profile is not None
        self.panel.led_mode_row.set_selected(1)
        self.panel.adapt_to_variant(G502_VARIANTS["g502_x"])
        self.panel.update_texts()

        self.assertEqual(self.panel.led_group.get_title(), "LIGHTSYNC RGB Lighting")
        self.assertEqual(self.panel.color_row.get_title(), "Lighting Color")
        self.assertIn("G502 X", self.panel.led_group.get_description())
        self.assertEqual(self.panel.led_mode_row.get_selected(), 1)
        updated_at_before = self.profile.updated_at

        set_language("es", persist=False)
        self.panel.update_texts()

        self.assertEqual(self.panel.led_group.get_title(), TRANSLATIONS_ES["LIGHTSYNC RGB Lighting"])
        self.assertEqual(self.panel.color_row.get_title(), TRANSLATIONS_ES["Lighting Color"])
        self.assertIn("G502 X", self.panel.led_group.get_description())
        self.assertEqual(self.panel.led_mode_row.get_selected(), 1)
        self.assertEqual(self.profile.led_mode, "breathing")
        self.assertEqual(self.profile.updated_at, updated_at_before)

        mode_model = self.panel.led_mode_row.get_model()
        self.assertEqual(mode_model.get_string(1), TRANSLATIONS_ES["Breathing (Pulse)"])
        speed_btn, speed_key = self.panel._duration_preset_buttons[2]
        self.assertEqual(speed_btn.get_label(), TRANSLATIONS_ES[speed_key])
        palette_btn, hex_code, color_name = self.panel._palette_buttons[0]
        self.assertEqual(palette_btn.get_tooltip_text(), f"{TRANSLATIONS_ES[color_name]} ({hex_code})")

        set_language("en", persist=False)
        self.panel.update_texts()
        self.assertEqual(self.panel.color_row.get_title(), "Lighting Color")
        self.assertEqual(self.panel.led_mode_row.get_model().get_string(1), "Breathing (Pulse)")
        self.assertEqual(speed_btn.get_label(), speed_key)
        self.assertEqual(palette_btn.get_tooltip_text(), f"{color_name} ({hex_code})")

    def test_single_css_provider_reused_and_headless_display_safe(self) -> None:
        loaded_css: list[str] = []
        with (
            patch("gui.lighting_panel.Gdk.Display.get_default", return_value=MagicMock()),
            patch("gui.lighting_panel.Gtk.StyleContext.add_provider_for_display") as add_provider,
            patch(
                "gui.lighting_panel.Gtk.CssProvider.load_from_string",
                side_effect=lambda css: loaded_css.append(css),
            ),
        ):
            panel_with_display = LightingPanel(get_profile=lambda: None)
            add_provider.assert_called_once()
            self.assertEqual(len(panel_with_display._swatch_css_rules), len(QUICK_COLORS))
            self.assertTrue(loaded_css)
            self.assertIn(".color-swatch-00e5ff", loaded_css[-1])

        with patch("gui.lighting_panel.Gdk.Display.get_default", return_value=None):
            panel_headless = LightingPanel(get_profile=lambda: None)
            self.assertIsNone(panel_headless._swatch_css_provider)

    def test_constants_and_speed_presets_have_translations(self) -> None:
        for _hex, color_name in QUICK_COLORS:
            self.assertIn(color_name, TRANSLATIONS_ES)
        for _mode, mode_label in LED_MODE_OPTIONS:
            self.assertIn(mode_label, TRANSLATIONS_ES)
        for _ms, speed_label in SPEED_PRESETS:
            self.assertIn(speed_label, TRANSLATIONS_ES)


if __name__ == "__main__":
    unittest.main()
