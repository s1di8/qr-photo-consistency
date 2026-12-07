```python
"""
Automated unit test suite for qr_validator.py / validator_qr.py.
Covers:
1. Core validation (Mobile & PC, dominant colors, road flag, Middle East dust storm DS & sunshower RNH)
2. Full time-of-day validation (DAY_AM, DAY_PM, NIGHT_PM, NIGHT_AM) & indoor exemption
3. Error handling ("Device not found", malformed format, invalid inputs)
4. Auto-EXIF & auto-visual simulation from JPEG files (matching EXIF, spoofed device, missing EXIF, time drift)
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

try:
    from validator_qr import HAS_PIL, NULL, build_qr, check_qr_photo
except ImportError:
    from qr_validator import HAS_PIL, NULL, build_qr, check_qr_photo

if HAS_PIL:
    from PIL import Image


def create_dummy_jpeg_with_exif(
    folder: Path,
    filename: str,
    make: str | None = None,
    model: str | None = None,
    dt_str: str | None = None,
) -> Path:
    """Create a temporary JPEG file with optional EXIF metadata tags."""
    img_path = folder / filename
    img = Image.new("RGB", (64, 64), color=(120, 120, 120))
    exif = img.getexif()

    # Standard EXIF tags: 271 = Make, 272 = Model, 36867 = DateTimeOriginal
    if make is not None:
        exif[271] = make
    if model is not None:
        exif[272] = model
    if dt_str is not None:
        exif[36867] = dt_str

    img.save(img_path, format="JPEG", exif=exif)
    return img_path


class TestQRPhotoValidator(unittest.TestCase):
    def test_01_valid_mobile_day_am_and_sunshower(self):
        """Test mobile RMX750 in the morning (DAY_AM) with sunshower (RNH) on a road."""
        qr = build_qr(
            device_code="RMX750",
            hexes=["#101010", "#FFA500", "#7D7D7D"],  # K, O, X
            road="R1",
            weather="RNH",
            date_str="07122026",
            ts="0930",  # 09:30 AM
        )
        res = check_qr_photo(
            qr_raw=qr,
            photo_rgb=("X", "K", "O"),
            photo_weather="RNH",
            photo_lighting="BRIGHT",
            photo_road=True,
            photo_time_of_day="DAY_AM",
        )
        self.assertTrue(res["consistent"])
        self.assertEqual(res["label"], "CONSISTENT")
        self.assertEqual(res["detail"]["device_info"]["type"], "MOBILE")
        self.assertIn("Dimensity 800U", res["detail"]["device_info"]["processor"])

    def test_02_valid_pc_middle_east_dust_storm(self):
        """Test PC R7-7800X3D during a Middle East dust storm (DS) in the afternoon (DAY_PM)."""
        qr = build_qr(
            device_code="R7-7800X3D",
            hexes=["#FF8C00", "#FFD700", "#808080"],  # O, Y, X
            road="R1",
            weather="DS",
            date_str="07122026",
            ts="1545",  # 03:45 PM
        )
        res = check_qr_photo(
            qr_raw=qr,
            photo_rgb=("O", "Y", "X"),
            photo_weather="DS",
            photo_lighting="DIM",
            photo_road=True,
            photo_time_of_day="DAY_PM",
        )
        self.assertTrue(res["consistent"])
        self.assertEqual(res["detail"]["device_info"]["type"], "PC")
        self.assertIn("Ryzen 7 7800X3D", res["detail"]["device_info"]["processor"])

    def test_03_device_not_found(self):
        """Test unregistered mobile/PC code returns 'Device not found'."""
        qr = build_qr(
            device_code="NOKIA-3310",
            hexes=["#000000", "#FFFFFF", "#808080"],
            road="R0",
            weather="CLR",
            date_str="07122026",
            ts="0800",
        )
        res = check_qr_photo(
            qr_raw=qr,
            photo_rgb=("K", "W", "X"),
            photo_weather="CLR",
            photo_lighting="BRIGHT",
            photo_road=False,
            photo_time_of_day="DAY_AM",
        )
        self.assertFalse(res["consistent"])
        self.assertEqual(res["detail"]["device"], NULL)
        self.assertEqual(res["detail"]["device_info"], "Device not found")

    def test_04_am_pm_mismatch(self):
        """Test AM vs PM mismatch (Photo NIGHT_AM early morning vs QR 22:15 PM)."""
        qr = build_qr(
            device_code="IPH15PM",
            hexes=["#050505", "#FFFFFF", "#707070"],
            road="R1",
            weather="DRK",
            date_str="07122026",
            ts="2215",  # Should be NIGHT_PM, not NIGHT_AM
        )
        res = check_qr_photo(
            qr_raw=qr,
            photo_rgb=("K", "W", "X"),
            photo_weather="DRK",
            photo_lighting="DARK",
            photo_road=True,
            photo_time_of_day="NIGHT_AM",
        )
        self.assertFalse(res["consistent"])
        self.assertEqual(res["detail"]["timestamp"], NULL)

    def test_05_indoor_exemption(self):
        """Test DRKR (Dark indoor) bypasses outdoor time-of-day window constraints."""
        qr = build_qr(
            device_code="I5-12400F",
            hexes=["#121212", "#F5F5F5", "#777777"],
            road="R0",
            weather="DRKR",
            date_str="07122026",
            ts="1015",
        )
        res = check_qr_photo(
            qr_raw=qr,
            photo_rgb=("K", "W", "X"),
            photo_weather="DRKR",
            photo_lighting="DARK",
            photo_road=False,
            photo_time_of_day="NIGHT_PM",
        )
        self.assertTrue(res["consistent"])

    def test_06_malformed_qr(self):
        """Test malformed QR string with missing fields."""
        res = check_qr_photo(
            qr_raw="RMX750|#000000|CLR",
            photo_rgb=("K", "W", "X"),
            photo_weather="CLR",
        )
        self.assertFalse(res["consistent"])
        self.assertEqual(res["label"], "MALFORMED_FORMAT")

    @unittest.skipUnless(HAS_PIL, "Pillow is not installed, skipping auto-EXIF tests")
    def test_07_auto_exif_scenarios(self):
        """Test automatic EXIF & visual extraction from JPEG files."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # A. EXIF matches QR perfectly (Apple iPhone 15 Pro Max, 2-minute diff)
            valid_img = create_dummy_jpeg_with_exif(
                tmp_dir,
                "valid.jpg",
                make="Apple",
                model="iPhone 15 Pro Max",
                dt_str="2026:12:07 10:32:00",
            )
            qr_ok = build_qr(
                device_code="IPH15PM",
                hexes=["#111111", "#EEEEEE", "#888888"],
                road="R1",
                weather="CLR",
                date_str="07122026",
                ts="1030",
            )
            res_ok = check_qr_photo(
                qr_raw=qr_ok,
                photo_rgb=("K", "W", "X"),
                photo_weather="CLR",
                photo_lighting="BRIGHT",
                photo_road=True,
                photo_time_of_day="DAY_AM",
                photo_path=valid_img,
            )
            self.assertTrue(res_ok["consistent"])
            self.assertEqual(res_ok["exif_checked"]["camera_model"], "Apple iPhone 15 Pro Max")

            # B. Device spoof: QR claims IPH15PM, but EXIF says Samsung S24 Ultra
            spoof_img = create_dummy_jpeg_with_exif(
                tmp_dir,
                "spoof.jpg",
                make="Samsung",
                model="SM-S928B",
                dt_str="2026:12:07 10:30:00",
            )
            res_spoof = check_qr_photo(
                qr_raw=qr_ok,
                photo_rgb=("K", "W", "X"),
                photo_weather="CLR",
                photo_lighting="BRIGHT",
                photo_road=True,
                photo_time_of_day="DAY_AM",
                photo_path=spoof_img,
            )
            self.assertFalse(res_spoof["consistent"])
            self.assertEqual(res_spoof["detail"]["device"], NULL)
            self.assertIn("EXIF mismatch", res_spoof["detail"]["device_info"])

            # C. Screenshot / stripped EXIF metadata
            no_exif_img = create_dummy_jpeg_with_exif(tmp_dir, "screenshot.jpg")
            res_no_exif = check_qr_photo(
                qr_raw=qr_ok,
                photo_rgb=("K", "W", "X"),
                photo_weather="CLR",
                photo_lighting="BRIGHT",
                photo_road=True,
                photo_time_of_day="DAY_AM",
                photo_path=no_exif_img,
            )
            self.assertFalse(res_no_exif["consistent"])
            self.assertIn("No EXIF", res_no_exif["detail"]["device_info"])

            # D. Timestamp drift beyond tolerance (photo at 10:50 vs QR 10:30 -> 20 mins > 5 mins)
            late_img = create_dummy_jpeg_with_exif(
                tmp_dir,
                "late.jpg",
                make="Apple",
                model="iPhone 15 Pro Max",
                dt_str="2026:12:07 10:50:00",
            )
            res_late = check_qr_photo(
                qr_raw=qr_ok,
                photo_rgb=("K", "W", "X"),
                photo_weather="CLR",
                photo_lighting="BRIGHT",
                photo_road=True,
                photo_time_of_day="DAY_AM",
                photo_path=late_img,
            )
            self.assertFalse(res_late["consistent"])
            self.assertEqual(res_late["detail"]["timestamp"], NULL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
```
