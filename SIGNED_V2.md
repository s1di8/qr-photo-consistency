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
3. Key registry (only with `--registry`): is the signing key still
   trusted? Revoked or expired → FAKE; unknown key → warning, still
   verifies. See "Key registry" below.
4. Image hash: SHA-256 match = the file has not changed at all;
   SHA-256 differs but pHash distance <= 8 = same content, the file was only
   re-encoded / resized; pHash distance > 8 = content changed → FAKE.
   Edited after signing is FAKE, directly.
5. Does the V1 metadata logically match the photo? The device in the
   QR is compared with the device in the photo's EXIF — a mismatch
   makes the verdict UNCERTAIN and the reason names it. The check only
   runs when the EXIF names a camera; screenshots and chat photos
   strip the camera tag, so the check is skipped with a warning.
6. AI detection runs again on the presented image and is compared with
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
`check.py` prints the same two-axis line; `--detail` adds the photo
timestamp (`Photo time (from QR): ...`), the device check, and both AI
labels with confidence and method.

## Key registry (draft, V2.3-compatible)

A signature proves "whoever holds the private key signed this" — but
nothing records WHICH keys are trusted, when they expire, or how to
kill one. If a private key leaks, every image signed with it stays
"valid" forever. The registry (`key_registry.py` + `keys.json`) is
the fix, designed so existing QRs keep working.

### Registry format

`keys.json` lists trusted public keys — never private keys:

```json
{
  "keys": [
    {
      "key_id": "demo-2026-12",
      "owner": "qr-photo-consistency demo (demo/demo_public.pem)",
      "fingerprint": "91f86f36d8f4ce16ccd10ddbe7ab75fe90ffc1b54a950495cbb7fa30ad93da4e",
      "created": "2026-12-08",
      "expires": "2027-12-08",
      "status": "active"
    }
  ]
}
```

- `key_id`: short human handle (e.g. `demo-2026-12`, `owner-main-2026`).
- `fingerprint`: SHA-256 of the public key's DER encoding — the
  cryptographic identity of the key. Computed by
  `key_registry.key_fingerprint()` from a PEM file or key object.
  The `public_key` PEM text may be stored alongside instead, but the
  fingerprint is enough: verification only needs to match the public
  key it was handed against the registry.
- `created` / `expires`: ISO dates (`YYYY-MM-DD`). `expires: null`
  means no expiry (not recommended — keys should rotate).
- `status`: `active` | `revoked`.

### Expiry / revocation semantics

Verification consults the registry only when asked
(`verify_signed.py --registry keys.json`, or `verify(..., registry=...)`).
The check runs AFTER the signature check: a forged QR is FAKE for
its signature either way, and only a genuinely-signed QR can be
killed by revocation.

| Registry outcome | Verdict |
|---|---|
| Key in registry, active, not expired | Verifies as before (`key_status: "usable"`) |
| Key revoked | **FAKE** — "signing key … is revoked" |
| Key past its expiry date | **FAKE** — "signing key … expired on …" |
| Key NOT in the registry | **Warn and allow** — warning line printed, QR still verifies |
| No registry supplied | No key check at all, behaviour unchanged |

Why FAKE for revoked/expired, not UNCERTAIN: the whole point of
revocation is that a leaked key must stop working the moment it is
killed. UNCERTAIN would still look like "maybe real" to a reader;
FAKE is the hard rejection a leaked key needs. (Exit code is 1
either way — only REAL exits 0.)

Why warn-and-allow for an unknown key, not reject: every QR signed
before the registry existed has a key that is, by definition, not
in it. Rejecting unknown keys would break all of them at once —
including the demo QRs and any QR already printed or shared. The
warning line makes the gap visible instead of silent, and the
verifier's result dict carries `key_status: "unknown"` so a UI or
the PWA can surface it (e.g. "signer not in registry"). Strict mode
(reject unknown keys) is a one-line change once old QRs are
re-signed or registered — see "what still needs a decision" below.

`--key-id` pins the expected signer: the fingerprint of the supplied
public key must belong to that registry entry, otherwise the verdict
is FAKE ("signing key does not match --key-id …"). Useful when a
photo is supposed to come from one specific person/device key.

Managing the registry:

```bash
python3 key_registry.py --registry keys.json list
python3 key_registry.py --registry keys.json revoke demo-2026-12
# -> status flips to "revoked" and is saved; images signed with
#    that key now verify as FAKE.
```

`sign_qr.py --registry keys.json` records which `key_id` signed (printed
as `Signed with key: …`, also in the `build_signed_qr()` return dict
as `key_id` / `key_fingerprint`). It does NOT change the QR string.

### Proposal: key_id inside the QR (NOT implemented)

