# Signed QR V2 (Ed25519)

V1 is plain text: anyone who knows the format can create a QR
that matches an AI-edited photo. V2 closes that gap with a
digital signature. V2.3 adds the AI-detection origin label and a
device check on top.

## How it works

When an image is created / uploaded:

1. Compute the `SHA-256` of the image file — its byte fingerprint.
2. Compute a `pHash` (perceptual hash, 64-bit) — the fingerprint of the image content.
   pHash survives re-encoding and resizing, but changes when the content is edited.
3. Build the V1 payload as usual (device, colors, weather, date, time).
4. Run the AI detector on the image (`ai_detect.py`) and record its
   verdict — AI / real photo / uncertain — with confidence and method.
   The label comes from detection, never from the signer.
5. Sign `"<V1 payload>|<sha256>|<phash>|<AI label>|<AI conf>|<AI method>"`
   with an Ed25519 private key.
6. Store everything in the QR:

```
V2|<V1 payload>|<image sha256>|<image phash>|<AI label>|<AI conf>|<AI method>|<base64url signature>
```

AI label: `AI` / `RL` / `UN`. AI method: `vit` (ML model) / `heur`
(heuristic fallback). Older V2.1 codes
(`V2|<V1>|<sha>|<phash>|<sig>`) and old V2 codes without pHash still
verify; their fresh detection is shown in `--detail` but does not
change the verdict.

When an image is checked (`verify_signed.py`):

1. Is the V2 format correct?
2. Is the signature valid with the public key?
3. Image hash: SHA-256 match = the file has not changed at all;
   SHA-256 differs but pHash distance <= 8 = same content, the file was only
   re-encoded / resized; pHash distance > 8 = content changed → FAKE.
   Edited after signing is FAKE, directly.
4. Does the V1 metadata logically match the photo? The device in the
   QR is compared with the device in the photo's EXIF — a mismatch
   makes the verdict UNCERTAIN and the reason names it. The check only
   runs when the EXIF names a camera; screenshots and chat photos
   strip the camera tag, so the check is skipped with a warning.
5. AI detection runs again on the presented image and is compared with
   the label recorded in the QR. A high-confidence disagreement
   (recorded real photo, detection now says AI, or vice versa, at
   confidence ≥ 0.75) → integrity drops to UNCERTAIN, with the
   mismatch as the reason.

## Verification results — two axes

Integrity (signature + hashes) and origin (AI detection) are always
shown together. REAL alone never describes a photo.

| Result | Meaning |
|---|---|
| `REAL • REAL PHOTO (99%)` | Signature valid, content matches, and the photo looks real |
| `REAL • AI-GENERATED (92%)` | Signature valid, content matches — and the photo is AI-generated |
| `REAL • UNCERTAIN` | Signature valid, content matches, detector unsure about origin |
| `FAKE` | Content changed (pHash distance > 8) or signature invalid |
| `UNCERTAIN • ...` | Signature valid, but metadata does not match, or the AI label is disputed |
| `INVALID QR FORMAT` | Not V2 format |

`verify_signed.py` exits with code 0 only for REAL integrity, 1 otherwise.
`cek.py` prints the same two-axis line; `--detail` adds the photo
timestamp (`Photo time (from QR): ...`), the device check, and both AI
labels with confidence and method.

## Usage

```bash
pip install -r requirements.txt

# 1. Create keys (once only)
python3 sign_qr.py --gen-keys
# -> private.pem (PRIVATE, never share / commit)
# -> public.pem  (may be shared, this is what verification uses)

# 2. Sign an image (AI detection runs automatically)
python3 sign_qr.py --image photo.jpg --device RMX750 \
    --date 07122026 --time 1030 --weather CLR --road false \
    --private-key private.pem --output qr-v2.png --qr-file qr-v2.txt
# -> AI detection: REAL PHOTO (1.00, vit)

# 3. Verify on upload — from a file or directly from the destination URL
python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt \
    --public-key public.pem --weather CLR --lighting BRIGHT \
    --road false --tod DAY_AM --env OUTDOOR

# Directly from the destination URL (image is downloaded first, then checked):
python3 verify_signed.py --url https://example.com/photo.jpg \
    --qr-file qr-v2.txt --public-key public.pem \
    --weather CLR --lighting BRIGHT --road false --tod DAY_AM --env OUTDOOR
```

## Tested examples

Rice harvest image, V2.3 QR created and verified:

- Original image + QR: **REAL • REAL PHOTO (100%)** (SHA-256 matches)
- Image re-saved as JPEG quality 70 and resized 50%: **REAL • REAL PHOTO** (same content, pHash distance 0; dominant colors may shift slightly after resizing — that is written as a warning, not proof of forgery)
- Image flipped / cropped 20% / a quarter of the image covered in black: **FAKE** (pHash distance 18-34)
- QR changed (weather `CLR` to `DRK`): **FAKE** — invalid signature
- Verification directly from a URL (`--url` to a local server): **REAL • REAL PHOTO**

AI / device cases (see `test_v23.py`):

- AI-generated guitar photo, signed at creation: **REAL • AI-GENERATED (99%)** — integrity REAL, origin AI.
- Same AI photo with a forged "real photo" label re-signed into the QR: **UNCERTAIN • AI-GENERATED (99%)** — AI-detection mismatch.
- QR claims an iPhone, photo EXIF says Samsung: **UNCERTAIN** — "device mismatch" named in the reason.
- Real 2016 Jimbaran silhouette (screenshot, no camera EXIF): **REAL • UNCERTAIN** — detector unsure (dark silhouette), device check skipped with a warning.
- Known miss: the AI-generated cafe-outfit-man photo verifies as **REAL • REAL PHOTO (98%)** — the detector calls it a real photo. Documented as an expected test failure; detector deep-dive is V2.5.

## Limitations — read this first

- A signature proves **origin** (whoever signed it holds the private key)
  and **integrity** (the image has not changed since it was signed).
  A signature does not prove the photo content is a real event in the
  world — that is what the origin axis is for, and it can be wrong
  (see the known miss above and README Limitations).
- A leaked private key means all images can be forged in the signer's
  name. Keep the private key outside the repo, never commit it.
  The `.gitignore` in this repo already excludes `private.pem`.
- A V2.3 QR is longer than a V1 one (64-character hash + AI fields +
  88-character signature), so the QR is denser — still scannable, but
  it needs a large enough print size.
