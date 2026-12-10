"""Test QR scanning from QR images (qr_scan.py + --qr-image in verify).

Run:  python3 test_qr_scan.py
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
HARVEST = Path.home() / "workspace/user/files/1000907693_0_9tih.jpg"
V1_QR = "RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030"


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT,
                          capture_output=True, text=True)


class TestQrScan(unittest.TestCase):
    def setUp(self):
        # Scratch files (e.g. the flipped image) go to a temp dir, never
        # into the repo root: a shared file in the repo is state that
        # leaks between runs and can be committed by accident.
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_decode_v1_qr_png(self):
        from qr_scan import decode_qr_image
        self.assertEqual(decode_qr_image(ROOT / "qr-harvest.png"), V1_QR)

    def test_decode_v2_qr_png_matches_txt(self):
        from qr_scan import decode_qr_image
        txt = (ROOT / "qr-v2-harvest.txt").read_text().strip()
        self.assertEqual(decode_qr_image(ROOT / "qr-v2-harvest.png"), txt)

    def test_decode_non_qr_returns_none(self):
        from qr_scan import decode_qr_image
        self.assertIsNone(decode_qr_image(HARVEST))

    def test_decode_cafe_qr_after_jpeg_recompression(self):
        # V2.5 regression: the Dec-8 cafe-man QR was reported
        # unscannable, but a freshly generated one (690x690, same as
        # Jimbaran's) decodes fine — including after JPEG
        # recompression at quality 40. Keep this pinned so a future
        # QR-format change cannot silently break cafe-man QRs again.
        from PIL import Image

        from qr_scan import decode_qr_image
        qr_png = ROOT / "test_fixtures" / "cafe-outfit-man-ai.qr.png"
        txt = (ROOT / "test_fixtures"
               / "cafe-outfit-man-ai.qr.txt").read_text().strip()
        self.assertEqual(decode_qr_image(qr_png), txt)
        recompressed = self.tmp / "cafe-qr-q40.jpg"
        Image.open(qr_png).convert("RGB").save(recompressed, quality=40)
        self.assertEqual(decode_qr_image(recompressed), txt)

    def test_upscale_not_built_when_as_is_decodes(self):
        # Bug 3 (2026-12-10): variants used to be built eagerly, so
        # every decode paid for an upscale before trying as-is.
        # When as-is decodes, no resize may run at all.
        from unittest.mock import patch

        from qr_scan import decode_qr_image
        with patch("cv2.resize") as mock_resize:
            self.assertEqual(decode_qr_image(ROOT / "qr-harvest.png"), V1_QR)
            mock_resize.assert_not_called()

    def test_large_qr_image_decodes_without_upscale(self):
        # Bug 3 (2026-12-10): a 4000x3000 photo was upscaled to
        # 8000x6000 (~576 MB) before the as-is attempt. A QR that
        # big reads fine at full size, so the upscale must be
        # skipped — and the decode must still succeed.
        import numpy as np
        from PIL import Image
        from unittest.mock import patch

        from qr_scan import decode_qr_image
        qr_png = ROOT / "test_fixtures" / "cafe-outfit-man-ai.qr.png"
        txt = (ROOT / "test_fixtures"
               / "cafe-outfit-man-ai.qr.txt").read_text().strip()
        qr = np.array(Image.open(qr_png).convert("RGB"))
        canvas = np.full((3000, 4000, 3), 255, dtype=np.uint8)
        y0 = (3000 - qr.shape[0]) // 2
        x0 = (4000 - qr.shape[1]) // 2
        canvas[y0:y0 + qr.shape[0], x0:x0 + qr.shape[1]] = qr
        big = self.tmp / "cafe-qr-4000x3000.png"
        Image.fromarray(canvas).save(big)
        with patch("cv2.resize") as mock_resize:
            self.assertEqual(decode_qr_image(big), txt)
            mock_resize.assert_not_called()

    def test_decode_cafe_qr_robustness_variants(self):
        # Bug 3: pin the retry behaviour — the same decode must
        # survive harsher damage than the q40 case above. Seeded so
        # the noise is the same on every run.
        import numpy as np
        from PIL import Image

        from qr_scan import decode_qr_image
        qr_png = ROOT / "test_fixtures" / "cafe-outfit-man-ai.qr.png"
        txt = (ROOT / "test_fixtures"
               / "cafe-outfit-man-ai.qr.txt").read_text().strip()
        # JPEG quality 20.
        q20 = self.tmp / "cafe-qr-q20.jpg"
        Image.open(qr_png).convert("RGB").save(q20, quality=20)
        self.assertEqual(decode_qr_image(q20), txt)
        # Salt-and-pepper noise, 8% of pixels (fails as-is, needs retry).
        rng = np.random.default_rng(42)
        noisy = np.array(Image.open(qr_png).convert("RGB"))
        mask = rng.random(noisy.shape[:2]) < 0.08
        noisy[mask] = (rng.integers(0, 2, size=int(mask.sum())) * 255)[:, None]
        noisy_path = self.tmp / "cafe-qr-noise.png"
        Image.fromarray(noisy).save(noisy_path)
        self.assertEqual(decode_qr_image(noisy_path), txt)
        # Rotated 15 degrees on an enlarged white canvas.
        import cv2

        img = cv2.imread(str(qr_png))
        h, w = img.shape[:2]
        size = int(max(h, w) * 1.5)
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), 15, 1.0)
        matrix[0, 2] += (size - w) / 2
        matrix[1, 2] += (size - h) / 2
        rotated = cv2.warpAffine(img, matrix, (size, size),
                                 borderValue=(255, 255, 255))
        rotated_path = self.tmp / "cafe-qr-rot15.png"
        cv2.imwrite(str(rotated_path), rotated)
        self.assertEqual(decode_qr_image(rotated_path), txt)

    def test_verify_image_qr_image_asli(self):
        r = run("verify_image.py", "--image", str(HARVEST),
                "--qr-image", str(ROOT / "qr-harvest.png"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REAL / MATCH", r.stdout)

    def test_verify_signed_qr_image_asli(self):
        r = run("verify_signed.py", "--image", str(HARVEST),
                "--qr-image", str(ROOT / "qr-v2-harvest.png"),
                "--public-key", str(ROOT / "demo-public.pem"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("REAL • REAL PHOTO", r.stdout)

    def test_verify_signed_qr_image_gambar_dipalsukan(self):
        from PIL import Image
        flipped = self.tmp / "flipped.jpg"
        Image.open(HARVEST).transpose(Image.FLIP_LEFT_RIGHT).save(flipped)
        r = run("verify_signed.py", "--image", str(flipped),
                "--qr-image", str(ROOT / "qr-v2-harvest.png"),
                "--public-key", str(ROOT / "demo-public.pem"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAKE", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
