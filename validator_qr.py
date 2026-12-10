"""
QR Photo Consistency Validator (V1).

A lightweight, standard-library-only Python validator that checks logical
consistency between QR metadata and the visual context of a photograph.

QR format (HEX_COUNT = 3 -> 8 fields):
    <device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Important: This tool validates logical CONSISTENCY between QR metadata and photo
conditions. It does not verify image authenticity or detect manipulation.
"""
from __future__ import annotations

import colorsys
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    from PIL import Image

    HAS_PIL = True
except ImportError:  # Pillow is optional; auto-EXIF tests are skipped without it
    Image = None  # type: ignore
    HAS_PIL = False


def read_exif_from_path(path) -> dict | None:
    """Read camera model + capture time from a JPEG via Pillow, or None if unavailable."""
    if not HAS_PIL:
        return None
    try:
        with Image.open(path) as img:
            exif = img.getexif()
            make = exif.get(271)
            model = exif.get(272)
            captured_at = exif.get(36867) or exif.get(306)
            parts = [str(x).strip() for x in (make, model) if x]
            camera_model = " ".join(parts) if parts else None
            return {
                "camera_model": camera_model,
                "captured_at": captured_at,
                "make": make,
                "model": model,
            }
    except Exception:
        return {"camera_model": None, "captured_at": None}

VERSION = "V1"
NULL = "null"

# Number of HEX color slots in the QR string. Change as needed (e.g., 2, 4, etc.).
HEX_COUNT = 3

# ---------------------------------------------------------------- Reference data
DEVICE_MAP = {
    # Mobile devices (Phones): direct model codes for instant readability
    "RMX750": {
        "type": "MOBILE",
        "model": "Realme X7 5G (RMX750)",
        "processor": "MediaTek Dimensity 800U",
        "exif_keywords": ("rmx750", "realme x7"),
    },
    "SM-A546": {
        "type": "MOBILE",
        "model": "Samsung Galaxy A54 5G",
        "processor": "Exynos 1380",
        "exif_keywords": ("sm-a546", "a54"),
    },
    "SM-S928": {
        "type": "MOBILE",
        "model": "Samsung Galaxy S24 Ultra",
        "processor": "Snapdragon 8 Gen 3",
        "exif_keywords": ("sm-s928", "s24 ultra"),
    },
    "IPH15PM": {
        "type": "MOBILE",
        "model": "iPhone 15 Pro Max",
        "processor": "Apple A17 Pro",
        "exif_keywords": ("iphone 15 pro max", "iphone16,2"),
    },
    "RN13P": {
        "type": "MOBILE",
        "model": "Redmi Note 13 Pro 5G",
        "processor": "Snapdragon 7s Gen 2",
        "exif_keywords": ("2312dra50", "redmi note 13 pro"),
    },
    # PC / Laptop: direct processor/SoC codes
    "I5-12400F": {
        "type": "PC",
        "model": "Mid-Range Desktop PC",
        "processor": "Intel Core i5-12400F",
        "exif_keywords": (),
    },
    "I7-13700K": {
        "type": "PC",
        "model": "Workstation Desktop PC",
        "processor": "Intel Core i7-13700K",
        "exif_keywords": (),
    },
    "R5-5600": {
        "type": "PC",
        "model": "Mainstream Ryzen PC",
        "processor": "AMD Ryzen 5 5600",
        "exif_keywords": (),
    },
    "R7-7800X3D": {
        "type": "PC",
        "model": "High-End Gaming/Workstation PC",
        "processor": "AMD Ryzen 7 7800X3D",
        "exif_keywords": (),
    },
    "M3-PRO": {
        "type": "PC",
        "model": "MacBook Pro 14 M3 Pro",
        "processor": "Apple M3 Pro (12-Core CPU)",
        "exif_keywords": ("macbook", "apple"),
    },
}

