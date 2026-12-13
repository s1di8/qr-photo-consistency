"""Tests for the V2.3 AI detector (ai_detect.py).

The fixtures are real photos the user sent (test_fixtures/):
- jimbaran-2016-real.jpg: a real 2016 phone photo, shown as a Google
  Photos screenshot (no camera EXIF — the REAL label must NOT rely
  on EXIF).
- guitar-sunset-ai.jpg: likely AI-generated (label from the user,
  not independently verified).
- cafe-outfit-man-ai.jpg: AI-generated (the TikTok reference man).
  V4 FIXED the known miss: the primary model alone calls it a real
  photo (p_ai ~0.02), but the second-opinion ensemble (Organika
  sdxl-detector, p_ai ~0.997) pulls the max-rule verdict to
  AI-GENERATED (see TestSecondOpinion).
- selfie-red-shirt-real.jpg: a real fresh selfie from the user's
  narzo 50 5G (matching camera EXIF). V4.1: the ensemble
  false-positived it (primary 0.003 REAL, Organika 0.93 AI), so
  the EXIF tiebreaker trusts the primary when the models strongly
  disagree and the photo has camera EXIF (see TestExifTiebreak).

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
JALAN = FIX / "jalan-bogor-narzo-real.jpg"
SELFIE = FIX / "selfie-red-shirt-real.jpg"
SELFIE_1647 = FIX / "selfie-real-1647.jpg"
SELFIE_1647_ORIG = FIX / "selfie-real-1647-original.jpg"
SELFIE_1649 = FIX / "selfie-real-1649.jpg"
# Real harvest photo also used by test_simple / test_qr_scan.
HARVEST = Path.home() / "workspace/user/files/1000907693_0_9tih.jpg"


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

    def test_bytes_input(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(JIMBARAN.read_bytes())
        self.assertIn(result["label"], ("RL", "UN"), result)


class TestAiClassIndex(unittest.TestCase):
    """Bug 4 (2026-12-10): the AI/FAKE class index must come from the
    model's own config, never a hardcoded 1. The two models disagree:
    primary manishpandey68 puts FAKE at 1, Organika puts
    "artificial" at 0 — and the regex must match "artificial", or the
    second model is silently inverted."""

    def _fake_model(self, id2label):
        from types import SimpleNamespace
        return SimpleNamespace(config=SimpleNamespace(id2label=id2label))

    def test_primary_style_labels(self):
        self.assertEqual(
            ai_detect._ai_class_index(self._fake_model({0: "REAL", 1: "FAKE"})), 1)

    def test_organika_style_labels(self):
        # The Organika second model: {0: "artificial", 1: "human"} —
        # "artificial" must resolve to index 0. This is the exact
        # case V2.5's regex missed (it only knew fake|ai|synthetic)
        # and would have inverted the model.
        self.assertEqual(
            ai_detect._ai_class_index(
                self._fake_model({0: "artificial", 1: "human"})), 0)

    def test_ai_generated_label(self):
        self.assertEqual(
            ai_detect._ai_class_index(
                self._fake_model({0: "human", 1: "ai-generated"})), 1)

    def test_reversed_order_still_found(self):
        self.assertEqual(
            ai_detect._ai_class_index(self._fake_model({0: "FAKE", 1: "REAL"})), 0)

    def test_unknown_labels_fall_back_to_1_with_warning(self):
        with self.assertWarns(UserWarning):
            self.assertEqual(
                ai_detect._ai_class_index(
                    self._fake_model({0: "LABEL_0", 1: "LABEL_1"})), 1)

    def test_loaded_models_resolve_to_config_indices(self):
        # Real configs, no inference: primary FAKE at 1, second
        # "artificial" at 0.
        primary = ai_detect._load_model()
        self.assertIsNotNone(primary, "detector model unavailable")
        self.assertEqual(primary[2], 1)
        second = ai_detect._load_second_model()
        self.assertIsNotNone(second, "second model unavailable")
        self.assertEqual(second[2], 0)


class TestSecondOpinion(unittest.TestCase):
    """V4: the second detector votes — p_ai is the max of the two.

    The V2.5 face-specialist veto is gone: the face model never
    separated AI from real faces (p_ai 0.08 on the AI portrait) and
    its veto only ever fired because V2.5 read its label index
    backwards. The ensemble replaces it: Organika/sdxl-detector
    rates the cafe man AI 0.997, so the max-rule verdict is
    AI-GENERATED, while real photos stay safe because the second
    model is near-zero on them. These tests pin the ensemble
    behaviour so the cafe-man miss cannot come back silently.
    """

    @classmethod
    def setUpClass(cls):
        cls.available = model_available()
        cls.second_available = ai_detect.second_model_status()["available"]

    def test_cafe_man_ai_now_caught(self):
        # The known miss, fixed: the primary alone calls him REAL
        # (p_ai 0.02), but the second model says AI 0.997, so the
        # ensemble verdict is AI — and the signal says which model
        # caught him.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(CAFE_MAN)
        self.assertEqual(result["label"], "AI", result)
        self.assertAlmostEqual(result["p_ai"], 0.9971, places=3)
        self.assertIn("second-model-ai", result["signals"])
        # The recorded source is the resolved local snapshot path,
        # not the HF id — just check it is the Organika model.
        self.assertIn("Organika", result["second_model"])

    def test_second_model_calls_cafe_man_ai(self):
        # Direct check of the second model on all fixtures: the AI
        # portrait is AI, every real photo is real.
        self.assertTrue(self.second_available, "second model unavailable")
        second = ai_detect._load_second_model()
        cafe = ai_detect._detect_with_model(CAFE_MAN, second,
                                            ai_detect.SECOND_MODEL_ID)
        self.assertEqual(cafe["label"], "AI", cafe)
        self.assertGreater(cafe["p_ai"], 0.75)
        for path, name in ((JIMBARAN, "jimbaran"), (JALAN, "jalan")):
            real = ai_detect._detect_with_model(path, second,
                                                ai_detect.SECOND_MODEL_ID)
            self.assertEqual(real["label"], "RL", f"{name}: {real}")
            self.assertLess(real["p_ai"], 0.25)
        if HARVEST.exists():
            real = ai_detect._detect_with_model(HARVEST, second,
                                                ai_detect.SECOND_MODEL_ID)
            self.assertEqual(real["label"], "RL", f"harvest: {real}")
            self.assertLess(real["p_ai"], 0.25)

    def test_real_street_photo_still_real(self):
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(JALAN)
        self.assertEqual(result["label"], "RL", result)

    def test_ai_guitar_still_ai(self):
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(GUITAR)
        self.assertEqual(result["label"], "AI", result)

    def test_jimbaran_still_not_called_ai(self):
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(JIMBARAN)
        self.assertIn(result["label"], ("RL", "UN"), result)

    def test_harvest_real_photo_still_real(self):
        # Both models say real (primary 0.0009, second 0.0000),
        # but the harvest fixture has no camera EXIF, so since
        # 2026-12-13 (AI wallpaper signed REAL PHOTO 93%) the
        # provenance rule caps it at UNCERTAIN: REAL PHOTO
        # requires camera evidence, not just clean pixels.
        if not HARVEST.exists():
            self.skipTest("harvest fixture missing")
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(HARVEST)
        self.assertEqual(result["label"], "UN", result)
        self.assertIn("no-camera-evidence", result["signals"])
        self.assertNotIn("second-model-ai", result["signals"])


class TestExifTiebreak(unittest.TestCase):
    """V4.1/V4.2: when the two models strongly disagree, camera
    EXIF breaks the tie in favour of the primary verdict.

    The red-shirt selfie is a real fresh narzo photo the live PWA
    flagged AI-GENERATED at 96%: primary 0.003 REAL, Organika
    0.93 AI, and the max-rule took the 0.93. The cafe-man AI
    portrait is the mirror image (primary 0.02, Organika 0.997)
    — the only evidence separating them is camera EXIF, which
    the selfie has and cafe-man lacks. V4.2 widened the rule:
    the 1647 selfie scored primary 0.33 (UNCERTAIN, leaning
    real) on its untouched original while Organika said 0.94 AI,
    so the old rule (confident primary REAL only) still let the
    live PWA call it AI. Now the tiebreaker fires whenever the
    primary leans real (p_ai < 0.5) and the photo carries camera
    EXIF — returning the primary verdict as-is, never upgrading
    an UNCERTAIN primary to REAL. These tests pin that the
    tiebreaker fires exactly there and nowhere else.
    """

    @classmethod
    def setUpClass(cls):
        cls.available = model_available()
        cls.second_available = ai_detect.second_model_status()["available"]

    def test_selfie_real_with_exif_tiebreak(self):
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(SELFIE)
        self.assertEqual(result["label"], "RL", result)
        self.assertIn("exif-tiebreak", result["signals"])
        self.assertNotIn("second-model-ai", result["signals"])
        # Pin the disagreement itself: Organika really did call
        # this real photo AI, so the test is not passing because
        # the second model changed its mind.
        self.assertGreater(result["second_p_ai"], 0.75, result)
        self.assertLess(result["p_ai"], 0.25, result)

    def test_1647_original_uncertain_with_exif_tiebreak(self):
        # V4.2 widened branch: the untouched 1647 original scores
        # primary 0.33 (UNCERTAIN, leaning real) while Organika
        # says 0.94 AI, so the old rule (confident primary REAL
        # only) could not fire and the live PWA called it AI.
        # The widened rule returns the primary verdict as-is:
        # UNCERTAIN, not upgraded to REAL.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(SELFIE_1647_ORIG)
        self.assertEqual(result["label"], "UN", result)
        self.assertIn("exif-tiebreak", result["signals"])
        self.assertNotIn("second-model-ai", result["signals"])
        # Pin the widened branch itself: primary is between the
        # old 0.25 line and the new 0.5 line, and Organika really
        # did call this real photo AI.
        self.assertGreater(result["p_ai"], 0.25, result)
        self.assertLess(result["p_ai"], 0.5, result)
        self.assertGreater(result["second_p_ai"], 0.75, result)

    def test_1647_chat_copy_still_real_with_tiebreak(self):
        # The downscaled chat copy scored primary 0.20 REAL, so
        # it already passed under the old rule — it must still
        # pass under the widened one.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(SELFIE_1647)
        self.assertEqual(result["label"], "RL", result)
        self.assertIn("exif-tiebreak", result["signals"])
        self.assertNotIn("second-model-ai", result["signals"])

    def test_cafe_man_still_ai_no_tiebreak(self):
        # No camera EXIF on the AI portrait, so the max-rule
        # stands and it stays caught.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(CAFE_MAN)
        self.assertEqual(result["label"], "AI", result)
        self.assertNotIn("exif-tiebreak", result["signals"])
        self.assertIn("second-model-ai", result["signals"])

    def test_guitar_still_ai(self):
        # Primary already says AI, so the tiebreaker (which only
        # protects a confident primary REAL call) cannot fire.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(GUITAR)
        self.assertEqual(result["label"], "AI", result)
        self.assertNotIn("exif-tiebreak", result["signals"])

    def test_jimbaran_still_uncertain(self):
        # Primary leans AI here (p_ai 0.73, above the 0.5 line)
        # and the photo has no camera EXIF, so the tiebreaker
        # (primary must lean real, p_ai < 0.5, plus camera EXIF)
        # cannot fire and the verdict is unchanged.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(JIMBARAN)
        self.assertEqual(result["label"], "UN", result)
        self.assertNotIn("exif-tiebreak", result["signals"])

    def test_jalan_still_real_without_tiebreak(self):
        # Both models agree it is real, so no disagreement and
        # no tiebreaker — the label is REAL for the ordinary reason.
        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        result = ai_detect.detect(JALAN)
        self.assertEqual(result["label"], "RL", result)
        self.assertNotIn("exif-tiebreak", result["signals"])

    def test_stripped_exif_selfie_has_no_tiebreak(self):
        # Control: the same selfie with EXIF stripped must NOT
        # get the tiebreaker — this proves the EXIF condition is
        # what flips it. Saved as PNG (lossless) so the pixels
        # the models see are identical, only the metadata is gone.
        import tempfile

        from PIL import Image

        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            stripped = Path(tmp) / "selfie-no-exif.png"
            with Image.open(SELFIE) as img:
                img.convert("RGB").save(stripped, format="PNG")
            result = ai_detect.detect(stripped)
            self.assertIn("no-camera-exif", result["signals"], result)
            self.assertNotIn("exif-tiebreak", result["signals"])
            # Without EXIF the max-rule stands: Organika's AI call
            # wins and the photo is (wrongly) AI again.
            self.assertEqual(result["label"], "AI", result)
            self.assertIn("second-model-ai", result["signals"])

    def test_stripped_exif_1647_original_has_no_tiebreak(self):
        # Control for the widened branch: the same 1647 original
        # with EXIF stripped must NOT get the tiebreaker — this
        # proves the EXIF condition is what flips it, not the
        # widened p_ai line. Saved as PNG (lossless) so the pixels
        # the models see are identical, only the metadata is gone.
        import tempfile

        from PIL import Image

        self.assertTrue(self.available, "detector model unavailable")
        self.assertTrue(self.second_available, "second model unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            stripped = Path(tmp) / "selfie-1647-no-exif.png"
            with Image.open(SELFIE_1647_ORIG) as img:
                img.convert("RGB").save(stripped, format="PNG")
            result = ai_detect.detect(stripped)
            self.assertIn("no-camera-exif", result["signals"], result)
            self.assertNotIn("exif-tiebreak", result["signals"])
            # Without EXIF the max-rule stands: Organika's AI call
            # wins and the photo is AI again (primary 0.33 is
            # UNCERTAIN, so it cannot win on its own).
            self.assertEqual(result["label"], "AI", result)
            self.assertIn("second-model-ai", result["signals"])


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


class TestScreenshotRule(unittest.TestCase):
    """Bang's decision (2026-12-10, implemented 2026-12-11): a
    screenshot is not a camera photo, so it gets UNCERTAIN instead
    of REAL PHOTO. Trigger case: a slot-game win screenshot signed
    REAL • REAL PHOTO (89%)."""

    @classmethod
    def setUpClass(cls):
        cls.available = model_available()

    def test_suspect_heuristic(self):
        suspect = ai_detect._screenshot_suspect
        # Tall screen shape, no camera EXIF -> suspect.
        self.assertTrue(suspect(["no-camera-exif", "size-1080x2400"]))
        self.assertTrue(suspect(["no-camera-exif", "size-918x2048"]))
        # Landscape screenshot too.
        self.assertTrue(suspect(["no-camera-exif", "size-2400x1080"]))
        # 16:9 exact screen resolution -> suspect via the list.
        self.assertTrue(suspect(["no-camera-exif", "size-1080x1920"]))
        # Camera EXIF exempts outright (narzo shoots 1464x3264).
        self.assertFalse(suspect(["has-camera-exif", "size-1464x3264"]))
        # Photo-shaped, no EXIF -> not a screenshot claim.
        self.assertFalse(suspect(["no-camera-exif", "size-4000x3000"]))
        self.assertFalse(suspect(["no-camera-exif", "size-1254x1254"]))

    def test_screenshot_of_real_photo_is_uncertain(self):
        # Weird-photo case 6: screenshot a real camera photo from
        # the gallery (EXIF gone, screen resolution). The detector
        # says REAL; the screenshot rule must downgrade it.
        import tempfile

        from PIL import Image

        self.assertTrue(self.available, "detector model unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            shot = Path(tmp) / "screenshot-real.png"
            with Image.open(JALAN) as img:
                img.convert("RGB").resize((1080, 2400)).save(
                    shot, format="PNG")
            result = ai_detect.detect(shot)
            self.assertIn("screenshot-suspect", result["signals"], result)
            self.assertEqual(result["label"], "UN", result)
            # The models still leaned real — p_ai is untouched.
            self.assertLessEqual(result["p_ai"], 0.25, result)

    def test_screenshot_of_ai_stays_ai(self):
        # Weird-photo case 1: the cafe-man fixture IS a screenshot
        # of an AI photo (918x2048, no EXIF). AI is never
        # downgraded — screenshot-of-AI stays AI-GENERATED.
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(CAFE_MAN)
        self.assertIn("screenshot-suspect", result["signals"], result)
        self.assertEqual(result["label"], "AI", result)

    def test_camera_photo_tall_with_exif_not_suspect(self):
        # The 1647 original is tall (1464x3264) but carries camera
        # EXIF — a real camera photo, never screenshot-suspect.
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(SELFIE_1647_ORIG)
        self.assertNotIn("screenshot-suspect", result["signals"], result)

    def test_jalan_with_exif_still_real(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(JALAN)
        self.assertNotIn("screenshot-suspect", result["signals"], result)
        self.assertEqual(result["label"], "RL", result)


class TestEditedRule(unittest.TestCase):
    """Bang's EDITED design (2026-12-11): detector says AI but the
    photo carries camera EXIF -> EDITED (filtered real photo), not
    AI-GENERATED. AI without camera EXIF stays AI-GENERATED, so
    the catch is preserved."""

    @classmethod
    def setUpClass(cls):
        cls.available = model_available()

    def test_filtered_selfie_with_exif_is_edited(self):
        # Synthetic beauty filter on the 1649 selfie, EXIF kept:
        # measured primary p_ai 0.955 (smoothing reads as AI).
        import tempfile

        from PIL import Image, ImageEnhance, ImageFilter

        self.assertTrue(self.available, "detector model unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            filtered = Path(tmp) / "selfie-filtered.jpg"
            with Image.open(SELFIE_1649) as img:
                exif = img.getexif()
                out = img.convert("RGB").filter(
                    ImageFilter.GaussianBlur(3.0))
                out = ImageEnhance.Brightness(out).enhance(1.08)
                out = ImageEnhance.Color(out).enhance(1.25)
                out = ImageEnhance.Contrast(out).enhance(1.05)
                out.save(filtered, format="JPEG", quality=92, exif=exif)
            result = ai_detect.detect(filtered)
            self.assertIn("has-camera-exif", result["signals"], result)
            self.assertIn("edited-filtered", result["signals"], result)
            self.assertEqual(result["label"], "ED", result)
            self.assertEqual(ai_detect.origin_word(result["label"]),
                             "EDITED")

    def test_ai_without_exif_stays_ai(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(CAFE_MAN)
        self.assertEqual(result["label"], "AI", result)
        self.assertNotIn("edited-filtered", result["signals"], result)

    def test_real_with_exif_stays_real(self):
        self.assertTrue(self.available, "detector model unavailable")
        result = ai_detect.detect(JALAN)
        self.assertEqual(result["label"], "RL", result)
        self.assertNotIn("edited-filtered", result["signals"], result)

    def test_edited_qr_field_roundtrip_and_mismatch(self):
        result = {"label": "ED", "confidence": 0.93, "method": "vit"}
        parsed = ai_detect.parse_ai_field(ai_detect.format_ai_field(result))
        self.assertEqual(parsed["label"], "ED")
        # Recorded EDITED vs fresh AI is a real disagreement.
        fresh = {"label": "AI", "confidence": 0.99, "method": "vit"}
        self.assertIsNotNone(ai_detect.ai_mismatch(parsed, fresh))
        # Recorded EDITED vs fresh EDITED agrees.
        self.assertIsNone(ai_detect.ai_mismatch(parsed, result))


class TestExplain(unittest.TestCase):
    """English 'why this label' sentence (Bang, 2026-12-12)."""

    def test_ai_no_exif_filtered_selfie_case(self):
        result = {"label": "AI", "confidence": 0.7718, "method": "vit",
                  "signals": ["no-camera-exif", "no-capture-time"]}
        self.assertEqual(
            ai_detect.explain(result),
            "No camera data found, and AI patterns were "
            "detected (77%).")

    def test_ai_full_confidence(self):
        result = {"label": "AI", "confidence": 0.9996, "method": "vit",
                  "signals": ["no-camera-exif"]}
        self.assertIn("(100%)", ai_detect.explain(result))

    def test_edited_camera_photo_names_device(self):
        result = {"label": "ED", "confidence": 0.9964, "method": "vit",
                  "signals": ["has-camera-exif", "edited-filtered"]}
        self.assertEqual(
            ai_detect.explain(result, device="RMX3571"),
            "Camera photo from RMX3571, but AI-style filtering "
            "or editing was detected.")

    def test_edited_unknown_device(self):
        result = {"label": "ED", "confidence": 0.96, "method": "vit",
                  "signals": ["has-camera-exif", "edited-filtered"]}
        self.assertEqual(
            ai_detect.explain(result, device="UNKNOWN"),
            "Camera data is present, but AI-style filtering "
            "or editing was detected.")

    def test_real_with_device(self):
        result = {"label": "RL", "confidence": 1.0, "method": "vit",
                  "signals": ["has-camera-exif"]}
        self.assertEqual(
            ai_detect.explain(result, device="RMX3571"),
            "Camera photo from RMX3571; no AI patterns detected.")

    def test_real_no_exif(self):
        result = {"label": "RL", "confidence": 0.9, "method": "vit",
                  "signals": ["no-camera-exif"]}
        self.assertEqual(
            ai_detect.explain(result),
            "No AI patterns detected, but no camera data "
            "was found in the file.")

    def test_uncertain_plain(self):
        result = {"label": "UN", "confidence": 0.6, "method": "vit",
                  "signals": ["has-camera-exif"]}
        self.assertEqual(
            ai_detect.explain(result),
            "Not enough evidence to confirm whether this photo "
            "is real, edited, or AI-generated.")

    def test_uncertain_screenshot(self):
        result = {"label": "UN", "confidence": 0.9, "method": "vit",
                  "signals": ["no-camera-exif", "screenshot-suspect"]}
        self.assertEqual(
            ai_detect.explain(result),
            "This looks like a screenshot, so where the photo "
            "came from cannot be confirmed.")

    def test_ai_screenshot_mentioned(self):
        result = {"label": "AI", "confidence": 0.9, "method": "vit",
                  "signals": ["no-camera-exif", "screenshot-suspect"]}
        text = ai_detect.explain(result)
        self.assertIn("AI patterns were detected (90%)", text)
        self.assertIn("looks like a screenshot", text)

    def test_recorded_label_without_signals(self):
        # A label parsed back from the QR carries no signals; the
        # sentence must not invent camera-data claims.
        result = {"label": "AI", "confidence": 0.77, "method": "vit"}
        self.assertEqual(
            ai_detect.explain(result),
            "AI patterns were detected in this image (77%).")


if __name__ == "__main__":
    unittest.main(verbosity=2)
