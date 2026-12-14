"""Equipment registry — devices recognized by the validator.

Previously all devices were hardcoded in `DEVICE_MAP` inside
`validator_qr.py`: a new phone was not recognized, and adding one device
meant editing validator code. Now the list lives in
`devices.json` (the file read here), and `validator_qr.py` only
keeps the 10 initial devices as a fallback.

Functions:
- load_devices(path=None)  -> built-in devices + devices.json combined
- get_device(code)         -> one device's spec, or None
- find_device_by_exif(camera_model) -> device code from EXIF, or None
- register_device(...)     -> add a new device to devices.json
- remove_device(code, ...) -> remove a device from devices.json
- list_devices(path=None)  -> list of (code, type, model)

Device types: MOBILE | PC | CAMERA.
Device code: letters/digits/dash, max 12 characters, e.g. RMX750, GP8P.
`exif_keywords`: lowercase keywords matched against the EXIF
`camera_model`, e.g. ["pixel 8 pro"].
"""
from __future__ import annotations

import json
from pathlib import Path

VALID_TYPES = {"MOBILE", "PC", "CAMERA"}
MAX_CODE_LEN = 12

# Recorded in the QR when the photo's camera is unknown: the signer
# honestly does not know the device. It must never be a real phone
# model — an earlier default of "RMX750" (the author's own phone)
# made every unknown device look like his, and verification then
# flagged real photos from other phones as device mismatches.
UNKNOWN_DEVICE = "UNKNOWN"


def _default_path() -> Path:
    return Path(__file__).with_name("devices.json")


def _builtin_devices() -> dict:
    from validator_qr import DEVICE_MAP

    return DEVICE_MAP


def load_devices(path: str | Path | None = None) -> dict:
    """Combine built-in devices (validator) + devices.json (wins)."""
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
    """Match the EXIF camera model to a device code, or None."""
    cam = str(camera_model or "").lower()
    if not cam:
        return None
    best = None
    best_len = 0
    for code, spec in load_devices(path).items():
        for kw in spec.get("exif_keywords", ()):
            if kw in cam and len(kw) > best_len:
                best = code
                best_len = len(kw)
    return best


def device_code_from_exif(camera_model: str | None) -> str | None:
    """Derive a device code from a raw EXIF camera model string.

    Used when the model is not in the registry: the QR records what
    the camera actually said instead of inventing a device. The
    registry lookup (find_device_by_exif) always runs first and wins
    — this is only the fallback for unknown models, and verify()
    accepts the derived code when it matches the photo's EXIF again.

    Rules, in order:
    1. A token carrying both a letter and a digit is a model number
       (SM-A307GN, RMX3571, R5) — use it as-is.
    2. Otherwise the first token carrying a digit, with its immediate
       neighbours ("Xiaomi Redmi Note 99 Pro" -> "NOTE-99-PRO").
    3. Otherwise all tokens joined with dashes.
    The result is upper-case, letters/digits/dash only, at most
    MAX_CODE_LEN characters. Returns None when nothing usable remains.
    """
    import re

    tokens = [t.strip("-") for t in re.split(r"[^A-Za-z0-9-]+", str(camera_model or "").upper())]
    tokens = [t for t in tokens if t]
    if not tokens:
        return None
    alnum_digit = [t for t in tokens if any(c.isalpha() for c in t) and any(c.isdigit() for c in t)]
    if alnum_digit:
        code = max(alnum_digit, key=len)
    else:
        digit_idx = next((i for i, t in enumerate(tokens) if any(c.isdigit() for c in t)), None)
        if digit_idx is not None:
            start = max(0, digit_idx - 1)
            end = min(len(tokens), digit_idx + 2)
            code = "-".join(tokens[start:end])
        else:
            code = "-".join(tokens)
    code = re.sub(r"[^A-Z0-9-]", "", code)[:MAX_CODE_LEN].strip("-")
    return code or None


def _validate(code: str, device_type: str) -> str:
    code = str(code).upper().strip()
    if not code or len(code) > MAX_CODE_LEN:
        raise ValueError(f"Device code must be 1-{MAX_CODE_LEN} characters")
    if not all(ch.isalnum() or ch == "-" for ch in code):
        raise ValueError("Device code may only contain letters, digits, and '-'")
    if device_type.upper() not in VALID_TYPES:
        raise ValueError(f"Type must be one of: {sorted(VALID_TYPES)}")
    return code


def register_device(code: str, device_type: str, model: str, processor: str = "",
                    keywords: list[str] | tuple[str, ...] | None = None,
                    path: str | Path | None = None, force: bool = False) -> str:
    """Add a new device to devices.json. Return its code."""
    code = _validate(code, device_type)
    p = Path(path) if path else _default_path()
    existing = {}
    if p.exists():
        try:
            existing = json.loads(p.read_text())
        except ValueError:
            existing = {}
    if code in existing and not force:
        raise ValueError(f"Device {code} already exists in {p} (use force=True to overwrite)")
    existing[code] = {
        "type": device_type.upper(),
        "model": model,
        "processor": processor,
        "exif_keywords": [k.lower() for k in (keywords or ())],
    }
    p.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
    return code


def remove_device(code: str, path: str | Path | None = None) -> bool:
    """Remove a device from devices.json. True if one was removed."""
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
