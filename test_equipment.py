"""Test the equipment registry (equipment.py + devices.json).

Run:  python3 test_equipment.py
"""
import json
import tempfile
import unittest
from pathlib import Path

from equipment import (
    find_device_by_exif,
    get_device,
    list_devices,
    load_devices,
    register_device,
    remove_device,
)
from validator_qr import DEVICE_MAP, check_qr_photo


class TestEquipment(unittest.TestCase):
    def test_builtin_devices_still_loaded(self):
        self.assertIn("RMX750", load_devices())
        self.assertEqual(get_device("RMX750")["model"], "Realme X7 5G (RMX750)")

    def test_devices_json_loaded(self):
        # 5 new devices from devices.json, on top of the 10 built-in ones
        devices = load_devices()
        self.assertIn("GP8P", devices)
        self.assertIn("IPH16PM", devices)
        self.assertIn("EOSR5", devices)
        self.assertIn("A7IV", devices)
        self.assertIn("SM-S918", devices)
        self.assertEqual(len(devices), 15)
        # The validator sees those new devices too
        self.assertIn("GP8P", DEVICE_MAP)

    def test_find_by_exif(self):
        self.assertEqual(find_device_by_exif("Google Pixel 8 Pro"), "GP8P")
        self.assertEqual(find_device_by_exif("Canon EOS R5"), "EOSR5")
        self.assertEqual(find_device_by_exif("Apple iPhone 15 Pro Max"), "IPH15PM")
        self.assertIsNone(find_device_by_exif("Mystery Camera 3000"))
        self.assertIsNone(find_device_by_exif(None))

    def test_register_and_remove_in_temp_file(self):
        tmp = Path(tempfile.mkdtemp()) / "devices.json"
        code = register_device("TST1", "MOBILE", "Test Phone 1",
                               "Test Chip", ["test phone 1"], path=tmp)
        self.assertEqual(code, "TST1")
        self.assertEqual(get_device("TST1", path=tmp)["model"], "Test Phone 1")
        self.assertEqual(find_device_by_exif("Test Phone 1", path=tmp), "TST1")
        with self.assertRaises(ValueError):
            register_device("TST1", "MOBILE", "Duplicate", path=tmp)
        self.assertTrue(remove_device("TST1", path=tmp))
        self.assertIsNone(get_device("TST1", path=tmp))
        self.assertFalse(remove_device("TST1", path=tmp))

    def test_register_validates_code_and_type(self):
        tmp = Path(tempfile.mkdtemp()) / "devices.json"
        with self.assertRaises(ValueError):
            register_device("KODE TERLALU PANJANG", "MOBILE", "X", path=tmp)
        with self.assertRaises(ValueError):
            register_device("OK1", "DRONE", "X", path=tmp)

    def test_validator_accepts_new_device(self):
        result = check_qr_photo(
            qr_raw="GP8P|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030",
            photo_rgb=("O", "B", "R"),
            photo_weather="CLR",
            photo_lighting="BRIGHT",
            photo_road=False,
            photo_time_of_day="DAY_AM",
            photo_environment="OUTDOOR",
        )
        self.assertTrue(result["consistent"])
        self.assertEqual(result["detail"]["device"], "GP8P")
        self.assertEqual(result["detail"]["device_info"]["model"],
                         "Google Pixel 8 Pro")

    def test_list_devices(self):
        rows = list_devices()
        self.assertGreaterEqual(len(rows), 15)
        self.assertIn(("GP8P", "MOBILE", "Google Pixel 8 Pro"), rows)


if __name__ == "__main__":
    unittest.main(verbosity=2)
