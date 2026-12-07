"""Read QR content directly from a QR image (PNG/JPG), without typing the text.

This completes the "pic becomes QR, from the QR you can tell real/fake" flow:
`make_qr.py` / `sign_qr.py` create a QR from an image, then
`verify_image.py` / `verify_signed.py` read that QR's content with
`--qr-image` — so there is no more manual typing of long QR content.

Usage:
    python3 qr_scan.py --image qr-v2-harvest.png
    python3 qr_scan.py --url https://example.com/qr.png

Functions:
    decode_qr_image(path) -> str | None
    decode_qr_url(url)    -> str | None

Requires OpenCV (opencv-python-headless, see requirements.txt).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def decode_qr_image(path: str | Path) -> str | None:
    """Read QR content from a QR image file. None if there is no QR."""
    import cv2

    image = cv2.imread(str(path))
    if image is None:
        return None
    detector = cv2.QRCodeDetector()
    data, _points, _straight = detector.detectAndDecode(image)
    if data:
        return data
    # Try once more with the image upscaled (small / blurry QR)
    upscaled = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    data, _points, _straight = detector.detectAndDecode(upscaled)
    return data or None


def decode_qr_url(url: str) -> str | None:
    """Download a QR image from a URL, then read its content."""
    from image_hash import download_image

    path = download_image(url)
    return decode_qr_image(path)


def resolve_qr_image(value: str) -> str | None:
    """Accept a local path or a QR image URL, return the QR content."""
    if value.startswith(("http://", "https://")):
        return decode_qr_url(value)
    return decode_qr_image(value)


def main() -> None:
    parser = argparse.ArgumentParser(description="Read QR content from a QR image")
    parser.add_argument("--image", help="QR image file path")
    parser.add_argument("--url", help="QR image URL")
    args = parser.parse_args()
    if bool(args.image) == bool(args.url):
        parser.error("Provide one of: --image or --url")
    data = decode_qr_url(args.url) if args.url else decode_qr_image(args.image)
    if data:
        print(data)
    else:
        print("QR not found / could not be read.", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