WEATHER_MAP = {
    # Bright / hot / sunny (Outdoor)
    "CLR": "Clear sky",
    "SP": "Scorching heat",
    "RNH": "Sunshower (Rain with sunlight)",
    # Cloudy, wind & atmospheric (Outdoor)
    "CLD": "Cloudy",
    "OVC": "Heavy overcast",
    "FG": "Foggy",
    "HZ": "Haze / Dense smoke",
    "DS": "Dust storm (Arid / Middle East)",
    "SS": "Sandstorm",
    "WND": "Windy (Dry strong wind)",
    # Rain & storm (Outdoor)
    "DRZ": "Drizzle",
    "RN": "Rain",
    "RNW": "Windy rain",
    "RNS": "Storm rain",
    "RNT": "Thunderstorm",
    "RNF": "Flood rain",
    # Cold, snow & extreme (Outdoor)
    "SN": "Snowfall",
    "RNSW": "Snow rain",
    "HL": "Hailstorm",
    "ASH": "Volcanic ash fall",
    # Night & Indoor
    "DRK": "Dark / Night (Outdoor)",
    "DRKR": "Dark room (Indoor)",
    "INDR": "Lit room (Indoor)",
}

# Weather codes compatible with bright lighting
BRIGHT_WEATHER = {"CLR", "SP", "RNH", "INDR"}
# Weather codes unlikely under bright glare
DARK_OR_DIM_WEATHER = {
    "DRK", "DRKR",
    "OVC", "FG", "HZ", "DS", "SS",
    "DRZ", "RN", "RNW", "RNS", "RNT", "RNF",
    "HL", "ASH",
}
# Indoor codes: outdoor time-window rules do not apply & environment is INDOOR
INDOOR_WEATHER = {"DRKR", "INDR"}
# Weather codes strictly associated with nighttime (outdoor)
NIGHT_ONLY_WEATHER = {"DRK"}

# Hour ranges combining DAY/NIGHT with AM/PM (inclusive, 24-hour clock)
TIME_OF_DAY_RANGES = {
    "DAY_AM": (6, 11),     # 06:00 AM - 11:59 AM (Morning)
    "DAY_PM": (12, 17),    # 12:00 PM - 05:59 PM (Afternoon)
    "NIGHT_PM": (18, 23),  # 06:00 PM - 11:59 PM (Evening / Night)
    "NIGHT_AM": (0, 5),    # 12:00 AM - 05:59 AM (Late night / Early morning)
}

ROAD_FLAG = {"R1": True, "R0": False}

# Extra devices from the equipment registry (devices.json), if present.
# New devices do not require editing this file — just register them via
# register_device.py (see equipment.py / EQUIPMENT.md).
try:
    import json as _json

    _devices_path = Path(__file__).with_name("devices.json")
    if _devices_path.exists():
        _extra = _json.loads(_devices_path.read_text())
        for _code, _spec in _extra.items():
            DEVICE_MAP[str(_code).upper()] = {
                "type": _spec.get("type", "MOBILE"),
                "model": _spec.get("model", _code),
                "processor": _spec.get("processor", ""),
                "exif_keywords": tuple(_spec.get("exif_keywords", ())),
            }
except Exception:
    pass

# Dominant color codes:
#   K black | W white | X gray | O orange | Y yellow | R red | G green | B blue
BLACK_THRESHOLD = 50      # max channel below this -> black
WHITE_THRESHOLD = 200     # all channels above this and nearly equal -> white
GRAY_TOLERANCE = 20       # channel spread below this -> gray
ORANGE_HUE = (12, 45)     # degrees
YELLOW_HUE = (45, 70)
MIN_SATURATION = 0.45
MIN_VALUE = 0.3


# --------------------------------------------------------------------- Helpers
def dominant_rgb_hex(hex_str: str) -> str:
    """Return dominant color code from #RRGGBB (K/W/X/O/Y/R/G/B), or 'null'."""
    if not isinstance(hex_str, str):
        return NULL
    h = hex_str.strip()
    if len(h) != 7 or not h.startswith("#"):
        return NULL
    try:
        r, g, b = int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)
    except ValueError:
        return NULL

    mx, mn = max(r, g, b), min(r, g, b)
    spread = mx - mn

    if mx < BLACK_THRESHOLD:
        return "K"
    if mn >= WHITE_THRESHOLD and spread < 30:
        return "W"
    if spread < GRAY_TOLERANCE:
        return "X"

    hue, sat, val = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    hue *= 360
    if sat >= MIN_SATURATION and val >= MIN_VALUE:
        if ORANGE_HUE[0] <= hue < ORANGE_HUE[1]:
            return "O"
        if YELLOW_HUE[0] <= hue < YELLOW_HUE[1]:
            return "Y"

    if r > g and r > b:
        return "R"
    if g > r and g > b:
        return "G"
    if b > r and b > g:
        return "B"
    return NULL


