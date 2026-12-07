"""Test scan QR dari gambar QR (qr_scan.py + --qr-image di verify).

Jalankan:  python3 test_qr_scan.py
"""
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
HARVEST = Path.home() / "workspace/user/files/1000907693_0_9tih.jpg"
V1_QR = "RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030"


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT,
                          capture_output=True, text=True)


class TestQrScan(unittest.TestCase):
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

    def test_verify_image_qr_image_asli(self):
        r = run("verify_image.py", "--image", str(HARVEST),
                "--qr-image", str(ROOT / "qr-harvest.png"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ASLI / COCOK", r.stdout)

    def test_verify_signed_qr_image_asli(self):
        r = run("verify_signed.py", "--image", str(HARVEST),
                "--qr-image", str(ROOT / "qr-v2-harvest.png"),
                "--public-key", str(ROOT / "demo-public.pem"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("ASLI / TERVERIFIKASI", r.stdout)

    def test_verify_signed_qr_image_gambar_dipalsukan(self):
        from PIL import Image
        flipped = ROOT / "__test_flipped.jpg"
        Image.open(HARVEST).transpose(Image.FLIP_LEFT_RIGHT).save(flipped)
        try:
            r = run("verify_signed.py", "--image", str(flipped),
                    "--qr-image", str(ROOT / "qr-v2-harvest.png"),
                    "--public-key", str(ROOT / "demo-public.pem"))
            self.assertEqual(r.returncode, 1)
            self.assertIn("DIPALSUKAN", r.stdout)
        finally:
            flipped.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