Today the QR carries no key identity: the verifier only knows the
key because the caller hands it a `--public-key` file. That means a
verifier cannot tell, from the QR alone, whose key signed it — it
must try keys (like `check.py` already does) or trust the caller.
Putting the `key_id` in the QR would fix that. This is a DESIGN
PROPOSAL ONLY — the V2.3 format is unchanged, and no code here
implements it.

How it would fit: one extra field, e.g. a 16th part

```
V2|<V1>|<sha256>|<phash>|<AI label>|<AI conf>|<AI method>|<key_id>|<sig>
```

or a shorter fingerprint prefix (`<fp16>`, first 16 hex chars of the
SHA-256 fingerprint — 64 bits, enough to disambiguate a registry of
any realistic size, and shorter in the QR). The `key_id` (or prefix)
would be part of the signed message, so it cannot be swapped without
breaking the signature.

What it breaks / costs:

- **Format change.** `parse_v2()` gains a 16-part branch; a 15-part
  code is still V2.3 and must keep verifying (old branch stays).
  The QR gets longer (a `key_id` like `owner-main-2026` is 15 chars;
  a 16-hex prefix is 16 chars) — denser QR, needs a slightly larger
  print, same trade-off as V2.3 already made.
- **Registry lookup becomes mandatory-ish.** A verifier that sees a
  `key_id` it does not know must decide: warn-and-allow (same as
  today) or reject. The unknown-key decision above applies again,
  now per-QR instead of per-public-key-file.
- **Key rotation gets a migration story.** Old QRs (no `key_id`)
  verify by fingerprint lookup as today; new QRs verify by `key_id`
  first, fingerprint as fallback. A signer rotates keys by adding
  the new key to the registry and signing new photos with it; old
  photos keep verifying under the old key until that key is revoked
  or expires — at which point those old photos become FAKE, which is
  the intended consequence of revocation, but also means revoking a
  much-used key invalidates a lot of history at once. (Mitigation:
  per-key expiry dates that outlive the photos' useful life, and
  revoking only on actual compromise, not on routine rotation.)
- **Privacy.** A `key_id` in the QR names the signer in every photo
  shared. A fingerprint prefix is pseudonymous but still linkable
  across photos. If signer anonymity matters, use opaque ids
  (`k-7f3a…`) rather than readable names.

Migration path for old QRs (no re-signing needed): keep the 15-part
branch forever; the registry already maps fingerprints, so any old
QR verifies against the registry as soon as its public key is added
to `keys.json`. New signings use the 16-part form once the format
decision is made. No QR ever needs to be re-issued just for this.

### What still needs a user decision

1. **Strict mode?** Unknown key = warn-and-allow today. Should a
   future version (or a `--strict` flag) REJECT unknown keys? That
   is the secure default for a platform, but it breaks every
   pre-registry QR until its key is registered.
2. **key_id in the QR?** Adopt the 16-part proposal above (and
   `key_id` vs 16-hex fingerprint prefix), or keep identity outside
   the QR (fingerprint lookup only)? This is a format change — it
   needs an explicit go-ahead, and a version bump discussion
   (V2.4? V3?).
3. **Who runs the registry?** `keys.json` in the repo is a local
   file. For the PWA / public use, the registry has to live
   somewhere verifiers can fetch it (repo file, hosted JSON, or
   on-chain later) — and someone has to own adding/revoking keys.
   Until that exists, the registry only helps local verification.
4. **Expiry policy.** How long should a signing key live? The demo
   key expires 2027-12-08 (1 year). A main key needs its own
   expiry, and a rotation plan before it lapses.
5. **Main key registration.** The repo's main `public.pem` is NOT
   in `keys.json` yet — only the demo key (public, safe to list)
   plus two clearly-marked EXAMPLE entries (expired / revoked,
   dummy fingerprints). Adding the main key is the user's call.
6. **Revocation channel.** Today revocation = editing `keys.json`.
   If keys are ever verified from a hosted registry, revocation
   needs a timely distribution story (otherwise a revoked key
   keeps verifying from cached copies).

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

# Check the signing key against the trusted registry as well:
python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt \
    --public-key public.pem --registry keys.json
# -> revoked/expired key: FAKE. Unknown key: warning, still verifies.
# -> pin the expected signer: --key-id demo-2026-12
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
  If a key does leak, revoke it in `keys.json`
  (`python3 key_registry.py revoke <key_id>`) — images signed with
  it then verify as FAKE when checked with `--registry`. Without a
  registry check, a leaked key still verifies: the registry only
  helps verifiers that consult it (see "Key registry" above).
- A V2.3 QR is longer than a V1 one (64-character hash + AI fields +
  88-character signature), so the QR is denser — still scannable, but
  it needs a large enough print size.
