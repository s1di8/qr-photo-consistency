"""Check an uploaded image: does its QR match (real) or not (uncertain)?

Usage:
    python3 verify_image.py --image photo.jpg --qr "RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030"

    # Directly from the destination URL (image is downloaded first, then checked):
    python3 verify_image.py --url https://example.com/photo.jpg --qr "..."

    # Without --weather / --lighting / --road / --tod / --env, the photo
    # conditions are guessed automatically from the image (photo_analysis.py).
    # Manually typed values win over automatic guesses.

    # QR from a text file:
    python3 verify_image.py --image photo.jpg --qr-file photo.qr.txt

    # QR from a QR image (scanned, no need to type the QR content):
    python3 verify_image.py --image photo.jpg --qr-image photo.qr.png
    python3 verify_image.py --url https://example.com/photo.jpg \
        --qr-image https://example.com/photo.qr.png

    # Photo conditions (fill in as seen in the photo):
    python3 verify_image.py --image photo.jpg --qr "..." \
        --weather CLR --lighting BRIGHT --road false --tod DAY_AM --env OUTDOOR

Results:
    CONSISTENT     -> REAL / MATCH: all QR fields match the image
    DATA_ANOMALY   -> UNCERTAIN: a field is null / does not match, see details
    MALFORMED_FORMAT -> INVALID QR FORMAT: QR field count does not match the V1 format

If the image has no EXIF (e.g. a painting / downloaded image),
verify_image still checks the logical fields, but writes a warning
that the device & date cannot be verified from the file. For a real
photo from a phone, EXIF is used to cross-check device & time.

Exits with code 0 on CONSISTENT, 1 otherwise.
Dominant colors are taken automatically from the image (make_qr.dominant_hexes),
EXIF is read automatically from the same image (photo_path).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from image_hash import download_image
from make_qr import dominant_hexes
from photo_analysis import auto_context
from qr_scan import resolve_qr_image
from validator_qr import NULL, check_qr_photo, dominant_rgb_hex, read_exif_from_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify image + QR (V1)")
    parser.add_argument("--image", help="Path of the uploaded image")
    parser.add_argument("--url", help="Image URL (checked directly from the destination URL)")
    parser.add_argument("--qr", help="QR content, 8 fields separated by |")
    parser.add_argument("--qr-file", help="Text file containing the QR content")
    parser.add_argument("--qr-image", help="QR image file/URL — its content is scanned (qr_scan.py)")
    parser.add_argument("--weather", help="Weather code in the photo (auto if not given)")
    parser.add_argument("--lighting", help="BRIGHT | DIM | DARK (auto if not given)")
    parser.add_argument("--road", choices=["true", "false"], help="Road present or not (auto if not given)")
    parser.add_argument("--tod", help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM (auto from EXIF if not given)")
    parser.add_argument("--env", choices=["INDOOR", "OUTDOOR"], help="Environment (auto if not given)")
    args = parser.parse_args()

    if args.qr_file:
        qr_string = Path(args.qr_file).read_text().strip()
    elif args.qr_image:
        qr_string = resolve_qr_image(args.qr_image)
        if not qr_string:
            parser.error(f"QR could not be read from: {args.qr_image}")
    elif args.qr:
        qr_string = args.qr.strip()
    else:
        parser.error("Provide one of: --qr, --qr-file, or --qr-image")
    if bool(args.image) == bool(args.url):
        parser.error("Provide one of: --image or --url")

    if args.url:
        print(f"Downloading image from: {args.url}")
        image_path = download_image(args.url)
    else:
        image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Image not found: {image_path}")

    hexes = dominant_hexes(image_path)
    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    print("Image:", image_path)
    print("Dominant colors:", hexes, "->", photo_rgb)
    print("QR:", qr_string)

    ctx = auto_context(image_path, overrides={
        "weather": args.weather,
        "lighting": args.lighting,
        "road": {"true": True, "false": False}.get(args.road) if args.road else None,
        "time_of_day": args.tod,
        "environment": args.env,
    })
    analysis = ctx["analysis"]
    print("Auto analysis: lighting", analysis["lighting"],
          f"({analysis['lighting_confidence']}), weather", analysis["weather"],
          f"({analysis['weather_confidence']}), road", analysis["road"],
          ", env", analysis["environment"], ", tod", analysis["time_of_day"])
    weather = ctx["weather"] or "CLR"
    lighting = ctx["lighting"] or "BRIGHT"
    if ctx["weather"] is None:
        print("Warning: weather is uncertain, using CLR as fallback.")
    if ctx["time_of_day"] is None:
        print("Note: time cannot be guessed from the image — time check skipped.")

    # EXIF is only used for cross-checking when it is actually in the file.
    # An image without EXIF (e.g. a painting / downloaded image) does not
    # automatically fail — its device & date are simply unverified, and that
    # is written as a warning below, not as proof of forgery.
    exif = read_exif_from_path(image_path)
    has_exif = bool(exif and (exif.get("camera_model") or exif.get("captured_at")))
    if has_exif:
        print("EXIF found:", exif)
    else:
        print("Warning: this image has no EXIF, "
              "device & date cannot be verified from the file.")

    result = check_qr_photo(
        qr_raw=qr_string,
        photo_rgb=photo_rgb,
        photo_weather=weather,
        photo_lighting=lighting,
        photo_road=ctx["road"],
        photo_time_of_day=ctx["time_of_day"],
        photo_environment=ctx["environment"],
        photo_path=image_path if has_exif else None,
    )

    label = result["label"]
    if label == "CONSISTENT":
        verdict = "REAL / MATCH"
    elif label == "DATA_ANOMALY":
        verdict = "UNCERTAIN / MISMATCH"
    else:
        verdict = "INVALID QR FORMAT"

    print(f"Result: {verdict} ({label})")
    print("Details:", result["detail"])
    if result.get("exif_checked"):
        print("EXIF:", result["exif_checked"])

    failed = [k for k, v in result["detail"].items() if v == NULL]
    if failed:
        print("Mismatched fields:", ", ".join(failed))

    raise SystemExit(0 if result["consistent"] else 1)


if __name__ == "__main__":
    main()
