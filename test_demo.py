"""Tests for the web demo (demo/app.py).

Run:  python3 test_demo.py
"""
import re
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "demo"))

from PIL import Image

from demo.app import DEMO_DIR, create_app, location_codes, share_text

FIX = ROOT / "test_fixtures"
JIMBARAN = FIX / "jimbaran-2016-real.jpg"
GUITAR = FIX / "guitar-sunset-ai.jpg"
CAFE_MAN = FIX / "cafe-outfit-man-ai.jpg"


def extract_qr_text(html: str) -> str:
    match = re.search(r"<code>(V2\|[^<]+)</code>", html)
    assert match, "no QR text in demo response"
    return match.group(1)


class TestDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = create_app()
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        uploads = DEMO_DIR / "uploads"
        if uploads.exists():
            shutil.rmtree(uploads, ignore_errors=True)

    def test_index(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Create a QR", r.text)
        self.assertIn("Detection always runs", r.text)
        self.assertIn("FAKE", r.text)

    def test_sign_jimbaran_two_axis(self):
        with open(JIMBARAN, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "jimbaran.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertIn("REAL", r.text)
        self.assertIn("UNCERTAIN", r.text)  # origin: detector unsure
        self.assertIn("Device", r.text)
        self.assertIn("V2|", r.text)
        # Result-card layout: timestamp clearly visible below the verdict.
        self.assertIn("Photo time", r.text)
        self.assertIn("02 Dec 2026", r.text)  # Jimbaran EXIF capture time

    def test_sign_jimbaran_no_fake_pct_in_share(self):
        # Bug 1 (2026-12-10): jimbaran (UNCERTAIN, p_ai 0.73) showed
        # "FAKE 73%" in the download/share text next to an UNCERTAIN
        # verdict. UNCERTAIN carries no percentage.
        with open(JIMBARAN, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "jimbaran.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertIn("UNCERTAIN", r.text)
        self.assertNotIn("FAKE 73%", r.text)

    def test_sign_cafe_man_no_fake_pct_in_share(self):
        # Bug 1 (2026-12-10): the veto-averaged p_ai 0.47 was shown
        # as "FAKE 47%" next to REAL • UNCERTAIN. No fake % for a
        # non-AI verdict — neither the veto average (0.47) nor the
        # raw primary p_ai (0.02 -> "FAKE 2%").
        with open(CAFE_MAN, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "cafe.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertNotIn("FAKE 47%", r.text)
        self.assertNotIn("FAKE 2%", r.text)

    def test_sign_guitar_share_still_shows_fake_pct(self):
        # The AI case keeps its "FAKE 99%" line in the share text.
        with open(GUITAR, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "guitar.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertIn("AI-GENERATED", r.text)
        self.assertIn("FAKE 99%", r.text)

    def test_sign_shows_detection_signals(self):
        # Bug 2 (2026-12-10): the result table shows the detection
        # signals — including a veto reason when one fires — so an
        # UNCERTAIN origin can be told apart from a merely unsure
        # model. Jimbaran has no camera EXIF, so its signals must
        # appear in the row.
        with open(JIMBARAN, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "jimbaran.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertIn("AI detection signals", r.text)
        self.assertIn("no-camera-exif", r.text)

    def _sign_guitar(self) -> str:
        """Sign the guitar fixture via the demo; returns the QR text."""
        with open(GUITAR, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "guitar.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        return extract_qr_text(r.text)

    def test_sign_guitar_shows_ai_generated(self):
        with open(GUITAR, "rb") as f:
            r = self.client.post("/sign", data={"photo": (f, "guitar.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        # Integrity REAL (the file is the signed one) + origin AI.
        self.assertIn("REAL", r.text)
        self.assertIn("AI-GENERATED", r.text)
        self.assertIn("Photo time", r.text)

    def test_verify_same_photo_and_edited_photo(self):
        qr_text = self._sign_guitar()
        with open(GUITAR, "rb") as f:
            r = self.client.post(
                "/verify",
                data={"photo": (f, "guitar.jpg"), "qr_text": qr_text},
                content_type="multipart/form-data")
        self.assertEqual(r.status_code, 200, r.text[:500])
        self.assertIn("REAL", r.text)
        self.assertIn("AI-GENERATED", r.text)

        # Edited after signing = FAKE.
        flipped = Path("/tmp/demo-flipped-guitar.jpg")
        Image.open(GUITAR).transpose(Image.FLIP_LEFT_RIGHT).save(flipped)
        try:
            with open(flipped, "rb") as f:
                r = self.client.post(
                    "/verify",
                    data={"photo": (f, "flipped.jpg"), "qr_text": qr_text},
                    content_type="multipart/form-data")
            self.assertEqual(r.status_code, 200, r.text[:500])
            self.assertIn("FAKE", r.text)
        finally:
            flipped.unlink(missing_ok=True)

    def test_verify_missing_qr_is_400(self):
        with open(GUITAR, "rb") as f:
            r = self.client.post("/verify", data={"photo": (f, "guitar.jpg")},
                                 content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)

    def test_gps_photo_shows_address_in_app_codes_in_share(self):
        # A photo with Shenzhen GPS EXIF: the full coordinates are
        # shown inside the app, the share text shows codes only.
        from PIL import Image as PILImage

        path = Path("/tmp/demo-gps-shenzhen.jpg")
        img = PILImage.new("RGB", (96, 96), color=(200, 60, 60))
        top = PILImage.new("RGB", (96, 32), color=(60, 60, 200))
        bottom = PILImage.new("RGB", (96, 32), color=(60, 200, 60))
        img.paste(top, (0, 0))
        img.paste(bottom, (0, 64))
        exif = img.getexif()
        # Plain dict (not an Exif instance): Pillow's tobytes() only
        # accepts a dict for a nested IFD on a fresh Exif object.
        # DMS components as floats — Pillow converts them to rationals.
        gps = {1: "N", 2: (22.0, 32.0, 24.0),
               3: "E", 4: (114.0, 3.0, 36.0)}
        exif[0x8825] = gps
        img.save(path, format="JPEG", exif=exif)
        try:
            with open(path, "rb") as f:
                r = self.client.post("/sign", data={"photo": (f, "gps.jpg")},
                                     content_type="multipart/form-data")
            self.assertEqual(r.status_code, 200, r.text[:500])
            self.assertIn("22.54000", r.text)  # full coords, in-app only
            self.assertIn("CN / SHN", r.text)  # codes in the share text
        finally:
            path.unlink(missing_ok=True)


class TestDownloadFormat(unittest.TestCase):
    def test_location_codes(self):
        self.assertEqual(location_codes(22.54, 114.06), ("CN", "SHN"))
        self.assertEqual(location_codes(-6.59, 106.79), ("ID", "BGR"))
        self.assertEqual(location_codes(-6.20, 106.85), ("ID", "JKT"))
        self.assertIsNone(location_codes(0.0, 0.0))

    def test_share_text_has_fake_pct_and_codes_not_address(self):
        text = share_text("REAL • AI-GENERATED (99%)", 99,
                          "04 Dec 2026, 11:25", "RMX750", "CN / SHN")
        self.assertIn("FAKE 99%", text)
        self.assertIn("REAL • AI-GENERATED (99%)", text)
        self.assertIn("Location: CN / SHN", text)
        self.assertNotIn("22.54", text)
        self.assertNotIn("114.06", text)

    def test_share_text_no_fake_pct_when_uncertain(self):
        # Bug 1 (2026-12-10): with no fake_pct the share text must
        # not contain any FAKE line at all — the verdict line already
        # says UNCERTAIN.
        text = share_text("REAL • UNCERTAIN", None,
                          "08 Dec 2026, 16:27", "RMX3571", "ID / BGR")
        self.assertNotIn("FAKE", text)
        self.assertIn("REAL • UNCERTAIN", text)
        self.assertIn("Location: ID / BGR", text)

    def test_download_route(self):
        app = create_app()
        client = app.test_client()
        r = client.post("/download", data={
            "verdict_line": "REAL • AI-GENERATED (99%)",
            "fake_pct": "99",
            "qr_datetime": "04 Dec 2026, 11:25",
            "device_qr": "RMX750",
            "loc_codes": "CN / SHN",
        })
        self.assertEqual(r.status_code, 200)
        self.assertIn("attachment", r.headers.get("Content-Disposition", ""))
        self.assertIn("FAKE 99%", r.text)
        self.assertIn("CN / SHN", r.text)
        self.assertNotIn("22.54", r.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
