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

NULL = "null"

# Number of HEX color slots in the QR string. Change as needed (e.g., 2, 4, etc.).
HEX_COUNT = 3

# ---------------------------------------------------------------- Reference data
DEVICE_MAP = {
    "SmGHf": "Rmx750",
}

WEATHER_MAP = {
    # Bright / hot
    "CLR": "Clear",
    "SP": "Scorching",
    # Dark / night / indoor
    "DRK": "Dark",
    "DRKR": "Dark indoor",       # DRK + R (room)
    "DRKN": "Night rain",
    "DRKTM": "Night thunderstorm",
    # Cloudy / dim / hazy
    "CLD": "Cloudy",
    "CLDB": "Heavy overcast",
    "CLFG": "Foggy",
    "SK": "Thick smoke",         # Smoke, denser than CLFG
    # Rain & wind
    "RN": "Rain",
    "RNZ": "Drizzle",
    "RNYX": "Rain with wind",
    "RNZX": "Storm rain",
    "RNWT": "Snow rain",
    # Extreme / other
    "RVC": "Volcanic ash rain",
    "RFRN": "Acid rain",
    "STM": "Thunderstorm",
    "WT": "Snow",                # White
}

# Weather codes compatible with bright lighting
BRIGHT_WEATHER = {"CLR", "SP"}
# Weather codes unlikely under bright glare (adjust as needed)
DARK_OR_DIM_WEATHER = {
    "DRK", "DRKR", "DRKN", "DRKTM",
    "CLDB", "SK", "RN", "RNYX", "RNZX", "STM", "RVC",
}
# Indoor codes: outdoor time-window rules do not apply
INDOOR_WEATHER = {"DRKR"}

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
    photo_hour_range: tuple[int, int] | None = None,
) -> dict:
    """
    photo_rgb        : HEX_COUNT dominant photo color codes in any order,
                       e.g. ("K", "O", "X")
    photo_weather    : weather code from photo analysis, e.g. "DRK"
    photo_lighting   : "BRIGHT" | "DIM" | "DARK"
    photo_road       : True/False if road presence is known, None to skip check
    photo_hour_range : expected hour window, e.g. (6, 17) for daytime or
                       (18, 5) for night wrapping past midnight
    """
    if len(photo_rgb) != HEX_COUNT:
        raise ValueError(f"photo_rgb must contain {HEX_COUNT} color codes")

    hex_names = [f"hex_{i}" for i in range(1, HEX_COUNT + 1)]
    empty = {
        k: NULL
        for k in ["device", *hex_names, "road", "weather", "date", "timestamp"]
    }

    parts = [p.strip() for p in str(qr_raw).split("|")]
    if len(parts) != HEX_COUNT + 5:
        return {"consistent": False, "label": "MALFORMED_FORMAT", "detail": empty}

    device_code = parts[0]
    hex_list = parts[1:1 + HEX_COUNT]
    road, weather, date_str, ts = parts[1 + HEX_COUNT:]

    # 1. Device
    device = device_code if device_code in DEVICE_MAP else NULL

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

    # 5. Timestamp (supports midnight-crossing ranges and indoor exemption)
    hour = parse_hour(ts)
    ts_out = ts if hour is not
  
