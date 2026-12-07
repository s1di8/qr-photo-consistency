"""Daftarkan / lihat / hapus device (equipment) tanpa mengedit kode.

Cara pakai:
    python3 register_device.py --list

    python3 register_device.py --add GP8P --type MOBILE \\
        --model "Google Pixel 8 Pro" --processor "Google Tensor G3" \\
        --keywords "pixel 8 pro,google pixel 8 pro"

    python3 register_device.py --remove GP8P

Device yang didaftarkan tersimpan di devices.json dan langsung
dikenali validator, make_qr, sign_qr, dan photo_analysis
(lewat EXIF). Tipe: MOBILE | PC | CAMERA.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from equipment import list_devices, register_device, remove_device


def main() -> None:
    parser = argparse.ArgumentParser(description="Kelola equipment registry")
    parser.add_argument("--list", action="store_true", help="Tampilkan semua device")
    parser.add_argument("--add", help="Kode device baru, mis. GP8P")
    parser.add_argument("--type", dest="device_type", default="MOBILE",
                        help="MOBILE | PC | CAMERA")
    parser.add_argument("--model", help="Nama model, mis. 'Google Pixel 8 Pro'")
    parser.add_argument("--processor", default="", help="Prosesor / SoC")
    parser.add_argument("--keywords", default="",
                        help="Kata kunci EXIF, dipisah koma")
    parser.add_argument("--remove", help="Hapus device dengan kode ini")
    parser.add_argument("--force", action="store_true", help="Timpa device yang sudah ada")
    args = parser.parse_args()

    if args.list:
        for code, dtype, model in list_devices():
            print(f"{code:12} {dtype:7} {model}")
        return
    if args.remove:
        print("Dihapus." if remove_device(args.remove) else "Device tidak ditemukan.")
        return
    if args.add:
        if not args.model:
            parser.error("--model wajib diisi saat --add")
        keywords = [k.strip() for k in args.keywords.split(",") if k.strip()]
        code = register_device(args.add, args.device_type, args.model,
                               args.processor, keywords, force=args.force)
        print(f"Device terdaftar: {code}")
        return
    parser.error("Isi salah satu: --list, --add, atau --remove")


if __name__ == "__main__":
    main()
