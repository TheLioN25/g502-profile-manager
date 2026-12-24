"""
Unit tests for RatbagDeviceAdapter.
"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from adapters import (
    RatbagDeviceAdapter,
    normalize_key_to_input_code,
)
from adapters.ratbag_adapter import default_command_runner
from domain import Action, Button, DpiConfiguration, Profile, G502_VARIANTS, DEFAULT_VARIANT


class TestRatbagDeviceAdapter(unittest.TestCase):
    def test_normalize_key_to_input_code(self):
        self.assertEqual(normalize_key_to_input_code("1"), "KEY_1")
        self.assertEqual(normalize_key_to_input_code("e"), "KEY_E")
        self.assertEqual(normalize_key_to_input_code("leftctrl"), "KEY_LEFTCTRL")
        self.assertEqual(normalize_key_to_input_code("ctrl"), "KEY_LEFTCTRL")
        self.assertEqual(normalize_key_to_input_code("KEY_SPACE"), "KEY_SPACE")
        # Explicitly mapped symbols
        self.assertEqual(normalize_key_to_input_code("."), "KEY_DOT")
        self.assertEqual(normalize_key_to_input_code(","), "KEY_COMMA")
        self.assertEqual(normalize_key_to_input_code("-"), "KEY_MINUS")
        # Unsupported symbols must raise ValueError
        with self.assertRaises(ValueError):
            normalize_key_to_input_code("!")
        with self.assertRaises(ValueError):
            normalize_key_to_input_code("?")
        with self.assertRaises(ValueError):
            normalize_key_to_input_code("unknown_symbol#")

    def test_find_device(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            output = "warbling-mara:       Logitech G502 HERO Gaming Mouse\n"
            return subprocess.CompletedProcess(cmd, returncode=0, stdout=output, stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        device_id = adapter.find_device("Logitech G502 HERO Gaming Mouse")

        self.assertEqual(device_id, "warbling-mara")
        self.assertEqual(executed_commands, [["ratbagctl", "list"]])

    def test_get_active_profile_slot(self):
        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="2\n", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        slot = adapter.get_active_profile_slot("warbling-mara")
        self.assertEqual(slot, 2)
        # Must synchronize internal cache with hardware-returned slot
        self.assertEqual(adapter._device_state_cache["warbling-mara"]["active_slot"], 2)

    def test_switch_profile_slot(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        success = adapter.switch_profile_slot("warbling-mara", 3)

        self.assertTrue(success)
        self.assertEqual(
            executed_commands,
            [["ratbagctl", "warbling-mara", "profile", "active", "set", "3"]],
        )
        self.assertEqual(adapter._device_state_cache["warbling-mara"]["active_slot"], 3)

    def test_set_dpi(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        success = adapter.set_dpi("warbling-mara", 1600, slot=1)

        self.assertTrue(success)
        self.assertEqual(
            executed_commands,
            [["ratbagctl", "warbling-mara", "profile", "1", "dpi", "set", "1600"]],
        )

    def test_get_led_count(self):
        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            return subprocess.CompletedProcess(
                cmd,
                returncode=0,
                stdout="warbling-mara - Logitech G502 HERO\nNumber of Leds: 2\n",
                stderr="",
            )

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        self.assertEqual(adapter.get_led_count("warbling-mara"), 2)

    def test_set_led_color(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        success = adapter.set_led_color("warbling-mara", "#00E5FF", slot=2, led_index=0)

        self.assertTrue(success)
        self.assertEqual(
            executed_commands,
            [
                ["ratbagctl", "warbling-mara", "profile", "2", "led", "0", "set", "mode", "on"],
                ["ratbagctl", "warbling-mara", "profile", "2", "led", "0", "set", "color", "00e5ff"],
            ],
        )

    def test_set_led_color_all_zones(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            if "info" in cmd:
                return subprocess.CompletedProcess(
                    cmd, returncode=0, stdout="Number of Leds: 2\n", stderr=""
                )
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        success = adapter.set_led_color("warbling-mara", "#00E5FF", slot=1, led_index=None)

        self.assertTrue(success)
        flattened = [" ".join(cmd) for cmd in executed_commands]
        self.assertIn("ratbagctl warbling-mara profile 1 led 0 set color 00e5ff", flattened)
        self.assertIn("ratbagctl warbling-mara profile 1 led 1 set color 00e5ff", flattened)

    def test_build_led_commands_all_modes(self):
        adapter = RatbagDeviceAdapter(state_cache_file=None)

        # 1. 'on' mode (Static)
        cmds_on = adapter.build_led_commands("warbling-mara", hex_color="#5500DD", mode="on", led_index=0)
        self.assertEqual(
            cmds_on,
            [
                ["ratbagctl", "warbling-mara", "led", "0", "set", "mode", "on"],
                ["ratbagctl", "warbling-mara", "led", "0", "set", "color", "5500dd"],
            ],
        )

        # 2. 'breathing' mode (Breathing with duration)
        cmds_breathe = adapter.build_led_commands("warbling-mara", hex_color="#FF0033", mode="breathing", duration=2500, led_index=1)
        self.assertEqual(
            cmds_breathe,
            [
                ["ratbagctl", "warbling-mara", "led", "1", "set", "mode", "breathing"],
                ["ratbagctl", "warbling-mara", "led", "1", "set", "color", "ff0033"],
                ["ratbagctl", "warbling-mara", "led", "1", "set", "duration", "2500"],
            ],
        )

        # 3. 'cycle' mode (Spectrum cycle, no color required)
        cmds_cycle = adapter.build_led_commands("warbling-mara", mode="cycle", duration=4000, led_index=0)
        self.assertEqual(
            cmds_cycle,
            [
                ["ratbagctl", "warbling-mara", "led", "0", "set", "mode", "cycle"],
                ["ratbagctl", "warbling-mara", "led", "0", "set", "duration", "4000"],
            ],
        )

        # 4. 'off' mode (Off)
        cmds_off = adapter.build_led_commands("warbling-mara", mode="off", led_index=0)
        self.assertEqual(
            cmds_off,
            [
                ["ratbagctl", "warbling-mara", "led", "0", "set", "mode", "off"],
            ],
        )

    def test_set_led_lighting_modes(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        success = adapter.set_led_lighting(
            "warbling-mara",
            hex_color="#5500DD",
            slot=0,
            led_index=0,
            mode="breathing",
            duration=3000,
        )
        self.assertTrue(success)
        self.assertEqual(
            executed_commands,
            [
                ["ratbagctl", "warbling-mara", "profile", "0", "led", "0", "set", "mode", "breathing"],
                ["ratbagctl", "warbling-mara", "profile", "0", "led", "0", "set", "color", "5500dd"],
                ["ratbagctl", "warbling-mara", "profile", "0", "led", "0", "set", "duration", "3000"],
            ],
        )

    def test_build_button_command_modifiers_vs_macros(self):
        adapter = RatbagDeviceAdapter(state_cache_file=None)
        
        # 1. LeftShift modifier (must use 'key' for hold and avoid error -22 in hidpp20)
        action_shift = Action(
            action_id="sprint",
            name="Acelerar",
            application_id="app",
            binding_type="key",
            binding_value="leftshift",
        )
        cmd_shift = adapter.build_button_command("dev", "G4", action_shift, slot=0)
        self.assertEqual(cmd_shift, ["ratbagctl", "dev", "profile", "0", "button", "3", "action", "set", "key", "KEY_LEFTSHIFT"])

        # 2. LeftCtrl modifier
        action_ctrl = Action(
            action_id="crouch",
            name="Agacharse",
            application_id="app",
            binding_type="key",
            binding_value="leftctrl",
        )
        cmd_ctrl = adapter.build_button_command("dev", "G4", action_ctrl, slot=0)
        self.assertEqual(cmd_ctrl, ["ratbagctl", "dev", "profile", "0", "button", "3", "action", "set", "key", "KEY_LEFTCTRL"])

        # 4. Punctuation key '.' (must become KEY_DOT and use 'macro' to trigger events in games)
        action_dot = Action(
            action_id="dot_key",
            name="Tecla .",
            application_id="app",
            binding_type="key",
            binding_value=".",
        )
        cmd_dot = adapter.build_button_command("dev", "G4", action_dot, slot=0)
        self.assertEqual(cmd_dot, ["ratbagctl", "dev", "profile", "0", "button", "3", "action", "set", "macro", "KEY_DOT"])

        # 3. Standard key (must use 'macro' to force modifiers=0 and ensure DirectInput/Proton reception)
        action_regular = Action(
            action_id="skill",
            name="Habilidad 1",
            application_id="app",
            binding_type="key",
            binding_value="1",
        )
        cmd_reg = adapter.build_button_command("dev", "G5", action_regular, slot=0)
        self.assertEqual(cmd_reg, ["ratbagctl", "dev", "profile", "0", "button", "4", "action", "set", "macro", "KEY_1"])

    def test_apply_profile(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)

        profile = Profile(
            name="Warframe Test",
            application_id="steam:230410",
            dpi=DpiConfiguration(1200),
            led_color="#00FF00",
        )
        btn_g5 = Button("G5", "G5")
        action = Action(
            action_id="ability_1",
            name="Habilidad 1",
            application_id="steam:230410",
            binding_type="key",
            binding_value="1",
        )
        profile.assign(btn_g5, action)

        success = adapter.apply_profile("warbling-mara", profile, slot=0)
        self.assertTrue(success)

        # Must have executed commands in atomic batch:
        # Intermediate steps include '--nocommit' and the last step runs the final commit
        flattened = [" ".join(cmd) for cmd in executed_commands]
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 dpi set 1200", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 led 0 set color 00ff00", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 4 action set macro KEY_1", flattened)
        # Verify unassigned buttons are restored to their factory defaults
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 0 action set button 1", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 1 action set button 2", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 2 action set button 3", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 3 action set button 4", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 5 action set special resolution-alternate", flattened)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 6 action set special resolution-down", flattened)
        self.assertIn("ratbagctl warbling-mara profile active set 0", flattened)

        # If slot=None, must default to hardware profile 0
        executed_commands.clear()
        success_default = adapter.apply_profile("warbling-mara", profile, slot=None)
        self.assertTrue(success_default)
        flattened_default = [" ".join(cmd) for cmd in executed_commands]
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 dpi set 1200", flattened_default)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 4 action set macro KEY_1", flattened_default)
        self.assertIn("ratbagctl --nocommit warbling-mara profile 0 button 5 action set special resolution-alternate", flattened_default)
        self.assertIn("ratbagctl warbling-mara profile active set 0", flattened_default)



    def test_find_device_regex_matching_without_target(self):
        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                stdout = "warbling-mara: Logitech G502 LIGHTSPEED Wireless Gaming Mouse\n"
                return subprocess.CompletedProcess(cmd, returncode=0, stdout=stdout, stderr="")
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        device_id = adapter.find_device()
        self.assertEqual(device_id, "warbling-mara")

    def test_detect_device_variants_all(self):
        # 1. G502 HERO
        def mock_hero(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev1: Logitech G502 HERO Gaming Mouse\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_hero)
        var_hero = adapter.detect_device_variant("dev1")
        self.assertEqual(var_hero, G502_VARIANTS["g502_hero"])

        # 2. G502 LIGHTSPEED
        def mock_lightspeed(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev2: Logitech G502 LIGHTSPEED Wireless Gaming Mouse\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_lightspeed)
        var_ls = adapter.detect_device_variant("dev2")
        self.assertEqual(var_ls, G502_VARIANTS["g502_lightspeed"])
        self.assertTrue(var_ls.capabilities.has_battery)

        # 2b. G502 Hero Wireless (official upstream naming in /usr/share/libratbag)
        def mock_hero_wireless(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev2b: Logitech G502 Hero Wireless\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_hero_wireless)
        var_hero_wl = adapter.detect_device_variant("dev2b")
        self.assertEqual(var_hero_wl, G502_VARIANTS["g502_lightspeed"])
        self.assertTrue(var_hero_wl.capabilities.has_battery)

        # 3. G502 X (without RGB)
        def mock_x(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev3: Logitech G502 X Gaming Mouse\n", "")
            if cmd == ["ratbagctl", "dev3", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "number of leds: 0\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_x)
        var_x = adapter.detect_device_variant("dev3")
        self.assertEqual(var_x, G502_VARIANTS["g502_x"])
        self.assertFalse(var_x.capabilities.has_lighting)

        # 4. G502 X Wireless / PLUS
        def mock_x_plus(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev4: Logitech G502 X PLUS Wireless Gaming Mouse\n", "")
            if cmd == ["ratbagctl", "dev4", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "number of leds: 8\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_x_plus)
        var_x_plus = adapter.detect_device_variant("dev4")
        self.assertEqual(var_x_plus.key, "g502_x_wireless")
        self.assertEqual(var_x_plus.capabilities.led_zones, 8)
        self.assertTrue(var_x_plus.capabilities.has_rgb)

        # 5. Proteus Core (disambiguation by info: 1 LED)
        def mock_core(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev5: Logitech Gaming Mouse G502\n", "")
            if cmd == ["ratbagctl", "dev5", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "Profile 0:\n  number of leds: 1\n  max dpi: 12000\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_core)
        var_core = adapter.detect_device_variant("dev5")
        self.assertEqual(var_core, G502_VARIANTS["g502_proteus_core"])
        self.assertEqual(var_core.capabilities.max_dpi, 12000)

        # 6. Proteus Spectrum (disambiguation by info: 2 LEDs + 12000 DPI)
        def mock_spectrum(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev6: Logitech Gaming Mouse G502\n", "")
            if cmd == ["ratbagctl", "dev6", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "Profile 0:\n  number of leds: 2\n  max dpi: 12000\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_spectrum)
        var_spec = adapter.detect_device_variant("dev6")
        self.assertEqual(var_spec, G502_VARIANTS["g502_proteus_spectrum"])

        # 7. Generic device with battery -> G502 LIGHTSPEED
        def mock_generic_wireless(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "list"]:
                return subprocess.CompletedProcess(cmd, 0, "dev7: Logitech Gaming Mouse G502\n", "")
            if cmd == ["ratbagctl", "dev7", "info"]:
                return subprocess.CompletedProcess(cmd, 0, "Capabilities: battery\nBattery: 85%\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_generic_wireless)
        var_gen_wl = adapter.detect_device_variant("dev7")
        self.assertEqual(var_gen_wl, G502_VARIANTS["g502_lightspeed"])
        self.assertTrue(var_gen_wl.capabilities.has_battery)

    def test_get_battery_level_and_cached(self):
        info_output = """Device 'singing-porcupine'
