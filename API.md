# QR Photo Consistency — JSON API (V2.5)

JSON API for the future Android APK. Same sign + verify flow as the
HTML demo (`demo/app.py`), but every endpoint speaks JSON. Implemented
in `demo/api.py` (new file — the HTML demo is untouched).

Run locally (development only):

```bash
~/.venv-qr/bin/python demo/api.py
# listens on http://127.0.0.1:5001
```

Base URL (local): `http://127.0.0.1:5001`

## Status

- **No auth yet.** Anyone who can reach the server can sign and
  verify. Add authentication before any public deployment.
- **Demo keypair.** Signing uses the throwaway demo key in
  `demo/demo_private.pem` (same key as the HTML demo). It proves the
  flow end to end. A production APK backend must use a real,
  protected signing key and must never ship the private key in the app.
- **No public hosting yet.** The API runs on localhost only.
- **Two-axis verdict, always together:** integrity
  (`REAL` / `FAKE` / `UNCERTAIN`) + origin (`REAL PHOTO` /
  `AI-GENERATED` / `UNCERTAIN`). `REAL` alone never describes a photo.

## Endpoints

### GET /api/health

```bash
curl http://127.0.0.1:5001/api/health
```

```json
{"status": "ok", "service": "qr-photo-consistency", "version": "V2.5"}
```

### GET /api

Endpoint index (service, version, endpoint list). Same shape as
`/api/health` plus an `endpoints` map.

### POST /api/sign

Multipart form, field `photo` (JPG, JPEG, PNG, or WebP, max 10 MB).
Signs the photo (V2.3 format QR, Ed25519) and verifies the pair
right away, exactly like the demo.

```bash
curl -X POST http://127.0.0.1:5001/api/sign \
  -F "photo=@jalan-bogor-narzo-real.jpg"
```

Response (200) — real example, `qr_png_base64` shortened:

```json
{
  "integrity": "REAL",
  "origin": "REAL PHOTO",
  "origin_label": "RL",
  "origin_display": "REAL PHOTO (100%)",
  "verdict": "REAL • REAL PHOTO (100%)",
  "reason": "",
  "photo_time": "09 Dec 2026, 17:15",
  "device": "RMX3571",
  "device_qr": "RMX3571",
  "device_exif": "realme narzo 50 5G",
  "device_match": true,
  "ai": {
    "label": "RL",
    "label_word": "REAL PHOTO",
    "confidence": 0.9966,
    "method": "vit",
    "p_ai": 0.0034,
    "signals": ["has-camera-exif", "has-capture-time", "format-jpeg", "size-921x2048"],
    "summary": "REAL PHOTO (1.00, vit)"
  },
  "recorded_ai": {
    "label": "RL",
    "label_word": "REAL PHOTO",
    "confidence": 1.0,
    "method": "vit",
    "p_ai": null,
    "signals": [],
    "summary": "REAL PHOTO (1.00, vit)"
  },
  "signals": ["has-camera-exif", "has-capture-time", "format-jpeg", "size-921x2048"],
  "qr_text": "V2|RMX3571|#5C6165|#D4DAE1|#191B23|R1|CLR|09122026|1715|c9795c83...|...",
  "qr_png_base64": "iVBORw0KGgoAAAANSUhEUgAAArIAAAKyAQAAAAAB...",
  "qr_png_media_type": "image/png",
  "sha256": "c9795c8369c2bf88d7b70bb4669dfc8dcd24d73b8f3ccf752d70346d71d30167",
  "phash": "c9868f38669d724d"
}
```

Notes:

- `ai` is the fresh detection at verify time; `recorded_ai` is what
  was written into the QR at signing time. They normally agree.
- `signals` carries the veto reason when the V2.5 face-veto fires
  (`face-model-disagrees`, `face-fraction-0.009`). See the caveat
  below: after the Bug-4 index fix the face model agrees the
  cafe-man photo looks real, so the veto does not fire on the
  current fixtures — the field is there for when it does.
