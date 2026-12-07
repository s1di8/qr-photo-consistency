"""Automatic photo analysis — so photo conditions no longer have to be entered manually.

Previously `verify_image.py` / `verify_signed.py` / `make_qr.py` asked for
`--weather`, `--lighting`, `--road`, `--tod`, `--env` to be typed manually.
That was the biggest hole: anyone could type values matching their QR
and pass. This module guesses those conditions from the image itself
(Pillow + numpy, no ML model), with confidence scores.

What is guessed:
- lighting  : BRIGHT / DIM / DARK from mean luminance + sky
- weather   : CLR / CLD / OVC / DRK from the sky (blue, bright, saturated)
- road      : True / False / None from gray pixels in the bottom half
- environment: OUTDOOR / None (OUTDOOR when the sky is detected)
- time_of_day: only from EXIF (time cannot be guessed from brightness
  alone — AM vs PM cannot be told apart from the image)
- device    : only from EXIF (matched against DEVICE_MAP)

This module's honest rule: when unsure, return None, not a guess.
`None` makes the validator skip that check instead of faking a result.
Confidence is printed so the user knows how strong the guess is.

Limitation: this is a color/light heuristic, not a real weather
recognizer. Cloudy vs clear sky, asphalt road vs gray ground, and dark
indoor vs outdoor photos can still be wrong — hence confidence and
None. For higher accuracy, the next step is an ML model / image-analysis
API, not heuristics.
"""
from __future__ import annotations

from pathlib import Path

from equipment import find_device_by_exif
from validator_qr import read_exif_from_path


def _sky_stats(arr):
    """Statistics of the top quarter of the image (sky area)."""
    import numpy as np

    h = arr.shape[0]
    sky = arr[: max(1, h // 4)].astype(float)
    r, g, b = sky[:, :, 0], sky[:, :, 1], sky[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    blueish = ((b > r + 10) & (b > g)).mean()
    bright = (lum > 180).mean()
    mx = sky.max(axis=2)
    mn = sky.min(axis=2)
    with np.errstate(invalid="ignore", divide="ignore"):
        sat = np.where(mx > 0, (mx - mn) / np.where(mx > 0, mx, 1), 0)
    return {
        "blue_ratio": float(blueish),
        "bright_ratio": float(bright),
        "mean_saturation": float(sat.mean()),
    }


def analyze_photo(image_path: str | Path) -> dict:
    import numpy as np
    from PIL import Image

    path = Path(image_path)
    with Image.open(path) as img:
        arr = np.asarray(img.convert("RGB")).astype(float)

    h, w, _ = arr.shape
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    mean_lum = float(lum.mean())
    median_lum = float(np.median(lum))
    mx = arr.max(axis=2)
    mn = arr.min(axis=2)
    with np.errstate(invalid="ignore", divide="ignore"):
        saturation = np.where(mx > 0, (mx - mn) / np.where(mx > 0, mx, 1), 0)
    mean_sat = float(saturation.mean())

    sky = _sky_stats(arr)

    # Gray pixels (asphalt) in the bottom half of the image
    bottom_lum = lum[h // 2:]
    bottom_mx = mx[h // 2:]
    bottom_mn = mn[h // 2:]
    gray_bottom = float(
        (((bottom_mx - bottom_mn) < 20) & (bottom_lum > 60) & (bottom_lum < 180)).mean()
    )

    # --- lighting ---
    if mean_lum < 50:
        lighting, lighting_conf = "DARK", 0.9
    elif mean_lum >= 110 or sky["bright_ratio"] >= 0.6:
        lighting, lighting_conf = "BRIGHT", 0.85
    else:
        lighting, lighting_conf = "DIM", 0.6

    # --- weather ---
    if lighting == "DARK":
        weather, weather_conf = "DRK", 0.7
    elif sky["blue_ratio"] >= 0.25 and sky["bright_ratio"] >= 0.5:
        weather, weather_conf = "CLR", 0.85
    elif sky["blue_ratio"] >= 0.10 and mean_sat >= 0.30:
        weather, weather_conf = "CLR", 0.6
    elif sky["bright_ratio"] >= 0.5 and sky["mean_saturation"] < 0.25:
        weather, weather_conf = "CLD", 0.6
    elif sky["mean_saturation"] < 0.15 and sky["blue_ratio"] < 0.05:
        # Gray / overcast sky: not blue, not bright, low saturation
        weather, weather_conf = "CLD", 0.6
    elif sky["blue_ratio"] >= 0.05:
        weather, weather_conf = "CLD", 0.55
    else:
        weather, weather_conf = None, 0.0

    # --- environment ---
    if sky["blue_ratio"] >= 0.15 or sky["bright_ratio"] >= 0.4:
        environment = "OUTDOOR"
    else:
        environment = None

    # --- road ---
    if gray_bottom >= 0.08:
        road, road_conf = True, 0.75
    elif gray_bottom <= 0.03:
        road, road_conf = False, 0.8
    else:
        road, road_conf = None, 0.0

    # --- time of day & device: EXIF only ---
    exif = read_exif_from_path(path)
    time_of_day = None
    device_code = None
    if exif:
        captured = exif.get("captured_at")
        if captured:
            try:
                hour = int(str(captured).split(" ")[1].split(":")[0])
                if 6 <= hour <= 11:
                    time_of_day = "DAY_AM"
                elif 12 <= hour <= 17:
                    time_of_day = "DAY_PM"
                elif 18 <= hour <= 23:
                    time_of_day = "NIGHT_PM"
                else:
                    time_of_day = "NIGHT_AM"
            except (IndexError, ValueError):
                time_of_day = None
        cam = str(exif.get("camera_model") or "")
        device_code = find_device_by_exif(cam) if cam else None

    return {
        "lighting": lighting,
        "lighting_confidence": lighting_conf,
        "weather": weather,
        "weather_confidence": weather_conf,
        "road": road,
        "road_confidence": road_conf,
        "environment": environment,
        "time_of_day": time_of_day,
        "device_code": device_code,
        "mean_luminance": round(mean_lum, 1),
        "median_luminance": round(median_lum, 1),
        "mean_saturation": round(mean_sat, 2),
        "sky_blue_ratio": round(sky["blue_ratio"], 2),
        "sky_bright_ratio": round(sky["bright_ratio"], 2),
        "sky_saturation": round(sky["mean_saturation"], 2),
        "gray_bottom_ratio": round(gray_bottom, 3),
        "exif": exif,
    }


def auto_context(image_path: str | Path, overrides: dict | None = None) -> dict:
    """Combine automatic analysis + manually entered values.

    `overrides`: explicit values from the CLI (None = not given).
    Manual values win over automatic guesses. If a guess is
    uncertain (None), the field is left None so the validator skips it.
    """
    analysis = analyze_photo(image_path)
    overrides = overrides or {}

    def pick(key: str, fallback=None):
        if overrides.get(key) is not None:
            return overrides[key]
        return analysis.get(key, fallback)

    return {
        "weather": pick("weather"),
        "lighting": pick("lighting"),
        "road": pick("road"),
        "time_of_day": pick("time_of_day"),
        "environment": pick("environment"),
        "device_code": pick("device_code"),
        "analysis": analysis,
    }
