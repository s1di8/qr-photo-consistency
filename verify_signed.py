"""Verify a signed V2 QR for an image.

Usage:
    # From a local file
    python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt --public-key public.pem

    # Directly from the destination URL (image is downloaded first, then checked)
    python3 verify_signed.py --url https://example.com/photo.jpg \
        --qr-file qr-v2.txt --public-key public.pem

    python3 verify_signed.py --image photo.jpg --qr "V2|..." --public-key public.pem

    # QR from a QR image (scanned, no need to type the QR content):
    python3 verify_signed.py --image photo.jpg --qr-image qr-v2.png \
        --public-key public.pem

    # Check the signing key against the trusted registry (keys.json):
    python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt \
        --public-key public.pem --registry keys.json
    # A revoked or expired key -> FAKE. A key not in the registry ->
    # a warning, but the QR still verifies (backwards compatibility:
    # old QRs were signed before any registry existed). With no
    # --registry, no key check runs at all. See key_registry.py and
    # SIGNED_V2.md ("Key registry") for the design.

    # Photo conditions (fill in as seen in the photo):
    python3 verify_signed.py --image photo.jpg --qr-file qr-v2.txt \
        --public-key public.pem --weather CLR --lighting BRIGHT \
        --road false --tod DAY_AM --env OUTDOOR

    # Without --weather / --lighting / --road / --tod / --env, the photo
    # conditions are guessed automatically from the image (photo_analysis.py).
    # Manually typed values win over automatic guesses.

Checked, in order:
    1. Whether the V2 format is correct
    2. Whether the Ed25519 signature is valid with the public key
       (changed QR / payload -> invalid signature -> FAKE)
    2b. Key registry (only with --registry / registry=): is the
       signing key still trusted? Revoked or expired -> FAKE.
       Unknown key (not in the registry) -> warning, still verifies.
    3. Image hash:
       - SHA-256 matches -> file unchanged (REAL, exact)
       - SHA-256 differs but pHash distance <= 8 -> same content, file only
         re-encoded / resized (REAL, re-encoded)
       - pHash distance > 8 -> image content changed (FAKE)
    4. V1 logic match with the photo (V1 validator)
       (signature valid but metadata does not match -> UNCERTAIN)
    5. V2.3 AI label: detection is re-run on the presented image and
       compared with the label recorded in the QR. A high-confidence
       disagreement (QR says real photo, detection now says AI, or
       vice versa) -> UNCERTAIN (the file is still the signed one,
       but what it is has become disputed). Old V2/V2.1 codes without
       AI fields still verify; their fresh detection is shown in
       --detail but does not change the verdict.

Results — two independent axes, always shown together:
    Integrity (signature + hashes): REAL / FAKE / UNCERTAIN
    Origin (AI detection): REAL PHOTO / AI-GENERATED / UNCERTAIN
    e.g. "Result: REAL • AI-GENERATED (92%) — ..." means the file is
    exactly what was signed, and what was signed is an AI image.
    REAL alone never describes a photo: it only says "untampered".

    REAL / VERIFIED  -> signature valid, content matches, logic consistent
    FAKE             -> content changed or signature invalid
    UNCERTAIN        -> signature valid, but logic inconsistent, or the
                        AI label is disputed by a fresh detection
    INVALID QR FORMAT -> not V2 format

V2.3 format: V2|<V1>|<sha256>|<phash>|<AI label>|<AI conf>|<AI method>|<sig>
AI label: AI (AI-generated) / RL (real photo) / UN (uncertain).
AI method: vit (ML model) / heur (heuristic, no model).

The verify() function below is importable (used by the web demo and
tests); main() is only the CLI wrapper around it.

Exits with code 0 only for REAL / VERIFIED, 1 otherwise.
"""
from __future__ import annotations

import argparse
import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from ai_detect import (
    ai_mismatch,
    describe,
    detect,
    explain,
    format_ai_field,
    origin_summary,
    parse_ai_field,
)
from image_hash import (
    PHASH_SAME_THRESHOLD,
    download_image,
    hamming_distance,
    phash_file,
    sha256_file,
)
from make_qr import dominant_hexes
from photo_analysis import auto_context
from qr_scan import resolve_qr_image
from validator_qr import check_qr_photo, dominant_rgb_hex, read_exif_from_path