- `qr_png_base64` is the QR as a PNG image (decode it and show it,
  or save it next to the photo). `qr_text` is the same QR as text.
- The first call downloads/loads the AI models (~330 MB primary +
  ~340 MB face model, cached in `~/.cache/huggingface`), so it takes
  longer; later calls take a few seconds.

### POST /api/verify

Multipart form: field `photo` (image) plus either field `qr`
(QR as an image file) or field `qr_text` (QR content as text).
If both are given, the `qr` image wins.

```bash
# QR as text
curl -X POST http://127.0.0.1:5001/api/verify \
  -F "photo=@jalan-bogor-narzo-real.jpg" \
  -F "qr_text=V2|RMX3571|..."

# QR as an image file
curl -X POST http://127.0.0.1:5001/api/verify \
  -F "photo=@jalan-bogor-narzo-real.jpg" \
  -F "qr=@jalan-bogor-narzo-real.qr.png"
```

Response (200) — real example for the unedited photo + its QR:

```json
{
  "integrity": "REAL",
  "origin": "REAL PHOTO",
  "origin_label": "RL",
  "origin_display": "REAL PHOTO (100%)",
  "verdict": "REAL • REAL PHOTO (100%)",
  "reason": "",
  "photo_time": "09 Dec 2026, 17:15",
  "device_qr": "RMX3571",
  "device_exif": "realme narzo 50 5G",
  "device_match": true,
  "ai": {
    "label": "RL",
    "label_word": "REAL PHOTO",
    "confidence": 0.9966,
    "method": "vit",
    "p_ai": 0.0034,
    "signals": ["has-camera-exif", "has-capture-time", "format-jpeg", "size-921x2048"],
    "summary": "REAL PHOTO (1.00, vit)"
  },
  "recorded_ai": {
    "label": "RL",
    "label_word": "REAL PHOTO",
    "confidence": 1.0,
    "method": "vit",
    "p_ai": null,
    "signals": [],
    "summary": "REAL PHOTO (1.00, vit)"
  },
  "signals": ["has-camera-exif", "has-capture-time", "format-jpeg", "size-921x2048"],
  "checks": {
    "signature": "valid",
    "sha256_match": true,
    "phash_distance": null,
    "re_encoded": false,
    "ai_mismatch": null,
    "key_status": "unchecked"
  }
}
```

An edited photo (center-cropped 70%) with the original QR:

```json
{
  "integrity": "FAKE",
  "origin": "UNCERTAIN",
  "verdict": "FAKE • UNCERTAIN",
  "reason": "image content changed after signing",
  "...": "(other fields as above)"
}
```

`checks` field meanings:

- `signature`: `valid` / `invalid` (a changed QR/payload breaks it).
- `sha256_match`: `true` when the file bytes are unchanged,
  `false` when they differ, `null` when not applicable.
- `phash_distance`: Hamming distance between the recorded and the
  current perceptual hash (`null` when SHA-256 matched, so no pHash
  comparison was needed). Distance ≤ 8 means same content,
  re-encoded/resized.
- `re_encoded`: `true` when SHA-256 differs but the content is the
  same (re-encoded/resized only).
- `ai_mismatch`: human-readable reason when the fresh detection
  confidently contradicts the label recorded in the QR, else `null`.
- `key_status`: `unchecked` (no registry configured — the API does
  not consult `keys.json` yet).

## Errors (always JSON)

| Code | When | Example |
|---|---|---|
| 400 | Missing/invalid input | No `photo` field, wrong file extension, no QR given |
| 422 | QR unreadable or not V2 | QR image has no decodable QR; `qr_text` is not a V2 QR |
| 413 | File too large | Over 10 MB |
| 500 | Server error | Signing/verification threw an exception |

```bash
# no file -> 400
curl -X POST http://127.0.0.1:5001/api/sign
```
```json
{"error": "Upload a photo in field 'photo' (JPG, JPEG, PNG, or WebP)."}
```

