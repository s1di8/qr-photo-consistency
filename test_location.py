"""Tests for photo country from GPS EXIF (location.py).

Bang's request (2026-12-11): show the country of origin as a code
(ID, CN, ...). Source is GPS EXIF only — no GPS, no country, never
a guess. Reverse geocoding is offline (countries.json).

Run:  python3 test_location.py
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

import location


class TestCountryFromCoords(unittest.TestCase):
    def test_known_cities(self):
        cases = [
            ("Bogor", -6.597, 106.799, "ID"),
            ("Jakarta", -6.208, 106.846, "ID"),
            ("Batam", 1.130, 104.053, "ID"),
            ("Shenzhen", 22.543, 114.057, "CN"),
            ("Kuala Lumpur", 3.139, 101.687, "MY"),
            ("Johor Bahru", 1.492, 103.741, "MY"),
            ("Singapore", 1.352, 103.820, "SG"),
            ("Tokyo", 35.676, 139.650, "JP"),
            ("Taipei", 25.033, 121.565, "TW"),
            ("Sydney", -33.869, 151.209, "AU"),
            ("New York", 40.713, -74.006, "US"),
            ("London", 51.507, -0.128, "GB"),
            # Enclave: smallest containing outline must win.
            ("Maseru", -29.315, 27.487, "LS"),
        ]
        for name, lat, lon, want in cases:
            with self.subTest(city=name):
                got = location.country_from_coords(lat, lon)
                self.assertIsNotNone(got, name)
                self.assertEqual(got["code"], want, name)
                self.assertTrue(got["name"], name)

    def test_ocean_is_none(self):
        self.assertIsNone(location.country_from_coords(-20.0, 80.0))
        self.assertIsNone(location.country_from_coords(0.0, -150.0))


def _jpeg_with_gps(path: Path, lat_dms, lat_ref, lon_dms, lon_ref):
    from PIL import Image

    img = Image.new("RGB", (64, 64), (120, 140, 160))
    exif = Image.Exif()
    gps = exif.get_ifd(0x8825)
    gps[1] = lat_ref
    gps[2] = lat_dms
    gps[3] = lon_ref
    gps[4] = lon_dms
    img.save(path, format="JPEG", exif=exif)


class TestPhotoCountry(unittest.TestCase):
    def test_bogor_gps_gives_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "bogor.jpg"
            # 6°35'49.2"S 106°47'56.4"E = Bogor
            _jpeg_with_gps(photo, (6.0, 35.0, 49.2), "S",
                           (106.0, 47.0, 56.4), "E")
            got = location.photo_country(photo)
            self.assertIsNotNone(got)
            self.assertEqual(got["code"], "ID")
            self.assertEqual(got["name"], "Indonesia")
            self.assertAlmostEqual(got["lat"], -6.597, places=3)
            self.assertAlmostEqual(got["lon"], 106.799, places=3)

    def test_shenzhen_gps_gives_cn(self):
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "shenzhen.jpg"
            # 22°32'34.8"N 114°3'25.2"E = Shenzhen
            _jpeg_with_gps(photo, (22.0, 32.0, 34.8), "N",
                           (114.0, 3.0, 25.2), "E")
            got = location.photo_country(photo)
            self.assertIsNotNone(got)
            self.assertEqual(got["code"], "CN")

    def test_no_gps_no_country(self):
        # The common case: chat-shared photos carry no GPS. The
        # feature must say nothing, not guess.
        jalan = ROOT / "test_fixtures" / "jalan-bogor-narzo-real.jpg"
        self.assertIsNone(location.gps_from_exif(jalan))
        self.assertIsNone(location.photo_country(jalan))

    def test_null_island_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            photo = Path(tmp) / "null.jpg"
            _jpeg_with_gps(photo, (0.0, 0.0, 0.0), "N",
                           (0.0, 0.0, 0.0), "E")
            self.assertIsNone(location.photo_country(photo))


if __name__ == "__main__":
    unittest.main(verbosity=2)
