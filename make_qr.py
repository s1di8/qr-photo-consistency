"""Buat QR untuk sebuah gambar, dalam format validator V1.

Format payload (8 field, dipisah "|"):
    <device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Contoh untuk gambar panen padi di pesan chat (cuaca, cahaya, jalan,
lingkungan, dan device ditebak otomatis dari gambar / EXIF):
    python3 make_qr.py --image ~/workspace/user/files/1000907693_0_9tih.jpg \
        --output qr-harvest.png

    # Nilai manual menang atas tebakan otomatis:
    python3 make_qr.py --image foto.jpg --device RMX750 \
        --date 07122026 --time 1030 --weather CLR --road false --tod DAY_AM

Script ini:
1. Analisis 3 warna dominan dari gambar (quantize, lalu klasifikasi
   validator: K/W/X/O/Y/R/G/B).
2. Bangun payload QR dengan build_qr().
3. Validasi payload itu dengan check_qr_photo().
4. Kalau konsisten, generate gambar QR (PNG) dengan library `qrcode`.

Install dulu:
    pip install qrcode pillow

Catatan: gambar lukisan / gambar tanpa EXIF tidak punya device, tanggal,
atau jam asli. Nilai-nilai itu di contoh ini adalah nilai contoh yang
kamu isi sendiri -- QR ini membuktikan kecocokan logis, bukan keaslian
foto (lihat README).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from PIL import Image

from photo_analysis import auto_context
from validator_qr import build_qr, check_qr_photo, dominant_rgb_hex


def dominant_hexes(image_path: Path, count: int = 3) -> list[str]:
    """Ambil `count` warna dominan dari gambar, sebagai #RRGGBB."""
    im = Image.open(image_path).convert("RGB")
    q = im.resize((200, 135)).quantize(colors=8, method=Image.MEDIANCUT)
    palette = q.getpalette()
    colors = sorted(q.getcolors(), reverse=True)
    # Ambil warna yang klasifikasinya berbeda, supaya 3 slot-nya bermakna.
    seen: set[str] = set()
    out: list[str] = []
    for _n, idx in colors:
        r, g, b = palette[idx * 3: idx * 3 + 3]
        hexv = f"#{r:02X}{g:02X}{b:02X}"
        cls = dominant_rgb_hex(hexv)
        if cls in seen:
            continue
        seen.add(cls)
        out.append(hexv)
        if len(out) == count:
            break
    # Kalau klasifikasinya kurang dari count, isi dengan warna teratas apa adanya.
    for _n, idx in colors:
        if len(out) == count:
            break
        r, g, b = palette[idx * 3: idx * 3 + 3]
        hexv = f"#{r:02X}{g:02X}{b:02X}"
        if hexv not in out:
            out.append(hexv)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Buat QR V1 untuk sebuah gambar")
    parser.add_argument("--image", required=True, help="Path gambar (JPG/PNG)")
    parser.add_argument("--device", help="Kode device, mis. RMX750 (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--date", help="DDMMYYYY, mis. 07122026 (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--time", help="HHMM, mis. 1030 (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--weather", help="Kode cuaca, mis. CLR (otomatis dari analisis foto kalau tidak diisi)")
    parser.add_argument("--lighting", help="BRIGHT | DIM | DARK (otomatis kalau tidak diisi)")
    parser.add_argument("--road", choices=["true", "false"], help="Ada jalan atau tidak (otomatis kalau tidak diisi)")
    parser.add_argument("--tod", help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM (otomatis dari EXIF kalau tidak diisi)")
    parser.add_argument("--env", choices=["INDOOR", "OUTDOOR"], help="Lingkungan (otomatis kalau tidak diisi)")
    parser.add_argument("--output", default="qr.png", help="Path PNG QR yang dibuat")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Gambar tidak ditemukan: {image_path}")

    ctx = auto_context(image_path, overrides={
        "device_code": args.device,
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
          ", env", analysis["environment"], ", tod", analysis["time_of_day"],
          ", device", analysis["device_code"])
    if analysis["road"] is None:
        print("Peringatan: jalan tidak yakin terdeteksi, QR ditulis R0 "
              "dan cek jalan dilewati.")
    if analysis["weather"] is None:
        print("Peringatan: cuaca tidak yakin, pakai CLR sebagai fallback.")
    if analysis["time_of_day"] is None:
        print("Catatan: jam tidak bisa ditebak dari gambar — "
              "cek jam tidak dilakukan (kecuali dari EXIF / --tod).")

    device = ctx["device_code"] or "RMX750"
    weather = ctx["weather"] or "CLR"
    lighting = ctx["lighting"] or "BRIGHT"
    road_flag = ctx["road"]  # boleh None -> cek jalan dilewati
    tod = ctx["time_of_day"]
    env = ctx["environment"]

    # Tanggal & jam: dari EXIF kalau ada, kalau tidak dari argumen / hari ini
    from datetime import datetime

    date_str, time_str = args.date, args.time
    exif = analysis.get("exif") or {}
    captured = exif.get("captured_at")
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
    print("Warna dominan:", hexes,
          "->", [dominant_rgb_hex(h) for h in hexes])

    road = "R1" if road_flag else "R0"
    qr_string = build_qr(device, hexes, road, weather, date_str, time_str)
    print("QR payload:", qr_string)

    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    result = check_qr_photo(
        qr_raw=qr_string,
        photo_rgb=photo_rgb,
        photo_weather=weather,
        photo_lighting=lighting,
        photo_road=road_flag,
        photo_time_of_day=tod,
        photo_environment=env,
    )
    print("Validasi:", result["consistent"], result["label"])
    print("Detail:", result["detail"])
    if not result["consistent"]:
        raise SystemExit("Payload tidak konsisten dengan gambar, QR tidak dibuat.")

    try:
        import qrcode
    except ImportError:
        raise SystemExit("Install dulu: pip install qrcode pillow")

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(qr_string)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    out = Path(args.output)
    img.save(out)
    print(f"QR disimpan di: {out}")


if __name__ == "__main__":
    main()
