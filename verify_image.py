"""Cek gambar yang diupload: QR-nya cocok (asli) atau tidak cocok (meragukan)?

Cara pakai:
    python3 verify_image.py --image foto.jpg --qr "RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030"

    # Langsung dari URL tujuan (gambar di-download dulu, lalu dicek):
    python3 verify_image.py --url https://contoh.com/foto.jpg --qr "..."

    # Tanpa --weather / --lighting / --road / --tod / --env, kondisi
    # foto ditebak otomatis dari gambar (photo_analysis.py).
    # Nilai yang diketik manual menang atas tebakan otomatis.

    # QR dari file teks:
    python3 verify_image.py --image foto.jpg --qr-file foto.qr.txt

    # QR dari gambar QR (di-scan, tidak perlu mengetik isi QR):
    python3 verify_image.py --image foto.jpg --qr-image foto.qr.png
    python3 verify_image.py --url https://contoh.com/foto.jpg \
        --qr-image https://contoh.com/foto.qr.png

    # Kondisi foto (isi sesuai yang terlihat di foto):
    python3 verify_image.py --image foto.jpg --qr "..." \
        --weather CLR --lighting BRIGHT --road false --tod DAY_AM --env OUTDOOR

Hasil:
    CONSISTENT     -> ASLI / COCOK: semua field QR cocok dengan gambar
    DATA_ANOMALY   -> MERAGUKAN: ada field yang null / tidak cocok, lihat detail
    MALFORMED_FORMAT -> FORMAT QR SALAH: jumlah field QR tidak sesuai format V1

Kalau gambar tidak punya EXIF (mis. lukisan / gambar download),
verify_image tetap mengecek field logisnya, tapi menulis peringatan
bahwa device & tanggal tidak bisa diverifikasi dari file. Untuk foto
asli dari HP, EXIF dipakai untuk cross-check device & waktu.

Keluar dengan kode 0 kalau CONSISTENT, 1 kalau tidak.
Warna dominan diambil otomatis dari gambar (make_qr.dominant_hexes),
EXIF dibaca otomatis dari gambar yang sama (photo_path).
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
    parser = argparse.ArgumentParser(description="Verifikasi gambar + QR (V1)")
    parser.add_argument("--image", help="Path gambar yang diupload")
    parser.add_argument("--url", help="URL gambar (langsung dicek dari URL tujuan)")
    parser.add_argument("--qr", help="Isi QR, 8 field dipisah |")
    parser.add_argument("--qr-file", help="File teks berisi isi QR")
    parser.add_argument("--qr-image", help="File/URL gambar QR — isinya di-scan (qr_scan.py)")
    parser.add_argument("--weather", help="Kode cuaca di foto (otomatis kalau tidak diisi)")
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

    if args.url:
        print(f"Download gambar dari: {args.url}")
        image_path = download_image(args.url)
    else:
        image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Gambar tidak ditemukan: {image_path}")

    hexes = dominant_hexes(image_path)
    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    print("Gambar:", image_path)
    print("Warna dominan:", hexes, "->", photo_rgb)
    print("QR:", qr_string)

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

    # EXIF hanya dipakai untuk cross-check kalau memang ada di file.
    # Gambar tanpa EXIF (mis. lukisan / gambar download) tidak otomatis
    # gagal — device & tanggalnya jadi tidak terverifikasi, dan itu
    # ditulis sebagai peringatan di bawah, bukan sebagai bukti palsu.
    exif = read_exif_from_path(image_path)
    has_exif = bool(exif and (exif.get("camera_model") or exif.get("captured_at")))
    if has_exif:
        print("EXIF ditemukan:", exif)
    else:
        print("Peringatan: gambar ini tidak punya EXIF, "
              "device & tanggal tidak bisa diverifikasi dari file.")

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
        verdict = "ASLI / COCOK"
    elif label == "DATA_ANOMALY":
        verdict = "MERAGUKAN / TIDAK COCOK"
    else:
        verdict = "FORMAT QR SALAH"

    print(f"Hasil: {verdict} ({label})")
    print("Detail:", result["detail"])
    if result.get("exif_checked"):
        print("EXIF:", result["exif_checked"])

    failed = [k for k, v in result["detail"].items() if v == NULL]
    if failed:
        print("Field yang tidak cocok:", ", ".join(failed))

    raise SystemExit(0 if result["consistent"] else 1)


if __name__ == "__main__":
    main()
