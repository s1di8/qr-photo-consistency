# QR Photo Consistency Validator

Attach a QR code to a photo. Scan the QR later and find out whether the
photo still matches — and what the photo is:

```
REAL • REAL PHOTO (99%)      the file is the signed one, and it is a real photo
REAL • EDITED (93%)          the file is the signed one; a real photo, filtered/edited
REAL • AI-GENERATED (92%)    the file is the signed one, and it is AI-generated
FAKE • ...                   the file was edited after signing, or the QR changed
UNCERTAIN • ...              signature OK, but metadata or the AI label is disputed
```

Two independent axes, always shown together:

- **Integrity** (REAL / FAKE / UNCERTAIN) — signature + hashes: is this
  the file that was signed?
- **Origin** (REAL PHOTO / EDITED / AI-GENERATED / UNCERTAIN) — AI
  detection: what is this photo?

The word REAL is never the whole answer. An AI image signed at creation
verifies as `REAL • AI-GENERATED`, not just `REAL` — that is the point.
The tool exists because web3 scammers use fake/AI photos and claim they
are real; catching that is the point. (Later, tying a wallet address to
the photo/signature would make a scammer traceable on-chain.)

> **Note:** This project is still in the testing phase — features, formats, and verdicts may change as development continues.

## Live demo

Try it in your browser (no install needed):

- Demo: https://hormanehdeui--qr-photo-consistency-flask-app.us-east.modal.run/
- PWA (installable on Android): https://hormanehdeui--qr-photo-consistency-flask-app.us-east.modal.run/pwa

Free hosting (Modal Starter, no card on file). The first request can take ~30 s while the AI models load; later requests are fast. See [DEPLOY.md](DEPLOY.md) for deploy notes and test results.

The hosted JSON API exposes `GET /api/health`, `POST /api/sign`, and
`POST /api/verify`. Sign and verify are rate-limited per IP: sign
10/minute + 120/hour, verify 30/minute + 300/hour. The HTML demo routes
(`/sign` and `/verify`) share the same buckets, so they cannot be used to
bypass the API limit. Over the limit, the server returns HTTP 429 with a
`Retry-After` header. Optional API-key auth is implemented in
`api_security.py`; the public demo leaves `QR_API_KEY` unset so the PWA/APK
keep working without an embedded secret.

## Quick start — just two commands

```bash
python3 create.py photo.jpg              # pic becomes QR (photo.qr.png + photo.qr.txt)
python3 check.py photo.jpg photo.qr.png  # REAL • REAL PHOTO (99%)
```

`create.py` creates a signed QR by default (the signed V2 payload with the
V2.3 AI-label fields; the current detector rules are V4.8) and re-checks it with
`check.py` right away. `check.py` accepts the image as a local file or a URL,
and the QR as a PNG/JPG file, a URL, a `.txt` file, or raw text. V1 and V2
are detected automatically and the public key is found on its own (it
tries each known public key in turn — a wrong key fails the signature,
so it retries instead of calling the photo FAKE). Exit code is 0 only
for REAL integrity. Add `--detail` to see the full check output,
including the photo timestamp, the device check, and the AI labels
with confidence and method.

Details of the full upload flow are in `QR_GUIDE.md`; the signed format
is documented in `SIGNED_V2.md`; devices are documented in `EQUIPMENT.md`.

## Web demo — no Python needed

```bash
python3 demo/app.py
# open http://127.0.0.1:5000
```

Upload a photo → the demo signs it, shows the QR, and verifies the pair
in ~10 seconds (the first check loads the AI model, ~15 s). You can also
verify a photo + QR made by the demo — try uploading an edited copy of
the photo with the same QR and watch it turn FAKE.

The result card shows, top to bottom: the verdict description (e.g.
REAL PHOTO / AI-GENERATED / FAKE), the photo timestamp (clearly
visible), then device, confidence, and method. The photo itself carries
a small corner caption — verdict + timestamp — in the spirit of a phone
camera watermark. Running `demo/app.py` locally signs with a throwaway demo
keypair. The hosted demo/PWA above runs the same verdict flow on Modal; do
not confuse the local demo keypair with a production signing key.

The result can be downloaded as a text file ("Download result (.txt)").
Privacy rule: the full address (GPS coordinates) is only readable
inside the app. A download shows the fake percentage (`FAKE 87%`) —
only when the verdict is AI-GENERATED — and the location as codes —
country code + city code (e.g. `CN / SHN` for Shenzhen) — never the
full address.

