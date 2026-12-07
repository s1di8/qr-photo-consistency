"""Buat QR V2 yang ditandatangani (Ed25519) untuk sebuah gambar.

Format V2 (V2.1, sejak perbaikan hash):
    V2|<payload V1>|<sha256 gambar>|<phash gambar>|<tanda tangan base64url>

    payload V1 = <device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
    yang ditandatangani = "<payload V1>|<sha256>|<phash>"

Dua hash dipakai bersama:
- SHA-256: byte file persis. Cocok = file tidak berubah sama sekali.
- pHash (64-bit, lihat image_hash.py): isi gambar. Tahan re-encode
  (JPEG quality 70) dan resize 50% (jarak 0 pada gambar tes), tapi
  flip / crop / edit besar jaraknya 18-34. Verifikasi menganggap
  isi sama kalau jarak Hamming pHash <= 8.

Kenapa ditandatangani? QR V1 adalah teks biasa — siapa pun bisa membuat
QR yang cocok dengan foto yang sudah diedit AI. Di V2, gambar yang
diubah isinya membuat hash-nya berubah, dan tanda tangan
tidak lagi cocok. Tanpa kunci pribadi, QR yang dipalsukan tidak bisa
lolos verifikasi.

Cara pakai:
    # Buat kunci (sekali saja, simpan kunci pribadi baik-baik!)
    python3 sign_qr.py --gen-keys

    # Tandatangani gambar panen padi (cuaca, jalan, device, tanggal
    # ditebak otomatis dari gambar / EXIF; nilai manual menang)
    python3 sign_qr.py --image ~/workspace/user/files/1000907693_0_9tih.jpg \
        --private-key private.pem --output qr-v2-harvest.png --qr-file qr-v2-harvest.txt

Install:
    pip install cryptography qrcode pillow

PENTING: jangan pernah commit / upload `private.pem` ke repo.
Kunci publik (`public.pem`) boleh dibagikan — itu yang dipakai
`verify_signed.py` untuk memeriksa tanda tangan.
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
    print(f"Kunci baru dibuat: {path} (PRIBADI — jangan dibagikan) dan {public_path}")
    return key


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat QR V2 yang ditandatangani")
    parser.add_argument("--gen-keys", action="store_true",
                        help="Buat private.pem + public.pem lalu keluar")
    parser.add_argument("--image", help="Path gambar (JPG/PNG)")
    parser.add_argument("--device", help="Kode device (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--date", help="DDMMYYYY (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--time", help="HHMM (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--weather", help="Kode cuaca (otomatis dari analisis foto kalau tidak diisi)")
    parser.add_argument("--road", choices=["true", "false"], help="Ada jalan atau tidak (otomatis kalau tidak diisi)")
    parser.add_argument("--private-key", default="private.pem")
    parser.add_argument("--output", default="qr-v2.png", help="Path PNG QR yang dibuat")
    parser.add_argument("--qr-file", default="qr-v2.txt", help="Path teks isi QR")
    args = parser.parse_args()

    if args.gen_keys:
        load_or_gen_private_key(Path(args.private_key))
        return
    if not args.image:
        parser.error("--image wajib diisi (atau pakai --gen-keys dulu)")

    image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Gambar tidak ditemukan: {image_path}")

    key = load_or_gen_private_key(Path(args.private_key))

    ctx = auto_context(image_path, overrides={
        "device_code": args.device,
        "weather": args.weather,
        "road": {"true": True, "false": False}.get(args.road) if args.road else None,
    })
    analysis = ctx["analysis"]
    print("Analisis otomatis: lighting", analysis["lighting"],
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
    print("Warna dominan:", hexes)
    road = "R1" if road_flag else "R0"
    v1 = build_qr(device, hexes, road, weather, date_str, time_str)
    print("Payload V1:", v1)

    image_hash = sha256_file(image_path)
    print("SHA-256 gambar:", image_hash)
    perceptual_hash = phash_file(image_path)
    print("pHash gambar:", perceptual_hash)

    message = f"{v1}|{image_hash}|{perceptual_hash}".encode("utf-8")
    signature = b64url_encode(key.sign(message))
    v2 = f"V2|{v1}|{image_hash}|{perceptual_hash}|{signature}"
    print("QR V2:", v2)

    Path(args.qr_file).write_text(v2)
    print(f"Isi QR disimpan di: {args.qr_file}")

    try:
        import qrcode
    except ImportError:
        raise SystemExit("Install dulu: pip install qrcode pillow")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(v2)
    qr.make(fit=True)
    qr.make_image(fill_color="black", back_color="white").save(args.output)
    print(f"QR disimpan di: {args.output}")


if __name__ == "__main__":
    main()
