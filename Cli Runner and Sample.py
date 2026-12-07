```python
"""
CLI Runner for QR Photo Consistency Validation.
Supports importing from either `validator_qr.py` or `qr_validator.py`.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

try:
    from validator_qr import HAS_PIL, build_qr, check_qr_photo
except ImportError:
    from qr_validator import HAS_PIL, build_qr, check_qr_photo


def generate_sample_photo(target_path: Path) -> Path:
    """Generate a temporary sample JPEG (3 color blocks + RMX750 EXIF) when no physical photo is supplied."""
    if not HAS_PIL:
        raise RuntimeError("Pillow is not installed. Run: pip install pillow")
    from PIL import Image

    img = Image.new("RGB", (300, 100))
    # 3 color blocks: Black (K), Orange (O), Light Gray (X)
    for x in range(300):
        for y in range(100):
            if x < 100:
                img.putpixel((x, y), (25, 25, 25))
            elif x < 200:
                img.putpixel((x, y), (255, 165, 0))
            else:
                img.putpixel((x, y), (210, 210, 210))

    exif = img.getexif()
    exif[271] = "Realme"
    exif[272] = "RMX750"
    exif[36867] = "2026:12:07 09:30:00"
    img.save(target_path, format="JPEG", exif=exif)
    return target_path


def run_demo() -> None:
    """Run built-in demo scenarios directly in the terminal."""
    print("=== 1. VALID TEST: Mobile RMX750 + Morning (DAY_AM) + Sunshower (RNH) ===")
    qr_1 = build_qr("RMX750", ["#1A1A1A", "#FFA500", "#808080"], "R1", "RNH", "07122026", "0930")
    res_1 = check_qr_photo(
        qr_raw=qr_1,
        photo_rgb=("K", "O", "X"),
        photo_weather="RNH",
        photo_lighting="BRIGHT",
        photo_road=True,
        photo_time_of_day="DAY_AM",
    )
    print(json.dumps(res_1, indent=2))

    print("\n=== 2. VALID TEST: PC R7-7800X3D + Afternoon (DAY_PM) + Dust Storm (DS) ===")
    qr_2 = build_qr("R7-7800X3D", ["#FF8C00", "#FFD700", "#808080"], "R1", "DS", "07122026", "1545")
    res_2 = check_qr_photo(
        qr_raw=qr_2,
        photo_rgb=("O", "Y", "X"),
        photo_weather="DS",
        photo_lighting="DIM",
        photo_road=True,
        photo_time_of_day="DAY_PM",
    )
    print(json.dumps(res_2, indent=2))

    print("\n=== 3. FAILED TEST: Unknown Device -> 'Device not found' ===")
    qr_3 = build_qr("UNKNOWN-99", ["#111111", "#EEEEEE", "#777777"], "R0", "CLR", "07122026", "1015")
    res_3 = check_qr_photo(
        qr_raw=qr_3,
        photo_rgb=("K", "W", "X"),
        photo_weather="CLR",
        photo_lighting="BRIGHT",
        photo_road=False,
        photo_time_of_day="DAY_AM",
    )
    print(json.dumps(res_3, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="QR Photo Consistency Runner")
    parser.add_argument("--qr", type=str, help="Full QR string (8 pipe-delimited fields)")
    parser.add_argument("--rgb", type=str, help="Optional if --photo is set: 3 color codes (e.g., K,O,X)")
    parser.add_argument("--weather", type=str, default="CLR", help="Photo weather code (e.g., CLR, RNH, DS)")
    parser.add_argument("--lighting", type=str, help="Optional if --photo is set: BRIGHT | DIM | DARK")
    parser.add_argument("--road", type=str, choices=["true", "false"], help="Road visibility (true/false)")
    parser.add_argument("--tod", type=str, help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM")
    parser.add_argument("--photo", type=str, help="Path to photo file (auto-reads EXIF, colors, and lighting)")
    parser.add_argument("--sample-photo", action="store_true", help="Test using an auto-generated sample photo")

    args = parser.parse_args()

    if args.sample_photo:
        with tempfile.TemporaryDirectory() as tmp:
            sample_file = generate_sample_photo(Path(tmp) / "sample_rmx750.jpg")
            qr_sample = args.qr or build_qr(
                "RMX750", ["#191919", "#FFA500", "#D2D2D2"], "R1", "CLR", "07122026", "0930"
            )
            result = check_qr_photo(
                qr_raw=qr_sample,
                photo_weather=args.weather,
                photo_road=True,
                photo_time_of_day=args.tod or "DAY_AM",
                photo_path=sample_file,
            )
            print("=== AUTO-ANALYSIS ON SAMPLE PHOTO (COLORS + LIGHTING + EXIF) ===")
            print(json.dumps(result, indent=2))
        return

    # Run built-in demo if no --qr argument is provided
    if not args.qr:
        run_demo()
        return

    if not args.rgb and not args.photo:
        parser.error("You must provide either --photo (for auto-extraction) or --rgb")

    rgb_list = [c.strip().upper() for c in args.rgb.split(",")] if args.rgb else None
    road_bool = None if args.road is None else (args.road == "true")

    result = check_qr_photo(
        qr_raw=args.qr,
        photo_rgb=rgb_list,
        photo_weather=args.weather,
        photo_lighting=args.lighting,
        photo_road=road_bool,
        photo_time_of_day=args.tod,
        photo_path=args.photo,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
```
