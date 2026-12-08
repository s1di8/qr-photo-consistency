"""Tests for the V2.3 AI detector (ai_detect.py).

The fixtures are real photos the user sent (test_fixtures/):
- jimbaran-2016-real.jpg: a real 2016 phone photo, shown as a Google
  Photos screenshot (no camera EXIF — the REAL label must NOT rely
  on EXIF).
- guitar-sunset-ai.jpg: likely AI-generated (label from the user,
  not independently verified).
- cafe-outfit-man-ai.jpg: AI-generated (the TikTok reference man).
  KNOWN MISS: the current model calls it a real photo (see
  test_cafe_man_known_miss) — detector deep-dive is V2.5 work.

Run:  python3 test_ai_detect.py
"""
import importlib
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))

import ai_detect

FIX = ROOT / "test_fixtures"
JIMBARAN = FIX / "jimbaran-2016-real.jpg"
GUITAR = FIX / "guitar-sunset-ai.jpg"
CAFE_MAN = FIX / "cafe-outfit-man-ai.jpg"


def model_available() -> bool:
    return ai_detect.model_status()["available"]


class TestDetectorVit(unittest.TestCase):
    """ML-model tests. Skipped when the model cannot load."""

    @classmethod
    def setUpClass(cls):
        cls.available = model_available()

    def test_jimbaran_real_photo_not_called_ai(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(JIMBARAN)
        self.assertEqual(result["method"], "vit")
        # A dark silhouette is a hard case: the model is unsure
        # (UNCERTAIN band), but it must NOT call a real photo AI.
        self.assertIn(result["label"], ("RL", "UN"), result)

    def test_guitar_ai_detected(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(GUITAR)
        self.assertEqual(result["label"], "AI", result)
        self.assertGreaterEqual(result["confidence"], 0.75)

    @unittest.expectedFailure
    def test_cafe_man_known_miss(self):
        # KNOWN MISS (V2.5): a photorealistic AI portrait shown as a
        # phone screenshot is called a real photo (p_ai ~0.02).
        # This test documents the miss; it will start passing when
        # the detector improves. Do not delete it to make the suite green.
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(CAFE_MAN)
        self.assertEqual(result["label"], "AI", result)

    def test_bytes_input(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(JIMBARAN.read_bytes())
        self.assertIn(result["label"], ("RL", "UN"), result)


class TestDetectorHeuristic(unittest.TestCase):
    """Without the model the label is always UNCERTAIN — never a verdict."""

    def test_model_off_gives_uncertain(self):
        old = os.environ.get("QR_AI_MODEL")
        os.environ["QR_AI_MODEL"] = "off"
        try:
            importlib.reload(ai_detect)
            result = ai_detect.detect(JIMBARAN)
            self.assertEqual(result["label"], "UN")
            self.assertEqual(result["method"], "heur")
            self.assertIn("no-camera-exif", result["signals"])
        finally:
            if old is None:
                os.environ.pop("QR_AI_MODEL", None)
            else:
                os.environ["QR_AI_MODEL"] = old
            importlib.reload(ai_detect)

    def test_no_exif_alone_is_not_a_verdict(self):
        # The Jimbaran screenshot has no camera EXIF and is still a
        # real photo. Heuristic signals are informational only.
        signals = ai_detect._heuristic_signals(JIMBARAN)
        self.assertIn("no-camera-exif", signals)


class TestAiFieldAndMismatch(unittest.TestCase):
    """Pure-function tests: QR field round-trip + mismatch rule."""

    def test_format_parse_roundtrip(self):
        result = {"label": "AI", "confidence": 0.92, "method": "vit"}
        parsed = ai_detect.parse_ai_field(ai_detect.format_ai_field(result))
        self.assertEqual(parsed["label"], "AI")
        self.assertAlmostEqual(parsed["confidence"], 0.92)
        self.assertEqual(parsed["method"], "vit")

    def test_parse_bad_field(self):
        self.assertIsNone(ai_detect.parse_ai_field("XX|0.5|vit"))
        self.assertIsNone(ai_detect.parse_ai_field("AI|0.5"))
        self.assertIsNone(ai_detect.parse_ai_field("AI|9.9|vit"))

    def test_mismatch_recorded_real_fresh_ai(self):
        recorded = {"label": "RL", "confidence": 0.99, "method": "vit"}
        fresh = {"label": "AI", "confidence": 0.99, "method": "vit"}
        reason = ai_detect.ai_mismatch(recorded, fresh)
        self.assertIsNotNone(reason)
        self.assertIn("mismatch", reason)

    def test_mismatch_recorded_ai_fresh_real(self):
        recorded = {"label": "AI", "confidence": 0.99, "method": "vit"}
        fresh = {"label": "RL", "confidence": 0.99, "method": "vit"}
        self.assertIsNotNone(ai_detect.ai_mismatch(recorded, fresh))

    def test_no_mismatch_when_agreeing(self):
        recorded = {"label": "RL", "confidence": 0.99, "method": "vit"}
        fresh = {"label": "RL", "confidence": 0.99, "method": "vit"}
        self.assertIsNone(ai_detect.ai_mismatch(recorded, fresh))

    def test_no_mismatch_when_uncertain(self):
        recorded = {"label": "RL", "confidence": 0.99, "method": "vit"}
        fresh = {"label": "UN", "confidence": 0.73, "method": "vit"}
        self.assertIsNone(ai_detect.ai_mismatch(recorded, fresh))
        recorded_un = {"label": "UN", "confidence": 0.73, "method": "vit"}
        fresh_ai = {"label": "AI", "confidence": 0.99, "method": "vit"}
        self.assertIsNone(ai_detect.ai_mismatch(recorded_un, fresh_ai))
        self.assertIsNone(ai_detect.ai_mismatch(None, fresh_ai))

    def test_no_mismatch_below_high_confidence(self):
        recorded = {"label": "RL", "confidence": 0.99, "method": "vit"}
        fresh = {"label": "AI", "confidence": 0.74, "method": "vit"}
        self.assertIsNone(ai_detect.ai_mismatch(recorded, fresh))

    def test_origin_summary(self):
        self.assertEqual(
            ai_detect.origin_summary({"label": "AI", "confidence": 0.92}),
            "AI-GENERATED (92%)")
        self.assertEqual(
            ai_detect.origin_summary({"label": "RL", "confidence": 0.99}),
            "REAL PHOTO (99%)")
        self.assertEqual(
            ai_detect.origin_summary({"label": "UN", "confidence": 0.73}),
            "UNCERTAIN")


if __name__ == "__main__":
    unittest.main(verbosity=2)