def is_valid_date(date_str: str) -> bool:
    """Validate DDMMYYYY as a real calendar date."""
    if len(date_str) != 8 or not date_str.isdigit():
        return False
    try:
        datetime.strptime(date_str, "%d%m%Y")
    except ValueError:
        return False
    return True


def parse_hour(ts: str) -> int | None:
    """Parse HHMM into an hour integer (0..23), or None if invalid."""
    if len(ts) != 4 or not ts.isdigit():
        return None
    hour, minute = int(ts[:2]), int(ts[2:])
    if 0 <= hour <= 23 and 0 <= minute <= 59:
        return hour
    return None


def is_hour_in_range(hour: int, hour_range: tuple[int, int]) -> bool:
    """Check if hour falls within (start, end), supporting midnight wrap-around."""
    start, end = hour_range
    if start <= end:
        return start <= hour <= end
    # Wraps past midnight, e.g. (18, 5) -> 18..23 or 0..5
    return hour >= start or hour <= end


def light_matches_weather(lighting: str, weather: str) -> bool:
    """Check lighting condition (BRIGHT/DIM/DARK) against weather code."""
    if lighting == "DARK" and weather in BRIGHT_WEATHER:
        return False
    if lighting == "BRIGHT" and weather in DARK_OR_DIM_WEATHER:
        return False
    return True  # DIM is unrestricted


def build_qr(device_code, hexes, road, weather, date_str, ts) -> str:
    """Assemble a QR string from individual fields (useful for tests)."""
    return "|".join([device_code, *hexes, road, weather, date_str, ts])


