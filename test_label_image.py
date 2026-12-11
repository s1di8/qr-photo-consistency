"""Tests for on-image labels (label_image.py, create.py --label, /api/sign).

Run:  python3 test_label_image.py
"""
import base64
import hashlib
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).parent
FIX = ROOT / "test_fixtures"
CAFE = FIX / "cafe-outfit-man-ai.jpg"
JALAN = FIX / "jalan-bogor-narzo-real.jpg"

sys.path.insert(0, str(ROOT))

from label_image import (
    device_display_name,
    format_photo_time,
    label_image,
    label_verdict_for,
    normalize_verdict,
)


def _arr(path) -> np.ndarray:
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def _sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(*args, cwd=None):
    return subprocess.run([sys.executable, str(ROOT / args[0]), *args[1:]],
                          cwd=cwd or ROOT, capture_output=True, text=True)


class TestLabelImage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cafe = self.tmp / "cafe.jpg"
        self.jalan = self.tmp / "jalan.jpg"
        self.cafe.write_bytes(CAFE.read_bytes())
        self.jalan.write_bytes(JALAN.read_bytes())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ai_stripe(self):
        before = _sha(self.cafe)
        out = label_image(self.cafe, "AI")
        self.assertEqual(out, self.tmp / "cafe.labeled.jpg")
        orig, lab = _arr(self.cafe), _arr(out)
        self.assertEqual(lab.shape[0], orig.shape[0] + round(orig.shape[0] * 0.07))
        self.assertEqual(lab.shape[1], orig.shape[1])
        stripe = lab[orig.shape[0]:, :, :]
        self.assertLess(stripe.mean(), 40, "stripe rows should be near-black")
        self.assertGreater(int((stripe.mean(axis=2) > 150).sum()), 1000,
                           "stripe text should be legible (bright pixels)")
        # The original picture area survives (only JPEG re-encode noise).
        self.assertLess(np.abs(lab[:orig.shape[0]] - orig).mean(), 2)
        self.assertEqual(_sha(self.cafe), before, "input must stay byte-identical")

    def test_fake_stripe_differs_from_ai(self):
        # Label pristine copies so the two stripes compare fairly.
        ai = self.tmp / "ai.jpg"
        fake = self.tmp / "fake.jpg"
        shutil.copy(CAFE, ai)
        shutil.copy(CAFE, fake)
        label_image(ai, "AI", out_path=self.tmp / "ai-labeled.jpg")
        label_image(fake, "FAKE", out_path=self.tmp / "fake-labeled.jpg")
        a = _arr(self.tmp / "ai-labeled.jpg")
        f = _arr(self.tmp / "fake-labeled.jpg")
        self.assertEqual(a.shape, f.shape)
        self.assertFalse(np.array_equal(a, f),
                         "AI and FAKE stripes must not render the same text")

    def test_edited_stripe_amber(self):
        # EDITED (2026-12-11): amber stripe, not the black AI stamp.
        out = label_image(self.jalan, "EDITED")
        orig, lab = _arr(self.jalan), _arr(out)
        self.assertEqual(lab.shape[0], orig.shape[0] + round(orig.shape[0] * 0.07))
        stripe = lab[orig.shape[0]:, :, :]
        # Amber (245,176,65): red channel high, blue low — clearly
        # not the near-black AI stripe.
        self.assertGreater(stripe[:, :, 0].mean(), 180)
        self.assertLess(stripe[:, :, 2].mean(), 120)

    def test_real_watermark_corner(self):
        out = label_image(self.jalan, "REAL", device="Realme narzo 50 5G",
                          photo_time="2026.12.09 17:15")
        orig, lab = _arr(self.jalan), _arr(out)
        self.assertEqual(lab.shape, orig.shape, "watermark must not resize")
        diff = np.abs(lab - orig).mean(axis=2)
        h, w = diff.shape
        rect = diff[int(h * 0.96):, int(w * 0.52):]
        rest = diff[:int(h * 0.9), :]
        self.assertGreater(rect.mean(), 10, "watermark rect must change pixels")
        self.assertLess(rest.mean(), 5, "rest of the image must stay ~untouched")
        self.assertGreater(int((lab[int(h * 0.96):, int(w * 0.52):].mean(axis=2) > 150).sum()),
                           100, "watermark text should be legible")

    def test_uncertain_returns_input_unchanged(self):
        out = label_image(self.cafe, "UNCERTAIN")
        self.assertEqual(out, self.cafe)
        self.assertFalse((self.tmp / "cafe.labeled.jpg").exists())

    def test_real_without_device_or_time_returns_input(self):
        out = label_image(self.cafe, "REAL")
        self.assertEqual(out, self.cafe)
        self.assertFalse((self.tmp / "cafe.labeled.jpg").exists())

    def test_png_input_stays_png(self):
        png = self.tmp / "plain.png"
        Image.new("RGB", (400, 300), (200, 30, 30)).save(png)
        out = label_image(png, "AI")
        self.assertEqual(out.suffix, ".png")
        with Image.open(out) as im:
            self.assertEqual(im.format, "PNG")
            # 7% of 300px is 21px, but the stripe has a 40px minimum
            # so the text fits.
            self.assertEqual(im.size, (400, 340))
        with Image.open(out) as im:
            stripe = np.asarray(im.convert("RGB"))[300:, :, :]
        self.assertLess(stripe.mean(), 40)

    def test_helpers(self):
        self.assertEqual(format_photo_time("08122026", "1608"), "2026.12.08 16:08")
        self.assertEqual(format_photo_time("bad", "1608"), "")
        self.assertEqual(format_photo_time("08122026", ""), "")
        self.assertEqual(device_display_name("RMX3571"), "Realme narzo 50 5G")
        self.assertEqual(device_display_name("NOPE123"), "NOPE123")
        self.assertIsNone(device_display_name(None))
        self.assertEqual(normalize_verdict("AI-GENERATED"), "AI")
        self.assertEqual(normalize_verdict("real photo"), "REAL")
        self.assertEqual(normalize_verdict("weird"), "UNCERTAIN")
        self.assertEqual(label_verdict_for(
            {"integrity": "REAL", "origin": {"label": "AI"}}), "AI")
        self.assertEqual(label_verdict_for(
            {"integrity": "REAL", "origin": {"label": "RL"}}), "REAL")
        self.assertEqual(label_verdict_for(
            {"integrity": "FAKE", "origin": {"label": "RL"}}), "FAKE")
        self.assertIsNone(label_verdict_for(
            {"integrity": "REAL", "origin": {"label": "UN"}}))
        self.assertIsNone(label_verdict_for(None))


