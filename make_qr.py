"""Buat QR untuk sebuah gambar, dalam format validator V1.

Format payload (8 field, dipisah "|"):
    <device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Contoh untuk gambar panen padi di pesan chat:
    python3 make_qr.py --image ~/workspace/user/files/1000907693_0_9tih.jpg \
        --device RMX750 --date 07122026 --time 1030 --weather CLR \
        --road false --tod DAY_AM --output qr-harvest.png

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
    parser.add_argument("--device", default="RMX750", help="Kode device, mis. RMX750")
    parser.add_argument("--date", default="07122026", help="DDMMYYYY, mis. 07122026")
    parser.add_argument("--time", default="1030", help="HHMM, mis. 1030")
    parser.add_argument("--weather", default="CLR", help="Kode cuaca, mis. CLR")
    parser.add_argument("--lighting", default="BRIGHT", help="BRIGHT | DIM | DARK")
    parser.add_argument("--road", default="false", choices=["true", "false"])
    parser.add_argument("--tod", default="DAY_AM",
                        help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM")
    parser.add_argument("--env", default="OUTDOOR", choices=["INDOOR", "OUTDOOR"])
    parser.add_argument("--output", default="qr.png", help="Path PNG QR yang dibuat")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Gambar tidak ditemukan: {image_path}")

    hexes = dominant_hexes(image_path)
    print("Warna dominan:", hexes,
          "->", [dominant_rgb_hex(h) for h in hexes])

    road = "R1" if args.road == "true" else "R0"
    qr_string = build_qr(args.device, hexes, road, args.weather,
                         args.date, args.time)
    print("QR payload:", qr_string)

    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    result = check_qr_photo(
        qr_raw=qr_string,
        photo_rgb=photo_rgb,
        photo_weather=args.weather,
        photo_lighting=args.lighting,
        photo_road=(args.road == "true"),
        photo_time_of_day=args.tod,
        photo_environment=args.env,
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
