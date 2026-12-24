"""
Hardware adapter for libratbag and ratbagctl.

Translates domain configurations (Profile, DPI, LED, Buttons) into real
ratbagctl commands on the Logitech G502 HERO mouse.
"""

from __future__ import annotations

from dataclasses import replace
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
from typing import Callable

logger = logging.getLogger("g502.ratbag")

DEFAULT_HARDWARE_STATE_FILE = Path.home() / ".config/g502-hardware-state.json" 

from domain import (
    Action,
    DeviceVariant,
    Profile,
    G502_VARIANTS,
    DEFAULT_VARIANT,
    nearest_supported_dpi,
)


G502_BUTTON_INDEX_MAP: dict[str, int] = {
    "LEFT": 0,
    "RIGHT": 1,
    "MIDDLE": 2,
    "G4": 3,
    "G5": 4,
    "SNIPER": 5,
    "G6": 5,
    "G7": 6,
    "G8": 7,
    "G9": 8,
    "WHEEL_RIGHT": 9,
    "WHEEL_LEFT": 10,
}

G502_DEFAULT_BUTTON_FALLBACKS: dict[str, tuple[str, str]] = {
    "LEFT": ("button", "1"),
    "RIGHT": ("button", "2"),
    "MIDDLE": ("button", "3"),
    "G4": ("button", "4"),
    "G5": ("button", "5"),
    "SNIPER": ("special", "resolution-alternate"),
    "G7": ("special", "resolution-down"),
    "G8": ("special", "resolution-up"),
    "G9": ("special", "profile-cycle-up"),
    "WHEEL_RIGHT": ("special", "wheel-right"),
    "WHEEL_LEFT": ("special", "wheel-left"),
}

KEY_TRANSLATIONS: dict[str, str] = {
    # Modifiers
    "ctrl": "KEY_LEFTCTRL",
    "leftctrl": "KEY_LEFTCTRL",
    "rightctrl": "KEY_RIGHTCTRL",
    "shift": "KEY_LEFTSHIFT",
    "leftshift": "KEY_LEFTSHIFT",
    "rightshift": "KEY_RIGHTSHIFT",
    "alt": "KEY_LEFTALT",
    "leftalt": "KEY_LEFTALT",
    "rightalt": "KEY_RIGHTALT",
    "meta": "KEY_LEFTMETA",
    "super": "KEY_LEFTMETA",
    "leftmeta": "KEY_LEFTMETA",
    "rightmeta": "KEY_RIGHTMETA",

    # Punctuation & standard keyboard symbols
    ".": "KEY_DOT",
    "dot": "KEY_DOT",
    "period": "KEY_DOT",
    "punto": "KEY_DOT",
    ",": "KEY_COMMA",
    "comma": "KEY_COMMA",
    "coma": "KEY_COMMA",
    "-": "KEY_MINUS",
    "minus": "KEY_MINUS",
    "menos": "KEY_MINUS",
    "dash": "KEY_MINUS",
    "=": "KEY_EQUAL",
    "equal": "KEY_EQUAL",
    "equals": "KEY_EQUAL",
    "igual": "KEY_EQUAL",
    "+": "KEY_KPPLUS",
    "plus": "KEY_KPPLUS",
    "mas": "KEY_KPPLUS",
    "/": "KEY_SLASH",
    "slash": "KEY_SLASH",
    "barra": "KEY_SLASH",
    "\\": "KEY_BACKSLASH",
    "backslash": "KEY_BACKSLASH",
    ";": "KEY_SEMICOLON",
    "semicolon": "KEY_SEMICOLON",
    "puntoycoma": "KEY_SEMICOLON",
    "ñ": "KEY_SEMICOLON",
    "'": "KEY_APOSTROPHE",
    "apostrophe": "KEY_APOSTROPHE",
    "quote": "KEY_APOSTROPHE",
    "comilla": "KEY_APOSTROPHE",
    "`": "KEY_GRAVE",
    "grave": "KEY_GRAVE",
    "backtick": "KEY_GRAVE",
    "acento": "KEY_GRAVE",
    "tilde": "KEY_GRAVE",
    "[": "KEY_LEFTBRACE",
    "leftbracket": "KEY_LEFTBRACE",
    "corcheteizq": "KEY_LEFTBRACE",
    "]": "KEY_RIGHTBRACE",
    "rightbracket": "KEY_RIGHTBRACE",
    "corcheteder": "KEY_RIGHTBRACE",

    # Control, Space & Navigation
    "space": "KEY_SPACE",
    " ": "KEY_SPACE",
    "espacio": "KEY_SPACE",
    "enter": "KEY_ENTER",
    "intro": "KEY_ENTER",
    "return": "KEY_ENTER",
    "tab": "KEY_TAB",
    "esc": "KEY_ESC",
    "escape": "KEY_ESC",
    "backspace": "KEY_BACKSPACE",
    "retroceso": "KEY_BACKSPACE",
    "capslock": "KEY_CAPSLOCK",
    "bloqmayus": "KEY_CAPSLOCK",
    "caps": "KEY_CAPSLOCK",
    "up": "KEY_UP",
    "arriba": "KEY_UP",
    "down": "KEY_DOWN",
    "abajo": "KEY_DOWN",
    "left": "KEY_LEFT",
    "izquierda": "KEY_LEFT",
    "right": "KEY_RIGHT",
    "derecha": "KEY_RIGHT",
    "pageup": "KEY_PAGEUP",
    "pgup": "KEY_PAGEUP",
    "repag": "KEY_PAGEUP",
    "pagedown": "KEY_PAGEDOWN",
    "pgdn": "KEY_PAGEDOWN",
    "avpag": "KEY_PAGEDOWN",
    "home": "KEY_HOME",
    "inicio": "KEY_HOME",
    "end": "KEY_END",
    "fin": "KEY_END",
    "insert": "KEY_INSERT",
    "ins": "KEY_INSERT",
    "delete": "KEY_DELETE",
    "del": "KEY_DELETE",
    "supr": "KEY_DELETE",
    "suprimir": "KEY_DELETE",
    "numlock": "KEY_NUMLOCK",
    "bloqnum": "KEY_NUMLOCK",
    "scrolllock": "KEY_SCROLLLOCK",
    "bloqdespl": "KEY_SCROLLLOCK",
    "print": "KEY_SYSRQ",
    "printscreen": "KEY_SYSRQ",
    "prtsc": "KEY_SYSRQ",
    "imprpant": "KEY_SYSRQ",
    "pause": "KEY_PAUSE",
    "pausa": "KEY_PAUSE",
}

