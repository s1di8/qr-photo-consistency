# Deploy — Demo + API + PWA (Modal)

Deploy report, 10 December 2026. The demo, JSON API, and PWA are
online and have been tested live.

## Live URLs

- Demo (desktop UI): https://hormanehdeui--qr-photo-consistency-flask-app.us-east.modal.run/
- PWA (mobile, installable on Android): https://hormanehdeui--qr-photo-consistency-flask-app.us-east.modal.run/pwa
- API: `GET /api/health`, `POST /api/sign`, `POST /api/verify`

## Hosting

- **Modal**, workspace `hormanehdeui`, Starter plan — **free, no card**.
  Only $1 of the $30/mo credit is unlocked without a card; the other
  $29 stays locked and only unlocks when a card is registered (not
  done — rule: never pay). When the $1 credit runs out, the workload
  stops on its own — no silent charges.
- Max 1 container, 2 GiB RAM, 1 CPU, scale-to-zero when idle. Estimated
  cost: ~$0.063 per active container-hour, so $1 ≈ 16 active
  hours/month — enough for a light demo.
- The AI models are baked into the image at build time
  (`warmup_models.py`), so a cold start only loads the models into RAM
  (~13–26 seconds in tests), instead of downloading ~670 MB.

## How to redeploy

The deploy source lives in `~/workspace/qr-modal/` (outside this repo —
see the note below):

```bash
cd ~/workspace/qr-modal
~/.venv-qr/bin/python -u -m modal deploy modal_app.py
```

CLI requirements: `pip install 'modal[api-proxy-support]'` (proxy
support), PATH must include `~/.venv-qr/bin`, and `modal setup` once
(the token is stored in `~/.modal.toml`). Note: Modal forbids build
steps after `add_local_dir` — use `copy=True` so warmup still runs.

## What was tested (10 Dec 2026)

- `GET /health` and `GET /api/health` → 200.
- `POST /api/sign` with the Bogor street photo (narzo 50 5G) → **REAL •
  REAL PHOTO (100%)**, device RMX3571 matches, photo time 09 Dec 2026
  17:15.
- `POST /api/verify` with the photo + the `qr_text` from signing →
  **REAL • REAL PHOTO (100%)**, signature valid, SHA-256 match.
- Live browser demo (upload a photo in the UI, "Create QR & check"
  button) → same result, shown fast.
- PWA: `GET /pwa` 200, `manifest.json` valid (standalone, 2 icons),
  `sw.js` 200, icons 192/512 200, live re-sign → REAL 100%.
- The Modal account was created by the user himself via Google
  (hormanehdeui@gmail.com). No new GitHub account — GitHub stays
  `s1di8` only.

## Known issues / open items

- The desktop `/sign` result page shows the QR content as text only —
  the QR image (PNG) did not appear in the browser check on 10 Dec
  2026. Needs a look (the PWA is not affected: its QR renders from
  base64).
- The AI cafe-man photo still passes as REAL PHOTO (98%) — the detector
  miss is still open since V2.5.
- The fixture JPEG/PNG files are not on GitHub yet (the connector
  rejects binary files) — a fresh clone fails the QR-scan test until
  they are uploaded manually.
- The deploy files (`modal_app.py`, PWA, `MODAL.md`) are **not** in this
  repo: the API code was removed from the public repo on 10 Dec 2026 at
  the owner's request ("to be safe", API stays local). To deploy from
  the repo, those files first need a decision: push them or keep them
  local.

## Next

- Bug hunt first (as planned), then V4 — V4 scope is now decided: full
  English conversion of the whole project (this copy).
