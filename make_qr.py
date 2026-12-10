"""Create a QR for an image, in V1 validator format.

Payload format (8 fields, separated by "|"):
    <device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Example for the rice harvest image from the chat message (weather, lighting,
road, environment, and device are guessed automatically from the image / EXIF):
    python3 make_qr.py --image ~/workspace/user/files/1000907693_0_9tih.jpg \
        --output qr-harvest.png

    # Manual values win over automatic guesses:
    python3 make_qr.py --image photo.jpg --device RMX750 \
        --date 07122026 --time 1030 --weather CLR --road false --tod DAY_AM

This script:
1. Analyzes the 3 dominant colors of the image (quantize, then validator
   classification: K/W/X/O/Y/R/G/B).
2. Builds the QR payload with build_qr().
3. Validates that payload with check_qr_photo().
4. If consistent, generates the QR image (PNG) with the `qrcode` library.

Install first:
    pip install qrcode pillow

Note: paintings / images without EXIF have no real device, date,
or time. Those values in this example are example values that
you fill in yourself -- this QR proves logical consistency, not photo
authenticity (see README).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from PIL import Image

from equipment import UNKNOWN_DEVICE, device_code_from_exif
from photo_analysis import auto_context
from validator_qr import build_qr, check_qr_photo, dominant_rgb_hex


def dominant_hexes(image_path: Path, count: int = 3) -> list[str]:
    """Take `count` dominant colors from the image, as #RRGGBB."""
    im = Image.open(image_path).convert("RGB")
    q = im.resize((200, 135)).quantize(colors=8, method=Image.MEDIANCUT)
    palette = q.getpalette()
    colors = sorted(q.getcolors(), reverse=True)
    # Take colors with different classifications, so the 3 slots are meaningful.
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
    # If fewer than count classifications are found, fill with the top colors as-is.
    for _n, idx in colors:
        if len(out) == count:
            break
        r, g, b = palette[idx * 3: idx * 3 + 3]
        hexv = f"#{r:02X}{g:02X}{b:02X}"
        if hexv not in out:
            out.append(hexv)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a V1 QR for an image")
    parser.add_argument("--image", required=True, help="Image path (JPG/PNG)")
    parser.add_argument("--device", help="Device code, e.g. RMX750 (auto from EXIF if not given)")
    parser.add_argument("--date", help="DDMMYYYY, e.g. 07122026 (auto from EXIF if not given)")
    parser.add_argument("--time", help="HHMM, e.g. 1030 (auto from EXIF if not given)")
    parser.add_argument("--weather", help="Weather code, e.g. CLR (auto from photo analysis if not given)")
    parser.add_argument("--lighting", help="BRIGHT | DIM | DARK (auto if not given)")
    parser.add_argument("--road", choices=["true", "false"], help="Road present or not (auto if not given)")
    parser.add_argument("--tod", help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM (auto from EXIF if not given)")
    parser.add_argument("--env", choices=["INDOOR", "OUTDOOR"], help="Environment (auto if not given)")
    parser.add_argument("--output", default="qr.png", help="Path of the QR PNG to create")
    args = parser.parse_args()

    image_path = Path(args.image)
    if not image_path.exists():
        parser.error(f"Image not found: {image_path}")

    ctx = auto_context(image_path, overrides={
        "device_code": args.device,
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
          ", env", analysis["environment"], ", tod", analysis["time_of_day"],
          ", device", analysis["device_code"])
    if analysis["road"] is None:
        print("Warning: road detection is uncertain, QR written as R0 "
              "and road check skipped.")
    if analysis["weather"] is None:
        print("Warning: weather is uncertain, using CLR as fallback.")
    if analysis["time_of_day"] is None:
        print("Note: time cannot be guessed from the image — "
              "time check skipped (unless from EXIF / --tod).")

    # Device: registry code first; an unknown EXIF model is recorded
    # from the EXIF itself; no EXIF at all is honestly UNKNOWN — never
    # a hardcoded phone model (see sign_qr.py).
    exif_model = (analysis.get("exif") or {}).get("camera_model")
    device = ctx["device_code"] or device_code_from_exif(exif_model) or UNKNOWN_DEVICE
    weather = ctx["weather"] or "CLR"
    lighting = ctx["lighting"] or "BRIGHT"
    road_flag = ctx["road"]  # may be None -> road check skipped
    tod = ctx["time_of_day"]
    env = ctx["environment"]

    # Date & time: from EXIF if available, otherwise from arguments / today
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
    print("Dominant colors:", hexes,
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
    print("Validation:", result["consistent"], result["label"])
    print("Details:", result["detail"])
    if not result["consistent"]:
        raise SystemExit("Payload does not match the image, QR not created.")

    try:
        import qrcode
    except ImportError:
        raise SystemExit("Install first: pip install qrcode pillow")

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(qr_string)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    out = Path(args.output)
    img.save(out)
    print(f"QR saved to: {out}")


if __name__ == "__main__":
    main()