## How it works

Three layers, all checked by `check.py`:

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
- pHash distance > 8, or a bad signature → FAKE. Edited after signing
  is FAKE, directly — not a soft warning.

So V1 answers "does this QR describe this photo?", V2 answers "is this
photo and this QR the ones that were signed?".

**V2.3 — AI detection + device check.** At signing time the detector
(`ai_detect.py`) runs on the image and its verdict is recorded in the QR
— never a claim typed by the signer. At verify time detection runs again
on the presented image and is compared with the recorded label:

- The recorded label says one thing, the fresh detection confidently
  (≥ 0.75) says the opposite → integrity drops to UNCERTAIN, with the
  mismatch as the reason. Nobody can claim an AI image as real: a QR
  signed with a forged "real photo" label for an AI image is caught.
- Detection always runs on the image pixels, even if the photo already
  carries an "AI-generated" label or watermark — an existing label is
  never trusted.
- The device in the QR is compared with the device in the photo's EXIF.
  A mismatch (QR claims an iPhone, EXIF says Samsung) makes the verdict
  UNCERTAIN and the reason names the mismatch plainly. The check only
  runs when the photo's EXIF actually names a camera — screenshots and
  chat photos strip the camera tag, and that is "no device to compare",
  not a mismatch (a warning is shown instead). A camera the registry
  does not know is recorded from the EXIF itself (sanitized into a
  code, e.g. SM-A307GN) or as `UNKNOWN` when there is no camera at
  all — the QR never claims a phone the photo did not come from, and
  `UNKNOWN` is "not checked", never a mismatch.

**V2.5 — face-veto + QR decode hardening (superseded in V4).** The primary detector still
misses some photorealistic AI portraits: it called the cafe-outfit man
a real photo with 0.98 confidence. A second, face-specialist ViT
(`desireemcv/vit-face-real-vs-fake`) was given a veto: when the primary
model confidently says REAL but the face model confidently says AI —
and a face is actually detected in the photo (YuNet gate: face at least
0.5% of the image area, score at least 0.8) — the origin verdict becomes
UNCERTAIN instead of a confident REAL. The veto can never produce an AI
verdict on its own and never touches results the primary model already
calls AI or UNCERTAIN. When the veto fires, the reported confidence is
the average of the two disagreeing models — a measure of disagreement,
not a probability. If the face model or the YuNet model file is missing,
the veto is skipped (fail-closed) and the primary result stands.
Because verification calls the same `detect()`, the veto applies at
verify time as well. QR scanning (`qr_scan.py`) now retries with several
preprocessing variants (as-is, upscale 2x, grayscale + Otsu, invert,
invert + Otsu) so damaged or re-saved QR pictures still decode.

