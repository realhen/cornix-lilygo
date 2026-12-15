"""Offline checks for the standard Cornix LP set. No personalized build needed."""
import json
import re
import tomllib
import unittest
from pathlib import Path

BASE = Path(__file__).resolve().parents[1] / "firmware"
HALVES = BASE / "peripherals"
RECEIVER = BASE / "receiver"


class CornixTargets(unittest.TestCase):
    def setUp(self):
        template = (RECEIVER / "keyboard.toml.in").read_text()
        self.receiver = tomllib.loads(template.replace("@RECEIVER@", "[0,0,0,0,0,0]"))
        self.halves = tomllib.loads((HALVES / "keyboard.toml").read_text())

    def test_shared_topology_and_defaults(self):
        for target, chip in [(self.receiver, "esp32s3"), (self.halves, "nrf52840")]:
            self.assertEqual(target["keyboard"]["chip"], chip)
            self.assertFalse(target["storage"]["clear_storage"])
            self.assertEqual(target["rmk"]["num_split_peripherals"], 2)
            self.assertEqual(target["split"]["connection"], "ble")
            central = target["split"]["central"]
            self.assertEqual((central["rows"], central["cols"]), (0, 0))
        for section in ("ble", "layout", "keymap", "host"):
            self.assertEqual(self.receiver[section], self.halves[section], section)
        self.assertEqual(self.receiver["split"]["peripheral"], self.halves["split"]["peripheral"])
        self.assertEqual(self.receiver["rmk"]["debounce_time"], self.halves["rmk"]["debounce_time"])

    def test_board_pins_and_roles(self):
        # The LED supply enable and data pins are reversed between the two PCBs.
        boards = [("left", "P1_09", "P0_13", "P0_24"), ("right", "P1_11", "P0_24", "P0_13")]
        sides = self.halves["split"]["peripheral"]
        self.assertEqual(len(sides), len(boards))
        for index, (role, charge, enable, data) in enumerate(boards):
            board = sides[index]
            source = (HALVES / "src" / (role + ".rs")).read_text()
            self.assertIn(f"rmk_peripheral(id = {index})", source)
            self.assertIn(f"Wake::init(p.{charge}, p.{enable},", source)
            self.assertEqual((board["rows"], board["cols"], board["row_offset"], board["col_offset"]),
                             (4, 7, index * 4, 0))
            adc = board["battery"]
            self.assertEqual((adc["battery_adc_pin"], adc["adc_divider_measured"], adc["adc_divider_total"]),
                             ("P0_05", 2000, 2806))
            matrix = board["matrix"]
            encoder, = board["input_device"]["encoder"]
            pins = matrix["row_pins"] + matrix["col_pins"] + [
                encoder["pin_a"], encoder["pin_b"], adc["battery_adc_pin"], charge, enable, data]
            self.assertEqual(len(set(pins)), len(pins), role)

    def test_vial_matches_physical_positions_and_knob_directions(self):
        vial = json.loads((RECEIVER / "vial.json").read_text())
        physical = json.loads((HALVES / "vial.json").read_text())
        if (BASE.parent / ".upstream/catalog.json").is_file():
            self.assertEqual(vial["matrix"], {"rows": 10, "cols": 9})
            positions = [k for row in vial["layouts"]["keymap"] for k in row
                         if isinstance(k, str) and "\n" not in k]
            self.assertCountEqual(positions, [f"{r},{c}" for r in range(10) for c in range(9)])
            self.assertEqual(vial["name"], "RMK USB")
            vial = physical
        else:
            self.assertEqual(vial, physical)
        self.assertEqual(vial["matrix"], {"rows": 8, "cols": 7})
        keys = re.findall(r"\((\d+,\d+)\)", self.receiver["layout"]["map"])
        self.assertEqual(len(set(keys)), 50)
        self.assertEqual(keys[30:32], ["2,6", "5,6"])
        labels = [k for row in vial["layouts"]["keymap"] for k in row if isinstance(k, str)]
        self.assertCountEqual([k for k in labels if "\n" not in k], keys)
        self.assertCountEqual([k.splitlines()[0] for k in labels if k.endswith("\ne")],
                              ["0,0", "0,1", "1,0", "1,1"])
        layers = self.receiver["keymap"]["layer"]
        self.assertEqual(len(layers), self.receiver["keymap"]["layers"])
        for layer in layers:
            self.assertEqual(len(layer["keys"].split()), len(keys))
            self.assertEqual([len(pair) for pair in layer["encoders"]], [2, 2])
