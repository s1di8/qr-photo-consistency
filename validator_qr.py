```python
"""
QR photo consistency validator.

QR format (HEX_COUNT = 3 -> 8 fields):
    <device_code>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>

Note: This checks CONSISTENCY (QR content vs. photo context), not authenticity.
"""
from __future__ import annotations

import colorsys
from collections import Counter
from datetime import datetime
from pathlib import Path

try:
    from PIL import ExifTags, Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

NULL = "null"

# Number of HEX color slots in the QR string. Change as needed (e.g., 2, 4, etc.).
HEX_COUNT = 3

# ---------------------------------------------------------------- Reference data
DEVICE_MAP = {
    # Mobile devices (HP): pakai kode model langsung yang umum dikenal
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
    # PC / Laptop: langsung pakai kode otak (CPU/SoC) biar langsung kebaca
    "I5-12400F": {
        "type": "PC",
        "model": "PC Mid-Range",
        "processor": "Intel Core i5-12400F + NVIDIA RTX 3060",
        "exif_keywords": (),
    },
    "I7-13700K": {
        "type": "PC",
        "model": "PC Workstation",
        "processor": "Intel Core i7-13700K + NVIDIA RTX 4070",
        "exif_keywords": (),
    },
    "R5-5600": {
        "type": "PC",
        "model": "PC Ryzen Mainstream",
        "processor": "AMD Ryzen 5 5600 + Radeon RX 6600",
        "exif_keywords": (),
    },
    "R7-7800X3D": {
        "type": "PC",
        "model": "PC High-End",
        "processor": "AMD Ryzen 7 7800X3D + NVIDIA RTX 4080",
        "exif_keywords": (),
    },
    "M3-PRO": {
        "type": "PC",
        "model": "MacBook Pro 14 M3 Pro",
        "processor": "Apple M3 Pro (12-Core CPU / 18-Core GPU)",
        "exif_keywords": ("macbook", "apple"),
    },
}

WEATHER_MAP = {
    # Bright / sunny
    "CLR": "Cerah",
    "RNH": "Hujan tapi panas (hujan ada cahaya matahari)",
    # Cloudy & atmospheric
    "CLD": "Berawan",
    "OVC": "Mendung tebal",
    "FG": "Kabut",
    "DS": "Badai debu (Dust storm)",
    # Rain & extreme
    "DRZ": "Gerimis",
    "RN": "Hujan",
    "RNW": "Hujan angin",
    "RNS": "Hujan badai",
    "RNSW": "Hujan salju",
    "RNF": "Hujan banjir",
    # Dark / indoor (opsional tetap disimpan untuk indoor exemption)
    "DRK": "Gelap / Malam",
    "DRKR": "Gelap dalam ruangan (Indoor)",
}

# Weather codes compatible with bright lighting (termasuk hujan panas / sunshower)
BRIGHT_WEATHER = {"CLR", "RNH"}
# Weather codes unlikely under bright glare
DARK_OR_DIM_WEATHER = {
    "DRK", "DRKR",
    "OVC", "FG", "DS",
    "DRZ", "RN", "RNW", "RNS", "RNF",
}
# Indoor codes: outdoor time-window rules do not apply
INDOOR_WEATHER = {"DRKR"}
# Weather codes strictly associated with nighttime (outdoor)
NIGHT_ONLY_WEATHER = {"DRK"}

# Hour ranges combining DAY/NIGHT with AM/PM (inclusive, 24-hour clock)
TIME_OF_DAY_RANGES = {
    "DAY_AM": (6, 11),     # 06:00 AM - 11:59 AM (Pagi)
    "DAY_PM": (12, 17),    # 12:00 PM - 05:59 PM (Siang - Sore)
    "NIGHT_PM": (18, 23),  # 06:00 PM - 11:59 PM (Malam)
    "NIGHT_AM": (0, 5),    # 12:00 AM - 05:59 AM (Dini hari)
}

ROAD_FLAG = {"R1": True, "R0": False}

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


def extract_photo_exif(photo_path: str | Path) -> dict:
    """
    Auto-extract camera Make/Model and capture DateTime from photo EXIF metadata.
    Requires Pillow (`pip install pillow`).
    """
    if not HAS_PIL:
        raise RuntimeError("Pillow belum terinstall. Jalankan: pip install pillow")

    path = Path(photo_path)
    if not path.is_file():
        raise FileNotFoundError(f"File foto tidak ditemukan: {path}")

    with Image.open(path) as img:
        raw_exif = img.getexif()

    if not raw_exif:
        return {"has_exif": False, "camera_model": None, "captured_at": None}

    exif_named = {ExifTags.TAGS.get(k, k): v for k, v in raw_exif.items()}
    make = str(exif_named.get("Make", "")).strip()
    model = str(exif_named.get("Model", "")).strip()
    camera_model = f"{make} {model}".strip() or None

    dt_raw = exif_named.get("DateTimeOriginal") or exif_named.get("DateTime")
    captured_at = None
    if isinstance(dt_raw, str):
        try:
            captured_at = datetime.strptime(dt_raw.strip(), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            captured_at = None

    return {
        "has_exif": True,
        "camera_model": camera_model,
        "captured_at": captured_at,
    }


# --------------------------------------------------------------- Main function
def check_qr_photo(
    qr_raw: str,
    photo_rgb: tuple[str, ...] | list[str],
    photo_weather: str,
    photo_lighting: str = "BRIGHT",
    photo_road: bool | None = None,
    photo_time_of_day: str | None = None,
    photo_path: str | Path | None = None,
    exif_tolerance_minutes: int = 5,
) -> dict:
    """
    photo_rgb              : HEX_COUNT dominant photo color codes in any order,
                             e.g. ("K", "O", "X")
    photo_weather          : weather code from photo analysis, e.g. "DRK"
    photo_lighting         : "BRIGHT" | "DIM" | "DARK"
    photo_road             : True/False if road presence is known, None to skip check
    photo_time_of_day      : "DAY_AM" | "DAY_PM" | "NIGHT_PM" | "NIGHT_AM"
                             (None to skip time-of-day check)
    photo_path             : optional path to image file for automatic EXIF check
    exif_tolerance_minutes : allowed time diff (minutes) between QR and photo EXIF
    """
    if len(photo_rgb) != HEX_COUNT:
        raise ValueError(f"photo_rgb must contain {HEX_COUNT} color codes")

    hex_names = [f"hex_{i}" for i in range(1, HEX_COUNT + 1)]
    empty = {
        k: NULL
        for k in ["device", "device_info", *hex_names, "road", "weather", "date", "timestamp"]
    }

    parts = [p.strip() for p in str(qr_raw).split("|")]
    if len(parts) != HEX_COUNT + 5:
        return {"consistent": False, "label": "MALFORMED_FORMAT", "detail": empty}

    device_code = parts[0].upper()
    hex_list = parts[1:1 + HEX_COUNT]
    road, weather, date_str, ts = parts[1 + HEX_COUNT:]

    # 0. Optional auto EXIF extraction from actual photo file
    exif_data = extract_photo_exif(photo_path) if photo_path is not None else None

    # 1. Device (Kode langsung: model HP atau jenis otak PC + auto EXIF check)
    if device_code in DEVICE_MAP:
        device = device_code
        device_info = DEVICE_MAP[device_code]

        if exif_data is not None and device_info["type"] == "MOBILE":
            cam_lower = (exif_data["camera_model"] or "").lower()
            keywords = device_info.get("exif_keywords", ())
            if not exif_data["has_exif"] or not any(kw in cam_lower for kw in keywords):
                device = NULL
                device_info = f"EXIF mismatch (foto: {exif_data['camera_model'] or 'No EXIF'})"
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

    # 3. Road flag
    road_up = road.upper()
    road_out = road_up if road_up in ROAD_FLAG else NULL
    if road_out != NULL and photo_road is not None and ROAD_FLAG[road_up] != photo_road:
        road_out = NULL

    # 4. Date
    date_out = date_str if is_valid_date(date_str) else NULL

    # 5. Timestamp (supports DAY_AM/DAY_PM/NIGHT_PM/NIGHT_AM and indoor exemption)
    hour = parse_hour(ts)
    ts_out = ts if hour is not None else NULL
    weather_up = weather.upper()
    tod_up = photo_time_of_day.strip().upper().replace(" ", "_") if photo_time_of_day else None

    if tod_up is not None and tod_up not in TIME_OF_DAY_RANGES:
        raise ValueError(
            "photo_time_of_day must be 'DAY_AM', 'DAY_PM', 'NIGHT_PM', 'NIGHT_AM', or None"
        )

    if (
        ts_out != NULL
        and tod_up is not None
        and weather_up not in INDOOR_WEATHER
        and not is_hour_in_range(hour, TIME_OF_DAY_RANGES[tod_up])
    ):
        ts_out = NULL

    # 6. Weather & Lighting consistency
    photo_weather_up = photo_weather.strip().upper()
    lighting_up = photo_lighting.strip().upper()
    weather_out = weather_up if weather_up in WEATHER_MAP else NULL
    if weather_out != NULL:
        if weather_out != photo_weather_up or not light_matches_weather(lighting_up, weather_out):
            weather_out = NULL
        elif tod_up in {"DAY_AM", "DAY_PM"} and weather_out in NIGHT_ONLY_WEATHER:
            weather_out = NULL

    # 6b. Auto EXIF Date & Timestamp cross-check (jika photo_path diberikan)
    if exif_data is not None and date_out != NULL and ts_out != NULL:
        captured_at = exif_data["captured_at"]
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
        "weather": weather_out,
        "date": date_out,
        "timestamp": ts_out,
    }

    is_consistent = all(val != NULL for val in detail.values())
    label = "CONSISTENT" if is_consistent else "INCONSISTENT"

    result = {
        "consistent": is_consistent,
        "label": label,
        "detail": detail,
    }
    if exif_data is not None:
        result["exif_checked"] = {
            "has_exif": exif_data["has_exif"],
            "camera_model": exif_data["camera_model"],
            "captured_at": exif_data["captured_at"].isoformat() if exif_data["captured_at"] else None,
        }
    return result


# ------------------------------------------------------------------ Quick Test
if __name__ == "__main__":
    # Contoh 1: Semua konsisten (HP Realme RMX750, pagi cerah jam 10:45 AM di jalan raya)
    qr_valid = build_qr(
        device_code="RMX750",
        hexes=["#1A1A1A", "#FFA500", "#808080"],  # K, O, X
        road="R1",
        weather="CLR",
        date_str="07122026",
        ts="1045",
    )
    res_1 = check_qr_photo(
        qr_raw=qr_valid,
        photo_rgb=("O", "K", "X"),
        photo_weather="CLR",
        photo_lighting="BRIGHT",
        photo_road=True,
        photo_time_of_day="DAY_AM",
    )
    print("Test 1 (Valid RMX750 DAY_AM):", res_1)

    # Contoh 2: PC langsung kebaca otaknya (I7-13700K) + Indoor (DRKR)
    qr_indoor = build_qr(
        device_code="I7-13700K",
        hexes=["#111111", "#EEEEEE", "#333333"],  # K, W, K
        road="R0",
        weather="DRKR",
        date_str="07122026",
        ts="1430",  # 02:30 PM tapi indoor gelap
    )
    res_2 = check_qr_photo(
        qr_raw=qr_indoor,
        photo_rgb=("K", "W", "K"),
        photo_weather="DRKR",
        photo_lighting="DARK",
        photo_road=False,
        photo_time_of_day="NIGHT_PM",  # Diabaikan karena DRKR ada di INDOOR_WEATHER
    )
    print("Test 2 (PC I7-13700K Indoor):", res_2)

    # Contoh 3: Tidak konsisten (Foto DAY_AM, tapi QR jam 02:15 PM / 14:15)
    qr_mismatch = build_qr(
        device_code="SM-S928",
        hexes=["#1A1A1A", "#FFA500", "#808080"],  # K, O, X
        road="R1",
        weather="CLR",
        date_str="07122026",
        ts="1415",
    )
    res_3 = check_qr_photo(
        qr_raw=qr_mismatch,
        photo_rgb=("O", "K", "X"),
        photo_weather="CLR",
        photo_lighting="BRIGHT",
        photo_road=True,
        photo_time_of_day="DAY_AM",
    )
    print("Test 3 (Mismatch DAY_AM vs 14:15 PM):", res_3)
```
