"""Equipment registry — daftar device yang dikenali validator.

Sebelumnya semua device di-hardcode di `DEVICE_MAP` di dalam
`validator_qr.py`: HP baru tidak dikenal, dan menambah satu device
berarti mengedit kode validator. Sekarang daftarnya hidup di
`devices.json` (file ini yang dibaca), dan `validator_qr.py` hanya
menyimpan 10 device awal sebagai fallback.

Fungsi:
- load_devices(path=None)  -> gabungan device bawaan + devices.json
- get_device(code)         -> spec satu device, atau None
- find_device_by_exif(camera_model) -> kode device dari EXIF, atau None
- register_device(...)     -> tambah device baru ke devices.json
- remove_device(code, ...) -> hapus device dari devices.json
- list_devices(path=None)  -> daftar (kode, type, model)

Tipe device: MOBILE | PC | CAMERA.
Kode device: huruf/angka/dash, maks 12 karakter, mis. RMX750, GP8P.
`exif_keywords`: kata kunci huruf kecil yang dicocokkan ke
`camera_model` dari EXIF, mis. ["pixel 8 pro"].
"""
from __future__ import annotations

import json
from pathlib import Path

VALID_TYPES = {"MOBILE", "PC", "CAMERA"}
MAX_CODE_LEN = 12


def _default_path() -> Path:
    return Path(__file__).with_name("devices.json")


def _builtin_devices() -> dict:
    from validator_qr import DEVICE_MAP

    return DEVICE_MAP


def load_devices(path: str | Path | None = None) -> dict:
    """Gabungkan device bawaan (validator) + devices.json (menang)."""
    devices = {code: dict(spec) for code, spec in _builtin_devices().items()}
    p = Path(path) if path else _default_path()
    if p.exists():
        try:
            extra = json.loads(p.read_text())
        except (ValueError, OSError):
            return devices
        for code, spec in extra.items():
            devices[str(code).upper()] = {
                "type": spec.get("type", "MOBILE"),
                "model": spec.get("model", code),
                "processor": spec.get("processor", ""),
                "exif_keywords": tuple(spec.get("exif_keywords", ())),
            }
    return devices


def get_device(code: str, path: str | Path | None = None) -> dict | None:
    return load_devices(path).get(str(code).upper())


def find_device_by_exif(camera_model: str | None, path: str | Path | None = None) -> str | None:
    """Cocokkan model kamera dari EXIF ke kode device, atau None."""
    cam = str(camera_model or "").lower()
    if not cam:
        return None
    for code, spec in load_devices(path).items():
        if any(kw in cam for kw in spec.get("exif_keywords", ())):
            return code
    return None


def _validate(code: str, device_type: str) -> str:
    code = str(code).upper().strip()
    if not code or len(code) > MAX_CODE_LEN:
        raise ValueError(f"Kode device harus 1-{MAX_CODE_LEN} karakter")
    if not all(ch.isalnum() or ch == "-" for ch in code):
        raise ValueError("Kode device hanya boleh huruf, angka, dan '-'")
    if device_type.upper() not in VALID_TYPES:
        raise ValueError(f"Tipe harus salah satu dari: {sorted(VALID_TYPES)}")
    return code


def register_device(code: str, device_type: str, model: str, processor: str = "",
                    keywords: list[str] | tuple[str, ...] | None = None,
                    path: str | Path | None = None, force: bool = False) -> str:
    """Tambah device baru ke devices.json. Kembalikan kodenya."""
    code = _validate(code, device_type)
    p = Path(path) if path else _default_path()
    existing = {}
    if p.exists():
        try:
            existing = json.loads(p.read_text())
        except ValueError:
            existing = {}
    if code in existing and not force:
        raise ValueError(f"Device {code} sudah ada di {p} (pakai force=True untuk menimpa)")
    existing[code] = {
        "type": device_type.upper(),
        "model": model,
        "processor": processor,
        "exif_keywords": [k.lower() for k in (keywords or ())],
    }
    p.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
    return code


def remove_device(code: str, path: str | Path | None = None) -> bool:
    """Hapus device dari devices.json. True kalau ada yang dihapus."""
    code = str(code).upper()
    p = Path(path) if path else _default_path()
    if not p.exists():
        return False
    existing = json.loads(p.read_text())
    if code not in existing:
        return False
    del existing[code]
    p.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
    return True


def list_devices(path: str | Path | None = None) -> list[tuple[str, str, str]]:
    return [(code, spec["type"], spec["model"])
            for code, spec in sorted(load_devices(path).items())]
