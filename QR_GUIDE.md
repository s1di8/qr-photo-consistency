# QR for Every Uploaded Image

## The easiest way — just two commands

```bash
python3 create.py photo.jpg              # pic becomes QR (photo.qr.png + photo.qr.txt)
python3 check.py photo.jpg photo.qr.png  # REAL / FAKE / UNCERTAIN
```

`create.py` creates a signed V2 QR (keys are created automatically
if missing). `check.py` accepts an image file or URL, and a QR as a PNG
file, URL, .txt file, or raw text — V1/V2 are detected automatically,
and the public key is found on its own. Add `--detail` to see the
full check output. Each step is detailed below; the older scripts
(`make_qr.py`, `sign_qr.py`, `verify_image.py`, `verify_signed.py`)
still work.

## The idea, briefly

Images and their backgrounds differ, and so do the results. The QR stores
that image's metadata — device, 3 dominant colors, road present/absent,
weather, date, time — in V1 format:

```
<device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
```

Example, the rice harvest image:
```
RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030
```
Meaning: device RMX750, gold (O), blue (B), dark brown (R) colors,
no road (R0), clear weather (CLR), 07-12-2026 at 10:30.

## Automatic photo analysis (new)

Since this update, weather, lighting, road, environment, device, and time
no longer need to be typed manually — they are guessed automatically from
the image (`photo_analysis.py`, Pillow + numpy, no ML model):

```bash
# No manual flags at all:
python3 make_qr.py --image photo.jpg --output photo.qr.png
python3 verify_image.py --image photo.jpg --qr "..."
python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt --public-key public.pem
```

What is guessed: lighting (BRIGHT/DIM/DARK from luminance), weather
(CLR/CLD/DRK from the sky), road (gray pixels at the bottom), environment
(OUTDOOR when the sky is detected), device + time (EXIF only).
Manually typed values win over automatic guesses.

Honest rule: when unsure, the result is `None` and that check is
skipped — not guessed at random. AM vs PM cannot be told apart from
an image without EXIF, so the time check is skipped when there is no EXIF.
Tests are in `test_photo_analysis.py` (5 tests).

## Upload flow — pic becomes QR, from the QR you can tell real/fake

The flow is three steps, without typing QR content manually:

1. **Create a QR from the image**
   ```bash
   python3 make_qr.py --image photo.jpg --output photo.qr.png
   # or the signed one (V2):
   python3 sign_qr.py --image photo.jpg --output photo.qr.png --public-key public.pem
   ```
   Keep that QR together with the image. The QR content can also be saved
   as `photo.qr.txt` so machines can read it easily.

2. **Scan the QR, check the image**
   ```bash
   # V1 — scan the QR file, check a local image:
   python3 verify_image.py --image photo.jpg --qr-image photo.qr.png

   # V2 — scan the QR file, check signature + hash + logic:
   python3 verify_signed.py --image photo.jpg --qr-image photo.qr.png \
       --public-key public.pem

   # Directly from the destination URL (image + QR are downloaded, then checked):
   python3 verify_signed.py --url https://example.com/photo.jpg \
       --qr-image https://example.com/photo.qr.png --public-key public.pem
   ```
   `--qr-image` accepts a local file or a QR image URL; its content
   is read with OpenCV (`qr_scan.py`), so there is no more manual
   typing of long QR content. `--qr` / `--qr-file` still work
   if the QR content is already available as text.

3. **Read the result**

   | Label | Meaning | Conclusion |
   |---|---|---|
   | `CONSISTENT` | All QR fields match the image | **REAL / MATCH** |
   | `DATA_ANOMALY` | A field is `null` / does not match | **UNCERTAIN** — check the listed field |
   | `MALFORMED_FORMAT` | Wrong QR field count | **INVALID QR FORMAT** |

   `verify_image.py` exits with code 0 on a match, 1 otherwise,
   so it can be used as a gate in an upload / CI process.

   For V2 (`verify_signed.py`), the results are stricter:
   **REAL / VERIFIED** (valid signature, content matches),
   **FAKE** (image changed or QR changed),
   **UNCERTAIN** (valid signature but metadata does not match).

## Fake / mismatched examples

Change just one field — for example the weather in the QR to `DRK` (dark)
even though the photo is bright daylight, or change a color — and the result
becomes `DATA_ANOMALY`, with the failing field listed as `null`.

```bash
# Example: the same QR, but the weather is forged to DRK
python3 verify_image.py --image photo.jpg \
    --qr "RMX750|#947421|#AADEE0|#423B15|R0|DRK|07122026|1030" \
    --weather CLR --lighting BRIGHT --road false --tod DAY_AM
# -> UNCERTAIN / MISMATCH, weather: null
```

## Limitations — read this first

What is checked here is the **logical match** between the QR and the
photo conditions, not forensic proof that the photo is real:

- The QR in this format is plain text, without a digital signature.
  Anyone who knows the format can create a QR that matches an
  edited photo.
- The validator does not detect image manipulation, synthetic images,
  or forged metadata.
- Paintings / images without EXIF have no real device, date,
  or time — those values must be filled in manually as examples,
  and the result is only as good as the match of those examples.

For stronger proof in a later version, what is needed is a
cryptographic signature over the QR payload + image hash,
not just field matching.