MODIFIER_KEYCODES: set[str] = {
    "KEY_LEFTSHIFT",
    "KEY_RIGHTSHIFT",
    "KEY_LEFTCTRL",
    "KEY_RIGHTCTRL",
    "KEY_LEFTALT",
    "KEY_RIGHTALT",
    "KEY_LEFTMETA",
    "KEY_RIGHTMETA",
}


def normalize_key_to_input_code(key: str) -> str:
    """
    Convert a simple key (e.g. '1', 'e', 'leftctrl') to the linux/input-event-codes.h
    code expected by ratbagctl (e.g. 'KEY_1', 'KEY_E', 'KEY_LEFTCTRL').
    """
    clean_key = key.strip().casefold()
    if clean_key.startswith("key_"):
        return clean_key.upper()

    if clean_key in KEY_TRANSLATIONS:
        return KEY_TRANSLATIONS[clean_key]

    if clean_key.isalnum():
        return f"KEY_{clean_key.upper()}"

    raise ValueError(
        f"Unsupported key: {key!r}. Use a valid KEY_* code or a mapped symbol."
    )


# ratbagctl gives each ratbagd call 2 s (25 s to load the D-Bus proxy), so a
# command still running at 30 s is hung, not slow
RATBAGCTL_TIMEOUT_SEC: float = 30.0
TIMEOUT_RETURNCODE: int = 124  # Same code as coreutils timeout(1)


def default_command_runner(command: list[str]) -> subprocess.CompletedProcess:
    """Default system command runner; a hung command becomes a failed result."""
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=RATBAGCTL_TIMEOUT_SEC,
        )
    except subprocess.TimeoutExpired:
        logger.warning("Command timed out after %.0f s: %s", RATBAGCTL_TIMEOUT_SEC, " ".join(command))
        return subprocess.CompletedProcess(command, TIMEOUT_RETURNCODE, stdout="", stderr="timed out")


G502_DEVICE_REGEXES: tuple[re.Pattern, ...] = (
    re.compile(r"Logitech.*G502", re.IGNORECASE),
    re.compile(r"Logitech.*Lightspeed", re.IGNORECASE),
)


