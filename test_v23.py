"""Tests for the V2.3 signed format + two-axis verdict.

Two axes, always shown together:
- Integrity: REAL / FAKE / UNCERTAIN (signature + hashes).
- Origin: REAL PHOTO / AI-GENERATED / UNCERTAIN (detection only).

Rules under test (user, 2026-12-08):
1. Detection runs on the image itself — never trust an existing
   label/watermark on the photo.
2. AI content is labeled AI, period — no one can claim it as real.
3. Edited after signing = FAKE, directly.

Run:  python3 test_v23.py
"""
import inspect
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

from PIL import Image

from sign_qr import b64url_encode, build_signed_qr
from verify_signed import parse_v2, verify

FIX = ROOT / "test_fixtures"
JIMBARAN = FIX / "jimbaran-2016-real.jpg"
GUITAR = FIX / "guitar-sunset-ai.jpg"
HARVEST = Path.home() / "workspace/user/files/1000907693_0_9tih.jpg"


def make_jpeg_with_exif(folder: Path, filename: str, make=None, model=None,
                        dt_str=None, description=None) -> Path:
    """Small JPEG with optional EXIF tags (Pillow only).

    Painted in three colour bands so dominant_hexes() finds 3 distinct
    colours (a uniform image yields only one hex and a short V1 payload).
    """
    path = folder / filename
    img = Image.new("RGB", (96, 96), color=(200, 60, 60))
    top = Image.new("RGB", (96, 32), color=(60, 60, 200))
    bottom = Image.new("RGB", (96, 32), color=(60, 200, 60))
    img.paste(top, (0, 0))
    img.paste(bottom, (0, 64))
    exif = img.getexif()
    if make is not None:
        exif[271] = make
    if model is not None:
        exif[272] = model
    if dt_str is not None:
        exif[36867] = dt_str
    if description is not None:
        exif[270] = description
    img.save(path, format="JPEG", exif=exif)
    return path


