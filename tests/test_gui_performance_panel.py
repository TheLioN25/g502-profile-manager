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
from gi.repository import Adw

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

    def test_commit_dpi_entry_handles_invalid_unchanged_and_new_values(self) -> None:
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

        # New valid value snaps to nearest supported DPI
        self.panel.dpi_entry.set_text("8800")
        self.panel.commit_dpi_entry()
        self.assertEqual(self.profile.dpi.dpi, 9000)
        self.assertEqual(self.panel.dpi_entry.get_text(), "9000")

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

        # After clear_edit_tracking, current DPI becomes the clean baseline again
        self.panel.clear_edit_tracking(self.profile.id)
        self.toasts.clear()
        self.panel.finish_dpi_edit()
        self.assertEqual(self.profile.dpi.dpi, 8500)
        self.assertEqual(self.toasts, [])

    def test_quick_presets_and_forget_supported_dpis(self) -> None:
        assert self.profile is not None
        self.assertEqual(QUICK_DPIS, [1500, 2500, 3800, 5000, 7000, 8500, 9000, 15000])
        self.panel.supported_dpis = [1500, 5000, 9000]
        self.panel.load_profile(self.profile)
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Your mouse will use 1500 DPI")

        self.panel.make_quick_dpi_handler(5000)(None)
        self.assertEqual(self.profile.dpi.dpi, 5000)
        self.assertEqual(int(self.panel.dpi_adjustment.get_value()), 5000)
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "")

        # Disconnecting mouse clears supported_dpis and any active hint
        self.panel.forget_supported_dpis()
        self.assertEqual(self.panel.supported_dpis, [])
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
        self.assertEqual(self.panel.dpi_row.get_title(), TRANSLATIONS_ES["Primary Sensitivity"])
        self.assertEqual(
            self.panel.shift_group.get_title(),
            TRANSLATIONS_ES["Sniper Button Sensitivity (DPI Shift)"],
        )
        self.assertEqual(self.panel.shift_row.get_title(), TRANSLATIONS_ES["Sniper DPI"])
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Tu ratón usará 1500 DPI")
        self.assertEqual(self.profile.updated_at, updated_at_before)

        set_language("en", persist=False)
        self.panel.update_texts()
        self.assertEqual(self.panel.dpi_group.get_title(), "HERO 25K Sensor Sensitivity")
        self.assertEqual(self.panel.dpi_row.get_title(), "Primary Sensitivity")
        self.assertEqual(self.panel.shift_row.get_title(), "Sniper DPI")
        self.assertEqual(self.panel.dpi_row.get_subtitle(), "Your mouse will use 1500 DPI")


if __name__ == "__main__":
    unittest.main()