# --------------------------------------------------------------- Main function
def check_qr_photo(
    qr_raw: str,
    photo_rgb: tuple[str, ...] | list[str],
    photo_weather: str,
    photo_lighting: str = "BRIGHT",
    photo_road: bool | None = None,
    photo_time_of_day: str | tuple[int, int] | None = None,
    photo_environment: str | None = None,
    photo_exif: dict | None = None,
    exif_tolerance_minutes: int = 5,
    photo_path: str | Path | None = None,
) -> dict:
    """
    photo_rgb              : HEX_COUNT dominant photo color codes in any order,
                             e.g. ("K", "O", "X")
    photo_weather          : weather code from photo analysis, e.g. "RNH"
    photo_lighting         : "BRIGHT" | "DIM" | "DARK"
    photo_road             : True/False if road presence is known, None to skip check
    photo_time_of_day      : "DAY_AM" | "DAY_PM" | "NIGHT_PM" | "NIGHT_AM",
                             or a V0 (start, end) hour tuple e.g. (18, 5),
                             or None to skip time-of-day check
    photo_environment      : "INDOOR" | "OUTDOOR" (optional cross-check; None to infer from weather)
    photo_exif             : optional dict supplied by external EXIF reader, e.g.
                             {"camera_model": "Realme RMX750", "captured_at": "2026:12:07 09:30:00"}
    exif_tolerance_minutes : allowed time diff (minutes) between QR and external EXIF
    photo_path             : optional JPEG path; EXIF is read from it (Pillow)
                             and used as photo_exif, with the result in
                             the returned "exif_checked" field
    """
    if len(photo_rgb) != HEX_COUNT:
        raise ValueError(f"photo_rgb must contain {HEX_COUNT} color codes")

    exif_checked = None
    if photo_path is not None:
        exif_checked = read_exif_from_path(photo_path)
        if exif_checked is not None:
            photo_exif = exif_checked

    hex_names = [f"hex_{i}" for i in range(1, HEX_COUNT + 1)]
    empty = {
        k: NULL
        for k in [
            "device", "device_info", *hex_names,
            "road", "environment", "weather", "weather_desc", "date", "timestamp",
        ]
    }

    parts = [p.strip() for p in str(qr_raw).split("|")]
    if len(parts) != HEX_COUNT + 5:
        return {"version": VERSION, "consistent": False, "label": "MALFORMED_FORMAT", "detail": empty}

    device_code = parts[0].upper()
    hex_list = parts[1:1 + HEX_COUNT]
    road, weather, date_str, ts = parts[1 + HEX_COUNT:]

    # 1. Device (Direct codes: mobile model or PC processor + optional external EXIF check)
    if device_code in DEVICE_MAP:
        device = device_code
        spec = DEVICE_MAP[device_code]
        device_info = {
            "type": spec["type"],
            "model": spec["model"],
            "processor": spec["processor"],
        }

        if photo_exif is not None and spec["type"] == "MOBILE":
            cam_model = photo_exif.get("camera_model")
            cam_lower = str(cam_model or "").lower()
            keywords = spec.get("exif_keywords", ())
            if not cam_model or not any(kw in cam_lower for kw in keywords):
                device = NULL
                device_info = f"EXIF mismatch (photo: {cam_model or 'No EXIF'})"
    else:
        # Not in the registry. Three honest cases, none of them a
        # mismatch by itself:
        # - "UNKNOWN" (equipment.UNKNOWN_DEVICE): the signer recorded
        #   that the device is unknown — the check is skipped.
        # - No EXIF to compare against: same as a known device, the
        #   check is skipped, not failed.
        # - A code derived from the EXIF itself at signing time:
        #   accept it when the same derivation from this photo's
        #   EXIF agrees; anything else is still "not found".
        if device_code == "UNKNOWN":
            device = device_code
            device_info = "Device unknown — check skipped"
        elif photo_exif is None:
            device = device_code
            device_info = "Device not in registry — check skipped (no EXIF)"
        else:
            cam_model = photo_exif.get("camera_model")
            derived = None
            try:
                from equipment import device_code_from_exif

                derived = device_code_from_exif(cam_model)
            except Exception:  # noqa: BLE001 - fall back to "not found"
                derived = None
            if cam_model and derived == device_code:
                device = device_code
                device_info = {"type": "MOBILE", "model": cam_model, "processor": ""}
            else:
                device = NULL
                device_info = "Device not found"

    # 2. Dominant colors: match each HEX against remaining photo color quota
    #    so a single mismatch does not null out valid slots
    remaining = Counter(x.upper() for x in photo_rgb)
    hex_out = []
    for hx in hex_list:
        dom = dominant_rgb_hex(hx)
        if dom != NULL and remaining[dom] > 0:
            remaining[dom] -= 1
            hex_out.append(dom)
        else:
            hex_out.append(NULL)

    # 3. Road flag & Indoor/Outdoor environment consistency
    road_up = road.upper()
    road_out = road_up if road_up in ROAD_FLAG else NULL
    if road_out != NULL and photo_road is not None and ROAD_FLAG[road_up] != photo_road:
        road_out = NULL

    weather_up = weather.upper()
    env_up = photo_environment.strip().upper() if photo_environment else None
    if env_up is not None and env_up not in {"INDOOR", "OUTDOOR"}:
        raise ValueError("photo_environment must be 'INDOOR', 'OUTDOOR', or None")

    # Indoor photos cannot legitimately have a public road flag R1
    if road_out == "R1" and (weather_up in INDOOR_WEATHER or env_up == "INDOOR"):
        road_out = NULL

    # 4. Date
    date_out = date_str if is_valid_date(date_str) else NULL

    # 5. Timestamp (supports DAY_AM/DAY_PM/NIGHT_PM/NIGHT_AM, V0 tuple, and indoor exemption)
    hour = parse_hour(ts)
    ts_out = ts if hour is not None else NULL

    hour_range: tuple[int, int] | None = None
    tod_up: str | None = None
    if isinstance(photo_time_of_day, tuple):
        hour_range = photo_time_of_day
    elif isinstance(photo_time_of_day, str):
        tod_up = photo_time_of_day.strip().upper().replace(" ", "_")
        if tod_up not in TIME_OF_DAY_RANGES:
            raise ValueError(
                "photo_time_of_day must be 'DAY_AM', 'DAY_PM', 'NIGHT_PM', 'NIGHT_AM', a (start, end) tuple, or None"
            )
        hour_range = TIME_OF_DAY_RANGES[tod_up]

    if (
        ts_out != NULL
        and hour_range is not None
        and weather_up not in INDOOR_WEATHER
        and not is_hour_in_range(hour, hour_range)
    ):
        ts_out = NULL

    # 6. Weather, Environment (INDOOR/OUTDOOR) & Lighting consistency
    photo_weather_up = photo_weather.strip().upper()
    lighting_up = photo_lighting.strip().upper()
    weather_out = weather_up if weather_up in WEATHER_MAP else NULL
    weather_desc = WEATHER_MAP[weather_out] if weather_out != NULL else NULL

    if weather_out != NULL:
        inferred_env = "INDOOR" if weather_out in INDOOR_WEATHER else "OUTDOOR"
        if weather_out != photo_weather_up or not light_matches_weather(lighting_up, weather_out):
            weather_out = NULL
            weather_desc = NULL
        elif tod_up in {"DAY_AM", "DAY_PM"} and weather_out in NIGHT_ONLY_WEATHER:
            weather_out = NULL
            weather_desc = NULL
        elif env_up is not None and env_up != inferred_env:
            weather_out = NULL
            weather_desc = NULL

    if weather_out != NULL:
        environment_out = "INDOOR" if weather_out in INDOOR_WEATHER else "OUTDOOR"
    else:
        environment_out = NULL

    # 6b. Optional external EXIF Date & Timestamp cross-check
    if photo_exif is not None and date_out != NULL and ts_out != NULL:
        raw_dt = photo_exif.get("captured_at")
        captured_at: datetime | None = None
        if isinstance(raw_dt, datetime):
            captured_at = raw_dt
        elif isinstance(raw_dt, str):
            for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                try:
                    captured_at = datetime.strptime(raw_dt.strip(), fmt)
                    break
                except ValueError:
                    continue

        if captured_at is None:
            date_out = NULL
            ts_out = NULL
        else:
            qr_dt = datetime.strptime(f"{date_str}{ts}", "%d%m%Y%H%M")
            diff_minutes = abs((qr_dt - captured_at).total_seconds()) / 60.0
            if diff_minutes > exif_tolerance_minutes:
                if qr_dt.date() != captured_at.date():
                    date_out = NULL
                ts_out = NULL

    # 7. Assemble detail & evaluate overall consistency
    detail = {
        "device": device,
        "device_info": device_info,
        **dict(zip(hex_names, hex_out)),
        "road": road_out,
        "environment": environment_out,
        "weather": weather_out,
        "weather_desc": weather_desc,
        "date": date_out,
        "timestamp": ts_out,
    }

    is_consistent = all(val != NULL for val in detail.values())
    label = "CONSISTENT" if is_consistent else "DATA_ANOMALY"

    return {
        "version": VERSION,
        "consistent": is_consistent,
        "label": label,
        "detail": detail,
        "exif_checked": exif_checked,
    }


# ------------------------------------------------------------------ Quick Test
if __name__ == "__main__":
    qr_valid = build_qr(
        device_code="RMX750",
        hexes=["#0F0D0C", "#B5622A", "#485655"],  # K, O, X
        road="R1",
        weather="RNH",
        date_str="07122026",
        ts="0930",
    )
    res_1 = check_qr_photo(
        qr_raw=qr_valid,
        photo_rgb=("K", "O", "X"),
        photo_weather="RNH",
        photo_lighting="BRIGHT",
        photo_road=True,
        photo_time_of_day="DAY_AM",
        photo_environment="OUTDOOR",
    )
    print("Version:", res_1["version"])
    print("Consistent:", res_1["consistent"])
    print("Label:", res_1["label"])
    print("Details:", res_1["detail"])
