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
