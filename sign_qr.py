"""Create a signed V2 QR (Ed25519) for an image.

V2 format (V2.3, current):
    V2|<V1 payload>|<image sha256>|<image phash>|<AI label>|<AI conf>|<AI method>|<base64url signature>

    V1 payload = <device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
    signed message = "<V1 payload>|<sha256>|<phash>|<AI label>|<AI conf>|<AI method>"

The AI fields record what the DETECTOR said about the image at signing
time (ai_detect.py) — never a claim typed by the signer. Label is
AI (AI-generated), RL (real photo), or UN (uncertain); confidence is
0.00-1.00; method is "vit" (the ML model) or "heur" (no model
available, signals only). Older V2.1 codes without the AI fields are
still accepted by verify_signed.py. Use --no-ai to sign a V2.1 code.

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

The build_signed_qr() function below is importable (used by the web
demo and tests); main() is only the CLI wrapper around it.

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
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from equipment import UNKNOWN_DEVICE, device_code_from_exif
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


def save_qr_png(qr_string: str, output) -> None:
    """Render a QR string to a PNG file."""
    import qrcode

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(qr_string)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(output)


def build_signed_qr(image_path, key, overrides: dict | None = None,
                    no_ai: bool = False, registry=None) -> dict:
    """Build the signed V2/V2.3 QR string for an image (no files written).

    `overrides`: device / date / time / weather / road (None = auto).
    `registry`: optional registry dict or keys.json path — used ONLY
    to look up which key_id signed (recorded in the returned dict,
    never in the QR string; the V2.3 format is unchanged).
    Returns the QR string plus the parts that went into it.
    """
    image_path = Path(image_path)
    overrides = overrides or {}
    ctx = auto_context(image_path, overrides={
        "device_code": overrides.get("device"),
        "weather": overrides.get("weather"),
        "road": overrides.get("road"),
    })
    analysis = ctx["analysis"]
    # Device: registry code first; an unknown EXIF model is recorded
    # from the EXIF itself; no EXIF at all is honestly UNKNOWN. The
    # QR must never claim a phone the photo did not come from — an
    # earlier hardcoded "RMX750" default made every unknown device
    # look like the author's own phone and broke verification.
    exif_model = (analysis.get("exif") or {}).get("camera_model")
    device = ctx["device_code"] or device_code_from_exif(exif_model) or UNKNOWN_DEVICE
    weather = ctx["weather"] or "CLR"
    road_flag = ctx["road"]

    date_str, time_str = overrides.get("date"), overrides.get("time")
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
    road = "R1" if road_flag else "R0"
    v1 = build_qr(device, hexes, road, weather, date_str, time_str)

    image_hash = sha256_file(image_path)
    perceptual_hash = phash_file(image_path)

    # V2.3: record what the DETECTOR says, not what the signer claims.
    ai_result, ai_field = None, None
    if not no_ai:
        from ai_detect import detect, format_ai_field

        ai_result = detect(image_path)
        ai_field = format_ai_field(ai_result)
    if ai_field is not None:
        message = f"{v1}|{image_hash}|{perceptual_hash}|{ai_field}".encode("utf-8")
        v2 = (f"V2|{v1}|{image_hash}|{perceptual_hash}|{ai_field}|"
              f"{b64url_encode(key.sign(message))}")
    else:
        message = f"{v1}|{image_hash}|{perceptual_hash}".encode("utf-8")
        v2 = (f"V2|{v1}|{image_hash}|{perceptual_hash}|"
              f"{b64url_encode(key.sign(message))}")

    # Key identity is metadata only — the QR string above is untouched.
    # (The V2.3 format carries no key id; see SIGNED_V2.md for the
    # proposal to add one. Until then, who signed is known from the
    # signer's own records, not from the QR.)
    key_id, key_fingerprint = None, None
    if registry is not None:
        from key_registry import (
            get_key,
            key_fingerprint as fingerprint_of,
            load_registry,
        )

        key_fingerprint = fingerprint_of(key.public_key())
        loaded = registry if isinstance(registry, dict) else load_registry(registry)
        entry = get_key(loaded, fingerprint=key_fingerprint)
        key_id = entry.get("key_id") if entry else None
    # Country of origin from GPS EXIF (location.py) — display
    # metadata only, deliberately NOT in the QR string: the GPS is
    # in the photo itself (covered by the hashes), so verify can
    # recompute it from the presented file. No GPS -> None, never
    # a guess and never a signer-typed claim.
    from location import photo_country

    country = photo_country(image_path)
    return {
        "qr": v2,
        "country": country,
        "key_id": key_id,
        "key_fingerprint": key_fingerprint,
        "v1": v1,
        "sha256": image_hash,
        "phash": perceptual_hash,
        "ai": ai_result,
        "ai_field": ai_field,
        "device": device,
        "weather": weather,
        "hexes": hexes,
        "analysis": analysis,
        "date": date_str,
        "time": time_str,
    }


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
    parser.add_argument("--registry", default=None,
                        help="Registry JSON (keys.json) — only records which key_id signed, in the printed output; the QR string is unchanged")
    parser.add_argument("--no-ai", action="store_true",
                        help="Sign a V2.1 code without AI-detection fields")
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
    info = build_signed_qr(image_path, key, overrides={
        "device": args.device,
        "date": args.date,
        "time": args.time,
        "weather": args.weather,
        "road": {"true": True, "false": False}.get(args.road) if args.road else None,
    }, no_ai=args.no_ai, registry=args.registry)
    analysis = info["analysis"]
    if info["key_fingerprint"]:
        print(f"Signed with key: {info['key_id'] or '(not in registry)'} "
              f"(fingerprint {info['key_fingerprint'][:16]}...)")
    print("Auto analysis: lighting", analysis["lighting"],
          ", weather", analysis["weather"], ", road", analysis["road"],
          ", device", analysis["device_code"])
    print("Dominant colors:", info["hexes"])
    if info.get("country"):
        print(f"Photo country (GPS): {info['country']['code']} "
              f"({info['country']['name']})")
    print("V1 payload:", info["v1"])
    print("SHA-256 of the image:", info["sha256"])
    print("pHash of the image:", info["phash"])
    if info["ai"] is not None:
        from ai_detect import describe

        print("AI detection:", describe(info["ai"]))
        if info["ai"]["method"] == "heur":
            print("Warning: ML detector unavailable — AI label recorded "
                  "as UNCERTAIN (heuristic signals only, never a verdict).")
    v2 = info["qr"]
    print("V2 QR:", v2)

    Path(args.qr_file).write_text(v2)
    print(f"QR content saved to: {args.qr_file}")

    try:
        save_qr_png(v2, args.output)
    except ImportError:
        raise SystemExit("Install first: pip install qrcode pillow")
    print(f"QR saved to: {args.output}")


if __name__ == "__main__":
    main()