```bash
# garbage QR text -> 422 (verdict fields still included)
curl -X POST http://127.0.0.1:5001/api/verify \
  -F "photo=@jalan-bogor-narzo-real.jpg" -F "qr_text=bukan-qr"
```
```json
{
  "error": "Invalid QR format: not a V2 QR (expected V2|<payload>|<hash>|...).",
  "integrity": "INVALID",
  "origin": "UNCERTAIN",
  "verdict": "INVALID • UNCERTAIN",
  "...": "(other verdict fields as null/empty)"
}
```

```bash
# an image with no QR in it as `qr` -> 422
curl -X POST http://127.0.0.1:5001/api/verify \
  -F "photo=@jalan-bogor-narzo-real.jpg" -F "qr=@jalan-bogor-narzo-real.jpg"
```
```json
{"error": "QR could not be read from the uploaded image."}
```

## Notes for the APK developer

- **APK talks to this API over HTTP.** In development the base URL
  is `http://127.0.0.1:5001` (same machine). For a real phone, run
  the server on a reachable host and use `https://` + auth — neither
  exists yet.
- **Upload as multipart.** Both endpoints take `multipart/form-data`
  (`photo`, plus `qr` or `qr_text` for verify). Do not send base64
  JSON bodies — the API does not accept them.
- **Display the verdict as two axes.** Show `verdict`
  (e.g. `REAL • AI-GENERATED (92%)`) with `integrity` and `origin`
  separately. Never show `REAL` alone — it only means untampered.
- **`origin` UNCERTAIN is not a failure.** It means the detector is
  not sure; show it as "belum bisa dipastikan", not as fake.
- **The QR PNG is in the sign response.** Save `qr_png_base64`
  (decode it) or keep `qr_text` and render the QR on-device.
  To verify later, send the photo + either the PNG or the text.
- **Privacy:** the API never returns GPS coordinates or a full
  address. `photo_time`, device, and verdict are the only
  photo metadata returned.
- **Performance:** first request loads the AI models (tens of
  seconds); later requests take a few seconds on CPU. Keep the
  server warm, or the APK will see long first-call latency.
- **Known caveat (2026-12-10):** the V2.5 face-veto was found to
  have been inverted in the shipped code (it read the face model's
  REAL probability as AI probability). After the index fix, the
  face model agrees the AI cafe-man portrait looks real
  (face p_ai 0.08), so the veto does not fire on the current
  fixtures and that photo signs as `REAL • REAL PHOTO (98%)`.
  The veto plumbing (`signals`, `face-model-disagrees`) is in
  place and correct — but a second model that actually catches
  the miss is still an open question for V2.5. Do not promise
  the APK that every AI portrait will be caught.
```

## Tests

Local tests (Flask test client, no server needed) live in
`/tmp/test_api.py` — not in the repo, so they do not clash with
the repo's test files. Results 2026-12-10 (13 of 14 passed):

- `GET /api/health` → 200, `ok`, `V2.5` ✓
- `POST /api/sign` cafe-man → 200, QR PNG decodes to the same text ✓
- `POST /api/sign` jalan-bogor → `REAL • REAL PHOTO (100%)` ✓
- `POST /api/verify` with each sign pair → verdict consistent ✓
- `POST /api/verify` with the QR as an image file → `REAL PHOTO` ✓
- `POST /api/verify` cropped photo + original QR → `FAKE` ✓
- `POST /api/sign` without a file → 400 JSON error ✓
- `POST /api/verify` without anything → 400 JSON error ✓
- `POST /api/verify` garbage `qr_text` → 422 JSON error ✓
- `POST /api/verify` non-QR image as `qr` → 422 JSON error ✓
- `POST /api/sign` cafe-man → expected `UNCERTAIN` (veto) ✗ —
  returned `REAL • REAL PHOTO (98%)` instead. Root cause is not
  the API: the V2.5 face-veto was inverted (see caveat above), and
  the Bug-4 index fix had already landed in `ai_detect.py` when
  these tests ran. With the corrected index the face model reads
  the cafe-man portrait as real (face p_ai 0.08), so no veto fires.
  The API faithfully returns what `detect()`/`verify()` produce.