class RatbagDeviceAdapter:
    """
    Hardware adapter for communicating with ratbagctl.
    """

    def __init__(
        self,
        command_runner: Callable[[list[str]], subprocess.CompletedProcess] = default_command_runner,
        state_cache_file: Path | str | None = DEFAULT_HARDWARE_STATE_FILE,
    ) -> None:
        self._runner = command_runner
        self._battery_cache: dict[str, tuple[float, int | None]] = {}
        self._device_state_cache: dict[str, dict] = {}
        self._variant_cache: dict[str, DeviceVariant] = {}
        self._supported_dpi_cache: dict[str, list[int]] = {}
        self._state_cache_file = Path(state_cache_file) if state_cache_file else None
        self._state_lock = threading.RLock()

        if self._state_cache_file:
            self._load_state_cache()

    def _load_state_cache(self) -> None:
        if not self._state_cache_file or not self._state_cache_file.exists():
            return
        try:
            with open(self._state_cache_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            loaded: dict[str, dict] = {}
            for dev, dev_data in data.get("devices", {}).items():
                loaded[dev] = {}
                if "active_slot" in dev_data:
                    loaded[dev]["active_slot"] = dev_data["active_slot"]
                for s_key, s_val in dev_data.items():
                    if s_key == "active_slot":
                        continue
                    try:
                        slot_idx = int(s_key)
                    except ValueError:
                        continue
                    btn_dict = {
                        int(b_k): tuple(b_v)
                        for b_k, b_v in s_val.get("buttons", {}).items()
                        if str(b_k).isdigit()
                    }
                    loaded[dev][slot_idx] = {
                        "dpi": s_val.get("dpi"),
                        "led_cmds": tuple(tuple(c) for c in s_val.get("led_cmds", [])),
                        "buttons": btn_dict,
                    }
            with self._state_lock:
                self._device_state_cache = loaded
        except Exception as exc:
            logger.debug("Failed to load hardware state cache: %s", exc)

    def _save_state_cache(self) -> None:
        if not self._state_cache_file:
            return
        tmp_path: Path | None = None
        try:
            with self._state_lock:
                data = {"devices": {}}
                for dev, dev_data in self._device_state_cache.items():
                    data["devices"][dev] = {}
                    if "active_slot" in dev_data:
                        data["devices"][dev]["active_slot"] = dev_data["active_slot"]
                    for k, v in dev_data.items():
                        if isinstance(k, int) and isinstance(v, dict):
                            data["devices"][dev][str(k)] = {
                                "dpi": v.get("dpi"),
                                "led_cmds": [list(c) for c in v.get("led_cmds", ())],
                                "buttons": {str(b_k): list(b_v) for b_k, b_v in v.get("buttons", {}).items()},
                            }
                self._state_cache_file.parent.mkdir(parents=True, exist_ok=True)
                fd, raw_tmp = tempfile.mkstemp(
                    prefix=".g502-hw-",
                    suffix=".tmp",
                    dir=str(self._state_cache_file.parent),
                )
                tmp_path = Path(raw_tmp)
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                tmp_path.replace(self._state_cache_file)
                tmp_path = None
        except Exception as exc:
            logger.warning("Failed to save hardware state cache: %s", exc)
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def invalidate_cache(self, device: str | None = None) -> None:
        """Invalidate the cached physical state and battery level of the mouse."""
        with self._state_lock:
            if device:
                self._device_state_cache.pop(device, None)
                self._battery_cache.pop(device, None)
                self._variant_cache.pop(device, None)
                self._supported_dpi_cache.pop(device, None)
            else:
                self._device_state_cache.clear()
                self._battery_cache.clear()
                self._variant_cache.clear()
                self._supported_dpi_cache.clear()
        self._save_state_cache()

    def find_device(
        self, target_name: str | None = None
    ) -> str | None:
        """
        Locate the libratbag identifier corresponding to the target device
        (e.g., 'warbling-mara').

        If target_name is None, search for any compatible Logitech G502 variant.
        If target_name is a string, match against the name reported by ratbagctl.
        """
        result = self._runner(["ratbagctl", "list"])
        if result.returncode != 0 or not result.stdout:
            return None

        for line in result.stdout.strip().splitlines():
            if ":" in line:
                dev_id, dev_name = line.split(":", 1)
                dev_id = dev_id.strip()
                dev_name = dev_name.strip()
                if target_name:
                    if target_name.casefold() in dev_name.casefold():
                        return dev_id
                else:
                    for regex in G502_DEVICE_REGEXES:
                        if regex.search(dev_name):
                            return dev_id

        return None

    def detect_device_variant(self, device: str) -> DeviceVariant:
        """
        Determine the exact connected Logitech G502 variant.
        Applies a two-step heuristic and caches the result:
        1. Check the model name from 'ratbagctl list'.
        2. If the name is generic or ambiguous, query 'ratbagctl <device> info'
           (LED count, max sensor) to disambiguate Proteus Core vs. Spectrum.
        """
        device_clean = device.strip()
        if device_clean in self._variant_cache:
            return self._variant_cache[device_clean]

        matched_name = ""
        leds_known = True
        info_failed = False

        # 1. Fetch descriptive name via 'ratbagctl list'
        list_res = self._runner(["ratbagctl", "list"])
        if list_res.returncode == 0 and list_res.stdout:
            for line in list_res.stdout.strip().splitlines():
                if ":" in line:
                    dev_id, dev_name = line.split(":", 1)
                    if dev_id.strip() == device_clean:
                        matched_name = dev_name.strip()
                        break

        matched_name_lower = matched_name.casefold()

        variant = DEFAULT_VARIANT
        # Direct detection by unambiguous names
        if "g502 x" in matched_name_lower or "g502x" in matched_name_lower:
            if "wireless" in matched_name_lower or "plus" in matched_name_lower:
                # '046d:c098' covers both G502 X LIGHTSPEED and G502 X PLUS: the name does not
                # distinguish them, and only PLUS has the 8-LED RGB array. Hardware is the source of truth.
                leds = self._probe_led_count(device_clean)
                leds_known = leds is not None
                if leds is None:
                    # Without reliable data, never write zones that may not exist.
                    variant = self._with_led_capabilities(G502_VARIANTS["g502_x_wireless"], 0)
                else:
                    variant = self._with_led_capabilities(G502_VARIANTS["g502_x_wireless"], leds)
            else:
                leds = self._probe_led_count(device_clean)
                leds_known = leds is not None
                variant = (
                    self._with_led_capabilities(G502_VARIANTS["g502_x"], leds)
                    if leds is not None
                    else G502_VARIANTS["g502_x"]
                )
        elif "lightspeed" in matched_name_lower or ("hero" in matched_name_lower and "wireless" in matched_name_lower):
            variant = G502_VARIANTS["g502_lightspeed"]
        elif "hero" in matched_name_lower:
            variant = G502_VARIANTS["g502_hero"]
        elif "proteus spectrum" in matched_name_lower or "spectrum" in matched_name_lower:
            variant = G502_VARIANTS["g502_proteus_spectrum"]
        elif "proteus core" in matched_name_lower or "core" in matched_name_lower:
            variant = G502_VARIANTS["g502_proteus_core"]
        else:
            # 2. Disambiguation step for generic names (e.g. 'Logitech Gaming Mouse G502')
            info_res = self._runner(["ratbagctl", device_clean, "info"])
            info_failed = info_res.returncode != 0
            if info_res.returncode == 0 and info_res.stdout:
                stdout_lower = info_res.stdout.casefold()
                # If battery or wireless capabilities are reported -> G502 Lightspeed
                if "battery" in stdout_lower:
                    if "number of leds: 8" in stdout_lower:
                        variant = G502_VARIANTS["g502_x_wireless"]
                    else:
                        variant = G502_VARIANTS["g502_lightspeed"]
                # If 1 LED -> Proteus Core
                elif "number of leds: 1" in stdout_lower:
                    variant = G502_VARIANTS["g502_proteus_core"]
                # If 2 LEDs and 12000 max sensor -> Proteus Spectrum
                elif "number of leds: 2" in stdout_lower and "12000" in stdout_lower:
                    variant = G502_VARIANTS["g502_proteus_spectrum"]
                elif "number of leds: 8" in stdout_lower:
                    variant = G502_VARIANTS["g502_x_wireless"]
                elif "number of leds: 0" in stdout_lower:
                    variant = G502_VARIANTS["g502_x"]
                elif "g502" in matched_name_lower:
                    variant = DEFAULT_VARIANT
            elif "g502" in matched_name_lower:
                variant = DEFAULT_VARIANT

        # Cache only what the mouse answered: a guess made while ratbagctl failed
        # (or hung) would otherwise stick for the life of the process
        if leds_known and list_res.returncode == 0 and not info_failed:
            self._variant_cache[device_clean] = variant
        return variant

    def get_battery_level(self, device: str) -> int | None:
        """
        Return current battery percentage (0..100) for wireless devices.
        Returns None if the device has no battery, is powered off, or does not respond.
        """
        result = self._runner(["ratbagctl", device, "info"])
        if result.returncode == 0 and result.stdout:
            match = re.search(r"battery(?: level)?:\s*(\d+)%?", result.stdout, re.IGNORECASE)
            if match:
                try:
                    level = int(match.group(1))
                    return max(0, min(100, level))
                except ValueError:
                    pass

        # Secondary read attempt with dedicated command
        res_bat = self._runner(["ratbagctl", device, "battery", "get"])
        if res_bat.returncode == 0 and res_bat.stdout:
            match = re.search(r"(\d+)%?", res_bat.stdout)
            if match:
                try:
                    level = int(match.group(1))
                    return max(0, min(100, level))
                except ValueError:
                    pass

        return None

    def get_cached_battery_level(self, device: str, ttl_seconds: float = 30.0) -> int | None:
        """
        Return cached battery level to avoid overloading libratbag calls.
        Refreshes the value if more than ttl_seconds (default 30s) have elapsed.
        """
        now = time.time()
        if device in self._battery_cache:
            ts, val = self._battery_cache[device]
            if now - ts < ttl_seconds:
                return val

        val = self.get_battery_level(device)
        self._battery_cache[device] = (now, val)
        return val

    def get_active_profile_slot(self, device: str) -> int | None:
        """
        Get the active hardware profile slot index on the mouse (0..4).
        Syncs the state cache with the real value returned by hardware.
        """
        result = self._runner(["ratbagctl", device, "profile", "active", "get"])
        if result.returncode != 0:
            return None

        try:
            slot_idx = int(result.stdout.strip())
            with self._state_lock:
                cached = self._device_state_cache.setdefault(device, {})
                slot_changed = cached.get("active_slot") != slot_idx
                if slot_changed:
                    cached["active_slot"] = slot_idx
            if slot_changed:
                self._save_state_cache()
            return slot_idx
        except ValueError:
            return None

    def switch_profile_slot(self, device: str, slot: int) -> bool:
        """
        Switch the active hardware profile slot (0..4).
        Immediately updates and persists the active slot in the state cache.
        """
        result = self._runner(
            ["ratbagctl", device, "profile", "active", "set", str(slot)]
        )
        if result.returncode == 0:
            with self._state_lock:
                cached = self._device_state_cache.setdefault(device, {})
                cached["active_slot"] = slot
            self._save_state_cache()
            return True
        return False

    def get_supported_dpis(self, device: str) -> list[int]:
        """DPI values accepted by the sensor, or an empty list if unavailable."""
        with self._state_lock:
            if device in self._supported_dpi_cache:
                return list(self._supported_dpi_cache[device])
        result = self._runner(["ratbagctl", device, "dpi", "get-all"])
        if result.returncode != 0:
            return []  # Transient failure: ask again next time
        tokens = result.stdout.split()
        if tokens and not all(t.isdecimal() for t in tokens):
            return []  # Garbled output: do not cache
        dpis = sorted(int(t) for t in tokens)
        with self._state_lock:
            self._supported_dpi_cache[device] = dpis
        return list(dpis)

    def get_applied_dpi(self, device: str, slot: int | None = None) -> int | None:
        """DPI last sent to the mouse by apply_profile, or None if unknown. Doesn't query the mouse."""
        with self._state_lock:
            dev_state = self._device_state_cache.get(device, {})
            target_slot = slot if slot is not None else dev_state.get("active_slot", 0)
            if not isinstance(target_slot, int):
                target_slot = 0
            return dev_state.get(target_slot, {}).get("dpi")

    def build_dpi_command(
        self, device: str, dpi: int, slot: int | None = None
    ) -> list[str]:
        """Build the ratbagctl command to set DPI."""
        cmd = ["ratbagctl", device]
        if slot is not None:
            cmd.extend(["profile", str(slot)])
        cmd.extend(["dpi", "set", str(dpi)])
        return cmd

    def build_led_commands(
        self,
        device: str,
        hex_color: str | None = None,
        slot: int | None = None,
        led_index: int | None = None,
        mode: str = "on",
        duration: int | None = None,
        led_count: int | None = None,
    ) -> list[list[str]]:
        """Build commands to configure LED zone mode, color, and duration."""
        mode_clean = mode.strip().lower() if isinstance(mode, str) else "on"
        if mode_clean not in ("on", "breathing", "cycle", "off"):
            mode_clean = "on"

        color_clean = (hex_color.lstrip("#").strip().lower()) if hex_color else ""
        has_valid_color = len(color_clean) == 6

        if led_index is not None:
            indices = [led_index]
        elif led_count is not None:
            indices = list(range(led_count))
        else:
            indices = [0, 1]  # G502 HERO has exactly 2 zones: 'G' Logo (0) and DPI (1)
        commands = []
        for idx in indices:
            cmd_mode = ["ratbagctl", device]
            if slot is not None:
                cmd_mode.extend(["profile", str(slot)])
            cmd_mode.extend(["led", str(idx), "set", "mode", mode_clean])
            commands.append(cmd_mode)

            if mode_clean in ("on", "breathing") and has_valid_color:
                cmd_color = ["ratbagctl", device]
                if slot is not None:
                    cmd_color.extend(["profile", str(slot)])
                cmd_color.extend(["led", str(idx), "set", "color", color_clean])
                commands.append(cmd_color)

            if duration is not None and duration > 0 and mode_clean in ("breathing", "cycle"):
                cmd_dur = ["ratbagctl", device]
                if slot is not None:
                    cmd_dur.extend(["profile", str(slot)])
                cmd_dur.extend(["led", str(idx), "set", "duration", str(duration)])
                commands.append(cmd_dur)

        return commands

    def build_button_command(
        self,
        device: str,
        button_id: str,
        action: Action,
        slot: int | None = None,
    ) -> list[str] | None:
        """Build the ratbagctl command to configure a physical button action."""
        btn_key = button_id.strip().upper()
        if btn_key not in G502_BUTTON_INDEX_MAP:
            return None

        btn_index = G502_BUTTON_INDEX_MAP[btn_key]
        cmd = ["ratbagctl", device]
        if slot is not None:
            cmd.extend(["profile", str(slot)])

        cmd.extend(["button", str(btn_index), "action", "set"])

        if action.binding_type == "key" and action.binding_value:
            key_code = normalize_key_to_input_code(action.binding_value)
            # For modifiers (Shift, Ctrl, Alt, Meta), libratbag's hidpp20 driver
            # rejects 'macro <KEY>' with error -22 (EINVAL) when writing to mouse EEPROM.
            # Additionally, 'key' is required to support holding the key down (hold)
            # while sprinting, boosting, or dodging in-game.
            # For simple standard keys (e.g. 1, 2, e, r, .), 'macro <KEY>' is used to
            # force modifiers=0, clear sticky residual modifiers (libratbag 0.18 bug),
            # and ensure Proton/Wine and game engines receive complete down/up events.
            if key_code in MODIFIER_KEYCODES:
                cmd.extend(["key", key_code])
            else:
                cmd.extend(["macro", key_code])
        elif action.binding_type == "macro" and action.binding_value:
            cmd.extend(["macro", action.binding_value])
        elif action.binding_type == "special" and action.binding_value:
            cmd.extend(["special", action.binding_value])
        elif action.binding_type == "disabled":
            cmd.extend(["disabled"])
        else:
            return None

        return cmd

    def set_dpi(
        self, device: str, dpi: int, slot: int | None = None
    ) -> bool:
        """
        Set the DPI value on the mouse.
        """
        cmd = self.build_dpi_command(device, dpi, slot=slot)
        result = self._runner(cmd)
        return result.returncode == 0

    def _probe_led_count(self, device: str) -> int | None:
        """Number of LED zones reported by hardware, or None if unavailable."""
        result = self._runner(["ratbagctl", device, "info"])
        if result.returncode == 0 and result.stdout:
            for line in result.stdout.splitlines():
                if "number of leds:" in line.casefold():
                    try:
                        return max(0, int(line.split(":")[-1].strip()))
                    except ValueError:
                        return None
        return None

    def get_led_count(self, device: str) -> int:
        """Number of LED zones, defaulting to 2 for legacy compatibility."""
        leds = self._probe_led_count(device)
        return 2 if leds is None else leds

    @staticmethod
    def _with_led_capabilities(variant: DeviceVariant, led_count: int) -> DeviceVariant:
        """Adjust lighting and LED zones to match what the mouse actually reports."""
        if led_count <= 0:
            capabilities = replace(variant.capabilities, has_lighting=False, has_rgb=False, led_zones=0)
        elif led_count == 1:
            capabilities = replace(variant.capabilities, has_lighting=True, has_rgb=False, led_zones=1)
        else:
            capabilities = replace(variant.capabilities, has_lighting=True, has_rgb=True, led_zones=led_count)
        return replace(variant, capabilities=capabilities)

    def set_led_lighting(
        self,
        device: str,
        hex_color: str | None = None,
        slot: int | None = None,
        led_index: int | None = None,
        mode: str = "on",
        duration: int | None = None,
    ) -> bool:
        """
        Configure LED lighting mode, color, and duration.
        """
        commands = self.build_led_commands(
            device,
            hex_color=hex_color,
            slot=slot,
            led_index=led_index,
            mode=mode,
            duration=duration,
        )
        if not commands:
            return False

        all_success = True
        for cmd in commands:
            res = self._runner(cmd)
            if res.returncode != 0:
                all_success = False

        return all_success

    def set_led_color(
        self,
        device: str,
        hex_color: str,
        slot: int | None = None,
        led_index: int | None = None,
    ) -> bool:
        """
        Configure static LED lighting color ('on' mode).
        """
        return self.set_led_lighting(
            device=device,
            hex_color=hex_color,
            slot=slot,
            led_index=led_index,
            mode="on",
        )

    def apply_button_action(
        self,
        device: str,
        button_id: str,
        action: Action,
        slot: int | None = None,
    ) -> bool:
        """
        Configure an action on a physical mouse button via ratbagctl.
        """
        cmd = self.build_button_command(device, button_id, action, slot=slot)
        if not cmd:
            return False

        result = self._runner(cmd)
        return result.returncode == 0

    def apply_profile(
        self,
        device: str,
        profile: Profile,
        slot: int | None = None,
        variant: DeviceVariant | None = None,
        diff_only: bool = False,
        force_slot_switch: bool = False,
    ) -> bool:
        """
        Fully apply a domain Profile to hardware:
        - Sets active DPI (dynamically clamped to the variant's sensor limit).
        - Sets lighting adapted to the variant's LED zones and capabilities.
        - Assigns configured physical buttons and restores unassigned ones.

        Atomic & Differential Execution:
        If diff_only=True and cached state exists, only transmits parameters
        that differ from current hardware state (delta), avoiding redundant
        EEPROM writes and optical sensor stalls.
        Uses '--nocommit' on preparatory commands to batch changes without
        multiple Flash/EEPROM writes, runs the final command without '--nocommit'
        to commit atomically, and ensures the hardware slot is active.
        """
        target_slot = slot if slot is not None else 0
        actual_variant = variant or self.detect_device_variant(device)

        # 1. DPI command (clamped to variant's max sensor DPI, then to a value
        # the sensor accepts: unsupported values are silently ignored)
        effective_dpi = nearest_supported_dpi(
            min(profile.dpi.dpi, actual_variant.capabilities.max_dpi),
            self.get_supported_dpis(device),
        )
        dpi_cmd = self.build_dpi_command(device, effective_dpi, slot=target_slot)

        # 2. LED commands adapted to variant capabilities
        led_commands: list[list[str]] = []
        if actual_variant.capabilities.has_lighting:
            led_mode = getattr(profile, "led_mode", "on")
            led_duration = getattr(profile, "led_duration", None)
            led_count = actual_variant.capabilities.led_zones

            # Proteus Core: fixed monochrome blue (no configurable RGB)
            if not actual_variant.capabilities.has_rgb:
                if led_mode in ("on", "off", "breathing"):
                    led_commands.extend(
                        self.build_led_commands(
                            device,
                            hex_color=None,
                            slot=target_slot,
                            mode=led_mode,
                            duration=led_duration,
                            led_count=led_count,
                        )
                    )
            elif led_mode == "off" or profile.led_color or led_mode == "cycle":
                led_commands.extend(
                    self.build_led_commands(
                        device,
                        hex_color=profile.led_color,
                        slot=target_slot,
                        mode=led_mode,
                        duration=led_duration,
                        led_count=led_count,
                    )
                )

        # 3. Button commands (Assigned and factory-restored unassigned for full isolation)
        assigned_button_ids = {
            assignment.button.button_id.strip().upper(): assignment.action
            for assignment in profile.list_assignments()
        }

        button_cmds_ordered: list[tuple[int, list[str]]] = []

        # Program user-configured buttons
        for btn_id, action in assigned_button_ids.items():
            cmd = self.build_button_command(
                device=device,
                button_id=btn_id,
                action=action,
                slot=target_slot,
            )
            if cmd:
                btn_key = btn_id.strip().upper()
                btn_idx = G502_BUTTON_INDEX_MAP.get(btn_key, -1)
                button_cmds_ordered.append((btn_idx, cmd))

        # Restore buttons unassigned in this profile to factory defaults
        for fallback_btn_id, (action_type, action_val) in G502_DEFAULT_BUTTON_FALLBACKS.items():
            is_assigned = fallback_btn_id in assigned_button_ids
            if fallback_btn_id == "SNIPER" and "G6" in assigned_button_ids:
                is_assigned = True
            elif fallback_btn_id == "G6" and "SNIPER" in assigned_button_ids:
                is_assigned = True

            if not is_assigned:
                btn_index = G502_BUTTON_INDEX_MAP[fallback_btn_id]
                cmd = ["ratbagctl", device]
                if target_slot is not None:
                    cmd.extend(["profile", str(target_slot)])
                cmd.extend(["button", str(btn_index), "action", "set", action_type, action_val])
                button_cmds_ordered.append((btn_index, cmd))

        cached_slot_state = self._device_state_cache.get(device, {}).get(target_slot)
        new_cached_state = {
            "dpi": effective_dpi,
            "led_cmds": tuple(tuple(c) for c in led_commands),
            "buttons": {idx: tuple(cmd) for idx, cmd in button_cmds_ordered if idx >= 0},
        }

        commands: list[list[str]] = []
        if diff_only and cached_slot_state is not None:
            # Differential filtering: only what changed relative to hardware
            if cached_slot_state.get("dpi") != effective_dpi:
                commands.append(dpi_cmd)

            if cached_slot_state.get("led_cmds") != new_cached_state["led_cmds"]:
                commands.extend(led_commands)

            cached_buttons = cached_slot_state.get("buttons", {})
            for idx, cmd in button_cmds_ordered:
                if cached_buttons.get(idx) != tuple(cmd):
                    commands.append(cmd)
        else:
            commands.append(dpi_cmd)
            commands.extend(led_commands)
            for _, cmd in button_cmds_ordered:
                commands.append(cmd)

        with self._state_lock:
            cached_active_slot = self._device_state_cache.get(device, {}).get("active_slot")
        needs_slot_switch = force_slot_switch or (not diff_only) or (cached_active_slot != target_slot)

        if not commands:
            # No physical differences in DPI/LED/buttons for this slot.
            # If the hardware slot differs or switching is forced, switch the slot.
            if needs_slot_switch:
                if not self.switch_profile_slot(device, target_slot):
                    return False
            with self._state_lock:
                dev_state = self._device_state_cache.setdefault(device, {})
                cache_changed = (
                    dev_state.get(target_slot) != new_cached_state
                    or dev_state.get("active_slot") != target_slot
                )
                dev_state[target_slot] = new_cached_state
                dev_state["active_slot"] = target_slot
            if cache_changed:
                self._save_state_cache()
            return True

        all_success = True
        timed_out = False
        total = len(commands)

        for i, cmd in enumerate(commands):
            is_last = (i == total - 1)
            actual_cmd = list(cmd)
            if not is_last:
                # '--nocommit' flag batches all prior operations
                # without wearing out the mouse EEPROM.
                actual_cmd.insert(1, "--nocommit")

            res = self._runner(actual_cmd)
            if res.returncode != 0:
                all_success = False
                if res.returncode == TIMEOUT_RETURNCODE:
                    # ratbagd is hung: each remaining command would wait the full timeout
                    timed_out = True
                    break

        # 4. Ensure the hardware slot is physically active (not worth trying if ratbagd hung)
        # If diff_only=True and the slot is already active per cache,
        # skip 'profile active set' to save ~1.5s and avoid flash reloads
        if timed_out:
            pass
        elif needs_slot_switch:
            if not self.switch_profile_slot(device, target_slot):
                all_success = False
            else:
                with self._state_lock:
                    self._device_state_cache.setdefault(device, {})["active_slot"] = target_slot
        else:
            with self._state_lock:
                self._device_state_cache.setdefault(device, {})["active_slot"] = target_slot

        with self._state_lock:
            if all_success:
                self._device_state_cache.setdefault(device, {})[target_slot] = new_cached_state
            else:
                # If communication failed, invalidate to force a full write next time
                if device in self._device_state_cache:
                    self._device_state_cache[device].pop(target_slot, None)
        self._save_state_cache()

        return all_success
