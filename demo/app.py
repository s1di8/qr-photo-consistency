"""Web demo for V2.3 — try it in ~10 seconds, no Python needed.

Upload a photo -> the server signs it (V2.3 QR, Ed25519) -> verifies
the pair and shows the two-axis verdict:

    INTEGRITY • ORIGIN
    REAL • REAL PHOTO (99%)      the file is the signed one, and it is a real photo
    REAL • AI-GENERATED (92%)    the file is the signed one, and it is AI-generated
    FAKE • ...                   the file was edited after signing, or the QR was changed
    UNCERTAIN • ...              signature OK, but metadata or the AI label is disputed

Rules (see README for the full story):
1. Detection always runs on the image itself — never trust a label
   or watermark already on the photo.
2. AI content is labeled AI, period — nobody can claim it as real.
3. Edited after signing = FAKE, directly (hash/pHash beyond tolerance).

Run locally (never deploy this demo publicly — it signs with a
throwaway demo keypair generated in this folder):
    python3 demo/app.py
    # open http://127.0.0.1:5000

The demo keypair (demo_private.pem / demo_public.pem) is generated
on first run and is git-ignored (*.pem). Uploads live in
demo/uploads/ (also git-ignored) and are served back for display.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

DEMO_DIR = Path(__file__).parent
ROOT = DEMO_DIR.parent
sys.path.insert(0, str(ROOT))

from flask import Flask, render_template_string, request, send_from_directory

from ai_detect import describe as describe_ai
from sign_qr import build_signed_qr, save_qr_png
from verify_signed import verify

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_MB = 10

# Location codes for the download/share output. The full address (GPS
# coordinates) is only ever shown inside the app; a download shows
# just the country + city codes. Boxes are rough, extend as needed:
# (place, country code, city code, lat_min, lat_max, lon_min, lon_max).
PLACE_CODES = [
    ("Shenzhen", "CN", "SHN", 22.4, 22.9, 113.8, 114.6),
    ("Bogor", "ID", "BGR", -6.7, -6.4, 106.7, 107.0),
    ("Jakarta", "ID", "JKT", -6.4, -6.0, 106.6, 107.0),
]


def _gps_coords(photo_path: Path) -> tuple[float, float] | None:
    """GPS (lat, lon) from a photo's EXIF, or None when absent."""
    try:
        from PIL import Image

        with Image.open(photo_path) as img:
            exif = img.getexif()
            gps = exif.get_ifd(0x8825) if exif else None
            if not gps:
                return None

            def _dms(values, ref: str) -> float:
                deg = float(values[0]) + float(values[1]) / 60 + float(values[2]) / 3600
                return -deg if ref in ("S", "W") else deg

            lat = _dms(gps[2], str(gps[1]))
            lon = _dms(gps[4], str(gps[3]))
            return lat, lon
    except Exception:  # noqa: BLE001 - no GPS is not an error
        return None


