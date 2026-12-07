"""Register / list / remove devices (equipment) without editing code.

Usage:
    python3 register_device.py --list

    python3 register_device.py --add GP8P --type MOBILE \\
        --model "Google Pixel 8 Pro" --processor "Google Tensor G3" \\
        --keywords "pixel 8 pro,google pixel 8 pro"

    python3 register_device.py --remove GP8P

Registered devices are stored in devices.json and immediately
recognized by the validator, make_qr, sign_qr, and photo_analysis
(via EXIF). Types: MOBILE | PC | CAMERA.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from equipment import list_devices, register_device, remove_device


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage the equipment registry")
    parser.add_argument("--list", action="store_true", help="Show all devices")
    parser.add_argument("--add", help="New device code, e.g. GP8P")
    parser.add_argument("--type", dest="device_type", default="MOBILE",
                        help="MOBILE | PC | CAMERA")
    parser.add_argument("--model", help="Model name, e.g. 'Google Pixel 8 Pro'")
    parser.add_argument("--processor", default="", help="Processor / SoC")
    parser.add_argument("--keywords", default="",
                        help="EXIF keywords, comma-separated")
    parser.add_argument("--remove", help="Remove the device with this code")
    parser.add_argument("--force", action="store_true", help="Overwrite an existing device")
    args = parser.parse_args()

    if args.list:
        for code, dtype, model in list_devices():
            print(f"{code:12} {dtype:7} {model}")
        return
    if args.remove:
        print("Removed." if remove_device(args.remove) else "Device not found.")
        return
    if args.add:
        if not args.model:
            parser.error("--model is required with --add")
        keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
        code = register_device(args.add, args.device_type, args.model,
                               args.processor, keywords, force=args.force)
        print(f"Device registered: {code}")
        return
    parser.error("Provide one of: --list, --add, or --remove")


if __name__ == "__main__":
    main()
