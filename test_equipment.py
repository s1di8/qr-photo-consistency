"""Test the equipment registry (equipment.py + devices.json).

Run:  python3 test_equipment.py
"""
import json
import tempfile
import unittest
from pathlib import Path

from equipment import (
    UNKNOWN_DEVICE,
    device_code_from_exif,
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
        # 125 devices from devices.json (2021-2026 expansion plus the
        # global brands and 2016+ CPUs added 2026-12-14), merged with
        # the 10 built-in ones (4 overlap) = 131 total
        devices = load_devices()
        self.assertIn("GP8P", devices)
        self.assertIn("IPH16PM", devices)
        self.assertIn("EOSR5", devices)
        self.assertIn("A7IV", devices)
        self.assertIn("SM-S918", devices)
        self.assertIn("SM-A307GN", devices)
        self.assertEqual(len(devices), 131)
        # The validator sees those new devices too
        self.assertIn("GP8P", DEVICE_MAP)

    def test_find_by_exif(self):
        self.assertEqual(find_device_by_exif("Google Pixel 8 Pro"), "GP8P")
        self.assertEqual(find_device_by_exif("Canon EOS R5"), "EOSR5")
        self.assertEqual(find_device_by_exif("Apple iPhone 15 Pro Max"), "IPH15PM")
        self.assertIsNone(find_device_by_exif("Mystery Camera 3000"))
        self.assertIsNone(find_device_by_exif(None))

    def test_find_by_exif_2021_2026_expansion(self):
        # User's own phone first: narzo 50 5G (RMX3571)
        self.assertEqual(find_device_by_exif("RMX3571"), "RMX3571")
        self.assertEqual(find_device_by_exif("narzo 50 5G"), "RMX3571")
        self.assertEqual(find_device_by_exif("Realme narzo 50 5G"), "RMX3571")
        # Samsung / Xiaomi / Oppo / Vivo / Infinix / Pixel / Tecno
        self.assertEqual(find_device_by_exif("SM-A556B"), "SM-A556")
        self.assertEqual(find_device_by_exif("SM-S938B"), "SM-S938")
        self.assertEqual(find_device_by_exif("Redmi 13C"), "23108RN04Y")
        self.assertEqual(find_device_by_exif("Poco X6 Pro 5G"), "2311DRK48G")
        self.assertEqual(find_device_by_exif("CPH2599"), "CPH2599")
        self.assertEqual(find_device_by_exif("Oppo Reno11 5G"), "CPH2599")
        self.assertEqual(find_device_by_exif("V2318"), "V2318")
        self.assertEqual(find_device_by_exif("Infinix Note 40"), "X6853")
        self.assertEqual(find_device_by_exif("Pixel 9 Pro"), "GP9P")
        self.assertEqual(find_device_by_exif("Tecno Camon 20 Pro"), "CK7N")
        # iPhone: Pro Max must win over the plain model (substring match)
        self.assertEqual(find_device_by_exif("iPhone 16 Pro Max"), "IPH16PM")
        self.assertEqual(find_device_by_exif("iPhone 16"), "IPH16")
        self.assertEqual(find_device_by_exif("iPhone 14 Pro Max"), "IPH14PM")
        # PCs are CPU-only in the registry (no GPU in processor strings)
        for code in ("I5-12400F", "I7-13700K", "R5-5600", "R7-7800X3D",
                     "M3-PRO", "I3-12100F", "I9-14900K", "R9-9950X"):
            proc = get_device(code)["processor"]
            self.assertNotIn("RTX", proc)
            self.assertNotIn("Radeon", proc)
            self.assertNotIn("GPU", proc)

    def test_global_brands_and_cpus_2026_12_14(self):
        # Global brands Bang asked for: HTC, OnePlus, US/EU brands
        self.assertEqual(find_device_by_exif("OnePlus 13"), "CPH2609")
        self.assertEqual(find_device_by_exif("HTC U24 pro"), "HTC-U24P")
        self.assertEqual(find_device_by_exif("Motorola Edge 50 Pro"), "XT2401")
        self.assertEqual(find_device_by_exif("Nokia X30"), "NOKIA-X30")
        self.assertEqual(find_device_by_exif("Sony Xperia 1 VI"), "XQ-EC54")
        self.assertEqual(find_device_by_exif("Fairphone 5"), "FP5")
        # Nothing writes the model with parentheses in EXIF, but the
        # plain spelling must match too, and 2a must win over 2
        self.assertEqual(find_device_by_exif("Nothing Phone (2a)"), "A142")
        self.assertEqual(find_device_by_exif("Nothing Phone 2a"), "A142")
        self.assertEqual(find_device_by_exif("Nothing Phone 2"), "A065")
        # CPUs from 2016 on; longest keyword wins (5800X3D, not 5800X)
        self.assertEqual(find_device_by_exif("Ryzen 7 5800X3D"), "R7-5800X3D")
        # Chinese CPU brands stay unregistered on purpose (Bang,
        # 2026-12-14: "tulisan aja -- not register")
        self.assertIsNone(find_device_by_exif("Zhaoxin KX-7000"))
        self.assertIsNone(find_device_by_exif("Loongson 3A6000"))

    def test_samsung_a30s_registered(self):
        # The friend's phone (live-tested 2026-12-10): its photo was
        # flagged UNCERTAIN only because the model was not in the
        # registry and signing fell back to a hardcoded RMX750.
        self.assertEqual(find_device_by_exif("samsung SM-A307GN"), "SM-A307GN")
        self.assertEqual(find_device_by_exif("SM-A307GN"), "SM-A307GN")
        self.assertEqual(find_device_by_exif("Galaxy A30s"), "SM-A307GN")
        self.assertEqual(get_device("SM-A307GN")["model"], "Samsung Galaxy A30s")
        self.assertIn("SM-A307GN", DEVICE_MAP)

    def test_device_code_from_exif(self):
        # A model number (letters + digits) is used as-is.
        self.assertEqual(device_code_from_exif("samsung SM-A307GN"), "SM-A307GN")
        self.assertEqual(device_code_from_exif("Realme RMX3571"), "RMX3571")
        self.assertEqual(device_code_from_exif("Canon EOS R5"), "R5")
        # No model-number token: the digit token with its neighbours.
        self.assertEqual(device_code_from_exif("Xiaomi Redmi Note 99 Pro"),
                         "NOTE-99-PRO")
        # Nothing usable -> None (the signer then records UNKNOWN).
        self.assertIsNone(device_code_from_exif(None))
        self.assertIsNone(device_code_from_exif(""))
        self.assertIsNone(device_code_from_exif("!!!"))
        # Codes are upper-case, alphanumerics/dash only, max 12 chars.
        code = device_code_from_exif("Some Very Long Camera Model Name 12345")
        self.assertIsNotNone(code)
        self.assertEqual(code, code.upper())
        self.assertLessEqual(len(code), 12)
        self.assertTrue(all(c.isalnum() or c == "-" for c in code))

    def test_unknown_device_constant(self):
        self.assertEqual(UNKNOWN_DEVICE, "UNKNOWN")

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
        self.assertGreaterEqual(len(rows), 62)
        self.assertIn(("GP8P", "MOBILE", "Google Pixel 8 Pro"), rows)
        self.assertIn(("RMX3571", "MOBILE", "Realme narzo 50 5G"), rows)


if __name__ == "__main__":
    unittest.main(verbosity=2)
