# Equipment — Device List

Previously all devices were hardcoded in `DEVICE_MAP` inside
`validator_qr.py` (10 devices). A new phone or camera was not recognized,
and adding one device meant editing validator code.

Now the device list lives in `devices.json`, managed via
`equipment.py` / `register_device.py`. The validator, `make_qr`,
`sign_qr`, and `photo_analysis` all read the same list.

## See the recognized devices

```bash
python3 register_device.py --list
```

## Add a new device

```bash
python3 register_device.py --add GP8P --type MOBILE \
    --model "Google Pixel 8 Pro" --processor "Google Tensor G3" \
    --keywords "pixel 8 pro,google pixel 8 pro"
```

- `--add`: device code, letters/digits/dash, max 12 characters, e.g. `GP8P`
- `--type`: `MOBILE` | `PC` | `CAMERA`
- `--model`: model name shown in validation results
- `--processor`: processor / SoC (may be empty)
- `--keywords`: EXIF keywords, comma-separated — used to match
  the EXIF `camera_model` to this device code.
  If a photo's EXIF says "Google Pixel 8 Pro", the device is recognized
  as `GP8P` without typing it manually.
- `--force`: overwrite a device whose code already exists

## Remove a device

```bash
python3 register_device.py --remove GP8P
```

Only devices in `devices.json` can be removed;
the 10 built-in devices in `validator_qr.py` cannot be removed from here.

## Devices in devices.json

52 devices (2021–2026 expansion, Dec 2026): popular Indonesian-market
phones — Samsung, Xiaomi/Redmi/Poco, Oppo, Vivo, Realme (incl. narzo 50 5G),
Infinix, iPhone, Google Pixel, Tecno — plus PC CPUs. PCs are identified by
CPU only, never GPU.

