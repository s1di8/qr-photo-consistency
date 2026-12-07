"""Test automatic photo analysis (photo_analysis.py).

Run:  python3 test_photo_analysis.py
"""
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from photo_analysis import analyze_photo, auto_context

HARVEST = Path(__file__).parent / ".." / "user" / "files" / "1000907693_0_9tih.jpg"
# Fallback: harvest image not in the repo, use the absolute workspace path
if not HARVEST.exists():
    HARVEST = Path("/home/hatch/workspace/user/files/1000907693_0_9tih.jpg")


def _variant(kind: str, tmp: Path) -> Path:
    im = Image.open(HARVEST).convert("RGB")
    out = tmp / f"{kind}.jpg"
    if kind == "dark":
        Image.fromarray(
            np.clip(np.asarray(im).astype(float) * 0.2, 0, 255).astype("uint8")
        ).save(out, quality=90)
    elif kind == "cloudy":
        c = im.copy()
        ImageDraw.Draw(c).rectangle([0, 0, 736, 124], fill=(150, 155, 155))
        c.save(out, quality=90)
    elif kind == "road":
        c = im.copy()
        ImageDraw.Draw(c).rectangle([0, 380, 736, 495], fill=(90, 90, 90))
        c.save(out, quality=90)
    return out


class TestPhotoAnalysis(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_harvest_bright_clear_no_road_outdoor(self):
        a = analyze_photo(HARVEST)
        self.assertEqual(a["lighting"], "BRIGHT")
        self.assertEqual(a["weather"], "CLR")
        self.assertEqual(a["road"], False)
        self.assertEqual(a["environment"], "OUTDOOR")
        # Time cannot be guessed from an image without EXIF
        self.assertIsNone(a["time_of_day"])

    def test_dark_is_dark_and_night_weather(self):
        a = analyze_photo(_variant("dark", self.tmp))
        self.assertEqual(a["lighting"], "DARK")
        self.assertEqual(a["weather"], "DRK")

    def test_cloudy_sky_is_not_clear(self):
        a = analyze_photo(_variant("cloudy", self.tmp))
        self.assertEqual(a["weather"], "CLD")

    def test_road_band_detected(self):
        a = analyze_photo(_variant("road", self.tmp))
        self.assertEqual(a["road"], True)

    def test_manual_override_wins(self):
        ctx = auto_context(HARVEST, overrides={"weather": "RN"})
        self.assertEqual(ctx["weather"], "RN")
        self.assertEqual(ctx["lighting"], "BRIGHT")  # from analysis


if __name__ == "__main__":
    unittest.main(verbosity=2)