> **Correction (2026-12-10): the veto shipped inverted.** The V2.5 code
> read the AI probability from class index 1 for both models, but the
> face model puts FAKE at index 0 (`id2label {0: FAKE, 1: REAL}`) — so
> it was reading P(REAL) as P(AI). The "cafe-man → UNCERTAIN" result
> was that inversion: the face model actually rates the photo 92%
> REAL. With the class index fixed (read from each model's own config),
> the veto does not fire on the cafe-man photo and it verifies as REAL
> PHOTO (0.98) again — the miss is still open, and a different second
> model (or approach) is needed to catch it. V4 (2026-12-10) did that:
> the face veto is gone, replaced by a second-opinion ensemble — a
> second detector (`Organika/sdxl-detector`) always runs and
> `p_ai = max(primary, second)`, so the cafe-man photo now verifies as
> AI-GENERATED (Organika p_ai 0.9971, primary 0.0195). The YuNet face
> gate is gone with the veto. The QR decode retry above is unaffected
> and works as described.

**V4 current origin rules.** The current detector is an ensemble: the
primary model plus `Organika/sdxl-detector`, with the reported AI score
driven by the stronger AI signal unless the EXIF tiebreaker rules above
apply. Two provenance rules sit on top of the models:

- **EDITED:** if the detector says AI but the photo carries camera EXIF,
  the origin is EDITED, not AI-GENERATED. This is the filtered/edited real
  photo case: beauty filters smooth skin and can read as AI to the models.
- **REAL PHOTO requires camera EXIF (V4.8):** without camera proof, the
  best origin label is UNCERTAIN. Screenshots, chat-app copies with EXIF
  stripped, illustrations, and wallpapers therefore cannot be stamped REAL
  PHOTO just because the detector leans real. The trade-off is honest but
  real: a genuine photo whose EXIF was stripped also caps at UNCERTAIN.

Residual hole: an AI image with faked camera EXIF can land as EDITED
instead of AI-GENERATED. That is still a warning label, not a clean REAL
PHOTO pass, and the device/EXIF checks still run against the presented
metadata.

## QR formats

### V1 (unsigned)

```
<device>|<hex_1>|<hex_2>|<hex_3>|<R1/R0>|<weather>|<DDMMYYYY>|<HHMM>
```

Example: `RMX750|#947421|#AADEE0|#423B15|R0|CLR|07122026|1030`

| Field | Meaning |
|---|---|
| `device` | Device code — registry code when known, else the EXIF model sanitized into a code, else `UNKNOWN` |
| `hex_1..hex_3` | Dominant photo colors, `#RRGGBB` |
| `R1` / `R0` | Road visible / no road visible |
| `weather` | Weather code (see below) |
| `DDMMYYYY` | Valid calendar date |
| `HHMM` | 24-hour time |

### V2.3 (signed format)

```
V2|<V1 payload>|<sha256>|<phash>|<AI label>|<AI conf>|<AI method>|<base64url signature>
```

AI label: `AI` (AI-generated) / `RL` (real photo) / `ED`
(edited/filtered) / `UN` (uncertain).
AI confidence: 0.00–1.00. AI method: `vit` (ML model) / `heur`
(heuristic fallback, no model). Signed message:
`<V1 payload>|<sha256>|<phash>|<AI label>|<AI conf>|<AI method>`.
Older V2.1 codes (`V2|<V1>|<sha>|<phash>|<sig>`) and old V2 codes
without pHash still verify; their fresh detection is shown in
`--detail` but does not change the verdict. Keys are Ed25519; the
public key is looked up as `public.pem` in the current folder, then in
the repo folder, then the repo's `demo-public.pem`.

## Features

- **One-command flow** — `create.py` / `check.py`, no flags required.
- **Two-axis verdict** — integrity + origin, always together; the
  origin label is blunt ("AI-GENERATED") by design, no softening.
- **AI detection (V2.3 fields, V4.8 rules)** — a ViT image classifier run locally on CPU
  (`manishpandey68/detection-of-ai-generated-images-through-ViT`);
  the label comes from detection, never from the signer. V4 adds a
  second-opinion ensemble: `Organika/sdxl-detector` always runs and
  the reported `p_ai` is the max of the two, so the photorealistic
  AI cafe-man portrait the primary model missed (0.02) is now caught
  (Organika 0.9971). The old V2.5 face veto is gone. V4.1 adds an
  EXIF tiebreaker: when the two models strongly disagree and the
  photo carries camera EXIF, the primary verdict wins instead (a
  real narzo selfie the max-rule had flagged AI is REAL again).
  V4.2 widens it: the primary only needs to lean real
  (p_ai < 0.5), so a selfie whose primary call is UNCERTAIN
  comes back UNCERTAIN instead of AI — never upgraded to REAL.
- **Device check (V2.3)** — QR device vs EXIF camera, surfaced as a
  named reason when they differ.
- **Automatic photo analysis** — lighting (BRIGHT/DIM/DARK), weather,
  road detection, and outdoor detection from the image itself; EXIF for
  date, time, and device. Unsure fields are skipped instead of guessed.
- **Tamper-proof hashes** — SHA-256 for exact matches plus a 64-bit
  perceptual hash that survives JPEG re-encoding and resizing.
- **QR scanning** — verify straight from a QR picture with `--qr-image`
  (local file or URL), no need to type the QR text.
- **QR decode retry (V2.5)** — the scanner retries with several
  preprocessing variants, so QR pictures that survived JPEG
  re-encoding, downscaling, noise, or rotation still decode.
- **URL verification** — check an image straight from its destination URL
  (`--url` on the verify scripts, or a URL as the image argument to
  `check.py`).
- **Web demo** — `demo/app.py`, upload a photo, get a QR and a verdict
  in ~10 seconds.
- **Device registry** — 131 recognized devices (125 entries in
  `devices.json` plus built-in fallbacks, deduplicated): global phone
  brands, cameras, and PC CPUs from 2016 onward. A PC is identified by CPU
  only, not GPU.
  Add a new one without touching validator code:
  `python3 register_device.py --code GP8P --model "Google Pixel 8 Pro" ...`
  EXIF camera models are matched to the registry automatically. A model
  the registry does not know is recorded from the EXIF itself instead
  of defaulting to any phone (see the device check above).
- **Key registry (draft)** — `key_registry.py` + `keys.json`: trusted keys
  with key ID, owner, expiry, and revocation. Verification with
  `--registry keys.json` rejects expired/revoked keys (FAKE) and warns on
  unknown keys; with no registry, verification behaves exactly as before.
  Full design in `SIGNED_V2.md`.
- **Camera-EXIF rule (V4.8)** — REAL PHOTO requires camera EXIF.
  Screenshots, chat-app copies with EXIF stripped, illustrations, and
  wallpapers without camera proof cap at UNCERTAIN instead of REAL PHOTO.
  An AI verdict is never downgraded by this rule.
- **EDITED label** — detector says AI but the photo carries camera
  EXIF: a real photo altered by a beauty filter/edit (smoothed skin
  reads as AI to the models), labelled EDITED with an amber
  "Image edited / filtered" stripe. AI without camera EXIF stays
  AI-GENERATED, so the catch is preserved.
- **Country of origin** — from GPS EXIF, shown as an ISO country code
  (`ID`, `CN`, ...) in sign/verify results, resolved fully offline
  (`location.py` + `countries.json`). Code + name only, never
  coordinates; no GPS in the photo means no country shown.
- **API security** — `api_security.py` adds per-IP rate limits for
  sign/verify (HTML demo routes share the same buckets), 429 +
  `Retry-After` responses, and optional `QR_API_KEY` auth. The public demo
  leaves the key unset for smooth PWA/APK use; `test_api_security.py`
  covers the limiter/auth behavior with 9 tests.
- **GenLayer registry** — `genlayer/` contains the PhotoVerdictRegistry
  Intelligent Contract and a `genlayer-js` client example. It is deployed
  on GenLayer Studionet (hosted dev network); public-testnet deploy is
  still pending. See `genlayer/README.md`.
- **159 discovered tests** — V1, photo analysis, equipment, QR scan,
  AI detection, V2.3 format, the web demo, API security, the key registry,
  on-image labels, location, and the simple `create.py`/`check.py` flow.

## On-image labels

The verdict can also be baked into the picture itself (`label_image.py`),
so it stays visible wherever the picture is uploaded — unlike a
social-media tag that lives outside the image:

- **AI** — a black stripe added at the bottom: "Image generated by AI".
- **FAKE** (edited after signing) — the same stripe, honest text:
  "Image edited after signing — FAKE". An edited real photo is never
  labeled AI-generated.
- **REAL** — a small corner watermark, bottom-right, like a phone camera
  watermark: "<device> | <YYYY.MM.DD HH:MM>", e.g.
  "Realme narzo 50 5G | 2026.12.09 17:15".
- **UNCERTAIN** — no label. A verdict we are unsure about is never stamped.

The labeled picture is always a separate file (`<stem>.labeled.<ext>`)
next to the signed original — the original is never modified, because
the signature covers its hash. Get one with `create.py photo.jpg
--label`, or from the JSON API: `POST /api/sign` returns
`labeled_png_base64` (+ `labeled_png_media_type`) for AI, FAKE, and
REAL verdicts, and omits it for UNCERTAIN.

## Installation

```bash
python3 -m venv ~/.venv-qr
~/.venv-qr/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
~/.venv-qr/bin/pip install -r requirements.txt
```

Requirements: Python 3.9+, Pillow, qrcode, cryptography, numpy,
opencv-python-headless, torch (CPU), transformers, huggingface_hub,
Flask (see `requirements.txt`). The current AI models download once from
Hugging Face and are cached in `~/.cache/huggingface`: the primary
detector (`manishpandey68/detection-of-ai-generated-images-through-ViT`)
and the second-opinion model (`Organika/sdxl-detector`). After that,
detection runs locally on CPU. Override the primary model with
`QR_AI_MODEL`; disable the second model with `QR_AI_SECOND_MODEL=off`.

## Usage

| Command | What it does |
|---|---|
| `python3 create.py photo.jpg` | Create a signed V2.3 QR (`photo.qr.png` + `photo.qr.txt`), self-checked |
| `python3 create.py photo.jpg --v1` | Same, but an unsigned V1 QR |
| `python3 check.py photo.jpg photo.qr.png` | One-line verdict: `REAL • REAL PHOTO (99%)` |
| `python3 check.py photo.jpg photo.qr.png --detail` | Full check output (timestamp, device, AI labels) |
| `python3 check.py <image-url> <qr-url>` | Same check, everything from URLs |
| `python3 demo/app.py` | Web demo on http://127.0.0.1:5000 |
| `python3 make_qr.py --image photo.jpg` | Create a V1 QR (older script) |
| `python3 sign_qr.py --image photo.jpg` | Create a signed V2.3 QR (older script) |
| `python3 verify_image.py --image photo.jpg --qr "..."` | Check a V1 QR in detail |
| `python3 verify_signed.py --image photo.jpg --qr "..."` | Check a V2.3 QR in detail |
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

- **AI detection is a signal, not proof.** Measured 2026-12-08 on a
  small local set (7 real photos, 4 AI images): the primary detector
  caught 3 of 4 AI images and called 6 of 7 real photos real (the 7th,
  a dark silhouette, landed UNCERTAIN rather than a confident call). It
  confidently missed one photorealistic AI portrait (the cafe-outfit
  man, `test_fixtures/cafe-outfit-man-ai.jpg`) — it called it a real
  photo with 0.98 confidence. V2.5 (2026-12-10) tried to fix that miss
  with a face-specialist veto, but the veto shipped inverted (it read
  the face model's P(REAL) as P(AI)) and, with the class index
  corrected, the face model rates the cafe-man photo 92% REAL — so the
  veto never fired. V4 (2026-12-10) replaced the veto with a
  second-opinion ensemble: a second detector
  (`Organika/sdxl-detector`) always runs and `p_ai` is the max of the
  two, so the cafe-man photo is now caught (Organika 0.9971) and the
  guitar AI photo stays caught (primary 0.9928), while the real
  Jimbaran silhouette stays UNCERTAIN (0.7258) and the real Bogor and
  harvest photos stay REAL. V4.1 adds an EXIF tiebreaker: the
  max-rule false-positived a real narzo selfie (primary 0.003 REAL,
  Organika 0.93 AI), so when the models strongly disagree and the
  photo carries camera EXIF, the primary verdict wins (signalled as
  `exif-tiebreak`); without camera EXIF the max-rule stands, so
  cafe-man stays caught. V4.2 widens the rule to a primary that
  only leans real (p_ai < 0.5): the 1647 selfie scored primary
  0.33 on its untouched original, so it now comes back UNCERTAIN
  instead of AI — an uncertain primary is never upgraded to REAL.
  EXIF can be faked, so this reduces that class of false positive
  — it does not eliminate it. The ensemble
  was measured on 5 fixtures only — do not treat it as detection
  solved. Detection only says the
  image does not look like the AI images the model was trained on; it
  cannot prove a photo is real. The integrity axis (signature +
  hashes) is what proves the file is the signed one.
- **V1 checks logical consistency, not authenticity.** A matching QR
  means the metadata fits the photo, not that the photo is real.
- **V2 proves origin and integrity, not reality.** A signature proves
  whoever held the private key signed this photo. The origin axis is
  what says whether the photo looks AI-generated — and it can be wrong
  (see above).
- **The device check needs camera EXIF.** Screenshots and chat photos
  strip the camera tag; then the check is skipped with a warning.
  Stripping EXIF evades the device check — that is why the origin
  detector and the hashes matter too.
- **Key registry (draft, opt-in).** `key_registry.py` + `keys.json` record
  trusted keys (key ID, owner, expiry, status). With `--registry`,
  verification rejects expired/revoked keys; unknown keys warn-and-allow
  (old QRs predate the registry). Without a registry, nothing changes.
  Key ID inside the QR is a design proposal, not implemented yet — see
  `SIGNED_V2.md` for the format implications and open decisions.
- **Photo analysis is heuristic**, not a ML model — it can be unsure,
  and then it skips the check instead of guessing.
- **No C2PA or forensic analysis yet.** The on-image label is implemented
  as a separate derivative image (bottom stripe for AI/FAKE/EDITED, small
  corner watermark for REAL PHOTO, no stamp for UNCERTAIN), but the QR
  itself still lives next to the signed original; nothing is embedded in
  the original image file.
- **Pre-signing edits are invisible to the signature.** The signature
  proves the file has not changed since signing and records the detector
  label from signing time. If a photo was edited before it was signed, the
  signature alone cannot reveal that earlier edit.
- **API rate limiting is in-memory.** The limiter protects the free-tier
  demo from casual abuse, but counters reset on cold start and only loosen
  briefly. Optional same-origin auth can be spoofed by a non-browser
  client, so the rate limit is the main protection for the public demo;
  strict API-key mode is for API-only deployments.
- `sign_qr.py` silently generates a new keypair if the private-key path
  does not exist — a typo can create a new identity. Keep `private.pem`
  safe; it is git-ignored and must never be shared or pushed.
- The detector model (`manishpandey68/...`) states **no license** on its
  model page. If this project is ever shipped commercially, confirm its
  license first — or switch back to the Apache-2.0
  `dima806/ai_vs_human_generated_image_detection` model with
  `QR_AI_MODEL=dima806/ai_vs_human_generated_image_detection`
  (it catches fewer modern AI images: 0 of 4 on our local set). The
  second model (`Organika/sdxl-detector`, V4) is CC-BY-NC-3.0 — fine
  for demo and testing, not for commercial shipping; a permissively
  licensed replacement is still needed before that.

## Tests

```bash
~/.venv-qr/bin/python -m unittest discover   # 159 discovered tests
                                              # (full run can be slow: model loads)
~/.venv-qr/bin/python "Unit test Qr.py"       # 7 V1 tests
```

Detector fixtures live in `test_fixtures/` in the repo: real and
AI-generated photos, QR pictures, QR text payloads, and labeled derivatives
used by the detector/demo tests. Some tests load the AI models, so the full
suite is slower than the focused unit tests; run a single file such as
`test_api_security.py` when checking only the API limiter/auth behavior.

## Versioning

- **V0** — baseline reference implementation (8-field payload, stdlib only).
- **V1** — EXIF support, automatic photo conditions, device registry.
- **V2** — Ed25519-signed QR with SHA-256 image hash.
- **V2.1** — adds pHash so re-encoded/resized copies still verify,
  plus QR scanning and URL verification.
- **V2.2** — README upgrade + flaky-test fix.
- **V2.3** — AI-detection origin label (detection, not
  self-declaration) + web demo + two-axis verdict (integrity • origin)
  + device-mismatch surfacing + photo timestamp in the result.
- **V2.5** — face-veto experiment (shipped with an inverted class
  index — see "How it works"; superseded by V4), QR decode retry
  hardening, and AI-detection-at-verify confirmed (already present
  since V2.3).
- **V4** — second-opinion detector ensemble (`Organika/sdxl-detector`),
  replacing the face veto.
- **V4.6** — EDITED origin label for detector-AI photos that still carry
  camera EXIF (filtered/edited real-photo case).
- **V4.8 (current detector rules)** — REAL PHOTO requires camera EXIF;
  without camera proof the origin caps at UNCERTAIN.
- **API security (2026-12-16)** — per-IP sign/verify rate limits, HTML
  demo routes sharing the same buckets, and optional `QR_API_KEY` auth.

Product/detector version numbers (V4.x) are separate from the QR payload
format names (V1/V2/V2.3 fields).

## Roadmap

- **Public demo/PWA (done):** hosted on Modal free tier; the PWA is
  installable on Android and uses the same sign/verify flow.
- **On-image label (done):** AI/FAKE/EDITED photos get a visible stripe on
  a separate labeled derivative; REAL PHOTO gets a small corner watermark
  (device + date); UNCERTAIN is not stamped. The label only checks
  authenticity; it is neutral by design, not meant to make photos or
  people look bad.
- **Device registry expansion (done Dec 2026):** 131 recognized devices,
  including global phone brands, cameras, and PC CPUs from 2016 onward
  (CPU only, not GPU).
- **GenLayer (Studionet done, public testnet pending):**
  PhotoVerdictRegistry contract + client are in `genlayer/`; verdicts can
  be registered, read back, and challenged on the hosted dev network.
- **Base (January 2027):** registry/users path for the signed photo
  verdicts, after the APK/demo milestone. Tying a wallet address to the
  photo/signature would make a scammer traceable on-chain and exposed.
- **Still pending:** trusted key registry hardening and a commercial-safe
  detector license/replacement.
- Focus: selfies (office use — attendance / field photos). The core is
  the photo's data: device, time, hash, signature. Fingerprints are out
  of scope.

## Project status

Current version: **V4.8** · Language: Python 3.9+ · License: not set yet (no LICENSE file in the repo)
