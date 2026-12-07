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

## Devices already in devices.json

| Code | Type | Model |
|---|---|---|
| `GP8P` | MOBILE | Google Pixel 8 Pro |
| `IPH16PM` | MOBILE | iPhone 16 Pro Max |
| `EOSR5` | CAMERA | Canon EOS R5 |
| `A7IV` | CAMERA | Sony Alpha 7 IV |

Plus the 10 built-in devices: `RMX750`, `SM-A546`, `SM-S928`,
`IPH15PM`, `RN13P`, `I5-12400F`, `I7-13700K`, `R5-5600`,
`R7-7800X3D`, `M3-PRO`.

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
- A duplicate device code in `devices.json` overwrites the built-in
  device — be careful overwriting an existing code.
- This registry proves that the claimed device is on the list,
  not that the photo was really taken with that device —
  that is the job of EXIF + the V2 signature.
