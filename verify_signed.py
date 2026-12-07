"""Verify a signed V2 QR for an image.

Usage:
    # From a local file
    python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt --public-key public.pem

    # Directly from the destination URL (image is downloaded first, then checked)
    python3 verify_signed.py --url https://example.com/photo.jpg \
        --qr-file qr-v2.txt --public-key public.pem

    python3 verify_signed.py --image photo.jpg --qr "V2|..." --public-key public.pem

    # QR from a QR image (scanned, no need to type the QR content):
    python3 verify_signed.py --image photo.jpg --qr-image qr-v2.png \
        --public-key public.pem

    # Photo conditions (fill in as seen in the photo):
    python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt \
        --public-key public.pem --weather CLR --lighting BRIGHT \
        --road false --tod DAY_AM --env OUTDOOR

    # Without --weather / --lighting / --road / --tod / --env, the photo
    # conditions are guessed automatically from the image (photo_analysis.py).
    # Manually typed values win over automatic guesses.

Checked, in order:
    1. Whether the V2 format is correct
    2. Whether the Ed25519 signature is valid with the public key
       (changed QR / payload -> invalid signature -> FAKE)
    3. Image hash:
       - SHA-256 matches -> file unchanged (REAL, exact)
       - SHA-256 differs but pHash distance <= 8 -> same content, file only
         re-encoded / resized (REAL, re-encoded)
       - pHash distance > 8 -> image content changed (FAKE)
    4. V1 logic match with the photo (V1 validator)
       (signature valid but metadata does not match -> UNCERTAIN)

Results:
    REAL / VERIFIED  -> signature valid, content matches, logic consistent
    FAKE             -> content changed or signature invalid
    UNCERTAIN        -> signature valid, but logic inconsistent
    INVALID QR FORMAT -> not V2 format

Exits with code 0 only for REAL / VERIFIED, 1 otherwise.
"""
from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from image_hash import (
    PHASH_SAME_THRESHOLD,
    download_image,
    hamming_distance,
    phash_file,
    sha256_file,
)
from make_qr import dominant_hexes
from photo_analysis import auto_context
from qr_scan import resolve_qr_image
from validator_qr import check_qr_photo, dominant_rgb_hex, read_exif_from_path


def b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def parse_v2(qr_string: str):
    """Return (v1, sha256, phash_or_None, signature_b64) or None."""
    parts = qr_string.strip().split("|")
    if parts[0] != "V2":
        return None
    if len(parts) == 12:  # V2.1: V2 + 8 V1 fields + sha + phash + sig
        return "|".join(parts[1:9]), parts[9], parts[10], parts[11]
    if len(parts) == 11:  # old V2: without phash
        return "|".join(parts[1:9]), parts[9], None, parts[10]
    return None


def resolve_image(args) -> Path:
    if args.url:
        print(f"Downloading image from: {args.url}")
        return download_image(args.url)
    return Path(args.image)


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify a signed V2 QR")
    parser.add_argument("--image", help="Local image path")
    parser.add_argument("--url", help="Image URL (checked directly from the destination URL)")
    parser.add_argument("--qr", help="V2 QR content")
    parser.add_argument("--qr-file", help="Text file containing the V2 QR content")
    parser.add_argument("--qr-image", help="V2 QR image file/URL — its content is scanned (qr_scan.py)")
    parser.add_argument("--public-key", default="public.pem")
    parser.add_argument("--weather", help="Weather code (auto if not given)")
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

    image_path = resolve_image(args)
    if not image_path.exists():
        parser.error(f"Image not found: {image_path}")

    parsed = parse_v2(qr_string)
    if parsed is None:
        print("Result: INVALID QR FORMAT (not V2 format)")
        raise SystemExit(1)
    v1, claimed_hash, claimed_phash, signature_b64 = parsed
    print("V1 payload:", v1)
    print("SHA-256 in QR:", claimed_hash)
    if claimed_phash:
        print("pHash in QR:", claimed_phash)

    from cryptography.hazmat.primitives import serialization
    from cryptography.exceptions import InvalidSignature

    public_key = serialization.load_pem_public_key(Path(args.public_key).read_bytes())
    if claimed_phash:
        signed_message = f"{v1}|{claimed_hash}|{claimed_phash}".encode("utf-8")
    else:
        signed_message = f"{v1}|{claimed_hash}".encode("utf-8")
    try:
        public_key.verify(b64url_decode(signature_b64), signed_message)
    except (InvalidSignature, ValueError):
        print("Result: FAKE — invalid signature "
              "(QR / payload was changed)")
        raise SystemExit(1)
    print("Signature valid.")

    actual_hash = sha256_file(image_path)
    print("SHA-256 of the image now:", actual_hash)
    re_encoded = False
    if actual_hash == claimed_hash:
        print("SHA-256 matches: the file has not changed at all.")
    elif claimed_phash:
        actual_phash = phash_file(image_path)
        distance = hamming_distance(claimed_phash, actual_phash)
        print(f"SHA-256 differs, pHash of the image now: {actual_phash} "
              f"(Hamming distance: {distance}, limit: {PHASH_SAME_THRESHOLD})")
        if distance <= PHASH_SAME_THRESHOLD:
            print("Image content is the same — the file was only re-encoded / resized.")
            re_encoded = True
        else:
            print("Result: FAKE — image content changed "
                  "after signing")
            raise SystemExit(1)
    else:
        print("Result: FAKE — image was changed after signing "
              "(SHA-256 mismatch)")
        raise SystemExit(1)

    hexes = dominant_hexes(image_path)
    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    print("Dominant colors:", hexes, "->", photo_rgb)
    exif = read_exif_from_path(image_path)
    has_exif = bool(exif and (exif.get("camera_model") or exif.get("captured_at")))
    if not has_exif:
        print("Warning: this image has no EXIF, "
              "device & date cannot be verified from the file.")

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

    result = check_qr_photo(
        qr_raw=v1,
        photo_rgb=photo_rgb,
        photo_weather=weather,
        photo_lighting=lighting,
        photo_road=ctx["road"],
        photo_time_of_day=ctx["time_of_day"],
        photo_environment=ctx["environment"],
        photo_path=image_path if has_exif else None,
    )
    print("V1 logic check:", result["consistent"], result["label"])
    print("Details:", result["detail"])
    if not result["consistent"]:
        failed = [k for k, v in result["detail"].items() if v == "null"]
        print("Mismatched fields:", ", ".join(failed))
        # A re-encoded / resized file can shift the dominant colors
        # slightly (e.g. the 3rd slot changes from R to G),
        # even though pHash already proved the content is the same. If
        # ONLY colors fail, that is a warning — not proof of forgery.
        # If other fields (weather, device, date, time) fail,
        # it stays UNCERTAIN.
        if re_encoded and failed and all(f.startswith("hex_") for f in failed):
            print("Warning: dominant colors shifted due to re-encoding/resizing, "
                  "but pHash proves the image content is the same.")
        else:
            print("Result: UNCERTAIN — signature valid, "
                  "but metadata does not match the photo")
            raise SystemExit(1)

    note = " (file re-encoded, same content)" if re_encoded else ""
    print(f"Result: REAL / VERIFIED{note} — signature valid, "
          "content matches, and metadata matches the photo")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
