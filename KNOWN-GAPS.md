# Known gaps — QR photo consistency detector

Draft 2026-12-10 (evening), status updates 2026-12-11. Measured cases
from live PWA / local tests. This file is in the public repo; sections
keep the original measured case and add an UPDATE line when a gap is
partly or fully closed, so the history stays checkable.

## 1. Filtered selfies read as AI-generated (found 2026-12-10 ~18:48 WIB)

- Case: crowded-event selfie `20261204_160639.jpg` (SM-A307GN, EXIF match) —
  live PWA verdict **REAL • AI-GENERATED (100%)**, but the photo is real.
- Measured on the WA copy (`IMG-20261210-WA0048.jpg`, 1200×1599, no EXIF):
  primary p_ai 0.7651 → AI, Organika 0.9992 → AI, ensemble AI 0.9992.
  Both models agree, so the EXIF tiebreaker cannot fire (it only helps when
  the primary leans real).
- Cause found by the user ~18:52 WIB: the subject used a beauty filter
  ("dia pake filter"). Filter smooths skin and removes sensor noise — exactly
  what the detector reads as AI. Blur alone does not explain it (Laplacian
  variance 116 vs 164 for a REAL selfie and 72 for an AI photo).
- Product meaning: the flag itself is not crazy (the photo *was* edited), but
  the label is wrong — it says AI-generated, not edited. Filtered selfies are
  very common, so this will recur. Needs a filter/edited-vs-AI distinction;
  that is research, not a quick fix. Do not upload the photo to the public
  repo (private photo of a real person).
- UPDATE 2026-12-11 (V4.6, live): detector AI + camera EXIF now reads
  **EDITED** (amber stripe "Image edited / filtered", signal
  `edited-filtered`); AI without camera EXIF stays AI-GENERATED, so the
  cafe-man catch is preserved. Residual holes: a filtered selfie shared
  through chat (EXIF stripped, like the WA copy above) still reads
  AI-GENERATED, and an AI image with faked camera EXIF lands EDITED
  instead of AI-GENERATED (still a warning; device-match still runs).

## 2. JPEG re-encoding washes out AI fingerprints (confirmed 2026-12-10)

- Case: Androe AI poster. PNG original (document) → p_ai 0.31 → UNCERTAIN.
  Same image as a chat JPEG → p_ai 0.13 → REAL. Same pixels, different
  verdict, only the encoding changed.
- Fixture saved: `androe-poster-ai-original.png`.

## 3. Screenshots have no category (found 2026-12-10; UNCERTAIN rule implemented 2026-12-11)

- Case: slot-game win screenshot (Mahjong-style, file 1000908246.jpg) →
  **REAL • REAL PHOTO (89%)**. The detector is right that it is not
  AI-generated, but a screenshot is not a camera photo either — there is no
  "screenshot" category, so it gets stamped REAL PHOTO.
- Risk: a screenshot *of an AI image* could plausibly also come back REAL
  (screen capture degrades AI fingerprints).
- Contrast: a screenshot of a real photo (two guys, file 1000906763.jpg) →
  REAL • REAL PHOTO (98%) — correct outcome, but the detector cannot tell
  "screenshot of a photo" from "screenshot of a game"; both are just pixels.
