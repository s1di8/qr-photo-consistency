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
    """Read QR content from a QR image file. None if there is no QR.

    V2.5: retry with preprocessing variants. A QR that was
    screenshotted, recompressed or photographed can defeat a single
    decode attempt even when a freshly generated QR reads fine, so
    each variant gets a try before giving up: the image as-is,
    upscaled 2x, grayscale + Otsu binarised, inverted, and inverted
    + binarised. Purely additive — the QR format is unchanged.

    Variants are built lazily (Bug 3, 2026-12-10): the old code built
    all five eagerly, so a 4000x3000 photo was upscaled to 8000x6000
    (~576 MB) before the as-is attempt even ran. A variant is now
    computed only if every earlier one failed, and the upscale is
    skipped for images that are already large — a QR that big reads
    fine at full size. First-success-wins and the variant order are
    unchanged.
    """
    import cv2

    image = cv2.imread(str(path))
    if image is None:
        return None
    detector = cv2.QRCodeDetector()
    for variant in _qr_variants(image):
        data, _points, _straight = detector.detectAndDecode(variant)
        if data:
            return data
    return None


# Only upscale small images: upscaling a photo that is already large
# (e.g. 4000x3000 -> 8000x6000) allocates ~576 MB for a variant that
# a QR that big does not need.
UPSCALE_MAX_DIM = 2000


def _qr_variants(image):
    """Preprocessing variants, lazily — one at a time, in try order.

    Yields: the image as-is, upscaled 2x (small images only),
    grayscale + Otsu binarised, inverted grayscale, inverted binary.
    """
    import cv2

    yield image
    height, width = image.shape[:2]
    if max(height, width) <= UPSCALE_MAX_DIM:
        yield cv2.resize(image, None, fx=2, fy=2,
                         interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _t, binary = cv2.threshold(gray, 0, 255,
                               cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield binary
    yield cv2.bitwise_not(gray)
    yield cv2.bitwise_not(binary)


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
