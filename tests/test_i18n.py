"""
Unit tests for the Internationalization (i18n) module.
"""

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

import i18n
from i18n import (
    I18nManager,
    _,
    get_available_languages,
    get_language,
    gettext,
    register_language_change_callback,
    set_language,
    set_preferences_file,
    unregister_language_change_callback,
)


class TestI18n(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.pref_file = Path(self.temp_dir) / "test-preferences.json"
        # Configure temporary file to avoid interfering with user preferences
        set_preferences_file(self.pref_file)
        set_language("es", persist=False)

    def tearDown(self):
        # Restore default configuration
        set_preferences_file(i18n.DEFAULT_PREFERENCES_FILE)
        set_language("es", persist=False)
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_default_language_is_english(self):
        set_language("en", persist=False)
        self.assertEqual(get_language(), "en")
        self.assertEqual(i18n.DEFAULT_LANGUAGE, "en")
        self.assertEqual(_("Apply to Mouse"), "Apply to Mouse")
        self.assertEqual(_("Save"), "Save")

    def test_translation_to_spanish(self):
        set_language("es", persist=False)
        self.assertEqual(get_language(), "es")
        self.assertEqual(_("Apply to Mouse"), "Aplicar al Ratón")
        self.assertEqual(_("Save"), "Guardar")
        self.assertEqual(_("Auto-Profile"), "Auto-Perfil")
        self.assertEqual(_("Searching for mouse..."), "Buscando mouse...")
        self.assertEqual(_("Primary Sensitivity"), "Sensibilidad Principal")
        self.assertEqual(_("LIGHTSYNC RGB Lighting"), "Iluminación LIGHTSYNC RGB")
        self.assertEqual(_("Give Feedback / Report"), "Dar Feedback / Reportar")

        # [M-01, M-02, M-03, M-04] Validate bilingual strings with 'or' conjunctions
        self.assertEqual(
            _("Automatic profile switching based on active game or application"),
            "Conmutación automática de perfiles según el juego o aplicación activa",
        )
        self.assertEqual(
            _("Duration of each pulse or color cycle"),
            "Duración de cada pulsación o ciclo de color",
        )
        self.assertEqual(
            _("Copy selection to clipboard (Ctrl+C)"),
            "Copiar selección al portapapeles (Ctrl+C)",
        )
        self.assertEqual(
            _("Toggle music or video playback"),
            "Alternar reproducción de música o video",
        )

    def test_untranslated_key_returns_original(self):
        set_language("es", persist=False)
        unknown = "Untranslated arbitrary text"
        self.assertEqual(_(unknown), unknown)
        self.assertEqual(gettext(unknown), unknown)

    def test_invalid_language_falls_back_to_default(self):
        set_language("fr", persist=False)
        self.assertEqual(get_language(), "en")
        self.assertEqual(_("Save"), "Save")

    def test_available_languages_catalog(self):
        langs = get_available_languages()
        self.assertIn("es", langs)
        self.assertIn("en", langs)
        self.assertEqual(langs["es"], "Español")
        self.assertEqual(langs["en"], "English")

    def test_persistence_atomic_write_and_reload(self):
        # Save in English
        set_language("en", persist=True)
        self.assertTrue(self.pref_file.exists())

        with open(self.pref_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(data.get("language"), "en")

        # Create a new independent instance and verify it loads "en"
        new_manager = I18nManager(preferences_file=self.pref_file)
        self.assertEqual(new_manager.get_language(), "en")
        self.assertEqual(new_manager.translate("Save"), "Save")
        new_manager.set_language("es", persist=False)
        self.assertEqual(new_manager.translate("Save"), "Guardar")

    def test_language_change_callbacks(self):
        notified = []

        def callback(new_lang):
            notified.append(new_lang)

        register_language_change_callback(callback)
        try:
            set_language("en", persist=False)
            self.assertEqual(notified, ["en"])

            set_language("es", persist=False)
            self.assertEqual(notified, ["en", "es"])
        finally:
            unregister_language_change_callback(callback)

        # After unregistering, must not receive further notifications
        set_language("en", persist=False)
        self.assertEqual(notified, ["en", "es"])




    def test_lighting_and_feedback_translations(self):
        set_language("es", persist=False)
        self.assertEqual(_("Calibrated G502 Colors:"), "Colores Calibrados G502:")
        self.assertEqual(_("Interactive color picker"), "Selector de color interactivo")
        self.assertEqual(_("1s (Fast)"), "1s (Rápido)")
        self.assertEqual(_("2s (Normal)"), "2s (Normal)")
        self.assertEqual(_("3s (Smooth)"), "3s (Suave)")
        self.assertEqual(_("5s (Slow)"), "5s (Lento)")
        self.assertEqual(_("10s (Relax)"), "10s (Relax)")
        self.assertEqual(
            _("Customize mode, color and effects of the G logo and DPI indicators ({zones} zones)").format(zones=2),
            "Personaliza el modo, color y efectos del logotipo G e indicadores DPI ({zones} zonas)".format(zones=2)
        )
        self.assertEqual(
            _("Experimental support for {short_name}: Help us calibrate it by reporting any issues.").format(short_name="G502 X"),
            "Soporte experimental para G502 X: Ayúdanos a calibrarlo reportando cualquier anomalía."
        )
        self.assertEqual(_("Help Us Improve and Calibrate Your Mouse"), "Ayúdanos a Mejorar y Calibrar tu Ratón")
        self.assertEqual(_("💬 Open in Reddit"), "💬 Abrir en Reddit")

    def test_detect_system_language(self):
        from unittest.mock import patch
        import os

        # Spanish case
        with patch.dict(os.environ, {"LANG": "es_CO.UTF-8", "LC_ALL": "", "LC_MESSAGES": ""}):
            self.assertEqual(i18n.detect_system_language(), "es")

        with patch.dict(os.environ, {"LANG": "es_ES.UTF-8", "LC_ALL": "", "LC_MESSAGES": ""}):
            self.assertEqual(i18n.detect_system_language(), "es")

        # English case
        with patch.dict(os.environ, {"LANG": "en_US.UTF-8", "LC_ALL": "", "LC_MESSAGES": ""}):
            self.assertEqual(i18n.detect_system_language(), "en")

        # International case (e.g., French, German) -> English fallback
        with patch.dict(os.environ, {"LANG": "fr_FR.UTF-8", "LC_ALL": "", "LC_MESSAGES": ""}):
            self.assertEqual(i18n.detect_system_language(), "en")

    def test_first_run_auto_detection_and_creation(self):
        from unittest.mock import patch
        import os

        # If preferences file does not exist and system is in English,
        # must auto-detect "en" and persist it
        test_pref = Path(self.temp_dir) / "first_run_pref.json"
        self.assertFalse(test_pref.exists())

        with patch.dict(os.environ, {"LANG": "en_GB.UTF-8", "LC_ALL": "", "LC_MESSAGES": ""}):
            manager = I18nManager(preferences_file=test_pref)
            self.assertEqual(manager.get_language(), "en")
            self.assertTrue(test_pref.exists())
            with open(test_pref, "r", encoding="utf-8") as f:
                saved = json.load(f)
            self.assertEqual(saved.get("language"), "en")

    def test_cli_status_i18n_formatting(self):
        import io
        from unittest.mock import MagicMock, patch
        from cli import cmd_status

        mock_repo = MagicMock()
        mock_repo.list_all.return_value = []
        mock_adapter = MagicMock()
        mock_adapter.find_device.return_value = None

        with patch("cli.get_services", return_value=(mock_repo, MagicMock(), MagicMock(), mock_adapter, MagicMock())):
            # In Spanish
            set_language("es", persist=False)
            out_es = io.StringIO()
            with patch("sys.stdout", out_es):
                cmd_status(MagicMock())
            self.assertIn("G502 Profile Manager - Estado", out_es.getvalue())
            self.assertIn("Ningún ratón G502 detectado", out_es.getvalue())

            # In English
            set_language("en", persist=False)
            out_en = io.StringIO()
            with patch("sys.stdout", out_en):
                cmd_status(MagicMock())
            self.assertIn("G502 Profile Manager - Status", out_en.getvalue())
            self.assertIn("No G502 mouse detected", out_en.getvalue())

    def test_all_source_i18n_keys_exist_in_translations_es(self):
        """Verify via AST that every literal _(...) call in src/ has an entry in TRANSLATIONS_ES."""
        import ast

        src_root = Path(__file__).resolve().parent.parent / "src"
        used_keys: set[str] = set()
        for py_file in sorted(src_root.rglob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "_"
                    and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)
                ):
                    used_keys.add(node.args[0].value)

        missing = sorted(used_keys - set(i18n.TRANSLATIONS_ES.keys()))
        self.assertEqual(missing, [], f"Missing TRANSLATIONS_ES keys: {missing}")

    def test_dynamic_ui_constants_exist_in_translations_es(self):
        """Protect dynamic UI constants passed to _(var) from accidental i18n pruning."""
        from gui.lighting_panel import LED_MODE_OPTIONS, QUICK_COLORS
        from gui.window import BUTTON_DEFINITIONS

        dynamic_keys: set[str] = set()
        for category, buttons in BUTTON_DEFINITIONS:
            dynamic_keys.add(category)
            for _btn_id, label, _icon in buttons:
                dynamic_keys.add(label)
        for _hex, color_name in QUICK_COLORS:
            dynamic_keys.add(color_name)
        for _mode, mode_label in LED_MODE_OPTIONS:
            dynamic_keys.add(mode_label)

        missing = sorted(dynamic_keys - set(i18n.TRANSLATIONS_ES.keys()))
        self.assertEqual(missing, [], f"Missing dynamic TRANSLATIONS_ES keys: {missing}")


if __name__ == "__main__":
    unittest.main()