- DECIDED 2026-12-10 (user's proposal, agreed): screenshots get a new
  label, UNCERTAIN, instead of REAL PHOTO — a screenshot is not a camera
  photo. IMPLEMENTED 2026-12-11 in `ai_detect.py` (`_apply_screenshot_rule`):
  no camera EXIF + screen-shaped pixels (aspect >= 1.95 or an exact common
  screen resolution) = "screenshot-suspect"; a REAL verdict is downgraded
  to UNCERTAIN, an AI verdict is never downgraded (screenshot-of-AI stays
  AI-GENERATED). Camera EXIF exempts outright. Accepted cost: a real tall
  photo shared through chat (EXIF stripped) also lands UNCERTAIN — it
  cannot be told apart from a screenshot, and REAL PHOTO should not be
  claimed blind. Measured: screenshot of jalan-bogor → REAL • UNCERTAIN;
  cafe-man (screenshot of AI) → AI-GENERATED. Tests: TestScreenshotRule.
- UPDATE 2026-12-13 (V4.8, live): rule widened — REAL PHOTO now requires
  camera EXIF outright, not just non-screenshot shape. Case: an AI
  Spider-Man wallpaper (webp, no camera EXIF, not screen-shaped) signed
  REAL • REAL PHOTO (93%) in Bang's live APK test; illustration-style AI
  slips past both models. Now any no-camera-EXIF image the detector calls
  REAL lands UNCERTAIN with signal "no-camera-evidence" (plus
  "screenshot-suspect" when screen-shaped). Accepted cost grows: ANY real
  photo shared through chat (EXIF stripped), tall or not, lands UNCERTAIN
  instead of REAL PHOTO.

## 4. Detector-coverage map — five AI types (planned for 2026-12-11)

The detector is an ensemble of two still-image ViT classifiers
(primary + Organika sdxl-detector, max-rule) + EXIF tiebreak; the
old face veto was dropped (Bug 4, see V2.5-NOTES.md). Coverage is
measured where a case exists, honest where it does not. The
alternative — naming the AI type in the sign result — was NOT
chosen; it needs new model research. Table evidence below is
2026-12-10 unless an UPDATE says otherwise.

| # | AI type | Status | Evidence (2026-12-10 unless noted) |
|---|---------|--------|--------------------------------------|
| 1 | Text-to-image | CAUGHT in measured cases; newer generators untested | Guitar-sunset AI 0.99, BTS-style AI photo 100% AI. Cafe-man AI portrait was a confident REAL miss on the primary alone (p_ai 0.02); UPDATE 2026-12-11: the ensemble catches it AI-GENERATED (100% live). Androe AI poster PNG 0.31 → UNCERTAIN (§2). Newer generators leave fainter traces than the older ones the detector was trained on. |
| 2 | AI photo edit (object added/removed, inpainting) | SLIPPERY — mostly real pixels | No direct measured case yet. By design the detector reads whole-image AI traces, so an edit that keeps most real pixels is expected to slip through. Pre-signing edits are invisible to the signature layer too (Jimbaran was edited before signing → REAL • UNCERTAIN, honest but not flagged as edited). |
| 3 | Face AI / deepfake (face swap, AI portrait) | PARTLY CAUGHT — no verified face model | Face-specialist veto does not work: Bug 4 showed the face model calls the AI cafe-man REAL 0.92, so the veto was dropped. UPDATE 2026-12-11: the general ensemble catches the cafe-man AI portrait; a true face swap is still untested and there is no verified face-specialist model. |
| 4 | Video AI | NOT COVERED | Detector takes still images only; there is no video input path. Out of scope for the current detector. |
| 5 | Enhancer / upscaler | UNTESTED, plausibly slippery | No measured case yet. Hypothesis, not a measurement: upscaling smooths sensor noise the same way a beauty filter does (§1), so it may read as AI the way filtered selfies do — or wash out AI traces the way JPEG re-encoding does (§2). Needs a test case. |

## 5. Makeup vs filter — cannot tell which caused the Yunita flag (2026-12-10)

- The Yunita false positive (§1) is ambiguous to the user: she may have
  used makeup, a filter, or both — both smooth the skin, so it is hard
  to tell which one pushed the detector to AI 100%.
- Product meaning (2026-12-10): the detector had no "edited" signal
  at all, so a filtered/made-up real selfie and an AI portrait were
  indistinguishable to it — both read as AI-generated.
  UPDATE 2026-12-11: the EDITED label (§1) now separates the
  camera-EXIF case; makeup vs filter vs AI is still indistinguishable
  when EXIF is stripped, and makeup alone (no filter) is untested.
- Research direction (2026-12-11 agenda): sensor-noise / PRNU
  fingerprint — a real camera leaves a per-device noise pattern that
  filters, makeup and AI generation all disturb differently. Needs
  reference shots from the same device, and is damaged by JPEG
  re-encoding (§2), so it is research, not a quick fix.

## What is NOT a gap (verified today)

- Device fallback (V4.4): unknown phones no longer sign as RMX750 — verified
  live on vivo V2130 (93% REAL) and on a no-EXIF AI photo (device UNKNOWN).
- Empty-response blank card: PWA fix implemented 2026-12-10 ~18:09 WIB
  (retry up to 3x, clear "server busy" message), tested 9/9 locally —
  DEPLOYED live 2026-12-10 ~19:27 WIB (user-approved, Modal-only).
