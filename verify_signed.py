"""Verifikasi QR V2 yang ditandatangani untuk sebuah gambar.

Cara pakai:
    # Dari file lokal
    python3 verify_signed.py --image foto.jpg --qr-file qr-v2.txt --public-key public.pem

    # Langsung dari URL tujuan (gambar di-download dulu, lalu dicek)
    python3 verify_signed.py --url https://contoh.com/foto.jpg \
        --qr-file qr-v2.txt --public-key public.pem

    python3 verify_signed.py --image foto.jpg --qr "V2|..." --public-key public.pem

    # QR dari gambar QR (di-scan, tidak perlu mengetik isi QR):
    python3 verify_signed.py --image foto.jpg --qr-image qr-v2.png \
        --public-key public.pem

    # Kondisi foto (isi sesuai yang terlihat di foto):
    python3 verify_signed.py --image foto.jpg --qr-file qr-v2.txt \
        --public-key public.pem --weather CLR --lighting BRIGHT \
        --road false --tod DAY_AM --env OUTDOOR

    # Tanpa --weather / --lighting / --road / --tod / --env, kondisi
    # foto ditebak otomatis dari gambar (photo_analysis.py).
    # Nilai yang diketik manual menang atas tebakan otomatis.

Yang dicek, berurutan:
    1. Format V2 benar atau tidak
    2. Tanda tangan Ed25519 valid dengan kunci publik atau tidak
       (QR / payload diubah -> tanda tangan tidak valid -> DIPALSUKAN)
    3. Hash gambar:
       - SHA-256 sama -> file tidak berubah sama sekali (ASLI, exact)
       - SHA-256 beda tapi jarak pHash <= 8 -> isi sama, file hanya
         di-encode ulang / di-resize (ASLI, re-encoded)
       - Jarak pHash > 8 -> isi gambar berubah (DIPALSUKAN)
    4. Kecocokan logis V1 dengan foto (validator V1)
       (tanda tangan valid tapi metadata tidak cocok -> MERAGUKAN)

Hasil:
    ASLI / TERVERIFIKASI  -> tanda tangan valid, isi cocok, logis konsisten
    DIPALSUKAN            -> isi berubah atau tanda tangan tidak valid
    MERAGUKAN             -> tanda tangan valid, tapi logis tidak konsisten
    FORMAT QR SALAH       -> bukan format V2

Keluar dengan kode 0 hanya kalau ASLI / TERVERIFIKASI, 1 kalau tidak.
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
    """Kembalikan (v1, sha256, phash_atau_None, signature_b64) atau None."""
    parts = qr_string.strip().split("|")
    if parts[0] != "V2":
        return None
    if len(parts) == 12:  # V2.1: V2 + 8 field V1 + sha + phash + sig
        return "|".join(parts[1:9]), parts[9], parts[10], parts[11]
    if len(parts) == 11:  # V2 lama: tanpa phash
        return "|".join(parts[1:9]), parts[9], None, parts[10]
    return None


def resolve_image(args) -> Path:
    if args.url:
        print(f"Download gambar dari: {args.url}")
        return download_image(args.url)
    return Path(args.image)


def main() -> None:
    parser = argparse.ArgumentParser(description="Verifikasi QR V2 yang ditandatangani")
    parser.add_argument("--image", help="Path gambar lokal")
    parser.add_argument("--url", help="URL gambar (langsung dicek dari URL tujuan)")
    parser.add_argument("--qr", help="Isi QR V2")
    parser.add_argument("--qr-file", help="File teks berisi isi QR V2")
    parser.add_argument("--qr-image", help="File/URL gambar QR V2 — isinya di-scan (qr_scan.py)")
    parser.add_argument("--public-key", default="public.pem")
    parser.add_argument("--weather", help="Kode cuaca (otomatis kalau tidak diisi)")
    parser.add_argument("--lighting", help="BRIGHT | DIM | DARK (otomatis kalau tidak diisi)")
    parser.add_argument("--road", choices=["true", "false"], help="Ada jalan atau tidak (otomatis kalau tidak diisi)")
    parser.add_argument("--tod", help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--env", choices=["INDOOR", "OUTDOOR"], help="Lingkungan (otomatis kalau tidak diisi)")
    args = parser.parse_args()

    if args.qr_file:
        qr_string = Path(args.qr_file).read_text().strip()
    elif args.qr_image:
        qr_string = resolve_qr_image(args.qr_image)
        if not qr_string:
            parser.error(f"QR tidak bisa dibaca dari: {args.qr_image}")
    elif args.qr:
        qr_string = args.qr.strip()
    else:
        parser.error("Isi salah satu: --qr, --qr-file, atau --qr-image")
    if bool(args.image) == bool(args.url):
        parser.error("Isi salah satu: --image atau --url")

    image_path = resolve_image(args)
    if not image_path.exists():
        parser.error(f"Gambar tidak ditemukan: {image_path}")

    parsed = parse_v2(qr_string)
    if parsed is None:
        print("Hasil: FORMAT QR SALAH (bukan format V2)")
        raise SystemExit(1)
    v1, claimed_hash, claimed_phash, signature_b64 = parsed
    print("Payload V1:", v1)
    print("SHA-256 di QR:", claimed_hash)
    if claimed_phash:
        print("pHash di QR:", claimed_phash)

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
        print("Hasil: DIPALSUKAN — tanda tangan tidak valid "
              "(QR / payload sudah diubah)")
        raise SystemExit(1)
    print("Tanda tangan valid.")

    actual_hash = sha256_file(image_path)
    print("SHA-256 gambar sekarang:", actual_hash)
    re_encoded = False
    if actual_hash == claimed_hash:
        print("SHA-256 cocok: file tidak berubah sama sekali.")
    elif claimed_phash:
        actual_phash = phash_file(image_path)
        distance = hamming_distance(claimed_phash, actual_phash)
        print(f"SHA-256 beda, pHash gambar sekarang: {actual_phash} "
              f"(jarak Hamming: {distance}, batas: {PHASH_SAME_THRESHOLD})")
        if distance <= PHASH_SAME_THRESHOLD:
            print("Isi gambar sama — file hanya di-encode ulang / di-resize.")
            re_encoded = True
        else:
            print("Hasil: DIPALSUKAN — isi gambar sudah berubah "
                  "setelah ditandatangani")
            raise SystemExit(1)
    else:
        print("Hasil: DIPALSUKAN — gambar sudah diubah setelah ditandatangani "
              "(SHA-256 tidak cocok)")
        raise SystemExit(1)

    hexes = dominant_hexes(image_path)
    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    print("Warna dominan:", hexes, "->", photo_rgb)
    exif = read_exif_from_path(image_path)
    has_exif = bool(exif and (exif.get("camera_model") or exif.get("captured_at")))
    if not has_exif:
        print("Peringatan: gambar ini tidak punya EXIF, "
              "device & tanggal tidak bisa diverifikasi dari file.")

    ctx = auto_context(image_path, overrides={
        "weather": args.weather,
        "lighting": args.lighting,
        "road": {"true": True, "false": False}.get(args.road) if args.road else None,
        "time_of_day": args.tod,
        "environment": args.env,
    })
    analysis = ctx["analysis"]
    print("Analisis otomatis: lighting", analysis["lighting"],
          f"({analysis['lighting_confidence']}), weather", analysis["weather"],
          f"({analysis['weather_confidence']}), road", analysis["road"],
          ", env", analysis["environment"], ", tod", analysis["time_of_day"])
    weather = ctx["weather"] or "CLR"
    lighting = ctx["lighting"] or "BRIGHT"
    if ctx["weather"] is None:
        print("Peringatan: cuaca tidak yakin, pakai CLR sebagai fallback.")
    if ctx["time_of_day"] is None:
        print("Catatan: jam tidak bisa ditebak dari gambar — cek jam dilewati.")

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
    print("Cek logis V1:", result["consistent"], result["label"])
    print("Detail:", result["detail"])
    if not result["consistent"]:
        failed = [k for k, v in result["detail"].items() if v == "null"]
        print("Field yang tidak cocok:", ", ".join(failed))
        # File yang di-encode ulang / di-resize bisa menggeser warna
        # dominan sedikit (mis. slot ke-3 berubah dari R jadi G),
        # padahal pHash sudah membuktikan isinya sama. Kalau yang
        # gagal HANYA warna, itu peringatan — bukan bukti palsu.
        # Kalau field lain (cuaca, device, tanggal, jam) yang gagal,
        # tetap MERAGUKAN.
        if re_encoded and failed and all(f.startswith("hex_") for f in failed):
            print("Peringatan: warna dominan bergeser karena re-encode/resize, "
                  "tapi pHash membuktikan isi gambar sama.")
        else:
            print("Hasil: MERAGUKAN — tanda tangan valid, "
                  "tapi metadata tidak cocok dengan foto")
            raise SystemExit(1)

    note = " (file di-encode ulang, isi sama)" if re_encoded else ""
    print(f"Hasil: ASLI / TERVERIFIKASI{note} — tanda tangan valid, "
          "isi cocok, dan metadata cocok dengan foto")
    raise SystemExit(0)


if __name__ == "__main__":
    main()
