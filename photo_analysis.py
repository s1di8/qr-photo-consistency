"""Analisis foto otomatis — supaya kondisi foto tidak lagi diisi manual.

Sebelumnya `verify_image.py` / `verify_signed.py` / `make_qr.py` meminta
`--weather`, `--lighting`, `--road`, `--tod`, `--env` diketik manual.
Itu lubang terbesar: siapa pun bisa mengetik nilai yang cocok dengan
QR-nya, lalu lolos. Modul ini menebak kondisi itu dari gambarnya
sendiri (Pillow + numpy, tanpa model ML), lengkap dengan confidence.

Yang ditebak:
- lighting  : BRIGHT / DIM / DARK dari luminansi rata-rata + langit
- weather   : CLR / CLD / OVC / DRK dari langit (biru, terang, jenuh)
- road      : True / False / None dari piksel abu-abu di setengah bawah
- environment: OUTDOOR / None (OUTDOOR kalau langit terdeteksi)
- time_of_day: hanya dari EXIF (jam tidak bisa ditebak dari terang
  saja — siang AM vs PM tidak bisa dibedakan dari gambar)
- device    : hanya dari EXIF (dicocokkan ke DEVICE_MAP)

Aturan jujur modul ini: kalau tidak yakin, kembalikan None, bukan
tebakan. `None` membuat validator melewati cek itu, bukan memalsukan
hasil. Confidence dicetak supaya pemakai tahu seberapa kuat tebakannya.

Batasan: ini heuristik warna/cahaya, bukan pengenal cuaca beneran.
Langit mendung vs cerah, jalan aspal vs tanah abu-abu, dan foto
indoor vs outdoor gelap masih bisa salah — makanya ada confidence
dan None. Untuk akurasi lebih tinggi, langkah berikutnya adalah
model ML / API analisis gambar, bukan heuristik.
"""
from __future__ import annotations

from pathlib import Path

from validator_qr import DEVICE_MAP, read_exif_from_path


def _sky_stats(arr):
    """Statistik seperempat atas gambar (daerah langit)."""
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

    # Piksel abu-abu (aspal) di setengah bawah gambar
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
        # Langit abu-abu / mendung: tidak biru, tidak terang, jenuh rendah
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

    # --- time of day & device: hanya dari EXIF ---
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
        cam = str(exif.get("camera_model") or "").lower()
        if cam:
            for code, spec in DEVICE_MAP.items():
                if any(kw in cam for kw in spec.get("exif_keywords", ())):
                    device_code = code
                    break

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
    """Gabungkan analisis otomatis + nilai yang diketik manual.

    `overrides`: nilai eksplisit dari CLI (None = tidak diisi).
    Nilai manual menang atas tebakan otomatis. Kalau tebakan tidak
    yakin (None), field itu dibiarkan None supaya validator melewatinya.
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
