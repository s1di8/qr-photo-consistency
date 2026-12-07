```python
"""
Example integration & CLI runner for QR Photo Consistency Validator (V1).
Zero third-party dependencies (Python standard library only).
"""
from __future__ import annotations

import argparse
import json

from validator_qr import build_qr, check_qr_photo


def run_demo() -> None:
    """Run built-in V1 reference demonstrations."""
    print("=== 1. CONSISTENT: Outdoor Mobile RMX750 + Morning (DAY_AM) + Sunshower (RNH) ===")
    qr_1 = build_qr("RMX750", ["#0F0D0C", "#B5622A", "#485655"], "R1", "RNH", "07122026", "0930")
    res_1 = check_qr_photo(
        qr_raw=qr_1,
        photo_rgb=("K", "O", "X"),
        photo_weather="RNH",
        photo_lighting="BRIGHT",
        photo_road=True,
        photo_time_of_day="DAY_AM",
        photo_environment="OUTDOOR",
    )
    print(json.dumps(res_1, indent=2))

    print("\n=== 2. CONSISTENT: Indoor Lit Room (INDR) + PC I7-13700K ===")
    qr_2 = build_qr("I7-13700K", ["#111111", "#EEEEEE", "#808080"], "R0", "INDR", "07122026", "2130")
    res_2 = check_qr_photo(
        qr_raw=qr_2,
        photo_rgb=("K", "W", "X"),
        photo_weather="INDR",
        photo_lighting="BRIGHT",
        photo_road=False,
        photo_time_of_day="NIGHT_PM",
        photo_environment="INDOOR",
    )
    print(json.dumps(res_2, indent=2))

    print("\n=== 3. DATA_ANOMALY: Indoor Photo claiming Outdoor Dust Storm (DS) ===")
    qr_3 = build_qr("SM-S928", ["#FF8C00", "#FFD700", "#808080"], "R0", "DS", "07122026", "1500")
    res_3 = check_qr_photo(
        qr_raw=qr_3,
        photo_rgb=("O", "Y", "X"),
        photo_weather="DS",
        photo_lighting="DIM",
        photo_road=False,
        photo_time_of_day="DAY_PM",
        photo_environment="INDOOR",
    )
    print(json.dumps(res_3, indent=2))


def main() -> None:
    parser = argparse.ArgumentParser(description="QR Photo Consistency Runner (V1)")
    parser.add_argument("--qr", type=str, help="Full QR string (8 pipe-delimited fields)")
    parser.add_argument("--rgb", type=str, help="3 dominant photo color codes (e.g., K,O,X)")
    parser.add_argument("--weather", type=str, default="CLR", help="Photo weather code (e.g., CLR, RNH, DS, INDR)")
    parser.add_argument("--lighting", type=str, default="BRIGHT", help="BRIGHT | DIM | DARK")
    parser.add_argument("--road", type=str, choices=["true", "false"], help="Road visibility (true/false)")
    parser.add_argument("--tod", type=str, help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM")
    parser.add_argument("--env", type=str, choices=["INDOOR", "OUTDOOR"], help="INDOOR | OUTDOOR")

    args = parser.parse_args()

    if not args.qr:
        run_demo()
        return

    if not args.rgb:
        parser.error("--rgb is required when --qr is provided (e.g., --rgb K,O,X)")

    rgb_list = [c.strip().upper() for c in args.rgb.split(",")]
    road_bool = None if args.road is None else (args.road == "true")

    result = check_qr_photo(
        qr_raw=args.qr,
        photo_rgb=rgb_list,
        photo_weather=args.weather,
        photo_lighting=args.lighting,
        photo_road=road_bool,
        photo_time_of_day=args.tod,
        photo_environment=args.env,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
```
