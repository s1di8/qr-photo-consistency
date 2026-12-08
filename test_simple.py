"""Test the easiest flow: buat.py + cek.py.

Run:  python3 test_simple.py
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parent
HARVEST = Path.home() / "workspace/user/files/1000907693_0_9tih.jpg"


def run(*args, cwd=None):
    script, rest = args[0], args[1:]
    return subprocess.run([sys.executable, str(ROOT / script), *rest],
                          cwd=cwd or ROOT, capture_output=True, text=True)


class TestSimple(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.img = self.tmp / "panen.jpg"
        self.img.write_bytes(HARVEST.read_bytes())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_buat_lalu_cek_asli(self):
        r = run("buat.py", str(self.img), cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertTrue((self.tmp / "panen.qr.png").exists())
        self.assertTrue((self.tmp / "panen.qr.txt").exists())
        self.assertIn("Recheck: REAL", r.stdout)
        r = run("cek.py", str(self.img), str(self.tmp / "panen.qr.png"), cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0)
        self.assertIn("REAL • REAL PHOTO", r.stdout)

    def test_cek_gambar_dipalsukan(self):
        run("buat.py", str(self.img), cwd=str(self.tmp))
        from PIL import Image
        flipped = self.tmp / "panen-palsu.jpg"
        Image.open(self.img).transpose(Image.FLIP_LEFT_RIGHT).save(flipped)
        r = run("cek.py", str(flipped), str(self.tmp / "panen.qr.png"), cwd=str(self.tmp))
        self.assertEqual(r.returncode, 1)
        self.assertTrue(r.stdout.startswith("FAKE"), r.stdout)

    def test_cek_qr_teks_mentah_dan_txt(self):
        run("buat.py", str(self.img), cwd=str(self.tmp))
        qr_text = (self.tmp / "panen.qr.txt").read_text().strip()
        r = run("cek.py", str(self.img), qr_text, cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("REAL • REAL PHOTO", r.stdout)
        r = run("cek.py", str(self.img), str(self.tmp / "panen.qr.txt"), cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_buat_v1_lalu_cek(self):
        r = run("buat.py", str(self.img), "--v1", cwd=str(self.tmp))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("Recheck: REAL", r.stdout)

    def test_cek_qr_tidak_bisa_dibaca(self):
        r = run("cek.py", str(self.img), str(self.img), cwd=str(self.tmp))
        self.assertEqual(r.returncode, 1)
        self.assertIn("FAKE", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