| Code | Type | Model | Processor |
|---|---|---|---|
| `22101316G` | MOBILE | Xiaomi Redmi Note 12 Pro 5G | MediaTek Dimensity 1080 |
| `23090RA98G` | MOBILE | Xiaomi Redmi Note 13 Pro+ 5G | MediaTek Dimensity 7200 Ultra |
| `23108RN04Y` | MOBILE | Xiaomi Redmi 13C | MediaTek Helio G85 |
| `2311DRK48G` | MOBILE | Xiaomi Poco X6 Pro 5G | MediaTek Dimensity 8300 Ultra |
| `23127PN0CG` | MOBILE | Xiaomi 14 | Qualcomm Snapdragon 8 Gen 3 |
| `24069PC21G` | MOBILE | Xiaomi Poco F6 | Qualcomm Snapdragon 8s Gen 3 |
| `24090RA29G` | MOBILE | Xiaomi Redmi Note 14 Pro 5G | MediaTek Dimensity 7300 Ultra |
| `A7IV` | CAMERA | Sony Alpha 7 IV | Sony BIONZ XR |
| `APPLE-M1` | PC | Apple M1 | Apple M1 |
| `APPLE-M4` | PC | Apple M4 | Apple M4 |
| `CK7N` | MOBILE | Tecno Camon 20 Pro | MediaTek Helio G99 |
| `CPH2495` | MOBILE | Oppo A78 5G | MediaTek Dimensity 700 |
| `CPH2531` | MOBILE | Oppo Reno10 5G | MediaTek Dimensity 7050 |
| `CPH2599` | MOBILE | Oppo Reno11 5G | MediaTek Dimensity 7050 |
| `CPH2625` | MOBILE | Oppo Reno12 5G | MediaTek Dimensity 7300 Energy |
| `CPH2651` | MOBILE | Oppo Find X8 | MediaTek Dimensity 9400 |
| `EOSR5` | CAMERA | Canon EOS R5 | Canon DIGIC X |
| `GP8P` | MOBILE | Google Pixel 8 Pro | Google Tensor G3 |
| `GP9P` | MOBILE | Google Pixel 9 Pro | Google Tensor G4 |
| `I3-12100F` | PC | Intel Core i3-12100F | Intel Core i3-12100F |
| `I9-14900K` | PC | Intel Core i9-14900K | Intel Core i9-14900K |
| `IPH13` | MOBILE | iPhone 13 | Apple A15 Bionic |
| `IPH14PM` | MOBILE | iPhone 14 Pro Max | Apple A16 Bionic |
| `IPH15` | MOBILE | iPhone 15 | Apple A16 Bionic |
| `IPH16` | MOBILE | iPhone 16 | Apple A18 |
| `IPH16PM` | MOBILE | iPhone 16 Pro Max | Apple A18 Pro |
| `IPH17PM` | MOBILE | iPhone 17 Pro Max | Apple A19 Pro |
| `R5-7600X` | PC | AMD Ryzen 5 7600X | AMD Ryzen 5 7600X |
| `R7-9800X3D` | PC | AMD Ryzen 7 9800X3D | AMD Ryzen 7 9800X3D |
| `R9-9950X` | PC | AMD Ryzen 9 9950X | AMD Ryzen 9 9950X |
| `RMX3571` | MOBILE | Realme narzo 50 5G | MediaTek Dimensity 810 |
| `RMX3710` | MOBILE | Realme C55 | MediaTek Helio G88 |
| `RMX3741` | MOBILE | Realme 11 Pro+ 5G | MediaTek Dimensity 7050 |
| `RMX3840` | MOBILE | Realme 12 Pro+ 5G | Qualcomm Snapdragon 7s Gen 2 |
| `RMX3851` | MOBILE | Realme GT 6 | Qualcomm Snapdragon 8s Gen 3 |
| `SM-A346` | MOBILE | Samsung Galaxy A34 5G | MediaTek Dimensity 1080 |
| `SM-A356` | MOBILE | Samsung Galaxy A35 5G | Exynos 1380 |
| `SM-A556` | MOBILE | Samsung Galaxy A55 5G | Exynos 1480 |
| `SM-A566` | MOBILE | Samsung Galaxy A56 5G | Exynos 1580 |
| `SM-S711` | MOBILE | Samsung Galaxy S23 FE | Exynos 2200 |
| `SM-S918` | MOBILE | Samsung Galaxy S23 Ultra | Snapdragon 8 Gen 2 |
| `SM-S938` | MOBILE | Samsung Galaxy S25 Ultra | Qualcomm Snapdragon 8 Elite |
| `U7-265K` | PC | Intel Core Ultra 7 265K | Intel Core Ultra 7 265K |
| `V2249` | MOBILE | Vivo Y27 | MediaTek Helio G85 |
| `V2250` | MOBILE | Vivo V29 5G | Qualcomm Snapdragon 778G |
| `V2309` | MOBILE | Vivo X100 Pro | MediaTek Dimensity 9300 |
| `V2318` | MOBILE | Vivo V30 5G | Qualcomm Snapdragon 7 Gen 3 |
| `V2348` | MOBILE | Vivo V40 5G | Qualcomm Snapdragon 7 Gen 3 |
| `X6731` | MOBILE | Infinix Zero 30 5G | MediaTek Dimensity 8020 |
| `X6833B` | MOBILE | Infinix Note 30 | MediaTek Helio G99 |
| `X6837` | MOBILE | Infinix Hot 40 Pro | MediaTek Helio G99 |
| `X6853` | MOBILE | Infinix Note 40 | MediaTek Helio G99 Ultimate |

Plus the 10 built-in devices: `RMX750`, `SM-A546`, `SM-S928`,
`IPH15PM`, `RN13P`, `I5-12400F`, `I7-13700K`, `R5-5600`,
`R7-7800X3D`, `M3-PRO` — 62 devices in total.

## How it works

1. `validator_qr.py` loads `devices.json` on import and merges it
   into `DEVICE_MAP` (devices.json wins on duplicate codes).
2. `equipment.py` provides `load_devices()`,
   `find_device_by_exif()`, `register_device()`, `remove_device()`,
   and `list_devices()` — used by `photo_analysis.py` to guess
   the device from EXIF.
3. `devices.json` is data, not code — so adding a device does not
   require changing the validator, and does not need a new release.

## Limitations

- The EXIF `camera_model` must contain one of the keywords for the
  device to be recognized automatically; otherwise the device must
  be entered manually (`--device`).
- EXIF form is verified for Samsung (SM-code), iPhone and Pixel
  (marketing name), and Xiaomi/Redmi/Poco (marketing name). For
  Oppo / Realme / Vivo / Infinix / Tecno the keywords include BOTH
  the model code and the marketing name, because the exact EXIF
  form was not directly verified per model — a one-photo-per-brand
  EXIF check would settle it.
- A duplicate device code in `devices.json` overwrites the built-in
  device — be careful overwriting an existing code.
- This registry proves that the claimed device is on the list,
  not that the photo was really taken with that device —
  that is the job of EXIF + the V2 signature.
