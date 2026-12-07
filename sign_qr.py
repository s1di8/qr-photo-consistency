"""Create a signed V2 QR (Ed25519) for an image.

V2 format (V2.1, since the hash fix):
    V2|<V1 payload>|<image sha256>|<image phash>|<base64url signature>

    V1 payload = <device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
    signed message = "<V1 payload>|<sha256>|<phash>"

Two hashes are used together:
- SHA-256: exact file bytes. Match = file unchanged.
- pHash (64-bit, see image_hash.py): image content. Resistant to re-encoding
  (JPEG quality 70) and 50% resize (distance 0 on the test image), but
  flip / crop / large edits give distances of 18-34. Verification treats
  content as the same when the pHash Hamming distance is <= 8.

Why sign it? A V1 QR is plain text — anyone can make a QR that matches
an AI-edited photo. In V2, changing the image content changes its hash,
and the signature no longer matches. Without the private key, a forged
QR cannot pass verification.

Usage:
    # Create keys (once only, keep the private key safe!)
    python3 sign_qr.py --gen-keys

    # Sign the rice harvest image (weather, road, device, date are
    # guessed automatically from the image / EXIF; manual values win)
    python3 sign_qr.py --image ~/workspace/user/files/1000907693_0_9tih.jpg \
        --private-key private.pem --output qr-v2-harvest.png --qr-file qr-v2-harvest.txt

Install:
    pip install cryptography qrcode pillow

IMPORTANT: never commit / upload `private.pem` to the repo.
The public key (`public.pem`) may be shared — that is what
`verify_signed.py` uses to check the signature.
"""
from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from image_hash import phash_file, sha256_file
from make_qr import dominant_hexes
from photo_analysis import auto_context
from validator_qr import build_qr


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def load_or_gen_private_key(path: Path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    if path.exists():
        return serialization.load_pem_private_key(path.read_bytes(), password=None)
    key = Ed25519PrivateKey.generate()
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    public_path = path.with_name("public.pem")
    public_path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    print(f"New key created: {path} (PRIVATE — do not share) and {public_path}")
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a signed V2 QR")
    parser.add_argument("--gen-keys", action="store_true",
                        help="Create private.pem + public.pem, then exit")
    parser.add_argument("--image", help="Image path (JPG/PNG)")
    parser.add_argument("--device", help="Device code (auto from EXIF if not given)")
    parser.add_argument("--date", help="DDMMYYYY (auto from EXIF if not given)")
    parser.add_argument("--time", help="HHMM (auto from EXIF if not given)")
    parser.add_argument("--weather", help="Weather code (auto from photo analysis if not given)")
    parser.add_argument("--road", choices=["true", "false"], help="Road present or not (auto if not given)")
    parser.add_argument("--private-key", default="private.pem")
    parser.add_argument("--output", default="qr-v2.png", help="Path of the QR PNG to create")
    parser.add_argument("--qr-file", default="qr-v2.txt", help="Path of the QR content text file")
    args = parser.parse_args()

    if args.gen_keys:
        load_or_gen_private_key(Path(args.private_key))
        return
    if not args.image:
        parser.error("--image is required (or use --gen-keys first)")

    image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Image not found: {image_path}")

    key = load_or_gen_private_key(Path(args.private_key))

    ctx = auto_context(image_path, overrides={
        "device_code": args.device,
        "weather": args.weather,
        "road": {"true": True, "false": False}.get(args.road) if args.road else None,
    })
    analysis = ctx["analysis"]
    print("Auto analysis: lighting", analysis["lighting"],
          ", weather", analysis["weather"], ", road", analysis["road"],
          ", device", analysis["device_code"])
    device = ctx["device_code"] or "RMX750"
    weather = ctx["weather"] or "CLR"
    road_flag = ctx["road"]

    from datetime import datetime

    date_str, time_str = args.date, args.time
    captured = (analysis.get("exif") or {}).get("captured_at")
    if (not date_str or not time_str) and captured:
        try:
            dt = datetime.strptime(str(captured).strip(), "%Y:%m:%d %H:%M:%S")
            date_str = date_str or dt.strftime("%d%m%Y")
            time_str = time_str or dt.strftime("%H%M")
        except ValueError:
            pass
    now = datetime.now()
    date_str = date_str or now.strftime("%d%m%Y")
    time_str = time_str or now.strftime("%H%M")

    hexes = dominant_hexes(image_path)
    print("Dominant colors:", hexes)
    road = "R1" if road_flag else "R0"
    v1 = build_qr(device, hexes, road, weather, date_str, time_str)
    print("V1 payload:", v1)

    image_hash = sha256_file(image_path)
    print("SHA-256 of the image:", image_hash)
    perceptual_hash = phash_file(image_path)
    print("pHash of the image:", perceptual_hash)

    message = f"{v1}|{image_hash}|{perceptual_hash}".encode("utf-8")
    signature = b64url_encode(key.sign(message))
    v2 = f"V2|{v1}|{image_hash}|{perceptual_hash}|{signature}"
    print("V2 QR:", v2)

    Path(args.qr_file).write_text(v2)
    print(f"QR content saved to: {args.qr_file}")

    try:
        import qrcode
    except ImportError:
        raise SystemExit("Install first: pip install qrcode pillow")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(v2)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(args.output)
    print(f"QR saved to: {args.output}")


if __name__ == "__main__":
    main()