class TestV23(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
        )

        cls.key = Ed25519PrivateKey.generate()
        cls.priv = cls.tmp / "private.pem"
        cls.pub = cls.tmp / "public.pem"
        cls.priv.write_bytes(cls.key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        cls.pub.write_bytes(cls.key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        ))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _sign(self, image, **overrides):
        return build_signed_qr(image, self.key, overrides=overrides or None)

    def _resign_with_ai(self, v2: str, ai_field: str) -> str:
        """Re-sign a V2.3 QR with a different recorded AI field."""
        parts = v2.split("|")
        self.assertEqual(len(parts), 15, v2[:80])
        v1 = "|".join(parts[1:9])
        sha, phash = parts[9], parts[10]
        message = f"{v1}|{sha}|{phash}|{ai_field}".encode("utf-8")
        sig = b64url_encode(self.key.sign(message))
        return f"V2|{v1}|{sha}|{phash}|{ai_field}|{sig}"

    def test_roundtrip_guitar_ai_image_is_real_integrity(self):
        # The key case: an AI image, signed at creation, verifies as
        # REAL integrity — and the origin axis still says AI-GENERATED.
        info = self._sign(GUITAR)
        result = verify(GUITAR, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertEqual(result["origin"]["label"], "AI")
        self.assertTrue(result["origin_display"].startswith("AI-GENERATED"))
        self.assertIn("REAL • AI-GENERATED", "\n".join(result["lines"]))

    def test_roundtrip_jimbaran_real_photo(self):
        info = self._sign(JIMBARAN)
        result = verify(JIMBARAN, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        # The detector is unsure about the dark silhouette — honest.
        self.assertEqual(result["origin"]["label"], "UN")
        self.assertEqual(result["origin_display"], "UNCERTAIN")
        # No camera EXIF: the device check is skipped, not failed.
        self.assertIsNone(result["device_match"])
        self.assertIn("REAL • UNCERTAIN", "\n".join(result["lines"]))

    def test_tampered_ai_label_is_fake(self):
        info = self._sign(GUITAR)
        parts = info["qr"].split("|")
        parts[11] = "RL"  # rewrite the recorded label, keep the old signature
        tampered = "|".join(parts)
        result = verify(GUITAR, tampered, self.pub)
        self.assertEqual(result["integrity"], "FAKE")
        self.assertIn("invalid signature", result["reason"])

    def test_second_opinion_signals_shown_in_detail_lines(self):
        # Bug 2 (2026-12-10): when the fresh detection carries
        # second-opinion signals, verify() must name them in its
        # detail lines, so check.py --detail shows WHY the origin is
        # AI instead of leaving the reader to guess. The detection
        # is stubbed with a second-model-caught result here — this
        # pins the rendering path, not the ensemble itself.
        import verify_signed

        info = self._sign(GUITAR)
        flagged = {"label": "AI", "confidence": 0.99, "method": "vit",
                   "model": "manishpandey68/detection-of-ai-generated-images-through-ViT",
                   "signals": ["no-camera-exif", "second-model-ai"],
                   "p_ai": 0.99,
                   "second_model": "Organika/sdxl-detector",
                   "second_p_ai": 0.99}
        old_detect = verify_signed.detect
        verify_signed.detect = lambda _path: flagged
        try:
            result = verify(GUITAR, info["qr"], self.pub)
        finally:
            verify_signed.detect = old_detect
        lines = "\n".join(result["lines"])
        self.assertIn("second-model-ai", lines)
        self.assertIn("second opinion", lines)

    def test_mismatch_downgrades_to_uncertain(self):
        # Rule 2: the maker cannot claim an AI image as real. The QR
        # is validly signed with a forged "real photo" label — the
        # fresh detection contradicts it, so integrity drops to UNCERTAIN.
        info = self._sign(GUITAR)
        forged = self._resign_with_ai(info["qr"], "RL|0.99|vit")
        result = verify(GUITAR, forged, self.pub)
        self.assertEqual(result["integrity"], "UNCERTAIN", result["lines"])
        self.assertIn("mismatch", result["reason"])
        self.assertEqual(result["origin"]["label"], "AI")
        self.assertIn("UNCERTAIN • AI-GENERATED", "\n".join(result["lines"]))

    def test_edited_is_fake(self):
        # Rule 3: flip the photo after signing -> FAKE, directly.
        info = self._sign(JIMBARAN)
        flipped = self.tmp / "flipped.jpg"
        Image.open(JIMBARAN).transpose(Image.FLIP_LEFT_RIGHT).save(flipped)
        result = verify(flipped, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "FAKE")
        self.assertIn("content changed", result["reason"])

    def test_reencoded_is_still_real(self):
        # Re-encoding (same pixels, new JPEG bytes) is not editing.
        info = self._sign(JIMBARAN)
        reenc = self.tmp / "reenc.jpg"
        Image.open(JIMBARAN).save(reenc, format="JPEG", quality=70)
        result = verify(reenc, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertTrue(result["re_encoded"])

    def test_device_mismatch_is_uncertain_and_named(self):
        # The photo's EXIF says Samsung; the QR claims an iPhone.
        img = make_jpeg_with_exif(self.tmp, "samsung.jpg", make="Samsung",
                                  model="SM-S928B", dt_str="2026:12:07 10:30:00")
        info = self._sign(img, device="IPH15PM")
        result = verify(img, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "UNCERTAIN", result["lines"])
        self.assertFalse(result["device_match"])
        self.assertIn("device mismatch", result["reason"].lower())
        lines = "\n".join(result["lines"])
        self.assertIn("Device mismatch:", lines)
        self.assertIn("IPH15PM", lines)

    def test_device_match_is_real(self):
        img = make_jpeg_with_exif(self.tmp, "iphone.jpg", make="Apple",
                                  model="iPhone 15 Pro Max",
                                  dt_str="2026:12:07 10:30:00")
        info = self._sign(img, device="IPH15PM")
        result = verify(img, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertTrue(result["device_match"])

    def test_samsung_a30s_signs_and_matches(self):
        # The friend's phone (live-tested 2026-12-10): a real photo
        # from a Samsung SM-A307GN was flagged UNCERTAIN only because
        # signing fell back to a hardcoded RMX750. The registry now
        # knows the phone, so the QR claims SM-A307GN and verifies.
        img = make_jpeg_with_exif(self.tmp, "a30s.jpg", make="samsung",
                                  model="samsung SM-A307GN",
                                  dt_str="2026:12:10 08:34:00")
        info = self._sign(img)
        self.assertEqual(info["device"], "SM-A307GN", info["qr"])
        result = verify(img, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertTrue(result["device_match"])

    def test_unknown_exif_model_gets_sanitized_code(self):
        # A camera the registry does not know: the QR records a code
        # derived from the EXIF model itself, and verification accepts
        # it when the same derivation from the photo's EXIF agrees —
        # never a hardcoded phone, never a false mismatch.
        img = make_jpeg_with_exif(self.tmp, "xiaomi.jpg", make="Xiaomi",
                                  model="Xiaomi Redmi Note 99 Pro",
                                  dt_str="2026:12:07 10:30:00")
        info = self._sign(img)
        self.assertEqual(info["device"], "NOTE-99-PRO", info["qr"])
        result = verify(img, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertTrue(result["device_match"])

    def test_no_exif_gets_unknown_not_a_phone(self):
        # No camera EXIF at all: the QR honestly says UNKNOWN — never
        # a specific phone model — and the device check is skipped.
        img = make_jpeg_with_exif(self.tmp, "noexif.jpg")
        info = self._sign(img)
        self.assertEqual(info["device"], "UNKNOWN", info["qr"])
        result = verify(img, info["qr"], self.pub)
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertIsNone(result["device_match"])

    def test_detection_ignores_embedded_label(self):
        # Rule 1: the photo carries a written "AI-generated" label in
        # its EXIF description. Detection looks at pixels, not at the
        # label — the origin is still what the detector says.
        labelled = self.tmp / "labelled.jpg"
        Image.open(JIMBARAN).save(labelled, format="JPEG")
        img = Image.open(labelled)
        exif = img.getexif()
        exif[270] = "AI-generated"
        img.save(labelled, format="JPEG", exif=exif)
        info = self._sign(labelled)
        result = verify(labelled, info["qr"], self.pub)
        self.assertNotEqual(result["origin"]["label"], "AI")
        self.assertEqual(result["origin"]["label"], "UN")

    def test_no_way_to_claim_a_label_by_hand(self):
        # Rule 2, API level: signing takes no label argument at all.
        params = inspect.signature(build_signed_qr).parameters
        self.assertNotIn("label", params)
        self.assertNotIn("ai_label", params)
        self.assertNotIn("origin", params)

    def test_old_v21_still_verifies(self):
        qr_text = (ROOT / "qr-v2-harvest.txt").read_text().strip()
        self.assertEqual(len(qr_text.split("|")), 12)  # V2.1, no AI fields
        result = verify(HARVEST, qr_text, ROOT / "demo-public.pem")
        self.assertEqual(result["integrity"], "REAL", result["lines"])
        self.assertIsNone(result["recorded_ai"])
        self.assertEqual(result["origin"]["label"], "RL")

    def test_parse_v2_accepts_all_versions(self):
        info = self._sign(GUITAR)
        self.assertEqual(len(info["qr"].split("|")), 15)
        parsed = parse_v2(info["qr"])
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed[4]["label"], "AI")


if __name__ == "__main__":
    unittest.main(verbosity=2)
