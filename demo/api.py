"""JSON API for the future Android APK (V2.5).

Same sign + verify flow as the HTML demo (`demo/app.py`), but every
endpoint speaks JSON so an app can call it:

    POST /api/sign   — photo in, signed QR + two-axis verdict out
    POST /api/verify — photo + QR in, two-axis verdict out
    GET  /api/health — status ok + version
    GET  /api        — endpoint index

Run locally (development only — no auth, throwaway demo keypair):

    python3 demo/api.py
    # listens on http://127.0.0.1:5001

WARNING: this signs with the demo keypair in demo/ (demo_private.pem),
the same throwaway key as the HTML demo. It proves the flow end to
end, but a production APK backend must use a real, protected signing
key and add authentication — see API.md.

All responses are JSON, including errors:
    400 — bad input (missing file, wrong extension, missing QR)
    422 — the QR could not be read / is not a V2 QR
    500 — server error (model failure, unexpected exception)
"""
from __future__ import annotations

import base64
import sys
import tempfile
import uuid
from pathlib import Path

DEMO_DIR = Path(__file__).parent
ROOT = DEMO_DIR.parent
sys.path.insert(0, str(ROOT))

from flask import Flask, jsonify, request

from ai_detect import describe as describe_ai
from ai_detect import origin_summary, origin_word
from sign_qr import build_signed_qr, save_qr_png
from verify_signed import verify

API_VERSION = "V2.5"
ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp"}
MAX_MB = 10


def _demo_keypair():
    """The demo's throwaway keypair — SAME files as demo/app.py.

    Generated once on first run, git-ignored (*.pem). Production
    must replace this with a real protected key (see API.md).
    """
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


def _save_upload(file_storage, tmpdir: Path) -> Path | None:
    """Save an uploaded file into tmpdir, or None when missing/invalid."""
    if file_storage is None or not file_storage.filename:
        return None
    ext = Path(file_storage.filename).suffix.lower()
    if ext not in ALLOWED_EXT:
        return None
    path = tmpdir / f"{uuid.uuid4().hex}{ext}"
    file_storage.save(path)
    return path


def _ai_json(ai: dict | None) -> dict | None:
    """Normalize an ai_detect result dict for JSON output."""
    if not ai:
        return None
    return {
        "label": ai.get("label"),
        "label_word": origin_word(ai.get("label", "UN")),
        "confidence": ai.get("confidence"),
        "method": ai.get("method"),
        "p_ai": ai.get("p_ai"),
        "signals": list(ai.get("signals") or []),
        "summary": describe_ai(ai),
    }


def _verdict_json(checked: dict) -> dict:
    """Shared two-axis verdict payload for /api/sign and /api/verify."""
    origin = checked.get("origin") or {}
    recorded = checked.get("recorded_ai")
    return {
        "integrity": checked.get("integrity"),
        "origin": origin_word(origin.get("label", "UN")),
        "origin_label": origin.get("label"),
        "origin_display": checked.get("origin_display"),
        "verdict": (f"{checked.get('integrity')} • "
                    f"{checked.get('origin_display') or 'UNCERTAIN'}"),
        "reason": checked.get("reason", ""),
        "photo_time": checked.get("qr_datetime"),
        "device_qr": checked.get("device_qr"),
        "device_exif": checked.get("device_exif"),
        "device_match": checked.get("device_match"),
        "ai": _ai_json(origin),
        "recorded_ai": _ai_json(recorded),
        "signals": list(origin.get("signals") or []),
    }


