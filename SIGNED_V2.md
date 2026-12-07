# Signed QR V2 (Ed25519)

V1 is plain text: anyone who knows the format can create a QR
that matches an AI-edited photo. V2 closes that gap with a
digital signature.

## How it works

When an image is created / uploaded:

1. Compute the `SHA-256` of the image file — its byte fingerprint.
2. Compute a `pHash` (perceptual hash, 64-bit) — the fingerprint of the image content.
   pHash survives re-encoding and resizing, but changes when the content is edited.
3. Build the V1 payload as usual (device, colors, weather, date, time).
4. Sign `"<V1 payload>|<sha256>|<phash>"` with an Ed25519 private key.
5. Store everything in the QR:

```
V2|<V1 payload>|<image sha256>|<image phash>|<base64url signature>
```

When an image is checked (`verify_signed.py`):

1. Is the V2 format correct?
2. Is the signature valid with the public key?
3. Image hash: SHA-256 match = the file has not changed at all;
   SHA-256 differs but pHash distance <= 8 = same content, the file was only
   re-encoded / resized; pHash distance > 8 = content changed.
4. Does the V1 metadata logically match the photo?

Only if everything passes is the result **REAL / VERIFIED**.

## Usage

```bash
pip install -r requirements.txt

# 1. Create keys (once only)
python3 sign_qr.py --gen-keys
# -> private.pem (PRIVATE, never share / commit)
# -> public.pem  (may be shared, this is what verification uses)

# 2. Sign an image
python3 sign_qr.py --image photo.jpg --device RMX750 \
    --date 07122026 --time 1030 --weather CLR --road false \
    --private-key private.pem --output qr-v2.png --qr-file qr-v2.txt

# 3. Verify on upload — from a file or directly from the destination URL
python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt \
    --public-key public.pem --weather CLR --lighting BRIGHT \
    --road false --tod DAY_AM --env OUTDOOR

# Directly from the destination URL (image is downloaded first, then checked):
python3 verify_signed.py --url https://example.com/photo.jpg \
    --qr-file qr-v2.txt --public-key public.pem \
    --weather CLR --lighting BRIGHT --road false --tod DAY_AM --env OUTDOOR
```

## Verification results

| Result | Meaning |
|---|---|
| `REAL / VERIFIED` | Signature valid, content matches (exact, or re-encoded with the same content) |
| `FAKE` | Content changed (pHash distance > 8) or signature invalid |
| `UNCERTAIN` | Signature valid, but metadata does not match the photo |
| `INVALID QR FORMAT` | Not V2 format |

`verify_signed.py` exits with code 0 only for REAL, 1 otherwise.

## Tested examples

Rice harvest image, V2.1 QR created and verified:

- Original image + QR: **REAL / VERIFIED** (SHA-256 matches)
- Image re-saved as JPEG quality 70 and resized 50%: **REAL / VERIFIED** (same content, pHash distance 0; dominant colors may shift slightly after resizing — that is written as a warning, not proof of forgery)
- Image flipped / cropped 20% / a quarter of the image covered in black: **FAKE** (pHash distance 18-34)
- QR changed (weather `CLR` to `DRK`): **FAKE** — invalid signature
- Verification directly from a URL (`--url` to a local server): **REAL / VERIFIED**

## Limitations — read this first

- A signature proves **origin** (whoever signed it holds the private key)
  and **integrity** (the image has not changed since it was signed).
  A signature does not prove the photo content is a real event in the
  world — if the private key holder signs an AI image, the result is
  still "verified" as an image from that signer. Trust lies with whoever
  holds the key, ideally the device / camera that took the photo, not
  just anyone.
- A leaked private key means all images can be forged in the signer's
  name. Keep the private key outside the repo, never commit it.
  The `.gitignore` in this repo already excludes `private.pem`.
- A V2 QR is longer than a V1 one (64-character hash + 88-character
  signature), so the QR is denser — still scannable, but it needs a
  large enough print size.