Capabilities: dpi, profile, switchable-resolution, led, battery
Battery: 78% (discharging)
number of leds: 2
"""
        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            if cmd == ["ratbagctl", "singing-porcupine", "info"]:
                return subprocess.CompletedProcess(cmd, 0, info_output, "")
            return subprocess.CompletedProcess(cmd, 1, "", "error")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)
        level = adapter.get_battery_level("singing-porcupine")
        self.assertEqual(level, 78)

        # Deferred cache test
        cached = adapter.get_cached_battery_level("singing-porcupine", ttl_seconds=60.0)
        self.assertEqual(cached, 78)

        # Device without battery
        self.assertIsNone(adapter.get_battery_level("cable-device"))

    def test_apply_profile_dpi_clamping_and_variant_lighting(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)

        # Profile with 16,000 DPI (exceeds Proteus Core sensor limit of 12,000)
        profile_high_dpi = Profile(
            name="High DPI",
            application_id="app",
            dpi=DpiConfiguration(16000),
            led_color="#00FFCC",
            led_mode="on",
        )

        # 1. Apply to Proteus Core: must clamp to 12,000 DPI and not send RGB hex color
        core_variant = G502_VARIANTS["g502_proteus_core"]
        success = adapter.apply_profile("dev_core", profile_high_dpi, slot=0, variant=core_variant)
        self.assertTrue(success)

        flattened = [" ".join(cmd) for cmd in executed_commands]
        # DPI must be clamped to 12000
        self.assertIn("ratbagctl --nocommit dev_core profile 0 dpi set 12000", flattened)
        # Proteus Core only has 1 LED (0) and 'on' mode, no RGB color command
        self.assertIn("ratbagctl --nocommit dev_core profile 0 led 0 set mode on", flattened)
        color_cmds = [c for c in flattened if "led 0 set color" in c]
        self.assertEqual(len(color_cmds), 0)

        # 2. Apply to G502 X (without lighting)
        executed_commands.clear()
        x_variant = G502_VARIANTS["g502_x"]
        success_x = adapter.apply_profile("dev_x", profile_high_dpi, slot=0, variant=x_variant)
        self.assertTrue(success_x)

        flattened_x = [" ".join(cmd) for cmd in executed_commands]
        # DPI on G502 X goes up to 25600, so 16000 is not clamped
        self.assertIn("ratbagctl --nocommit dev_x profile 0 dpi set 16000", flattened_x)
        # Must not emit any LED command
        led_cmds = [c for c in flattened_x if "led" in c]
        self.assertEqual(len(led_cmds), 0)



    def test_apply_profile_diff_only(self):
        executed_commands = []

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            executed_commands.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)

        profile = Profile(
            name="Differential Test",
            application_id="steam:100",
            dpi=DpiConfiguration(1200),
            led_color="#FF0000",
            led_mode="on",
        )
        btn_g5 = Button("G5", "G5")
        action = Action(
            action_id="act_1",
            name="Accion 1",
            application_id="steam:100",
            binding_type="key",
            binding_value="1",
        )
        profile.assign(btn_g5, action)

        # 1. First execution with diff_only=True: cache is empty, must apply all
        success_first = adapter.apply_profile("dev_diff", profile, slot=0, diff_only=True)
        self.assertTrue(success_first)
        self.assertGreater(len(executed_commands), 5)

        # 2. Second identical execution with diff_only=True: 0 commands executed (0ms)
        executed_commands.clear()
        success_second = adapter.apply_profile("dev_diff", profile, slot=0, diff_only=True)
        self.assertTrue(success_second)
        self.assertEqual(len(executed_commands), 0)

        # 3. Third execution with a single change (button G4 assigned to "2")
        btn_g4 = Button("G4", "G4")
        action_g4 = Action(
            action_id="act_2",
            name="Accion 2",
            application_id="steam:100",
            binding_type="key",
            binding_value="2",
        )
        profile.assign(btn_g4, action_g4)

        executed_commands.clear()
        success_third = adapter.apply_profile("dev_diff", profile, slot=0, diff_only=True)
        self.assertTrue(success_third)

        # Must have executed ONLY the G4 button command (index 3),
        # avoiding redundant active slot command because slot 0 is already active on hardware
        flattened = [" ".join(cmd) for cmd in executed_commands]
        self.assertEqual(len(flattened), 1)
        self.assertIn("ratbagctl dev_diff profile 0 button 3 action set macro KEY_2", flattened)

        # 3b. Physical slot change: if requested slot differs, must switch it
        executed_commands.clear()
        success_slot_change = adapter.apply_profile("dev_diff", profile, slot=1, diff_only=True)
        self.assertTrue(success_slot_change)
        flattened_slot = [" ".join(cmd) for cmd in executed_commands]
        self.assertIn("ratbagctl dev_diff profile active set 1", flattened_slot)

        # 4. Cache invalidation: next call runs all commands again
        adapter.invalidate_cache("dev_diff")
        executed_commands.clear()
        success_after_inv = adapter.apply_profile("dev_diff", profile, slot=0, diff_only=True)
        self.assertTrue(success_after_after := success_after_inv)
        self.assertGreater(len(executed_commands), 5)

        # 5. Hardware drift / force_slot_switch with diff=0:
        # Even if buttons/DPI/LED did not change, if active slot differs or is forced,
        # must execute physical slot switch
        executed_commands.clear()
        adapter._device_state_cache["dev_diff"]["active_slot"] = 1  # hardware drifted to slot 1
        success_drift = adapter.apply_profile("dev_diff", profile, slot=0, diff_only=True)
        self.assertTrue(success_drift)
        flattened_drift = [" ".join(cmd) for cmd in executed_commands]
        self.assertEqual(flattened_drift, ["ratbagctl dev_diff profile active set 0"])
        self.assertEqual(adapter._device_state_cache["dev_diff"]["active_slot"], 0)

        # 6. With explicit force_slot_switch=True
        executed_commands.clear()
        success_forced = adapter.apply_profile("dev_diff", profile, slot=0, diff_only=True, force_slot_switch=True)
        self.assertTrue(success_forced)
        flattened_forced = [" ".join(cmd) for cmd in executed_commands]
        self.assertEqual(flattened_forced, ["ratbagctl dev_diff profile active set 0"])

    def _adapter_with_info(self, leds_line: str) -> RatbagDeviceAdapter:
        def runner(cmd, **_kwargs):
            if cmd[1:] == ["list"]:
                return subprocess.CompletedProcess(cmd, 0, "0: Logitech G502 X Wireless\n", "")
            return subprocess.CompletedProcess(cmd, 0, f"number of leds: {leds_line}\n", "")
        return RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)

    def test_g502_x_wireless_without_leds_disables_lighting(self):
        variant = self._adapter_with_info("0").detect_device_variant("0")
        self.assertEqual(variant.key, "g502_x_wireless")
        self.assertFalse(variant.capabilities.has_lighting)
        self.assertEqual(variant.capabilities.led_zones, 0)
        self.assertTrue(variant.capabilities.has_battery)

    def test_g502_x_plus_keeps_eight_led_zones(self):
        variant = self._adapter_with_info("8").detect_device_variant("0")
        self.assertEqual(variant.capabilities.led_zones, 8)
        self.assertTrue(variant.capabilities.has_rgb)

    def test_g502_x_wireless_without_info_is_conservative_and_not_cached(self):
        def runner(cmd, **_kwargs):
            if cmd[1:] == ["list"]:
                return subprocess.CompletedProcess(cmd, 0, "0: Logitech G502 X Wireless\n", "")
            return subprocess.CompletedProcess(cmd, 1, "", "error")
        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
        variant = adapter.detect_device_variant("0")
        self.assertFalse(variant.capabilities.has_lighting)
        self.assertNotIn("0", adapter._variant_cache)

    def test_apply_profile_stops_at_the_first_hung_command(self):
        executed_commands = []
        def runner(cmd, **_kwargs):
            executed_commands.append(cmd)
            if cmd[1:] == ["list"]:
                return subprocess.CompletedProcess(cmd, 0, "0: Logitech G502 HERO Gaming Mouse\n", "")
            if "set" in cmd:
                return subprocess.CompletedProcess(cmd, 124, "", "timed out")  # ratbagd hung
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
        adapter._device_state_cache["0"] = {"active_slot": 1}  # Slot 0 needs a switch
        profile = Profile(name="Test", application_id="app", dpi=DpiConfiguration(1600))

        self.assertFalse(adapter.apply_profile("0", profile, slot=0))

        writes = [cmd for cmd in executed_commands if "set" in cmd]
        self.assertEqual(len(writes), 1)  # No further write waits on the hung daemon
        self.assertEqual(adapter._device_state_cache["0"], {"active_slot": 1})  # Slot not assumed switched

    def test_apply_profile_keeps_going_after_an_ordinary_error(self):
        def run(failing_index):
            executed = []
            def runner(cmd, **_kwargs):
                if cmd[1:] == ["list"]:
                    return subprocess.CompletedProcess(cmd, 0, "0: Logitech G502 HERO Gaming Mouse\n", "")
                if "set" not in cmd:
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                executed.append(cmd)
                code = 1 if len(executed) - 1 == failing_index else 0  # One rejected write (e.g. EINVAL)
                return subprocess.CompletedProcess(cmd, code, "", "")
            adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
            profile = Profile(name="Test", application_id="app", dpi=DpiConfiguration(1600))
            return adapter.apply_profile("0", profile, slot=0), executed

        ok, all_writes = run(failing_index=None)
        self.assertTrue(ok)
        # Index 1 must be mid-batch: count the batch without the slot switch
        self.assertGreater(len([w for w in all_writes if "active" not in w]), 2)
        failed, writes = run(failing_index=1)
        self.assertFalse(failed)
        # Every write still runs, so the last one of the batch commits the profile to the mouse
        self.assertEqual(writes, all_writes)
        batch = [w for w in writes if "active" not in w]  # Leave out the slot switch
        self.assertNotIn("--nocommit", batch[-1])
        self.assertTrue(all("--nocommit" in w for w in batch[:-1]))

    def test_apply_profile_with_zero_led_zones_emits_no_led_commands(self):
        executed_commands = []
        def runner(cmd, **_kwargs):
            executed_commands.append(cmd)
            if cmd[1:] == ["list"]:
                return subprocess.CompletedProcess(cmd, 0, "0: Logitech G502 X Wireless\n", "")
            if len(cmd) >= 3 and cmd[2] == "info":
                return subprocess.CompletedProcess(cmd, 0, "number of leds: 0\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
        variant = adapter.detect_device_variant("0")
        profile = Profile(
            name="Test",
            application_id="app",
            dpi=DpiConfiguration(1600),
            led_color="#00FFCC",
            led_mode="on",
        )
        success = adapter.apply_profile("0", profile, slot=0, variant=variant)
        self.assertTrue(success)
        flattened = [" ".join(cmd) for cmd in executed_commands]
        led_cmds = [c for c in flattened if "led" in c]
        self.assertEqual(len(led_cmds), 0)

    def test_default_command_runner(self) -> None:
        """
        [M-01, M-02, M-03] Verify that default_command_runner captures output as text
        (capture_output=True, text=True) and does not raise exceptions with check=False on errors.
        """
        # 1. Successful command: validates capture_output=True and text=True
        res = default_command_runner(["echo", "hello"])
        self.assertIsInstance(res.stdout, str)
        self.assertEqual(res.stdout.strip(), "hello")
        self.assertEqual(res.returncode, 0)

        # 2. Non-zero exit code command: validates check=False (does not raise CalledProcessError)
        res_fail = default_command_runner(["sh", "-c", "exit 42"])
        self.assertEqual(res_fail.returncode, 42)

    def test_variant_guessed_from_failed_reads_is_not_cached(self) -> None:
        responses = {"ok": False}
        def runner(cmd, **_kwargs):
            if not responses["ok"]:
                return subprocess.CompletedProcess(cmd, 124, "", "timed out")  # ratbagd hung
            if cmd[1:] == ["list"]:
                return subprocess.CompletedProcess(cmd, 0, "0: Logitech G502 X\n", "")
            if len(cmd) >= 3 and cmd[2] == "info":
                return subprocess.CompletedProcess(cmd, 0, "number of leds: 0\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
        self.assertEqual(adapter.detect_device_variant("0"), DEFAULT_VARIANT)  # A guess
        self.assertNotIn("0", adapter._variant_cache)

        responses["ok"] = True  # ratbagd recovers: the real model is detected
        self.assertEqual(adapter.detect_device_variant("0").short_name, G502_VARIANTS["g502_x"].short_name)
        self.assertIn("0", adapter._variant_cache)

    def test_variant_is_not_cached_when_only_one_read_fails(self) -> None:
        generic = "0: Logitech Gaming Mouse G502\n"  # Generic name: 'info' decides the model
        for failing in ("list", "info"):
            def runner(cmd, failing=failing, **_kwargs):
                step = "list" if cmd[1:] == ["list"] else "info"
                if step == failing:
                    return subprocess.CompletedProcess(cmd, 124, "", "timed out")
                stdout = generic if step == "list" else "number of leds: 1\n"
                return subprocess.CompletedProcess(cmd, 0, stdout, "")

            adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
            adapter.detect_device_variant("0")
            self.assertNotIn("0", adapter._variant_cache, f"cached although '{failing}' failed")

    def test_default_command_runner_turns_a_hang_into_a_failure(self) -> None:
        with patch("adapters.ratbag_adapter.RATBAGCTL_TIMEOUT_SEC", 0.2), self.assertLogs(
            "g502.ratbag", level="WARNING"
        ) as logs:
            started = time.monotonic()
            res = default_command_runner(["sleep", "5"])
        self.assertLess(time.monotonic() - started, 2.0)
        self.assertEqual(res.returncode, 124)
        self.assertEqual(res.stdout, "")
        self.assertIn("sleep 5", logs.output[0])

    def test_load_state_cache_with_none_file(self) -> None:
        """
        [M-04] Verify that _load_state_cache safely handles state_cache_file=None
        (validating short-circuit of 'or' operator without raising AttributeError).
        """
        adapter = RatbagDeviceAdapter(
            state_cache_file=None,
            command_runner=lambda cmd: subprocess.CompletedProcess(cmd, 0, "", ""),
        )
        # Direct call: must not raise AttributeError when evaluating .exists() on None
        adapter._load_state_cache()
        self.assertEqual(adapter._device_state_cache, {})

    def test_load_state_cache_parses_profile_slots_correctly(self) -> None:
        """
        [M-05] Verify that _load_state_cache processes profile slots properly
        and does not skip them when filtering the 'active_slot' key (validating 's_key == active_slot').
        """
        dummy_state = {
            "devices": {
                "dev_g502": {
                    "active_slot": 0,
                    "0": {
                        "dpi": 1200,
                        "led_cmds": [["led", "0", "set", "mode", "on"]],
                        "buttons": {"0": ["button", "0", "action", "set", "button", "1"]},
                    },
                }
            }
        }
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(dummy_state, f)
            temp_path = Path(f.name)

        try:
            adapter = RatbagDeviceAdapter(
                state_cache_file=temp_path,
                command_runner=lambda cmd: subprocess.CompletedProcess(cmd, 0, "", ""),
            )
            # Verify active_slot was loaded
            self.assertEqual(adapter._device_state_cache["dev_g502"]["active_slot"], 0)
            # Verify slot 0 was processed and is present (with != s_key it would be skipped)
            self.assertIn(0, adapter._device_state_cache["dev_g502"])
            self.assertEqual(adapter._device_state_cache["dev_g502"][0]["dpi"], 1200)
            self.assertIn(0, adapter._device_state_cache["dev_g502"][0]["buttons"])
        finally:
            temp_path.unlink(missing_ok=True)


class TestSupportedDpi(unittest.TestCase):
    def setUp(self):
        self.commands: list[list[str]] = []
        self.list_output = "8500\n9000\n9500\n12000\n"
        self.list_returncode = 0

        def mock_runner(cmd: list[str]) -> subprocess.CompletedProcess:
            self.commands.append(cmd)
            if cmd[-2:] == ["dpi", "get-all"]:
                return subprocess.CompletedProcess(cmd, self.list_returncode, self.list_output, "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        self.adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=mock_runner)

    def _sent_dpi(self) -> list[str]:
        return [c[-1] for c in self.commands if c[-3:-1] == ["dpi", "set"]]

    def test_list_is_read_once(self):
        self.assertEqual(self.adapter.get_supported_dpis("mouse"), [8500, 9000, 9500, 12000])
        self.adapter.get_supported_dpis("mouse")
        self.assertEqual(len(self.commands), 1)

    def test_failed_query_is_retried(self):
        self.list_returncode = 1
        self.assertEqual(self.adapter.get_supported_dpis("mouse"), [])
        self.list_returncode = 0
        self.assertEqual(self.adapter.get_supported_dpis("mouse"), [8500, 9000, 9500, 12000])

    def test_unreadable_list_is_empty(self):
        self.list_output = "usage: ratbagctl 100"
        self.assertEqual(self.adapter.get_supported_dpis("mouse"), [])

    def test_invalidate_cache_rereads_list(self):
        self.adapter.get_supported_dpis("mouse")
        self.adapter.invalidate_cache("mouse")
        self.adapter.get_supported_dpis("mouse")
        self.assertEqual(len(self.commands), 2)

    def test_apply_profile_sends_nearest_supported_dpi(self):
        profile = Profile(name="P", application_id="steam:1", dpi=12100)
        self.assertTrue(self.adapter.apply_profile("mouse", profile))
        self.assertEqual(self._sent_dpi(), ["12000"])
        self.assertEqual(profile.dpi.dpi, 12100)

    def test_apply_profile_without_list_sends_saved_dpi(self):
        self.list_returncode = 1
        self.adapter.apply_profile("mouse", Profile(name="P", application_id="steam:1", dpi=9094))
        self.assertEqual(self._sent_dpi(), ["9094"])

    def test_applied_dpi_is_the_one_sent(self):
        self.assertIsNone(self.adapter.get_applied_dpi("mouse"))
        self.adapter.apply_profile("mouse", Profile(name="P", application_id="steam:1", dpi=12100))
        self.commands.clear()
        self.assertEqual(self.adapter.get_applied_dpi("mouse"), 12000)
        self.assertEqual(self.commands, [])  # It doesn't query the mouse

    def test_applied_dpi_stays_true_after_a_failed_list_read(self):
        self.list_returncode = 1
        self.adapter.apply_profile("mouse", Profile(name="P", application_id="steam:1", dpi=9094))
        self.list_returncode = 0  # The list works again, but the mouse was sent 9094
        self.assertEqual(self.adapter.get_applied_dpi("mouse"), 9094)

    def test_get_applied_dpi_reads_target_or_active_slot(self):
        profile = Profile(name="Slot1", application_id="steam:1", dpi=8500)
        self.assertTrue(self.adapter.apply_profile("mouse", profile, slot=1))
        self.assertEqual(self.adapter.get_applied_dpi("mouse"), 8500)
        self.assertEqual(self.adapter.get_applied_dpi("mouse", slot=1), 8500)
        self.assertIsNone(self.adapter.get_applied_dpi("mouse", slot=0))

    def test_get_supported_dpis_returns_copy_and_skips_caching_garbage(self):
        calls: list[list[str]] = []
        outputs = ["not-a-number", "800 1600 3200"]

        def runner(cmd: list[str]) -> subprocess.CompletedProcess:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, returncode=0, stdout=outputs.pop(0), stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)
        self.assertEqual(adapter.get_supported_dpis("mouse"), [])
        dpis = adapter.get_supported_dpis("mouse")
        self.assertEqual(dpis, [800, 1600, 3200])
        dpis.append(99999)
        self.assertEqual(adapter.get_supported_dpis("mouse"), [800, 1600, 3200])
        self.assertEqual(len(calls), 2)

    def test_concurrent_cache_updates_and_saves_do_not_corrupt_or_drop(self):
        import json
        import tempfile
        import threading

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_file = Path(tmpdir) / "hw-state.json"
            adapter = RatbagDeviceAdapter(
                state_cache_file=cache_file,
                command_runner=lambda cmd: subprocess.CompletedProcess(cmd, returncode=0, stdout="", stderr=""),
            )
            errors: list[Exception] = []

            def worker(idx: int) -> None:
                try:
                    for i in range(10):
                        with adapter._state_lock:
                            adapter._device_state_cache.setdefault(f"dev-{idx}", {})[0] = {
                                "dpi": 800 + i * 100,
                                "led_cmds": (),
                                "buttons": {},
                            }
                        adapter._save_state_cache()
                except Exception as exc:
                    errors.append(exc)

            def slot_worker() -> None:
                try:
                    for slot in range(10):
                        adapter._runner = lambda cmd, s=slot: subprocess.CompletedProcess(
                            cmd, returncode=0, stdout=str(s % 3), stderr=""
                        )
                        adapter.get_active_profile_slot("dev-slot")
                        adapter.switch_profile_slot("dev-slot", slot % 3)
                except Exception as exc:
                    errors.append(exc)

            t1 = threading.Thread(target=worker, args=(1,))
            t2 = threading.Thread(target=worker, args=(2,))
            t3 = threading.Thread(target=slot_worker)
            t1.start()
            t2.start()
            t3.start()
            t1.join()
            t2.join()
            t3.join()

            self.assertEqual(errors, [])
            saved = json.loads(cache_file.read_text(encoding="utf-8"))
            self.assertIn("dev-1", saved["devices"])
            self.assertIn("dev-2", saved["devices"])

    def test_apply_profile_slot_switch_without_command_diff_saves_cache_once(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            cache_file = Path(tmpdir) / "hw-state.json"
            adapter = RatbagDeviceAdapter(
                state_cache_file=cache_file,
                command_runner=lambda cmd: subprocess.CompletedProcess(cmd, returncode=0, stdout="8500", stderr=""),
            )
            profile = Profile(name="Same", application_id="steam:1", dpi=8500)
            self.assertTrue(adapter.apply_profile("mouse", profile, slot=0, diff_only=True))

            with unittest.mock.patch.object(adapter, "_save_state_cache", wraps=adapter._save_state_cache) as mock_save:
                self.assertTrue(adapter.apply_profile("mouse", profile, slot=0, diff_only=True, force_slot_switch=True))
                self.assertEqual(mock_save.call_count, 1)

    def test_slot_methods_wait_for_state_lock_before_mutating_cache(self):
        import threading
        import time

        runner_called = threading.Event()

        def runner(cmd: list[str]) -> subprocess.CompletedProcess:
            runner_called.set()
            return subprocess.CompletedProcess(cmd, returncode=0, stdout="2", stderr="")

        adapter = RatbagDeviceAdapter(state_cache_file=None, command_runner=runner)

        with adapter._state_lock:
            t_get = threading.Thread(target=adapter.get_active_profile_slot, args=("dev-lock",))
            t_get.start()
            self.assertTrue(runner_called.wait(timeout=1.0))
            time.sleep(0.05)
            self.assertNotIn("dev-lock", adapter._device_state_cache)
        t_get.join(timeout=1.0)
        self.assertEqual(adapter._device_state_cache["dev-lock"]["active_slot"], 2)

        runner_called.clear()
        with adapter._state_lock:
            t_set = threading.Thread(target=adapter.switch_profile_slot, args=("dev-lock", 4))
            t_set.start()
            self.assertTrue(runner_called.wait(timeout=1.0))
            time.sleep(0.05)
            self.assertEqual(adapter._device_state_cache["dev-lock"]["active_slot"], 2)
        t_set.join(timeout=1.0)
        self.assertEqual(adapter._device_state_cache["dev-lock"]["active_slot"], 4)


if __name__ == "__main__":
    unittest.main()