def _error(message: str, code: int):
    return jsonify({"error": message}), code


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_MB * 1024 * 1024

    @app.errorhandler(400)
    def bad_request(_exc):
        return jsonify({"error": "Bad request"}), 400

    @app.errorhandler(404)
    def not_found(_exc):
        return jsonify({"error": "Not found"}), 404

    @app.errorhandler(405)
    def method_not_allowed(_exc):
        return jsonify({"error": "Method not allowed"}), 405

    @app.errorhandler(413)
    def too_large(_exc):
        return jsonify({"error": f"File too large (max {MAX_MB} MB)"}), 413

    @app.errorhandler(500)
    def server_error(exc):
        return jsonify({"error": f"Server error: {exc}"}), 500

    @app.get("/api/health")
    def health():
        return jsonify({
            "status": "ok",
            "service": "qr-photo-consistency",
            "version": API_VERSION,
        })

    @app.get("/api")
    def index():
        return jsonify({
            "service": "qr-photo-consistency",
            "version": API_VERSION,
            "endpoints": {
                "POST /api/sign": "multipart photo -> signed QR + verdict",
                "POST /api/verify": "multipart photo + qr/qr_text -> verdict",
                "GET /api/health": "status ok + version",
            },
        })

    @app.post("/api/sign")
    def sign():
        with tempfile.TemporaryDirectory(prefix="qr-api-") as tmp:
            tmpdir = Path(tmp)
            photo = _save_upload(request.files.get("photo"), tmpdir)
            if photo is None:
                return _error(
                    "Upload a photo in field 'photo' "
                    "(JPG, JPEG, PNG, or WebP).", 400)
            try:
                key, public = _demo_keypair()
                info = build_signed_qr(photo, key)
                qr_png_path = tmpdir / "qr.png"
                save_qr_png(info["qr"], qr_png_path)
                qr_png_b64 = base64.b64encode(qr_png_path.read_bytes()).decode("ascii")
                checked = verify(photo, info["qr"], public)
            except Exception as exc:  # noqa: BLE001 - surfaced as JSON 500
                return _error(f"Signing failed: {exc}", 500)
            payload = _verdict_json(checked)
            payload.update({
                "qr_text": info["qr"],
                "qr_png_base64": qr_png_b64,
                "qr_png_media_type": "image/png",
                "sha256": info["sha256"],
                "phash": info["phash"],
                "device": info["device"],
            })
            return jsonify(payload)

    @app.post("/api/verify")
    def verify_route():
        with tempfile.TemporaryDirectory(prefix="qr-api-") as tmp:
            tmpdir = Path(tmp)
            photo = _save_upload(request.files.get("photo"), tmpdir)
            if photo is None:
                return _error(
                    "Upload a photo in field 'photo' "
                    "(JPG, JPEG, PNG, or WebP).", 400)
            qr_text = (request.form.get("qr_text") or "").strip()
            qr_file = request.files.get("qr")
            if qr_file and qr_file.filename:
                tmp_qr = _save_upload(qr_file, tmpdir)
                if tmp_qr is None:
                    return _error("QR must be a JPG, JPEG, PNG, or WebP image.", 400)
                from qr_scan import decode_qr_image

                qr_text = decode_qr_image(tmp_qr) or ""
                if not qr_text:
                    return _error(
                        "QR could not be read from the uploaded image.", 422)
            if not qr_text:
                return _error(
                    "Provide a QR image in field 'qr' or paste the QR "
                    "content in field 'qr_text'.", 400)
            try:
                _, public = _demo_keypair()
                checked = verify(photo, qr_text, public)
            except Exception as exc:  # noqa: BLE001 - surfaced as JSON 500
                return _error(f"Verification failed: {exc}", 500)
            if checked.get("integrity") == "INVALID":
                payload = _verdict_json(checked)
                payload["error"] = ("Invalid QR format: not a V2 QR "
                                    "(expected V2|<payload>|<hash>|...).")
                return jsonify(payload), 422
            payload = _verdict_json(checked)
            reason = checked.get("reason", "")
            payload["checks"] = {
                "signature": ("invalid" if "invalid signature" in reason
                              else "valid"),
                "sha256_match": (
                    checked.get("actual_hash") == checked.get("claimed_hash")
                    if checked.get("actual_hash") and checked.get("claimed_hash")
                    else None),
                "phash_distance": checked.get("phash_distance"),
                "re_encoded": checked.get("re_encoded"),
                "ai_mismatch": checked.get("mismatch_reason"),
                "key_status": checked.get("key_status"),
            }
            return jsonify(payload)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5001)