def b64url_decode(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def format_qr_datetime(date_str: str, time_str: str) -> str:
    """Human-readable QR date+time: DDMMYYYY + HHMM -> '08 Dec 2026, 08:57'."""
    from datetime import datetime

    try:
        dt = datetime.strptime(date_str + time_str, "%d%m%Y%H%M")
        return dt.strftime("%d %b %Y, %H:%M")
    except ValueError:
        return f"{date_str} {time_str}"


def parse_v2(qr_string: str):
    """Return (v1, sha256, phash_or_None, signature_b64, ai_dict_or_None) or None.

    15 parts = V2.3 (with AI label/conf/method); 12 = V2.1; 11 = old V2.
    """
    parts = qr_string.strip().split("|")
    if parts[0] != "V2":
        return None
    if len(parts) == 15:  # V2.3: V2 + 8 V1 fields + sha + phash + 3 AI fields + sig
        ai = parse_ai_field("|".join(parts[11:14]))
        if ai is None:
            return None
        return "|".join(parts[1:9]), parts[9], parts[10], parts[14], ai
    if len(parts) == 12:  # V2.1: V2 + 8 V1 fields + sha + phash + sig
        return "|".join(parts[1:9]), parts[9], parts[10], parts[11], None
    if len(parts) == 11:  # old V2: without phash
        return "|".join(parts[1:9]), parts[9], None, parts[10], None
    return None


def resolve_image(args) -> Path:
    if args.url:
        print(f"Downloading image from: {args.url}")
        return download_image(args.url)
    return Path(args.image)


def verify(image_path, qr_string: str, public_key_path, overrides: dict | None = None,
           registry=None, key_id: str | None = None) -> dict:
    """Verify a signed V2 QR against an image. No printing, no exiting.

    `registry`: a registry dict, a path to keys.json, or None (default:
    no key check — every existing QR verifies exactly as before).
    `key_id`: optionally pin the expected signing key by its registry
    id; the fingerprint of the supplied public key must belong to
    that entry. With a registry, a revoked/expired key -> FAKE; a key
    not in the registry -> a warning line, but verification proceeds.

    Returns a dict with the two-axis verdict — "integrity" ("REAL" |
    "FAKE" | "UNCERTAIN" | "INVALID", also under the old key "verdict"),
    "origin" (the fresh detection dict) and "origin_display"
    (e.g. "AI-GENERATED (92%)") — plus "reason", the human-readable
    "lines" the CLI prints, and the structured fields (hashes, AI
    labels, V1 result). Registry outcome is in "key_status"
    ("usable" | "unknown" | "revoked" | "expired" | "unchecked")
    with "key_id" / "key_fingerprint" when a registry was consulted.
    """
    image_path = Path(image_path)
    overrides = overrides or {}
    lines: list[str] = []
    out: dict = {
        "verdict": "UNCERTAIN",
        "integrity": "UNCERTAIN",
        "reason": "",
        "lines": lines,
        "v1": None,
        "claimed_hash": None,
        "claimed_phash": None,
        "actual_hash": None,
        "actual_phash": None,
        "phash_distance": None,
        "re_encoded": False,
        "recorded_ai": None,
        "fresh_ai": None,
        "origin": None,
        "origin_display": None,
        "explanation": None,
        "mismatch_reason": None,
        "v1_result": None,
        "has_exif": False,
        "device_qr": None,
        "device_exif": None,
        "device_match": None,
        "qr_datetime": None,
        "key_status": "unchecked",
        "key_id": None,
        "key_fingerprint": None,
        "country": None,
    }

    def done(verdict: str, reason: str = "") -> dict:
        out["verdict"] = verdict
        out["integrity"] = verdict
        out["reason"] = reason
        return out

    parsed = parse_v2(qr_string)
    if parsed is None:
        lines.append("Result: INVALID QR FORMAT (not V2 format)")
        return done("INVALID", "not V2 format")
    v1, claimed_hash, claimed_phash, signature_b64, recorded_ai = parsed
    out.update({"v1": v1, "claimed_hash": claimed_hash,
                "claimed_phash": claimed_phash, "recorded_ai": recorded_ai})
    lines.append(f"V1 payload: {v1}")
    # The photo's recorded time, clearly visible (result-card layout:
    # verdict first, timestamp right below it, never buried).
    v1_parts = v1.split("|")
    if len(v1_parts) == 8:
        out["qr_datetime"] = format_qr_datetime(v1_parts[6], v1_parts[7])
        lines.append(f"Photo time (from QR): {out['qr_datetime']}")
    lines.append(f"SHA-256 in QR: {claimed_hash}")
    if claimed_phash:
        lines.append(f"pHash in QR: {claimed_phash}")
    if recorded_ai is not None:
        lines.append(f"AI label in QR: {describe(recorded_ai)}")
    else:
        lines.append("AI label in QR: none (V2.1 code, predates AI labels)")
    # Country of origin from the presented photo's GPS EXIF
    # (location.py). A fact about the file in hand, shown whatever
    # the verdict — a FAKE photo from CN is still from CN. No GPS
    # in the file means no country line; never guessed.
    from location import photo_country

    out["country"] = photo_country(image_path)
    if out["country"]:
        lines.append(f"Photo country (GPS): {out['country']['code']} "
                     f"({out['country']['name']})")

    from cryptography.hazmat.primitives import serialization
    from cryptography.exceptions import InvalidSignature

    public_key = serialization.load_pem_public_key(Path(public_key_path).read_bytes())
    if recorded_ai is not None:
        signed_message = (
            f"{v1}|{claimed_hash}|{claimed_phash}|{format_ai_field(recorded_ai)}"
        ).encode("utf-8")
    elif claimed_phash:
        signed_message = f"{v1}|{claimed_hash}|{claimed_phash}".encode("utf-8")
    else:
        signed_message = f"{v1}|{claimed_hash}".encode("utf-8")
    try:
        public_key.verify(b64url_decode(signature_b64), signed_message)
    except (InvalidSignature, ValueError):
        lines.append("Result: FAKE — invalid signature "
                     "(QR / payload was changed)")
        return done("FAKE", "invalid signature (QR / payload was changed)")
    lines.append("Signature valid.")

    # Key registry (opt-in): is the signing key still trusted? Runs
    # AFTER the signature check — a forged QR is FAKE either way,
    # and only a genuinely-signed QR can be killed by revocation.
    # The QR format carries no key id (see SIGNED_V2.md), so identity
    # comes from the fingerprint of the public key supplied here,
    # optionally pinned to a --key-id.
    if registry is not None:
        from key_registry import check_public_key

        key_status, key_entry, key_reason = check_public_key(
            public_key_path, registry, key_id=key_id)
        out["key_status"] = key_status
        out["key_fingerprint"] = key_entry.get("fingerprint") if key_entry else None
        out["key_id"] = key_entry.get("key_id") if key_entry else key_id
        if key_status == "usable":
            lines.append(f"Signing key: {out['key_id']} "
                         f"({out['key_fingerprint'][:16]}...) — trusted, active.")
        elif key_status == "unknown":
            # --key-id pins the expected signer: if that id exists in
            # the registry but this public key is not it, the QR was
            # signed by a different key than expected -> reject.
            if key_id is not None:
                from key_registry import get_key, load_registry

                if get_key(load_registry(registry), key_id=key_id) is not None:
                    lines.append(f"Result: FAKE — signing key does not match "
                                 f"--key-id {key_id}")
                    return done("FAKE", f"signing key does not match --key-id {key_id}")
            lines.append("Warning: signing key is NOT in the registry "
                         "(unknown signer) — verifying anyway for backwards "
                         "compatibility; add the key to keys.json to trust it.")
        else:  # revoked or expired: the signature can no longer be trusted
            lines.append(f"Result: FAKE — signing key {key_reason}")
            return done("FAKE", f"signing key {key_reason}")

    actual_hash = sha256_file(image_path)
    out["actual_hash"] = actual_hash
    lines.append(f"SHA-256 of the image now: {actual_hash}")
    re_encoded = False
    if actual_hash == claimed_hash:
        lines.append("SHA-256 matches: the file has not changed at all.")
    elif claimed_phash:
        actual_phash = phash_file(image_path)
        distance = hamming_distance(claimed_phash, actual_phash)
        out.update({"actual_phash": actual_phash, "phash_distance": distance})
        lines.append(f"SHA-256 differs, pHash of the image now: {actual_phash} "
                     f"(Hamming distance: {distance}, limit: {PHASH_SAME_THRESHOLD})")
        if distance <= PHASH_SAME_THRESHOLD:
            lines.append("Image content is the same — the file was only re-encoded / resized.")
            re_encoded = True
        else:
            lines.append("Result: FAKE — image content changed "
                         "after signing")
            return done("FAKE", "image content changed after signing")
    else:
        lines.append("Result: FAKE — image was changed after signing "
                     "(SHA-256 mismatch)")
        return done("FAKE", "image was changed after signing (SHA-256 mismatch)")
    out["re_encoded"] = re_encoded

    # V2.3: re-run AI detection on the presented image and compare
    # with the label recorded in the QR. This runs even when the V1
    # logic below fails, so --detail always shows the detection.
    fresh_ai = detect(image_path)
    out["fresh_ai"] = fresh_ai
    out["origin"] = fresh_ai
    out["origin_display"] = origin_summary(fresh_ai)
    lines.append(f"AI detection now: {describe(fresh_ai)}")
    # Bug 2 (2026-12-10): the second-opinion reason used to be
    # invisible — an AI verdict gave no hint whether the primary
    # model caught it or the second detector did. Name the
    # second-opinion signals here so --detail (and check.py --detail,
    # which prints these lines) shows why the origin is AI.
    second_signals = [s for s in fresh_ai.get("signals", [])
                      if s.startswith("second-model-")]
    if second_signals:
        lines.append(
            "AI detection note: second opinion — "
            + ", ".join(second_signals)
            + " (the second detector called this AI-generated; "
              "the primary model alone would have missed it)")
    if "screenshot-suspect" in fresh_ai.get("signals", []):
        # Bang's screenshot rule: screen-shaped pixels, no camera
        # EXIF. A REAL call was downgraded to UNCERTAIN in
        # ai_detect — say why, so UNCERTAIN here is not mistaken
        # for detector doubt about AI.
        lines.append(
            "AI detection note: screenshot-suspect — no camera EXIF "
            "and screen-shaped pixels, so this is not stamped REAL "
            "PHOTO (a screenshot is not a camera photo)")
    if "edited-filtered" in fresh_ai.get("signals", []):
        # Bang's EDITED rule: the pixels look AI to the detector
        # but the photo carries camera EXIF — a real photo altered
        # by a filter/edit, labelled EDITED, not AI-GENERATED.
        lines.append(
            "AI detection note: edited/filtered — the detector "
            "reads these pixels as AI, but camera EXIF says a real "
            "photo was altered (beauty filter / edit), so the "
            "origin is EDITED, not AI-GENERATED")
    mismatch_reason = ai_mismatch(recorded_ai, fresh_ai)
    out["mismatch_reason"] = mismatch_reason
    if mismatch_reason:
        lines.append(f"Warning: {mismatch_reason}")

    hexes = dominant_hexes(image_path)
    photo_rgb = tuple(dominant_rgb_hex(h) for h in hexes)
    lines.append(f"Dominant colors: {hexes} -> {photo_rgb}")
    exif = read_exif_from_path(image_path)
    has_exif = bool(exif and (exif.get("camera_model") or exif.get("captured_at")))
    out["has_exif"] = has_exif
    camera_model = (exif or {}).get("camera_model")
    out["device_qr"] = v1.split("|")[0]
    out["device_exif"] = camera_model
    # Plain-English "why this label" for the result card / API.
    out["explanation"] = explain(
        fresh_ai, device=camera_model or out["device_qr"])
    lines.append(f"Why: {out['explanation']}")
    # The device check only runs when the photo's EXIF actually names
    # a camera. A screenshot or chat recompression strips the camera
    # tag — that is "no device to compare", not a mismatch — so the
    # check is skipped (with a warning) instead of failing the photo.
    # A photo WITH camera EXIF is always checked against the QR.
    check_device = bool(camera_model)
    if not has_exif:
        lines.append("Warning: this image has no EXIF, "
                     "device & date cannot be verified from the file.")
    elif not check_device:
        lines.append("Warning: no camera EXIF — device check skipped "
                     "(screenshots and chat photos often strip it).")

    ctx = auto_context(image_path, overrides={
        "weather": overrides.get("weather"),
        "lighting": overrides.get("lighting"),
        "road": overrides.get("road"),
        "time_of_day": overrides.get("time_of_day"),
        "environment": overrides.get("environment"),
    })
    analysis = ctx["analysis"]
    out["analysis"] = analysis
    lines.append(f"Auto analysis: lighting {analysis['lighting']} "
                 f"({analysis['lighting_confidence']}), weather {analysis['weather']} "
                 f"({analysis['weather_confidence']}), road {analysis['road']}, "
                 f"env {analysis['environment']}, tod {analysis['time_of_day']}")
    weather = ctx["weather"] or "CLR"
    lighting = ctx["lighting"] or "BRIGHT"
    if ctx["weather"] is None:
        lines.append("Warning: weather is uncertain, using CLR as fallback.")
    if ctx["time_of_day"] is None:
        lines.append("Note: time cannot be guessed from the image — time check skipped.")

    result = check_qr_photo(
        qr_raw=v1,
        photo_rgb=photo_rgb,
        photo_weather=weather,
        photo_lighting=lighting,
        photo_road=ctx["road"],
        photo_time_of_day=ctx["time_of_day"],
        photo_environment=ctx["environment"],
        photo_path=image_path if check_device else None,
    )
    out["v1_result"] = result
    # Device: matched, mismatched, or not checked (no camera EXIF —
    # or the QR honestly says UNKNOWN, which is also "not checked").
    if not check_device:
        out["device_match"] = None
    elif out["device_qr"] == "UNKNOWN":
        out["device_match"] = None
    elif result["detail"].get("device") == "null":
        out["device_match"] = False
    else:
        out["device_match"] = True
    lines.append(f"V1 logic check: {result['consistent']} {result['label']}")
    lines.append(f"Details: {result['detail']}")
    if not result["consistent"]:
        failed = [k for k, v in result["detail"].items() if v == "null"]
        lines.append(f"Mismatched fields: {', '.join(failed)}")
        if "device" in failed:
            # A device mismatch is the editorial-fraud signal: the
            # photo claims one camera, its EXIF names another. Say
            # so plainly instead of burying it in "Details:".
            lines.append(
                f"Device mismatch: QR claims {out['device_qr']}, "
                f"photo EXIF camera is {camera_model}. "
                f"({result['detail'].get('device_info')})"
            )
        # A re-encoded / resized file can shift the dominant colors
        # slightly (e.g. the 3rd slot changes from R to G),
        # even though pHash already proved the content is the same. If
        # ONLY colors fail, that is a warning — not proof of forgery.
        # If other fields (weather, device, date, time) fail,
        # it stays UNCERTAIN.
        if re_encoded and failed and all(f.startswith("hex_") for f in failed):
            lines.append("Warning: dominant colors shifted due to re-encoding/resizing, "
                         "but pHash proves the image content is the same.")
        else:
            reason = "signature valid, but metadata does not match the photo"
            if "device" in failed:
                reason += (f" (device mismatch: QR claims {out['device_qr']}, "
                           f"EXIF says {camera_model})")
            elif failed:
                reason += f" (mismatched: {', '.join(failed)})"
            lines.append(f"Result: UNCERTAIN • {out['origin_display']} — {reason}")
            return done("UNCERTAIN", reason)

    note = " (file re-encoded, same content)" if re_encoded else ""
    if mismatch_reason:
        lines.append(f"Result: UNCERTAIN • {out['origin_display']} — {mismatch_reason}")
        return done("UNCERTAIN", mismatch_reason)
    lines.append(f"Result: REAL • {out['origin_display']} — signature valid, "
                 f"content matches, and metadata matches the photo{note}")
    return done("REAL", "")


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify a signed V2 QR")
    parser.add_argument("--image", help="Local image path")
    parser.add_argument("--url", help="Image URL (checked directly from the destination URL)")
    parser.add_argument("--qr", help="V2 QR content")
    parser.add_argument("--qr-file", help="Text file containing the V2 QR content")
    parser.add_argument("--qr-image", help="V2 QR image file/URL — its content is scanned (qr_scan.py)")
    parser.add_argument("--public-key", default="public.pem")
    parser.add_argument("--registry", default=None,
                        help="Registry JSON (keys.json) to check the signing key against")
    parser.add_argument("--key-id", default=None,
                        help="Expected signing key id in the registry (pins the signer)")
    parser.add_argument("--weather", help="Weather code (auto if not given)")
    parser.add_argument("--lighting", help="BRIGHT | DIM | DARK (auto if not given)")
    parser.add_argument("--road", choices=["true", "false"], help="Road present or not (auto if not given)")
    parser.add_argument("--tod", help="DAY_AM | DAY_PM | NIGHT_PM | NIGHT_AM (auto from EXIF if not given)")
    parser.add_argument("--env", choices=["INDOOR", "OUTDOOR"], help="Environment (auto if not given)")
    args = parser.parse_args()

    if args.qr_file:
        qr_string = Path(args.qr_file).read_text().strip()
    elif args.qr_image:
        qr_string = resolve_qr_image(args.qr_image)
        if not qr_string:
            parser.error(f"QR could not be read from: {args.qr_image}")
    elif args.qr:
        qr_string = args.qr.strip()
    else:
        parser.error("Provide one of: --qr, --qr-file, or --qr-image")
    if bool(args.image) == bool(args.url):
        parser.error("Provide one of: --image or --url")

    image_path = resolve_image(args)
    if not image_path.exists():
        parser.error(f"Image not found: {image_path}")

    result = verify(image_path, qr_string, args.public_key, overrides={
        "weather": args.weather,
        "lighting": args.lighting,
        "road": {"true": True, "false": False}.get(args.road) if args.road else None,
        "time_of_day": args.tod,
        "environment": args.env,
    }, registry=args.registry, key_id=args.key_id)
    print("\n".join(result["lines"]))
    raise SystemExit(0 if result["verdict"] == "REAL" else 1)


if __name__ == "__main__":
    main()
