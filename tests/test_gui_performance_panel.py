"""
Unit tests for the modular DPI and performance panel component (PerformancePanel).
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk

from domain import DpiConfiguration, G502_VARIANTS, Profile
from gui.performance_panel import QUICK_DPIS, PerformancePanel
from i18n import TRANSLATIONS_ES, get_language, set_language


class TestPerformancePanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        Adw.init()

    def setUp(self) -> None:
        original_lang = get_language()
        self.addCleanup(set_language, original_lang, persist=False)
        set_language("en", persist=False)

        self.profile: Profile | None = Profile(
            profile_id="p-dpi",
            name="DPI Test",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=1600, shift_dpi=800),
        )
        self.toasts: list[str] = []
        self.panel = PerformancePanel(
            get_profile=lambda: self.profile,
            on_show_toast=self.toasts.append,
        )

    def test_load_profile_populates_widgets_without_mutation(self) -> None:
        target = Profile(
            profile_id="p-target",
            name="Precision",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=2400, shift_dpi=600),
        )
        original_updated_at = target.updated_at
        self.profile = target
        self.panel.supported_dpis = [1500, 2000, 3000]

        self.panel.load_profile(target)

        self.assertEqual(int(self.panel.dpi_adjustment.get_value()), 2400)
        self.assertEqual(int(self.panel.shift_dpi_adjustment.get_value()), 600)
        self.assertEqual(self.panel.dpi_entry.get_text(), "2400")
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Your mouse will use 2000 DPI")
        self.assertEqual(target.updated_at, original_updated_at)

    def test_load_profile_without_shift_dpi_resets_spin_without_mutation(self) -> None:
        with_sniper = Profile(
            profile_id="p-with-sniper",
            name="With Sniper",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=1600, shift_dpi=800),
        )
        without_sniper = Profile(
            profile_id="p-no-sniper",
            name="No Sniper",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=1600, shift_dpi=None),
        )
        original_updated_at = without_sniper.updated_at

        self.profile = with_sniper
        self.panel.load_profile(with_sniper)
        self.assertEqual(int(self.panel.shift_dpi_adjustment.get_value()), 800)

        self.profile = without_sniper
        self.panel.load_profile(without_sniper)

        self.assertEqual(int(self.panel.shift_dpi_adjustment.get_value()), 400)
        self.assertIsNone(without_sniper.dpi.shift_dpi)
        self.assertEqual(without_sniper.updated_at, original_updated_at)

    def test_load_above_mouse_maximum_preserves_entry_text_and_profile(self) -> None:
        high = Profile(
            profile_id="p-high-core",
            name="High Saved",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=16000, shift_dpi=800),
        )
        original_updated_at = high.updated_at
        self.profile = high
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])

        self.panel.load_profile(high)

        self.assertEqual(int(self.panel.dpi_adjustment.get_value()), 12000)
        self.assertEqual(self.panel.dpi_entry.get_text(), "16000")
        self.panel.finish_dpi_edit()
        self.assertEqual(high.dpi.dpi, 16000)
        self.assertEqual(high.updated_at, original_updated_at)

    def test_slider_and_sniper_spin_update_profile_dpi(self) -> None:
        assert self.profile is not None
        self.panel.load_profile(self.profile)

        self.panel.dpi_adjustment.set_value(3200)
        self.assertEqual(self.profile.dpi.dpi, 3200)
        self.assertEqual(self.profile.dpi.shift_dpi, 800)
        self.assertEqual(self.panel.dpi_entry.get_text(), "3200")

        self.panel.shift_dpi_adjustment.set_value(1200)
        self.assertEqual(self.profile.dpi.dpi, 3200)
        self.assertEqual(self.profile.dpi.shift_dpi, 1200)

    def test_set_supported_dpi_when_slider_does_not_emit_updates_profile_and_hint(self) -> None:
        high = Profile(
            profile_id="p-clamp",
            name="Clamped",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=16000, shift_dpi=800),
        )
        self.profile = high
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])
        self.panel.supported_dpis = [1500, 9000, 12000]
        self.panel.load_profile(high)
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Your mouse will use 12000 DPI")

        # Slider is already at 12000 (upper limit), so value-changed will not fire
        self.panel.set_supported_dpi(12000)
        self.assertEqual(high.dpi, DpiConfiguration(12000, 800))
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "")

    def test_set_supported_dpi_snaps_clamps_and_toasts(self) -> None:
        assert self.profile is not None
        self.panel.supported_dpis = [1500, 9000, 12000, 20000]
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])

        self.assertEqual(self.panel.usable_dpis(), [1500, 9000, 12000])

        # Exact match produces no toast
        self.toasts.clear()
        self.panel.set_supported_dpi(9000)
        self.assertEqual(self.profile.dpi.dpi, 9000)
        self.assertEqual(self.toasts, [])

        # Value above sensor max_dpi clamps and snaps to nearest usable DPI with toast
        self.panel.set_supported_dpi(18000)
        self.assertEqual(self.profile.dpi.dpi, 12000)
        self.assertEqual(self.panel.dpi_entry.get_text(), "12000")
        self.assertEqual(int(self.panel.dpi_adjustment.get_value()), 12000)
        self.assertEqual(len(self.toasts), 1)
        self.assertIn("18000", self.toasts[0])
        self.assertIn("12000", self.toasts[0])

    def test_effective_dpi_clamps_to_variant_and_usable_steps(self) -> None:
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])
        self.panel.supported_dpis = []
        high_profile = Profile(
            profile_id="p-high",
            name="High",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=21126),
        )
        self.assertEqual(self.panel.effective_dpi(high_profile), 12000)

        self.panel.adapt_to_variant(G502_VARIANTS["g502_hero"])
        self.panel.supported_dpis = [1500, 9000, 21000]
        self.assertEqual(self.panel.effective_dpi(high_profile), 21000)

    def test_commit_dpi_entry_handles_invalid_unchanged_and_lower_bound(self) -> None:
        assert self.profile is not None
        self.panel.load_profile(self.profile)
        self.panel.supported_dpis = [1500, 9000]

        # Non-decimal input reverts to profile's stored DPI
        self.panel.dpi_entry.set_text("abc")
        self.panel.commit_dpi_entry()
        self.assertEqual(self.panel.dpi_entry.get_text(), "1600")
        self.assertEqual(self.profile.dpi.dpi, 1600)

        # Unchanged decimal keeps stored DPI untouched (even if unsupported by mouse)
        self.panel.dpi_entry.set_text("1600")
        self.panel.commit_dpi_entry()
        self.assertEqual(self.profile.dpi.dpi, 1600)
        self.assertEqual(self.toasts, [])

        # Value below minimum bound clamps to 100 DPI cleanly via activate signal
        self.panel.supported_dpis = []
        self.panel.dpi_entry.set_text("50")
        self.panel.dpi_entry.emit("activate")
        self.assertEqual(self.profile.dpi.dpi, 100)
        self.assertEqual(self.panel.dpi_entry.get_text(), "100")

        # New valid value snaps to nearest supported DPI
        self.panel.supported_dpis = [1500, 9000]
        self.panel.dpi_entry.set_text("8800")
        self.panel.commit_dpi_entry()
        self.assertEqual(self.profile.dpi.dpi, 9000)
        self.assertEqual(self.panel.dpi_entry.get_text(), "9000")

    def test_entry_focus_leave_and_quick_button_signals_update_profile(self) -> None:
        assert self.profile is not None
        self.panel.load_profile(self.profile)

        self.panel.quick_dpi_buttons[5000].emit("clicked")
        self.assertEqual(self.profile.dpi.dpi, 5000)
        self.assertEqual(self.panel.dpi_entry.get_text(), "5000")

        focus_controllers = [
            ctrl
            for ctrl in self.panel.dpi_entry.observe_controllers()
            if isinstance(ctrl, Gtk.EventControllerFocus)
        ]
        self.assertEqual(len(focus_controllers), 1)
        self.panel.dpi_entry.set_text("7200")
        focus_controllers[0].emit("leave")
        self.assertEqual(self.profile.dpi.dpi, 7200)

    def test_finish_dpi_edit_and_clear_edit_tracking(self) -> None:
        assert self.profile is not None
        self.profile = Profile(
            profile_id="p-edit",
            name="Edit",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=8000),
        )
        self.panel.supported_dpis = [1500, 8500, 9000]
        self.panel.load_profile(self.profile)

        # Unmodified unsupported DPI stays untouched by finish_dpi_edit
        self.panel.finish_dpi_edit()
        self.assertEqual(self.profile.dpi.dpi, 8000)

        # Moving slider records baseline DPI and finish_dpi_edit snaps to mouse step
        self.panel.dpi_adjustment.set_value(8400)
        self.assertEqual(self.profile.dpi.dpi, 8400)
        self.panel.finish_dpi_edit()
        self.assertEqual(self.profile.dpi.dpi, 8500)

        # Clear tracking, then make 8500 unsupported; finish_dpi_edit must NOT snap it
        self.panel.clear_edit_tracking(self.profile.id)
        self.panel.supported_dpis = [1500, 9000]
        self.toasts.clear()
        self.panel.finish_dpi_edit()
        self.assertEqual(self.profile.dpi.dpi, 8500)
        self.assertEqual(self.toasts, [])

    def test_set_supported_dpi_tracks_baseline_when_supported_list_arrives_later(self) -> None:
        high = Profile(
            profile_id="p-deferred-snap",
            name="Deferred Snap",
            application_id="steam:230410",
            dpi=DpiConfiguration(dpi=16000),
        )
        self.profile = high
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])
        self.panel.supported_dpis = []
        self.panel.load_profile(high)

        # Set to 12000 when slider is already clamped and list is empty
        self.panel.set_supported_dpi(12000)
        self.assertEqual(high.dpi.dpi, 12000)

        # Supported list arrives later; finish_dpi_edit still remembers 16000 -> 12000 edit
        self.panel.supported_dpis = [1500, 9000]
        self.panel.finish_dpi_edit()
        self.assertEqual(high.dpi.dpi, 9000)

    def test_quick_presets_and_forget_supported_dpis(self) -> None:
        assert self.profile is not None
        self.assertEqual(QUICK_DPIS, [1500, 2500, 3800, 5000, 7000, 8500, 9000, 15000])
        self.panel.supported_dpis = [1500, 5000, 9000]
        self.panel.load_profile(self.profile)
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Your mouse will use 1500 DPI")

        # Disconnecting mouse clears active hint and supported_dpis
        self.panel.forget_supported_dpis()
        self.assertEqual(self.panel.supported_dpis, [])
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "")

        self.panel.supported_dpis = [1500, 5000, 9000]
        self.panel.make_quick_dpi_handler(5000)(None)
        self.assertEqual(self.profile.dpi.dpi, 5000)
        self.assertEqual(int(self.panel.dpi_adjustment.get_value()), 5000)
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "")

    def test_adapt_to_variant_and_update_texts_preserve_profile(self) -> None:
        assert self.profile is not None
        self.panel.supported_dpis = [1500, 9000]
        self.panel.load_profile(self.profile)
        self.panel.adapt_to_variant(G502_VARIANTS["g502_proteus_core"])

        self.assertEqual(int(self.panel.dpi_adjustment.get_upper()), 12000)
        self.assertEqual(int(self.panel.shift_dpi_adjustment.get_upper()), 12000)

        self.panel.adapt_to_variant(G502_VARIANTS["g502_hero"])
        self.assertEqual(int(self.panel.dpi_adjustment.get_upper()), 25600)
        self.assertEqual(int(self.panel.shift_dpi_adjustment.get_upper()), 25600)

        updated_at_before = self.profile.updated_at
        set_language("es", persist=False)
        self.panel.update_texts()

        self.assertEqual(self.panel.dpi_group.get_title(), TRANSLATIONS_ES["HERO 25K Sensor Sensitivity"])
        self.assertEqual(
            self.panel.dpi_group.get_description(),
            TRANSLATIONS_ES["Adjust dots per inch (DPI) for precise aiming"],
        )
        self.assertEqual(self.panel.dpi_row.get_title(), TRANSLATIONS_ES["Primary Sensitivity"])
        self.assertEqual(
            self.panel.shift_group.get_title(),
            TRANSLATIONS_ES["Sniper Button Sensitivity (DPI Shift)"],
        )
        self.assertEqual(
            self.panel.shift_group.get_description(),
            TRANSLATIONS_ES["Temporary sensitivity activated while holding the thumb button"],
        )
        self.assertEqual(self.panel.shift_row.get_title(), TRANSLATIONS_ES["Sniper DPI"])
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Tu ratón usará 1500 DPI")
        self.assertEqual(self.profile.updated_at, updated_at_before)

        set_language("en", persist=False)
        self.panel.update_texts()
        self.assertEqual(self.panel.dpi_group.get_title(), "HERO 25K Sensor Sensitivity")
        self.assertEqual(self.panel.dpi_group.get_description(), "Adjust dots per inch (DPI) for precise aiming")
        self.assertEqual(self.panel.dpi_row.get_title(), "Primary Sensitivity")
        self.assertEqual(
            self.panel.shift_group.get_description(),
            "Temporary sensitivity activated while holding the thumb button",
        )
        self.assertEqual(self.panel.shift_row.get_title(), "Sniper DPI")
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Your mouse will use 1500 DPI")


if __name__ == "__main__":
    unittest.main()