def location_codes(lat: float, lon: float) -> tuple[str, str] | None:
    """(country code, city code) for coordinates, or None when unknown."""
    for _name, country, city, la0, la1, lo0, lo1 in PLACE_CODES:
        if la0 <= lat <= la1 and lo0 <= lon <= lo1:
            return country, city
    return None

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>QR Photo Check — demo V2.3</title>
<style>
body{font-family:system-ui,sans-serif;max-width:760px;margin:2em auto;padding:0 1em;color:#222}
h1{font-size:1.5em} h2{font-size:1.15em;margin-top:2em}
.badge{display:inline-block;padding:.15em .6em;border-radius:1em;font-weight:700;color:#fff}
.ok{background:#1a7f37}.bad{background:#c0392b}.warn{background:#b7791f}.mut{background:#666}
.big{font-size:1.6em;font-weight:800}
.two-axis{font-size:1.2em;font-weight:700}
.timestamp{font-size:1.1em;background:#f4f4f4;padding:.6em .8em;border-left:4px solid #666}
img.photo{max-width:100%;border:1px solid #ccc}
.photowrap{position:relative;display:inline-block;max-width:100%}
.corner{position:absolute;left:10px;bottom:10px;background:rgba(0,0,0,.65);color:#fff;padding:.3em .6em;font-size:.85em;border-radius:4px}
img.qr{width:220px;height:220px}
pre{background:#f4f4f4;padding:1em;overflow:auto;font-size:.85em}
table{border-collapse:collapse} td,th{border:1px solid #ddd;padding:.4em .7em;text-align:left}
.note{color:#555;font-size:.9em}
</style></head><body>
<h1>QR Photo Check — demo V2.3</h1>
<p class="note">Upload a photo, get a signed QR, and see the verdict:
<strong>integrity</strong> (is this the signed file?) &bull;
<strong>origin</strong> (real photo or AI-generated?). The first check
loads the AI model (~15 seconds), the next ones take ~2 seconds.</p>

<h2>1. Create a QR from a photo</h2>
<form action="/sign" method="post" enctype="multipart/form-data">
<input type="file" name="photo" accept="image/*" required>
<button type="submit">Create QR &amp; check</button></form>

<h2>2. Check a photo + QR made in this demo</h2>
<p class="note">Try uploading an edited photo (crop / flip / filter)
with the same QR — it should come out FAKE.</p>
<form action="/verify" method="post" enctype="multipart/form-data">
<p>Photo: <input type="file" name="photo" accept="image/*" required></p>
<p>QR: <input type="file" name="qr_image" accept="image/*">
or paste the QR content: <input type="text" name="qr_text" size="40"></p>
<button type="submit">Check</button></form>

<h2>The rules</h2>
<ul>
<li>Detection always runs on the image itself — a label / watermark
already on the photo is never trusted.</li>
<li>AI content is labeled AI, period — nobody can claim it as a real photo.</li>
<li>Edited after signing = FAKE, directly.</li>
<li>The device in the QR vs the device in the photo's EXIF is also
checked — if they differ, the verdict becomes UNCERTAIN and the
reason is shown.</li>
</ul>

{% if result %}
<hr>
{# Result card: TOP the description (the verdict), BELOW it the
   timestamp (clearly visible), then the other details. #}
<p class="big"><span class="badge {{ result.headline_class }}">{{ result.headline }}</span></p>
<p class="two-axis">{{ result.integrity }} &bull; {{ result.origin_display }}</p>
<p class="timestamp">Photo time (from QR): <strong>{{ result.qr_datetime or "not recorded" }}</strong>
&nbsp;&middot;&nbsp; Checked: {{ result.checked_at }}</p>
<p>
<span class="badge {{ result.integrity_class }}">{{ result.integrity }} — integrity</span>
<span class="badge {{ result.origin_class }}">{{ result.origin_display }} — origin</span>
</p>
{% if result.reason %}<p><strong>Reason:</strong> {{ result.reason }}</p>{% endif %}
<table>
<tr><th>Foto</th><td><div class="photowrap"><img class="photo" src="/uploads/{{ result.photo }}">
{# Corner caption in the spirit of a phone camera watermark
   (small, bottom-left, clearly readable): verdict + timestamp.
   This is only the demo's display overlay — nothing is burned
   into the photo file itself. #}
<div class="corner">{{ result.headline }}{% if result.qr_datetime %} &bull; {{ result.qr_datetime }}{% endif %}</div></div></td></tr>
{% if result.qr_png %}<tr><th>QR (V2.3)</th><td><img class="qr" src="/uploads/{{ result.qr_png }}"><br>
<code>{{ result.qr_text }}</code></td></tr>{% endif %}
<tr><th>Location (in-app only)</th><td>{{ result.loc_full or "not recorded" }}
<span class="note">(full address only here — the download shows location codes only)</span></td></tr>
<tr><th>Confidence (origin)</th><td>{{ result.origin_confidence }}</td></tr>
<tr><th>Method (origin)</th><td>{{ result.origin_method }}</td></tr>
<tr><th>Device in QR</th><td>{{ result.device_qr or "—" }}</td></tr>
<tr><th>Device in photo EXIF</th><td>{{ result.device_exif or "none (device check skipped)" }}</td></tr>
<tr><th>Device match?</th><td>{% if result.device_match is none %}not checked (no camera EXIF)
{% elif result.device_match %}yes{% else %}<strong>NO — device mismatch</strong>{% endif %}</td></tr>
<tr><th>AI label in QR</th><td>{{ result.recorded_ai or "none (old V2.1 code)" }}</td></tr>
<tr><th>AI detection now</th><td>{{ result.fresh_ai }}</td></tr>
<tr><th>AI detection signals</th><td>{{ result.origin_signals }}</td></tr>
</table>
<details><summary>Full detail</summary><pre>{{ result.detail }}</pre></details>
<h2>Download / share result</h2>
<p class="note">The download does NOT contain the full address — only location
codes (country + city), and the fake percentage when the result is
AI-GENERATED (no fake percentage for UNCERTAIN).</p>
<pre>{{ result.share }}</pre>
<form action="/download" method="post">
<input type="hidden" name="verdict_line" value="{{ result.integrity }} • {{ result.origin_display }}">
<input type="hidden" name="fake_pct" value="{{ result.fake_pct if result.fake_pct is not none else '' }}">
<input type="hidden" name="qr_datetime" value="{{ result.qr_datetime or '' }}">
<input type="hidden" name="device_qr" value="{{ result.device_qr or '' }}">
<input type="hidden" name="loc_codes" value="{{ result.loc_codes or '' }}">
<button type="submit">Download result (.txt)</button></form>
{% endif %}
</body></html>"""


def _save_upload(file_storage, subdir: str = "") -> Path | None:
    if file_storage is None or not file_storage.filename:
        return None
    ext = Path(file_storage.filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        return None
    uploads = DEMO_DIR / "uploads"
    uploads.mkdir(exist_ok=True)
    name = f"{uuid.uuid4().hex}{ext}"
    path = uploads / name
    file_storage.save(path)
    return path


def _demo_keypair():
    """The demo's throwaway keypair (generated once, git-ignored)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = DEMO_DIR / "demo_private.pem"
    public = DEMO_DIR / "demo_public.pem"
    if private.exists():
        key = serialization.load_pem_private_key(private.read_bytes(), password=None)
    else:
        key = Ed25519PrivateKey.generate()
        private.write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ))
        public.write_bytes(key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        ))
    return key, public


def _verdict_classes(integrity: str, origin_label: str) -> tuple[str, str]:
    integrity_class = {"REAL": "ok", "FAKE": "bad"}.get(integrity, "warn")
    origin_class = {"AI": "bad", "RL": "ok", "ED": "warn"}.get(origin_label, "mut")
    return integrity_class, origin_class


def share_text(verdict_line: str, fake_pct: int | None, qr_datetime: str | None,
               device_qr: str | None, loc_codes: str | None) -> str:
    """The downloadable/shareable result.

    Privacy rule: the full address (GPS coordinates) is only readable
    inside the app. A download shows the fake percentage and the
    location as codes (country + city) instead — never the address.

    Contract: fake_pct is only passed when the origin label is AI
    (see _render_result). For UNCERTAIN there is no fake percentage —
    the verdict line already says UNCERTAIN, and the p_ai behind it
    is either a veto average of two disagreeing models (cafe man:
    0.47) or a genuinely unsure model (jimbaran: 0.73); neither is
    a "fake %" (Bug 1, 2026-12-10).
    """
    lines = ["QR Photo Check — result"]
    if fake_pct is not None:
        lines.append(f"FAKE {fake_pct}%")
    lines.append(verdict_line)
    if qr_datetime:
        lines.append(f"Photo time: {qr_datetime}")
    if device_qr:
        lines.append(f"Device: {device_qr}")
    lines.append(f"Location: {loc_codes or 'not recorded'}")
    return "\n".join(lines) + "\n"


def _render_result(photo_path: Path, qr_png: Path | None, qr_text: str | None,
                   checked: dict) -> str:
    from datetime import datetime

    integrity_class, origin_class = _verdict_classes(
        checked["integrity"], (checked.get("origin") or {}).get("label", "UN"))
    # Headline: the description at the top of the result card.
    origin_label = (checked.get("origin") or {}).get("label", "UN")
    if checked["integrity"] == "FAKE":
        headline, headline_class = "FAKE", "bad"
    elif checked["integrity"] == "UNCERTAIN":
        headline, headline_class = "UNCERTAIN", "warn"
    elif checked["integrity"] == "INVALID":
        headline, headline_class = "INVALID QR", "bad"
    elif origin_label == "AI":
        headline, headline_class = "AI-GENERATED", "bad"
    elif origin_label == "ED":
        headline, headline_class = "EDITED", "warn"
    elif origin_label == "RL":
        headline, headline_class = "REAL PHOTO", "ok"
    else:
        headline, headline_class = "ORIGIN UNCERTAIN", "warn"
    recorded = checked.get("recorded_ai")
    origin = checked.get("origin") or {}
    # Location: full coordinates are shown only inside the app; the
    # download/share text gets codes only (see share_text()).
    gps = _gps_coords(photo_path)
    codes = location_codes(*gps) if gps else None
    loc_codes = f"{codes[0]} / {codes[1]}" if codes else None
    loc_full = f"{gps[0]:.5f}, {gps[1]:.5f}" if gps else None
    p_ai = origin.get("p_ai")
    # "FAKE xx%" only when the origin verdict is AI. For UNCERTAIN
    # the p_ai is not a fake percentage (see share_text): a veto
    # average of two disagreeing models, or an unsure model — and
    # the two-axis design says UNCERTAIN carries no percentage.
    # (Bug 1, 2026-12-10: cafe man showed "FAKE 47%" next to
    # REAL • UNCERTAIN; jimbaran "FAKE 73%" next to UNCERTAIN.)
    fake_pct = (round(p_ai * 100) if origin_label == "AI"
                and isinstance(p_ai, (int, float)) else None)
    verdict_line = (f"{checked['integrity']} • "
                    f"{checked.get('origin_display') or 'UNCERTAIN'}")
    result = {
        "headline": headline,
        "headline_class": headline_class,
        "integrity": checked["integrity"],
        "origin_display": checked.get("origin_display") or "UNCERTAIN",
        "integrity_class": integrity_class,
        "origin_class": origin_class,
        "reason": checked.get("reason", ""),
        "qr_datetime": checked.get("qr_datetime"),
        "checked_at": datetime.now().strftime("%d %b %Y, %H:%M"),
        "origin_confidence": (f"{origin.get('confidence', 0):.2f}"
                              if origin_label != "UN" else "— (not sure)"),
        "origin_method": origin.get("method", "—"),
        "loc_full": loc_full,
        "loc_codes": loc_codes,
        "fake_pct": fake_pct,
        "share": share_text(verdict_line, fake_pct, checked.get("qr_datetime"),
                            checked.get("device_qr"), loc_codes),
        "photo": photo_path.name,
        "qr_png": qr_png.name if qr_png else None,
        "qr_text": qr_text or "",
        "device_qr": checked.get("device_qr"),
        "device_exif": checked.get("device_exif"),
        "device_match": checked.get("device_match"),
        "recorded_ai": describe_ai(recorded) if recorded else None,
        "fresh_ai": describe_ai(checked["origin"]) if checked.get("origin") else "—",
        # Bug 2 (2026-12-10): show the detection signals — including
        # the second-opinion reason ("second-model-ai") — so an AI
        # origin caught by the second detector can be told apart
        # from one the primary model caught. "—" when the detection
        # produced no signals.
        "origin_signals": (", ".join(origin.get("signals", []))
                           if origin.get("signals") else "—"),
        "detail": "\n".join(checked.get("lines", [])),
    }
    return render_template_string(PAGE, result=result)


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024

    @app.get("/")
    def index():
        return render_template_string(PAGE, result=None)

    @app.get("/uploads/<name>")
    def uploads(name: str):
        return send_from_directory(DEMO_DIR / "uploads", name)

    @app.post("/sign")
    def sign():
        photo = _save_upload(request.files.get("photo"))
        if photo is None:
            return "Upload a JPG/PNG/WebP photo.", 400
        key, public = _demo_keypair()
        info = build_signed_qr(photo, key)
        qr_png = photo.with_name(photo.stem + ".qr.png")
        save_qr_png(info["qr"], qr_png)
        checked = verify(photo, info["qr"], public)
        return _render_result(photo, qr_png, info["qr"], checked)

    @app.post("/download")
    def download():
        # Rebuilt server-side from the result fields (see share_text()).
        # It never contains the full address — fake % + location codes.
        fake_pct = request.form.get("fake_pct") or ""
        text = share_text(
            request.form.get("verdict_line") or "",
            int(fake_pct) if fake_pct.isdigit() else None,
            request.form.get("qr_datetime") or None,
            request.form.get("device_qr") or None,
            request.form.get("loc_codes") or None,
        )
        return app.response_class(
            text, mimetype="text/plain",
            headers={"Content-Disposition":
                     "attachment; filename=qr-photo-result.txt"})

    @app.post("/verify")
    def verify_route():
        photo = _save_upload(request.files.get("photo"))
        if photo is None:
            return "Upload a JPG/PNG/WebP photo.", 400
        qr_text = (request.form.get("qr_text") or "").strip()
        qr_file = request.files.get("qr_image")
        if qr_file and qr_file.filename:
            from qr_scan import decode_qr_image

            tmp = _save_upload(qr_file)
            if tmp is None:
                return "QR must be a JPG/PNG/WebP image.", 400
            qr_text = decode_qr_image(tmp) or ""
        if not qr_text:
            return "Provide a QR image or paste the QR content.", 400
        _, public = _demo_keypair()
        checked = verify(photo, qr_text, public)
        return _render_result(photo, None, qr_text, checked)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000)
