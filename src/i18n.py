"""
Central Internationalization (i18n) module for G502 Profile Manager.

Provides standard translation via _(text), atomic persistence of user
preferences (~/.config/g502-preferences.json), and full bilingual support
(Spanish / English).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Callable

logger = logging.getLogger("g502.i18n")

AVAILABLE_LANGUAGES: dict[str, str] = {
    "es": "Español",
    "en": "English",
}

def get_default_preferences_file() -> Path:
    """Canonical dynamic source for the user preferences file."""
    return Path.home() / ".config/g502-preferences.json"


DEFAULT_LANGUAGE: str = "en"
DEFAULT_PREFERENCES_FILE: Path = get_default_preferences_file()

# Complete Spanish translation catalog (English is the base language)
TRANSLATIONS_ES: dict[str, str] = {
    # Ventana Principal y HeaderBar
    "G502 Profile Manager": "G502 Profile Manager",
    "Select an application": "Selecciona una aplicación",
    "Searching for mouse...": "Buscando mouse...",
    "Auto-Profile": "Auto-Perfil",
    "Automatic profile switching based on active game or application": "Conmutación automática de perfiles según el juego o aplicación activa",
    "OSD Notifications enabled (click to mute)": "Notificaciones OSD activadas (clic para silenciar)",
    "OSD Notifications muted (click to enable)": "Notificaciones OSD silenciadas (clic para activar)",
    "🔔 OSD Notifications enabled": "🔔 Notificaciones OSD activadas",
    "🔕 OSD Notifications muted": "🔕 Notificaciones OSD silenciadas",
    "Apply to Mouse": "Aplicar al Ratón",
    "Write profile directly to mouse hardware": "Escribir perfil directamente al ratón",
    "Save": "Guardar",
    "Save profile changes": "Guardar cambios del perfil",
    "My Games & Apps": "Mis Juegos y Apps",
    "Installed on system": "Instalados en el sistema",
    "Refresh library": "Refrescar biblioteca",
    "Select profile for this game": "Seleccionar perfil para este juego",
    "Create new profile": "Crear nuevo perfil",
    "Profile options": "Opciones del perfil",
    "⭐ Set as Default": "⭐ Marcar como Predeterminado",
    "📋 Duplicate Profile": "📋 Duplicar Perfil",
    "🗑️ Delete Profile": "🗑️ Eliminar Perfil",

    # Pestañas / Stack
    "Buttons": "Botones",
    "Performance (DPI)": "Rendimiento (DPI)",
    "Interactive G502 Diagram": "Esquema Interactivo G502",
    "Click any mouse button to assign an action": "Haz clic en cualquier botón del ratón para asignar una acción",
    "Unassigned": "Sin asignar",
    # Hardware & Estado
    "Connected": "Conectado",
    "Disconnected": "Desconectado",
    "○ Mouse Disconnected": "○ Ratón Desconectado",
    "○ ratbagd not available": "○ ratbagd no disponible",

    # Sidebar y Búsqueda
    "Configured": "Configurado",
    "Search game or app...": "Buscar juego o app...",

    # Columna de botones y chips
    "No action assigned": "Sin acción asignada",
    "Change": "Cambiar",
    "Calibrated G502 Colors:": "Colores Calibrados G502:",
    "Effect Speed": "Velocidad del Efecto",
    "Duration of each pulse or color cycle": "Duración de cada pulsación o ciclo de color",
    "1s (Fast)": "1s (Rápido)",
    "2s (Normal)": "2s (Normal)",
    "3s (Smooth)": "3s (Suave)",
    "5s (Slow)": "5s (Lento)",
    "10s (Relax)": "10s (Relax)",

    # Submenú Modal de Asignación (Categorías de Presets)
    "Clipboard": "Portapapeles",
    "Navigation": "Navegación",
    "Multimedia": "Multimedia",
    "Combat": "Combate",
    "Weapons": "Armas",
    "Abilities": "Habilidades",
    "Profession": "Profesión",
    "Support & Elite": "Apoyo y Élite",
    "Movement": "Movimiento",
    "Interaction": "Interacción",
    "Editing": "Edición",
    "General": "General",
    "Command:": "Comando:",

    # Acciones de escritorio (Presets)
    "Copy": "Copiar",
    "Copy selection to clipboard (Ctrl+C)": "Copiar selección al portapapeles (Ctrl+C)",
    "Paste": "Pegar",
    "Paste clipboard content (Ctrl+V)": "Pegar contenido del portapapeles (Ctrl+V)",
    "Cut": "Cortar",
    "Cut selection to clipboard (Ctrl+X)": "Cortar selección al portapapeles (Ctrl+X)",
    "Undo": "Deshacer",
    "Undo last action (Ctrl+Z)": "Deshacer última acción (Ctrl+Z)",
    "Redo": "Rehacer",
    "Redo last undone action (Ctrl+Y)": "Rehacer última acción deshecha (Ctrl+Y)",
    "Next Tab": "Pestaña Siguiente",
    "Advance to next tab in browser or IDE (Ctrl+Tab)": "Avanzar a la siguiente pestaña en navegador o IDE (Ctrl+Tab)",
    "Previous Tab": "Pestaña Anterior",
    "Go back to previous tab (Ctrl+Shift+Tab)": "Retroceder a la pestaña anterior (Ctrl+Shift+Tab)",
    "Close Tab": "Cerrar Pestaña",
    "Close active tab (Ctrl+W)": "Cerrar la pestaña activa (Ctrl+W)",
    "Mute Audio": "Silenciar Audio",
    "Toggle master volume mute": "Alternar silencio del volumen maestro",
    "Play / Pause": "Reproducir / Pausar",
    "Toggle music or video playback": "Alternar reproducción de música o video",

    # Acciones comunes de juegos (Warframe, GW2, AION 2)
    "Ability 1": "Habilidad 1",
    "Ability 2": "Habilidad 2",
    "Ability 3": "Habilidad 3",
    "Ability 4 (Ultimate)": "Habilidad 4 (Ultimate)",
    "Transference / Operator": "Transferencia / Operador",
    "Primary Weapon": "Arma Primaria",
    "Secondary Weapon": "Arma Secundaria",
    "Melee": "Cuerpo a Cuerpo",
    "Heavy Attack / Alt Fire": "Ataque Pesado / Disparo Alt",
    "Waypoint / Tag": "Marcar Punto de Ruta",

    "Status": "Estado",
    "Hardware": "Hardware",
    "Max Sensor": "Sensor máx",
    "No RGB": "Sin RGB",
    "zone(s)": "zona(s)",
    "Lighting": "Iluminación",
    "Support": "Soporte",
    "Experimental (report anomalies at:": "Experimental (reporta anomalías en:",
    "No G502 mouse detected via libratbag.": "Ningún ratón G502 detectado vía libratbag.",
    "Repository": "Repositorio",
    "registered profile(s)": "perfil(es) registrado(s)",

    "Side Buttons": "Laterales",
    "Top Buttons": "Superiores",
    "Scroll Wheel": "Rueda de Desplazamiento",
    "Primary Clicks": "Clics Principales",
    "Button G5 (Front Side)": "Botón G5 (Lateral Delantero)",
    "Button G4 (Rear Side)": "Botón G4 (Lateral Trasero)",
    "SNIPER Button (Thumb / DPI Shift)": "Botón SNIPER (Pulgar / DPI Shift)",
    "Button G7 (DPI Down)": "Botón G7 (DPI Down)",
    "Button G8 (DPI Up)": "Botón G8 (DPI Up)",
    "Button G9 (Profile Switch / Top)": "Botón G9 (Cambio de Perfil / Superior)",
    "Middle Click (Wheel)": "Clic Central (Rueda)",
    "Wheel Tilt Left": "Inclinación Rueda Izquierda",
    "Wheel Tilt Right": "Inclinación Rueda Derecha",

    "Remove Assignment": "Quitar Asignación",
    "Catalog for": "Catálogo de",
    "Search action or ability...": "Buscar acción o habilidad...",
    "Directly assign any keyboard key": "Asigna directamente cualquier tecla del teclado",
    "Enter a descriptive name for this configuration.": "Ingresa un nombre descriptivo para esta configuración.",
    "Alternative": "Alternativo",
    "Assign": "Asignar",

    "Custom Assignment": "Asignación Personalizada",
    "Key or shortcut": "Tecla o atajo",
    "Reset to Factory Default": "Restablecer a Valor de Fábrica",
    "Create New Profile": "Crear Nuevo Perfil",
    "Profile Details": "Detalles del Perfil",
    "Profile Name": "Nombre del Perfil",
    "Language / Idioma": "Idioma / Language",
    "Change language": "Cambiar idioma",

    # Sección DPI
    "DPI Sensitivity": "Sensibilidad DPI",
    "Active DPI Level": "Nivel DPI Activo",
    "Sniper / Shift DPI": "DPI Sniper / Cambio",
    "Alternative DPI when pressing the Sniper button": "DPI alternativo al presionar el botón Sniper",

    # Sección Iluminación LED
    "LED Lighting": "Iluminación LED",
    "Primary Color": "Color Primario",
    "Logo and lighting strip color": "Color del logotipo y franjas luminosas",
    "Mode": "Modo",
    "Static": "Estático",
    "Breathing": "Respiración",
    "Color Cycle": "Ciclo de Color",
    "Off": "Apagado",

    # Sección Asignación de Botones
    "Button Mapping": "Asignación de Botones",
    "Click any button on the diagram to assign a key or macro": "Haz clic en cualquier botón del diagrama para asignarle una tecla o macro",

    # Banner Comunitario y Diálogo de Feedback
    "Experimental support: Help us calibrate this model by reporting any anomalies.": "Soporte experimental: Ayúdanos a calibrar este modelo reportando cualquier anomalía.",
    "Give Feedback / Report": "Dar Feedback / Reportar",
    "HERO 25K Sensor Sensitivity": "Sensibilidad del Sensor HERO 25K",
    "Adjust dots per inch (DPI) for precise aiming": "Ajusta los puntos por pulgada (DPI) para una puntería precisa",
    "Primary Sensitivity": "Sensibilidad Principal",
    "{value} DPI is not supported by this mouse; using {nearest}.": "El ratón no admite {value} DPI; se usará {nearest}.",
    "Your mouse will use {nearest} DPI": "Tu ratón usará {nearest} DPI",
    "Sniper Button Sensitivity (DPI Shift)": "Sensibilidad del Botón Sniper (DPI Shift)",
    "Temporary sensitivity activated while holding the thumb button": "Sensibilidad temporal activada al mantener presionado el botón pulgar",
    "Sniper DPI": "DPI de Francotirador",
    "LIGHTSYNC RGB Lighting": "Iluminación LIGHTSYNC RGB",
    "Customize the mode, color, and effects of the G logo and DPI indicator": "Personaliza el modo, color y efectos del logotipo G e indicador DPI",
    "Lighting Effect": "Efecto de Iluminación",
    "Lighting Color": "Color de Iluminación",
    "Click the sample to open the palette or enter the hex code": "Haz clic en la muestra para abrir la paleta o introduce el código hexadecimal",
    "Breathing (Pulse)": "Respiración (Pulsación)",
    "Spectrum Cycle (Rainbow)": "Ciclo de Espectro (Arcoíris)",
    "Help Us Improve and Calibrate Your Mouse": "Ayúdanos a Mejorar y Calibrar tu Ratón",
    "💬 Open in Reddit": "💬 Abrir en Reddit",
    "🐙 GitHub Issues": "🐙 GitHub Issues",
    "• Reddit: Great for quick community feedback without developer knowledge.": "• Reddit: Ideal para comentar rápido en la comunidad sin necesidad de conocimientos de desarrollo.",
    "• GitHub: Recommended for detailed technical reports and bug tracking.": "• GitHub: Recomendado para reportes técnicos detallados y seguimiento de bugs.",

    "Feedback & Compatibility Reports": "Feedback y Reportes de Compatibilidad",
    "Where would you like to share your feedback?": "¿Dónde prefieres compartir tus observaciones?",
    "Reddit (Official Thread)": "Reddit (Hilo Oficial)",
    "GitHub (Open Issue)": "GitHub (Abrir Issue)",
    "G502 Reddit Community": "Comunidad Reddit sobre G502",
    "Technical tracking and bugs": "Seguimiento técnico y bugs",

    # Diálogos Modales (Crear, Eliminar)
    "New Profile": "Nuevo Perfil",
    "Profile Name:": "Nombre del Perfil:",
    "Create": "Crear",
    "Cancel": "Cancelar",
    "OK": "Aceptar",
    "Delete": "Eliminar",
    "Are you sure you want to delete this profile?": "¿Estás seguro de que deseas eliminar este perfil?",
    "This action cannot be undone.": "Esta acción no se puede deshacer.",

    # Selector de Acciones
    "Assign Button": "Asignar Botón",
    "Recommended Actions": "Acciones Recomendadas",
    "Custom Key": "Tecla Personalizada",
    "Press a key...": "Presiona una tecla...",
    "Search actions...": "Buscar acciones...",
    "Uncategorized": "Sin categoría",

    # Diagrama del Ratón (Nombres Canónicos de Botones)
    "Left Click": "Clic Izquierdo",
    "Right Click": "Clic Derecho",
    "Middle Click": "Clic Central",
    "Wheel Left": "Rueda Izq.",
    "Wheel Right": "Rueda Der.",
    "Button G5 (Forward)": "Botón G5 (Delantero)",
    "Button G4 (Back)": "Botón G4 (Trasero)",
    "SNIPER Button": "Botón SNIPER",
    "Button G9 (Profile)": "Botón G9 (Perfil)",

    # Variantes históricas y alternativas de nombres de botones
    "Sniper Button": "Botón Sniper",
    "Button G7": "Botón G7",
    "Button G8": "Botón G8",
    "Button G9": "Botón G9",
    "Unassigned (default)": "Sin asignar (predeterminado)",

    # Presets de Acciones Comunes y Juegos
    "Crouch / Slide": "Agacharse / Deslizarse",
    "Melee Attack": "Ataque Cuerpo a Cuerpo",
    "Contextual / Interact": "Contextual / Interactuar",
    "Healing": "Curación",
    "Dodge": "Esquivar (Dodge)",
    "Ability 1 (Auto-attack)": "Habilidad 1 (Auto-attack)",
    "Elite Ability": "Habilidad de Élite",

    # Notificaciones Toast
    "Profile saved successfully.": "Perfil guardado exitosamente.",
    "Profile applied to mouse successfully.": "Perfil aplicado al ratón con éxito.",
    "Profile duplicated successfully.": "Perfil duplicado exitosamente.",
    "Profile deleted successfully.": "Perfil eliminado exitosamente.",
    "Profile set as default.": "Perfil establecido como predeterminado.",
    "Error applying profile to mouse.": "Error al aplicar perfil al ratón.",
    "Language changed successfully.": "Idioma cambiado exitosamente.",

    # Bandeja del Sistema (Tray / SNI)
    "Auto: Active": "Auto: Activo",
    "Auto: Inactive": "Auto: Inactivo",
    "Desktop / System": "Escritorio / Sistema",
    "Desktop": "Escritorio",
    "Desktop Mode": "Modo Escritorio",
    "Desktop profile restored": "Perfil de escritorio restaurado",
    "Profile:": "Perfil:",
    "On-Screen Notifications (OSD)": "Notificaciones en pantalla (OSD)",
    "Battery": "Batería",
    "Open Manager": "Abrir Administrador",
    "Toggle Auto-Profile": "Activar / Desactivar Auto-Perfil",
    "Quit": "Salir",

    # Interfaz CLI
    "Discovering installed applications...": "Descubriendo aplicaciones instaladas...",
    "Total applications detected:": "Total aplicaciones detectadas:",
    "Presets available": "Presets disponibles",
    "No profiles configured.": "No hay perfiles configurados.",
    "Configured profiles": "Perfiles configurados",
    "DEFAULT": "PREDETERMINADO",
    "Profile created successfully.": "Perfil creado exitosamente.",
    "Catalog available:": "Catálogo disponible:",
    "actions in": "acciones en",
    "categories.": "categorías.",
    "Logitech G502 Hardware and System Status": "Estado del Sistema y Hardware Logitech G502",
    "Connected Device:": "Dispositivo Conectado:",
    "Detected Variant:": "Variante Detectada:",
    "Battery Level:": "Nivel de Batería:",
    "Wireless": "Inalámbrico",
    "Wired": "Cableado",
    "Automation Engine:": "Motor de Automatización:",
    "Active": "Activo",
    "Inactive": "Inactivo",
    "No compatible mouse detected.": "No se detectó ningún ratón compatible.",
    # LED Lighting y Presets de Velocidad
    "Interactive color picker": "Selector de color interactivo",
    "Customize mode, color and effects of the G logo and DPI indicators ({zones} zones)": "Personaliza el modo, color y efectos del logotipo G e indicadores DPI ({zones} zonas)",
    "Lighting not available on {short_name} (model without RGB lighting)": "Iluminación no disponible en {short_name} (modelo sin iluminación RGB)",
    "Monochrome blue lighting (1 zone) on {short_name}": "Iluminación monocromo azul (1 zona) en {short_name}",

    # Soporte Experimental y Banner Comunitario
    "Community and Calibration": "Comunidad y Calibración",
    "Experimental support for {short_name}: Help us calibrate it by reporting any issues.": "Soporte experimental para {short_name}: Ayúdanos a calibrarlo reportando cualquier anomalía.",
    "You have connected a {variant_name}. Support for this model is based on libratbag specifications and your real-world experience is key to perfecting it.\n\nWhere would you like to share your feedback or report an issue?\n\n• Reddit: Ideal for quick community discussion without development background.\n• GitHub: Recommended for detailed technical reports and bug tracking.": "Has conectado un {variant_name}. El soporte para este modelo se basa en especificaciones de libratbag y tu experiencia real es clave para seguir perfeccionándolo.\n\n¿Dónde te gustaría compartir tu opinión o reportar alguna anomalía?\n\n• Reddit: Ideal para comentar rápido en la comunidad sin necesidad de conocimientos de desarrollo.\n• GitHub: Recomendado para reportes técnicos detallados y seguimiento de bugs.",

    # Diálogos y Botones
    "e.g.: e, 1, space, leftctrl": "ej: e, 1, space, leftctrl",
    "Key": "Tecla",
    "Manually assigned key": "Tecla asignada manualmente",
    "Custom": "Personalizado",

    # Notificaciones Toast y Avisos de Hardware
    "Application library synchronized": "Biblioteca de aplicaciones sincronizada",
    "Assigned '{action}' to {button}": "Asignado '{action}' al {button}",
    "Removed assignment from {button}": "Quitada asignación de {button}",
    "Active profile: {name}": "Perfil activo: {name}",
    "Profile '{name}' created.": "Perfil '{name}' creado.",
    "'{name}' marked as default ⭐": "'{name}' marcado como predeterminado ⭐",
    "'{name}' was deleted outside the app. Save it before marking it as default.": "'{name}' se eliminó fuera de la app. Guárdalo antes de marcarlo como predeterminado.",
    "Duplicated profile: '{name}'": "Perfil duplicado: '{name}'",
    "{name} (Copy)": "{name} (Copia)",
    "You cannot delete the only profile for this game.": "No puedes eliminar el único perfil de este juego.",
    "Profile '{name}' deleted.": "Perfil '{name}' eliminado.",
    "Profile '{name}' saved.": "Perfil '{name}' guardado.",
    "Profile changed outside the app": "El perfil cambió fuera de la app",
    "'{name}' was changed or deleted elsewhere (for example, from the terminal or the tray) after you opened it. Overwrite it with what you see here?": "'{name}' se modificó o se eliminó desde otro lugar (por ejemplo, la terminal o la bandeja) después de abrirlo. ¿Quieres sobrescribirlo con lo que ves aquí?",
    "Overwrite": "Sobrescribir",
    "'{name}' was not saved: another profile is now open.": "'{name}' no se guardó: ahora hay otro perfil abierto.",
    "Profile applied successfully to mouse!": "¡Perfil aplicado con éxito al ratón!",
    "Error: No G502 family mouse detected.": "Error: No se detectó ningún ratón de la familia G502 conectado.",
    "Warning: Could not completely apply to mouse {variant_name}.": "Advertencia: No se pudo aplicar completamente al ratón {variant_name}.",
    "Profile successfully applied to mouse {variant_name}!": "¡Perfil aplicado con éxito al ratón {variant_name}!",
    "Error communicating with ratbagctl: {error}": "Error al comunicar con ratbagctl: {error}",
    "Applying...": "Aplicando...",
    "⚡ Auto-detection enabled: monitoring processes...": "⚡ Auto-detección activada: supervisando procesos...",
    "Auto-detection disabled: desktop mode restored.": "Auto-detección desactivada: modo escritorio restaurado.",
    "Auto-detection disabled, but the desktop profile could not be restored.": "Auto-detección desactivada, pero no se pudo restaurar el perfil de escritorio.",
    "Auto-detection active with real-time sync": "Auto-detección activa con sincronización en tiempo real",
    "Could not stop background service; keeping it running.": "No se pudo detener el servicio en segundo plano; sigue activo.",
    "Profile": "Perfil",
    "Game": "Juego",
    "System": "Sistema",

    # Selector de Acento Neon Armor, Colores Rápidos y Errores de Repositorio
    "Interface / Energy Accent": "Acento de Interfaz / Energía",
    "🔴 Crimson": "🔴 Carmesí",
    "🌐 Cyan": "🌐 Cian",
    "Energy accent: Crimson": "Acento de energía: Carmesí",
    "Energy accent: Cyan": "Acento de energía: Cian",
    "Profiles file corrupted. Read-only mode enabled.": "Archivo de perfiles corrupto. Modo de solo lectura activado.",
    "Profiles file corrupted. Read-only mode enabled. Backup at: {path}": "Archivo de perfiles corrupto. Modo de solo lectura activado. Respaldo en: {path}",
    "Could not save notification preference.": "No se pudo guardar la preferencia de notificaciones.",
    "Operation blocked: the profiles file is corrupted.": "Operación bloqueada: el archivo de perfiles está corrupto.",
    "Corrupted repository (Read-only)": "Repositorio corrupto (Solo lectura)",
    "⚡ Desktop Mode (Default profile)": "⚡ Modo Escritorio (Perfil por defecto)",
    "Neon Cyan": "Cian Neón",
    "Pure Electric Blue": "Azul Eléctrico Puro",
    "Fury Red": "Rojo Furia",
    "Logitech Green": "Verde Logitech",
    "Royal Purple": "Púrpura Real",
    "Amber": "Ámbar",
    "Neutral White (Calibrated)": "Blanco Neutro (Calibrado)",
    "Cool White": "Blanco Frío",
    "Button": "Botón",
}



def detect_system_language() -> str:
    """
    Automatically detect preferred language from system locale settings.
    If environment (LC_ALL, LC_MESSAGES, LANG, LANGUAGE) starts with 'es', return 'es'.
    Otherwise return 'en'.
    """
    for var_name in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE"):
        val = os.environ.get(var_name, "").strip().lower()
        if val:
            if val.startswith("es"):
                return "es"
            return "en"

    try:
        import locale
        loc = locale.getdefaultlocale()[0]
        if loc and loc.strip().lower().startswith("es"):
            return "es"
    except Exception:
        pass

    return "en"


class I18nManager:
    """
    Singleton internationalization manager.
    Controls the active language, disk persistence, and reactive callbacks.
    """

    def __init__(self, preferences_file: Path | str | None = None):
        if preferences_file is None:
            self._preferences_file = get_default_preferences_file()
        else:
            self._preferences_file = Path(preferences_file).expanduser().resolve()

        self._current_language: str = DEFAULT_LANGUAGE
        self._callbacks: list[Callable[[str], None]] = []
        self._load_preferences()

    @property
    def preferences_file(self) -> Path:
        return self._preferences_file

    def set_preferences_file(self, path: Path | str) -> None:
        """Update storage path (useful for isolated unit tests)."""
        self._preferences_file = Path(path).expanduser().resolve()
        self._load_preferences()

    def get_language(self) -> str:
        """Return active language code ('es' or 'en')."""
        return self._current_language

    def set_language(self, lang_code: str, persist: bool = True) -> None:
        """
        Set the active language, save to disk if persist=True,
        and notify registered observers.
        """
        code = lang_code.strip().lower()
        if code not in AVAILABLE_LANGUAGES:
            logger.warning("Language '%s' not supported. Falling back to '%s'.", lang_code, DEFAULT_LANGUAGE)
            code = DEFAULT_LANGUAGE

        if self._current_language == code and not persist:
            return

        self._current_language = code
        if persist:
            self._save_preferences()

        for cb in list(self._callbacks):
            try:
                cb(self._current_language)
            except Exception as e:
                logger.error("Error in language change callback: %s", e)

    def register_callback(self, callback: Callable[[str], None]) -> None:
        """Register an observer to be invoked when the language changes."""
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def unregister_callback(self, callback: Callable[[str], None]) -> None:
        """Remove a registered observer."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def translate(self, text: str) -> str:
        """
        Translate the given text to the active language.
        English is the source language; when active language is 'es',
        look up the Spanish translation in TRANSLATIONS_ES.
        """
        if not text or self._current_language == "en":
            return text

        return TRANSLATIONS_ES.get(text, text)

    def _load_preferences(self) -> None:
        """Load language preference from the JSON config file."""
        if not self._preferences_file.exists():
            self._current_language = detect_system_language()
            try:
                self._save_preferences()
            except Exception:
                pass
            return

        try:
            with open(self._preferences_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                lang = data.get("language", DEFAULT_LANGUAGE)
                if isinstance(lang, str) and lang.strip().lower() in AVAILABLE_LANGUAGES:
                    self._current_language = lang.strip().lower()
                else:
                    self._current_language = DEFAULT_LANGUAGE
            else:
                self._current_language = DEFAULT_LANGUAGE
        except Exception as e:
            logger.warning("Could not read language preferences from %s: %s", self._preferences_file, e)

    def _save_preferences(self) -> None:
        """Atomically save the language preference to disk."""
        try:
            self._preferences_file.parent.mkdir(parents=True, exist_ok=True)
            tmp_file = self._preferences_file.with_suffix(f".tmp.{os.getpid()}")

            data = {}
            if self._preferences_file.exists():
                try:
                    with open(self._preferences_file, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                        if isinstance(loaded, dict):
                            data = loaded
                except Exception:
                    data = {}

            data["language"] = self._current_language

            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)

            tmp_file.replace(self._preferences_file)
        except Exception as e:
            logger.error("Error saving language preferences to %s: %s", self._preferences_file, e)


# Global singleton instance
_manager = I18nManager()


def gettext(text: str) -> str:
    """Canonical translation function."""
    return _manager.translate(text)


def _(text: str) -> str:
    """Standard gettext alias for internationalization."""
    return _manager.translate(text)


def get_language() -> str:
    """Return current language ('es' or 'en')."""
    return _manager.get_language()


def set_language(lang_code: str, persist: bool = True) -> None:
    """Set active language ('es' or 'en')."""
    _manager.set_language(lang_code, persist=persist)


def get_available_languages() -> dict[str, str]:
    """Return available languages {'es': 'Español', 'en': 'English'}."""
    return dict(AVAILABLE_LANGUAGES)


def register_language_change_callback(callback: Callable[[str], None]) -> None:
    """Register a callback to run when the language changes."""
    _manager.register_callback(callback)


def unregister_language_change_callback(callback: Callable[[str], None]) -> None:
    """Remove the registered callback."""
    _manager.unregister_callback(callback)


def set_preferences_file(path: Path | str) -> None:
    """Configure preferences file path (used in unit tests)."""
    _manager.set_preferences_file(path)


def reload_preferences() -> None:
    """Reload preferences from disk."""
    _manager._load_preferences()


def detect_language() -> str:
    """Return language auto-detected from the system environment."""
    return detect_system_language()