class TestCreateLabelEndToEnd(unittest.TestCase):
    """create.py --label on the real fixtures (keys auto-generated in tmp)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _run_label(self, fixture: Path, name: str):
        img = self.tmp / name
        img.write_bytes(fixture.read_bytes())
        result = run("create.py", str(img), "--label", cwd=str(self.tmp))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Labeled copy:", result.stdout, result.stdout)
        return img, self.tmp / f"{img.stem}.labeled.jpg"

    def test_label_ai_fixture(self):
        img, labeled = self._run_label(CAFE, "cafe.jpg")
        self.assertTrue(labeled.exists())
        orig, lab = _arr(img), _arr(labeled)
        self.assertGreater(lab.shape[0], orig.shape[0])
        stripe = lab[orig.shape[0]:, :, :]
        self.assertLess(stripe.mean(), 40)
        self.assertGreater(int((stripe.mean(axis=2) > 150).sum()), 1000)

    def test_label_real_fixture(self):
        img, labeled = self._run_label(JALAN, "jalan.jpg")
        self.assertTrue(labeled.exists())
        orig, lab = _arr(img), _arr(labeled)
        self.assertEqual(lab.shape, orig.shape)
        diff = np.abs(lab - orig).mean(axis=2)
        h, w = diff.shape
        self.assertGreater(diff[int(h * 0.96):, int(w * 0.52):].mean(), 10)


class TestApiSignLabeled(unittest.TestCase):
    """POST /api/sign returns the labeled image (demo/api.py)."""

    @classmethod
    def setUpClass(cls):
        from demo.api import create_app

        cls.client = create_app().test_client()

    def _sign(self, fixture: Path):
        with open(fixture, "rb") as f:
            return self.client.post("/api/sign", data={
                "photo": (f, fixture.name),
            }, content_type="multipart/form-data")

    def test_sign_ai_includes_labeled_png(self):
        resp = self._sign(CAFE)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        data = resp.get_json()
        self.assertIn("qr_text", data, "existing fields must survive")
        self.assertIn("labeled_png_base64", data)
        self.assertEqual(data["labeled_png_media_type"], "image/png")
        raw = base64.b64decode(data["labeled_png_base64"])
        with Image.open(io.BytesIO(raw)) as im:
            self.assertEqual(im.format, "PNG")
            self.assertEqual(im.size[0], 918)
            self.assertGreater(im.size[1], 2048, "AI label adds the stripe")
            stripe = np.asarray(im.convert("RGB"))[2048:, :, :]
        self.assertLess(stripe.mean(), 40)
        self.assertGreater(int((stripe.mean(axis=2) > 150).sum()), 1000)

    def test_sign_real_includes_labeled_png(self):
        resp = self._sign(JALAN)
        self.assertEqual(resp.status_code, 200, resp.get_data(as_text=True)[:300])
        data = resp.get_json()
        self.assertIn("labeled_png_base64", data)
        raw = base64.b64decode(data["labeled_png_base64"])
        with Image.open(io.BytesIO(raw)) as im:
            self.assertEqual(im.size, (921, 2048), "watermark must not resize")


if __name__ == "__main__":
    unittest.main()
