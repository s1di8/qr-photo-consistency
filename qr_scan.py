"""Baca isi QR langsung dari gambar QR (PNG/JPG), tanpa mengetik teksnya.

Ini melengkapi alur "pic jadi QR, dari QR ketahuan asli/palsu":
`make_qr.py` / `sign_qr.py` bikin QR dari gambar, lalu
`verify_image.py` / `verify_signed.py` membaca isi QR itu dengan
`--qr-image` — jadi tidak ada lagi ketik manual isi QR yang panjang.

Cara pakai:
    python3 qr_scan.py --image qr-v2-harvest.png
    python3 qr_scan.py --url https://contoh.com/qr.png

Fungsi:
    decode_qr_image(path) -> str | None
    decode_qr_url(url)    -> str | None

Butuh OpenCV (opencv-python-headless, lihat requirements.txt).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def decode_qr_image(path: str | Path) -> str | None:
    """Baca isi QR dari file gambar QR. None kalau tidak ada QR."""
    import cv2

    image = cv2.imread(str(path))
    if image is None:
        return None
    detector = cv2.QRCodeDetector()
    data, _points, _straight = detector.detectAndDecode(image)
    if data:
        return data
    # Coba sekali lagi dengan gambar yang diperbesar (QR kecil / blur)
    upscaled = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    data, _points, _straight = detector.detectAndDecode(upscaled)
    return data or None


def decode_qr_url(url: str) -> str | None:
    """Download gambar QR dari URL lalu baca isinya."""
    from image_hash import download_image

    path = download_image(url)
    return decode_qr_image(path)


def resolve_qr_image(value: str) -> str | None:
    """Terima path lokal atau URL gambar QR, kembalikan isi QR-nya."""
    if value.startswith(("http://", "https://")):
        return decode_qr_url(value)
    return decode_qr_image(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Baca isi QR dari gambar QR")
    parser.add_argument("--image", help="Path file gambar QR")
    parser.add_argument("--url", help="URL gambar QR")
    args = parser.parse_args()
    if bool(args.image) == bool(args.url):
        parser.error("Isi salah satu: --image atau --url")
    data = decode_qr_url(args.url) if args.url else decode_qr_image(args.image)
    if data:
        print(data)
    else:
        print("QR tidak ditemukan / tidak bisa dibaca.", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
