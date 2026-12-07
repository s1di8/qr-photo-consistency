"""Buat QR dari gambar — satu perintah, tanpa flag wajib.

Cara pakai:
    python3 buat.py foto.jpg
    python3 buat.py foto.jpg --v1        # QR biasa (tanpa tanda tangan)

Hasil: foto.qr.png + foto.qr.txt di sebelah gambarnya.
Bawaan: QR V2 yang ditandatangani. Kunci (private.pem / public.pem)
dibuat otomatis di folder ini kalau belum ada — private.pem JANGAN
dibagikan atau di-upload ke repo (sudah ada di .gitignore).

Setelah QR dibuat, langsung dicek ulang sendiri pakai cek.py.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat QR dari gambar")
    parser.add_argument("gambar", help="File gambar (JPG/PNG)")
    parser.add_argument("--v1", action="store_true",
                        help="QR biasa tanpa tanda tangan (bawaan: V2 ditandatangani)")
    args = parser.parse_args()

    image = Path(args.gambar)
    if not image.exists():
        print(f"Gambar tidak ditemukan: {image}")
        raise SystemExit(1)

    out_png = image.with_suffix("").with_suffix(".qr.png")
    out_txt = image.with_suffix("").with_suffix(".qr.txt")
    if args.v1:
        result = run(str(ROOT / "make_qr.py"), "--image", str(image),
                     "--output", str(out_png))
    else:
        result = run(str(ROOT / "sign_qr.py"), "--image", str(image),
                     "--private-key", str(Path.cwd() / "private.pem"),
                     "--output", str(out_png), "--qr-file", str(out_txt))
        if result.returncode != 0:
            print(result.stdout, end="")
            print(result.stderr, end="", file=sys.stderr)
            raise SystemExit(result.returncode)
    if result.returncode != 0:
        print(result.stdout, end="")
        print(result.stderr, end="", file=sys.stderr)
        raise SystemExit(result.returncode)

    print(f"QR dibuat: {out_png}")
    if not args.v1:
        print(f"Isi QR: {out_txt}")

    check = run(str(ROOT / "cek.py"), str(image), str(out_png))
    print(f"Cek ulang: {check.stdout.strip()}")
    raise SystemExit(check.returncode)


if __name__ == "__main__":
    main()
