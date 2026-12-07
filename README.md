# QR Photo Consistency Validator

Attach a QR code to a photo. Scan the QR later and find out whether the
photo still matches: **REAL**, **FAKE**, or **UNCERTAIN**.

The long-term goal is a simple way to tell a real photo from an edited or
AI-generated one. The current version checks two things: that the QR's
metadata is logically consistent with the photo's conditions (V1), and —
in the signed V2 format — that neither the photo nor the QR has been
tampered with since signing.

## Quick start — just two commands

```bash
python3 buat.py photo.jpg              # pic becomes QR (photo.qr.png + photo.qr.txt)
python3 cek.py photo.jpg photo.qr.png  # REAL / FAKE / UNCERTAIN
```

`buat.py` creates a signed V2 QR by default and re-checks it with `cek.py`
right away. `cek.py` accepts the image as a local file or a URL, and the QR
as a PNG/JPG file, a URL, a `.txt` file, or raw text. V1 and V2 are detected
automatically and the public key is found on its own. Exit code is 0 only
for REAL. Add `--detail` to see the full check output.

Details of the full upload flow are in `QR_GUIDE.md`; the signed format is
documented in `SIGNED_V2.md`; devices are documented in `EQUIPMENT.md`.

## How it works

Two layers, both checked by `cek.py`:

**V1 — logical consistency.** The QR carries metadata about the photo:
device, three dominant colors, road visible or not, weather, date, and
shooting time. The verifier compares that metadata against the photo
itself. Photo conditions are detected automatically from the image
(`photo_analysis.py` — lighting, weather, road, outdoor/indoor), with
date/time/device taken from EXIF when present. Manual values can override
the automatic ones.

**V2 — signed.** The QR additionally carries a SHA-256 hash and a
perceptual hash (pHash) of the image, plus an Ed25519 signature over the
whole payload. Verification checks the signature first, then the hashes:

- SHA-256 matches → the exact original file.
- SHA-256 differs but pHash distance ≤ 8 → the same photo, re-encoded or
  resized (recompression changes pixels, not content).
- pHash distance > 8, or a bad signature → FAKE.

So V1 answers "does this QR describe this photo?", V2 answers "is this
photo and this QR the ones that were signed?".

## QR formats

### V1 (unsigned)

```
<device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
```

Example: `RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030`

| Field | Meaning |
|---|---|
| `device` | Device code, must exist in the device registry |
| `hex_1..hex_3` | Dominant photo colors, `#RRGGBB` |
| `R1` / `R0` | Road visible / no road visible |
| `weather` | Weather code (see below) |
| `DDMMYYYY` | Valid calendar date |
| `HHMM` | 24-hour time |

### V2 (signed, current)

```
V2|<V1 payload>|<sha256>|<phash>|<base64url signature>
```

Signed message: `<V1 payload>|<sha256>|<phash>`. Older V2 codes without
the pHash field are still accepted. Keys are Ed25519; the public key is
looked up as `public.pem` in the current folder, then in the repo folder,
then the repo's `demo-public.pem`.

## Features

- **One-command flow** — `buat.py` / `cek.py`, no flags required.
- **Automatic photo analysis** — lighting (BRIGHT/DIM/DARK), weather,
  road detection, and outdoor detection from the image itself; EXIF for
  date, time, and device. Unsure fields are skipped instead of guessed.
- **Tamper-proof hashes** — SHA-256 for exact matches plus a 64-bit
  perceptual hash that survives JPEG re-encoding and resizing.
- **QR scanning** — verify straight from a QR picture with `--qr-image`
  (local file or URL), no need to type the QR text.
- **URL verification** — check an image straight from its destination URL
  (`--url` on the verify scripts, or a URL as the image argument to
  `cek.py`).
- **Device registry** — 15 devices (10 built in + 5 in `devices.json`).
  Add a new one without touching validator code:
  `python3 register_device.py --code GP8P --model "Google Pixel 8 Pro" ...`
  EXIF camera models are matched to the registry automatically.
- **30 tests, all passing** — V1, photo analysis, equipment, QR scan,
  and the simple `buat.py`/`cek.py` flow.

## Installation

```bash
python3 -m venv ~/.venv-qr
~/.venv-qr/bin/pip install -r requirements.txt
```

Requirements: Python 3.9+, Pillow, qrcode, cryptography, numpy,
opencv-python-headless (see `requirements.txt`).

## Usage

| Command | What it does |
|---|---|
| `python3 buat.py photo.jpg` | Create a signed V2 QR (`photo.qr.png` + `photo.qr.txt`), self-checked |
| `python3 buat.py photo.jpg --v1` | Same, but an unsigned V1 QR |
| `python3 cek.py photo.jpg photo.qr.png` | One-line verdict: REAL / FAKE / UNCERTAIN |
| `python3 cek.py <image-url> <qr-url>` | Same check, everything from URLs |
| `python3 make_qr.py --image photo.jpg` | Create a V1 QR (older script) |
| `python3 sign_qr.py --image photo.jpg` | Create a signed V2 QR (older script) |
| `python3 verify_image.py --image photo.jpg --qr "..."` | Check a V1 QR in detail |
| `python3 verify_signed.py --image photo.jpg --qr "..."` | Check a V2 QR in detail |
| `python3 verify_signed.py --url <image-url> --qr-image <qr-url>` | Check both from URLs |
| `python3 register_device.py --code X --model "..." ...` | Add a device to the registry |

## Weather codes

Weather metadata uses an Object + Modifier code structure. Common codes:

| Code | Meaning |
|---|---|
| `CLR` | Clear |
| `CLD` | Cloudy |
| `DRK` | Dark / night |
| `DRKR` | Dark indoor (room) |
| `RN` | Rain |
| `STM` | Thunderstorm |
| `WT` | Snow |

Full list (fog, drizzle, smoke, volcanic ash rain, and more) lives in
`validator_qr.py`.

## Color classification

Dominant colors are classified from RGB into HSV categories (black, white,
gray, orange, yellow, red, green, blue) with configurable thresholds at
the top of `validator_qr.py`. Classification is heuristic and coarse —
it is one signal among several, not a verdict on its own.

## Limitations — read this

- **V1 checks logical consistency, not authenticity.** A matching QR
  means the metadata fits the photo, not that the photo is real.
- **V2 proves origin and integrity, not reality.** A signature proves
  whoever held the private key signed this photo. If that person signs
  an AI-generated image, verification still passes.
- **No trusted key registry (yet).** Anyone can generate a keypair and
  sign anything. There is no key ID, expiry, or revocation.
- **Photo analysis is heuristic**, not a ML model — it can be unsure,
  and then it skips the check instead of guessing.
- **No AI-generation detection, C2PA, watermark, or forensic analysis.**
- The QR lives next to the image; nothing is embedded in the image file
  itself.
- `sign_qr.py` silently generates a new keypair if the private-key path
  does not exist — a typo can create a new identity. Keep `private.pem`
  safe; it is git-ignored and must never be shared or pushed.

## Tests

```bash
~/.venv-qr/bin/python -m unittest discover   # 23 tests
~/.venv-qr/bin/python "Unit test Qr.py"       # 7 V1 tests
```

## Versioning

- **V0** — baseline reference implementation (8-field payload, stdlib only).
- **V1** — EXIF support, automatic photo conditions, device registry.
- **V2** — Ed25519-signed QR with SHA-256 image hash.
- **V2.1 (current)** — adds pHash so re-encoded/resized copies still
  verify, plus QR scanning and URL verification.
- **V3** — not started yet.

## Project status

Current version: **V2.1** · Language: Python 3.9+ · License: see repo
