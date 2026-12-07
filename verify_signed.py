"""Verifikasi QR V2 yang ditandatangani untuk sebuah gambar.

Cara pakai:
    python3 verify_signed.py --image foto.jpg --qr-file qr-v2.txt --public-key public.pem
    python3 verify_signed.py --image foto.jpg --qr "V2|..." --public-key public.pem

    # Kondisi foto (isi sesuai yang terlihat di foto):
    python3 verify_signed.py --image foto.jpg --qr-file qr-v2.txt \
        --public-key public.pem --weather CLR --lighting BRIGHT \
        --road false --tod DAY_AM --env OUTDOOR

Yang dicek, berurutan:
    1. Format V2 benar atau tidak
    2. Hash gambar sama dengan hash di QR atau tidak
       (gambar diubah 1 piksel saja -> hash beda -> DIPALSUKAN)
    3. Tanda tangan Ed25519 valid dengan kunci publik atau tidak
       (QR / payload diubah -> tanda tangan tidak valid -> DIPALSUKAN)
    4. Kecocokan logis V1 dengan foto (validator V1)
       (tanda tangan valid tapi metadata tidak cocok -> MERAGUKAN)

Hasil:
    ASLI / TERVERIFIKASI  -> hash cocok, tanda tangan valid, logis konsisten
    DIPALSUKAN            -> hash beda atau tanda tangan tidak valid
    MERAGUKAN             -> tanda tangan valid, tapi logis tidak konsisten
    FORMAT QR SALAH       -> bukan format V2

Keluar dengan kode 0 hanya kalau ASLI / TERVERIFIKASI, 1 kalau tidak.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from make_qr import dominant_hexes
from validator_qr import check_qr_photo, dominant_rgb_hex, read_exif_from_path


def b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def parse_v2(qr_string: str):
    """Kembalikan (v1, image_hash, signature_b64) atau None kalau format salah."""
    parts = qr_string.strip().split("|")
    if len(parts) != 11 or parts[0] != "V2":
        return None
    v1 = "|".join(parts[1:9])
    return v1, parts[9], parts[10]


def main() -> None:
    parser = argparse.ArgumentParser(description="Verifikasi QR V2 yang ditandatangani")
    parser.add_argument("--image", required=True)
    parser.add_argument("--qr", help="Isi QR V2")
    parser.add_argument("--qr-file", help="File teks berisi isi QR V2")
    parser.add_argument("--public-key", default="public.pem")
    parser.add_argument("--weather", default="CLR")
    parser.add_argument("--lighting", default="BRIGHT")
    parser.add_argument("--road", default="false", choices=["true", "false"])
    parser.add_argument("--tod", default="DAY_AM")
    parser.add_argument("--env", default="OUTDOOR", choices=["INDOOR", "OUTDOOR"])
    args = parser.parse_args()

    if args.qr_file:
        qr_string = Path(args.qr_file).read_text().strip()
    elif args.qr:
        qr_string = args.qr.strip()
    else:
        parser.error("Isi salah satu: --qr atau --qr-file")

    image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Gambar tidak ditemukan: {image_path}")

    parsed = parse_v2(qr_string)
    if parsed is None:
        print("Hasil: FORMAT QR SALAH (bukan format V2)")
        raise SystemExit(1)
    v1, claimed_hash, signature_b64 = parsed
    print("Payload V1:", v1)
    print("Hash di QR:", claimed_hash)

    actual_hash = hashlib.sha256(image_path.read_bytes()).hexdigest()
    print("Hash gambar sekarang:", actual_hash)
    if actual_hash != claimed_hash:
        print("Hasil: DIPALSUKAN — gambar sudah diubah setelah ditandatangani "
              "(hash tidak cocok)")
        raise SystemExit(1)
    print("Hash cocok.")

    from cryptography.hazmat.primitives import serialization
    from cryptography.exceptions import InvalidSignature

    public_key = serialization.load_pem_public_key(Path(args.public_key).read_bytes())
    try:
        public_key.verify(
            b64url_decode(signature_b64),
            f"{v1}|{claimed_hash}".encode("utf-8"),
        )
    except (InvalidSignature, ValueError):
        print("Hasil: DIPALSUKAN — tanda tangan tidak valid "
              "(QR / payload sudah diubah)")
        raise SystemExit(1)
    print("Tanda tangan valid.")

    hexes = dominant_hexes(image_path)
    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    print("Warna dominan:", hexes, "->", photo_rgb)
    exif = read_exif_from_path(image_path)
    has_exif = bool(exif and (exif.get("camera_model") or exif.get("captured_at")))
    if not has_exif:
        print("Peringatan: gambar ini tidak punya EXIF, "
              "device & tanggal tidak bisa diverifikasi dari file.")

    result = check_qr_photo(
        qr_raw=v1,
        photo_rgb=photo_rgb,
        photo_weather=args.weather,
        photo_lighting=args.lighting,
        photo_road=(args.road == "true"),
        photo_time_of_day=args.tod,
        photo_environment=args.env,
        photo_path=image_path if has_exif else None,
    )
    print("Cek logis V1:", result["consistent"], result["label"])
    print("Detail:", result["detail"])
    if not result["consistent"]:
        failed = [k for k, v in result["detail"].items() if v == "null"]
        print("Field yang tidak cocok:", ", ".join(failed))
        print("Hasil: MERAGUKAN — tanda tangan valid, "
              "tapi metadata tidak cocok dengan foto")
        raise SystemExit(1)

    print("Hasil: ASLI / TERVERIFIKASI — hash cocok, tanda tangan valid, "
          "dan metadata cocok dengan foto")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
