"""AI-generation detection (V2.3) — DETECTION, not self-declaration.

The origin label in a V2.3 QR (REAL PHOTO / AI-GENERATED / UNCERTAIN)
comes from running a detector on the image at signing time. A signer
claiming "this is real" means nothing on its own, so there is
deliberately no flag to set the label by hand.

detect(image) returns a dict:
    {"label": "AI" | "REAL" | "UNCERTAIN",
     "confidence": 0.0-1.0,
     "method": "vit" | "heur",
     "model": "<hf model id>" | None,
     "signals": [...]}

Layers, in order:
1. ML model (primary, method "vit"): a ViT image classifier fine-tuned
   to tell AI-generated images from human photos
   (manishpandey68/detection-of-ai-generated-images-through-ViT,
   ViTForImageClassification, labels REAL/FAKE). The model is
   downloaded once from Hugging Face (~330 MB, cached in
   ~/.cache/huggingface) and then runs fully offline on CPU.
   It was chosen over dima806/ai_vs_human_generated_image_detection
   (Apache-2.0) because on our local 11-image eval set it caught
   3 of 4 modern AI images (dima806 caught 0 of 4), at the cost of
   being less sure about one unusual real photo (a dark silhouette,
   which now lands UNCERTAIN instead of a confident call).
   NOTE: the manishpandey68 model page states NO license — if this
   project is ever shipped commercially, confirm its license first
   or switch back to the Apache-2.0 dima806 model with
   QR_AI_MODEL=dima806/ai_vs_human_generated_image_detection.
2. Heuristic signals (weak, supporting only, method "heur"): camera
   EXIF present or not, and similar file facts. These NEVER produce an
   AI or REAL verdict on their own — without the model the result is
   always UNCERTAIN, with the signals listed for a human to read.
   (A real photo can easily have no EXIF: screenshots, chat-app
   recompression, crops. And an AI image can carry fake EXIF.)

Call thresholds (chosen on the local 11-image eval set, 2026-12-08):
the model outputs p_ai, the probability the image is AI-generated.
    p_ai >= 0.75  -> AI-generated
    p_ai <= 0.25  -> real photo
    in between    -> UNCERTAIN (the model is not sure; a human decides)
The thresholds are deliberately wide: a 0.5 cut would have called
a real dark-silhouette photo AI-generated (p_ai 0.73). "High
confidence" for the verify-time mismatch rule is >= 0.75, which
every AI/REAL call satisfies by construction.

Known limits (measured 2026-12-08, local set: 7 real photos, 4 AI
images — the AI set is small, so treat these as indicative, not
proof): the detector misses the cafe-outfit-man photo
(test_fixtures/cafe-outfit-man-ai.jpg, a photorealistic AI portrait
shown as a phone screenshot, p_ai 0.02 — called a real photo). It
also cannot prove a photo is real — it only says the image does not
look like the AI images it was trained on. Detection is a signal,
not proof; the integrity axis (signature + hashes) is what proves
the file is the signed one.

Set QR_AI_MODEL to a local model directory or another HF model id to
use a different (or pre-downloaded) model, e.g. for offline use or
tests. Set QR_AI_MODEL=off to skip the model and always use
heuristics.
"""
from __future__ import annotations

import os
from pathlib import Path

MODEL_ID = "manishpandey68/detection-of-ai-generated-images-through-ViT"
MODEL_LICENSE = "not stated on the model page (see module docstring)"
MODEL_BASE = "google/vit-base-patch16-224-in21k"

# Label codes used inside the V2.3 QR (short, to keep the QR small).
LABEL_AI = "AI"
LABEL_REAL = "RL"
LABEL_UNCERTAIN = "UN"

# Method codes used inside the V2.3 QR.
METHOD_MODEL = "vit"    # the ViT detector below
METHOD_HEURISTIC = "heur"  # no model available, signals only

# p_ai cut-offs for a confident call (see module docstring).
AI_CALL_THRESHOLD = 0.75
REAL_CALL_THRESHOLD = 0.25

# A fresh detection only disputes a recorded label when it is this sure.
# Every AI/REAL call already meets this by construction (see above).
HIGH_CONFIDENCE = 0.75

_MODEL = None       # (model, processor) once loaded
_MODEL_TRIED = False
_MODEL_ERROR = None
_MODEL_SOURCE = None  # where the loaded model actually came from


def _model_dir() -> str | None:
    """Where to load the model from, or None to skip it."""
    override = os.environ.get("QR_AI_MODEL")
    if override == "off":
        return None
    return override or MODEL_ID


def _load_model():
    """Load (and first download) the detector. Returns None if unavailable."""
    global _MODEL, _MODEL_TRIED, _MODEL_ERROR, _MODEL_SOURCE
    if _MODEL_TRIED:
        return _MODEL
    _MODEL_TRIED = True
    source = _model_dir()
    if source is None:
        _MODEL_ERROR = "model disabled (QR_AI_MODEL=off)"
        return None
    try:
        import torch
        from transformers import ViTForImageClassification, ViTImageProcessor

        # Resolve to a local directory first, downloading only the files
        # inference needs — the repo also holds training checkpoints
        # (optimizer.pt etc.) that would waste hundreds of MB.
        # Prefer the local cache (no network round-trip: the hub check
        # through this VM's proxy is very slow) and only download when
        # the model is not cached yet.
        if not os.path.isdir(source):
            from huggingface_hub import snapshot_download

            patterns = [
                "config.json",
                "preprocessor_config.json",
                "model.safetensors",
            ]
            try:
                source = snapshot_download(source, allow_patterns=patterns,
                                           local_files_only=True)
            except Exception:
                source = snapshot_download(source, allow_patterns=patterns)
        torch.set_num_threads(max(1, os.cpu_count() or 1))
        processor = ViTImageProcessor.from_pretrained(source)
        model = ViTForImageClassification.from_pretrained(source)
        model.eval()
        _MODEL = (model, processor)
        _MODEL_SOURCE = source
        return _MODEL
    except Exception as exc:  # noqa: BLE001 - model is best-effort
        _MODEL_ERROR = f"{type(exc).__name__}: {exc}"
        return None


def model_status() -> dict:
    """Whether the ML detector is usable (loads it on first call)."""
    loaded = _load_model()
    return {
        "available": loaded is not None,
        "model": _MODEL_SOURCE if loaded else None,
        "error": _MODEL_ERROR,
    }


def _heuristic_signals(image_path: Path) -> list[str]:
    """Weak file facts. Informational only — never a verdict."""
    signals: list[str] = []
    try:
        from PIL import Image

        with Image.open(image_path) as img:
            exif = img.getexif()
            has_camera = False
            has_time = False
            if exif:
                # 271 = Make, 272 = Model, 306 = DateTime
                has_camera = bool(exif.get(271) or exif.get(272))
                has_time = bool(exif.get(306))
            signals.append("has-camera-exif" if has_camera else "no-camera-exif")
            signals.append("has-capture-time" if has_time else "no-capture-time")
            signals.append(f"format-{str(img.format or 'unknown').lower()}")
            signals.append(f"size-{img.size[0]}x{img.size[1]}")
    except Exception:  # noqa: BLE001 - unreadable file: no signals
        signals.append("unreadable-image")
    return signals


def _detect_with_model(image_path: Path) -> dict:
    import torch
    from PIL import Image

    model, processor = _load_model()
    with Image.open(image_path) as img:
        image = img.convert("RGB")
    inputs = processor(images=image, return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits
    probs = torch.softmax(logits, dim=-1)[0]
    # Both supported models put the AI/FAKE class at index 1 and the
    # real/human class at index 0 (dima806: human/AI-generated,
    # manishpandey68: REAL/FAKE).
    p_ai = float(probs[1])
    if p_ai >= AI_CALL_THRESHOLD:
        label, confidence = LABEL_AI, p_ai
    elif p_ai <= REAL_CALL_THRESHOLD:
        label, confidence = LABEL_REAL, 1.0 - p_ai
    else:
        # In between: the model leans one way but not enough to call
        # it. Confidence is the probability of the nearest call.
        label, confidence = LABEL_UNCERTAIN, max(p_ai, 1.0 - p_ai)
    return {
        "label": label,
        "confidence": round(confidence, 4),
        "method": METHOD_MODEL,
        "model": _MODEL_SOURCE or MODEL_ID,
        "signals": _heuristic_signals(image_path),
        "p_ai": round(p_ai, 4),
    }


def detect(image) -> dict:
    """Detect whether an image is AI-generated.

    `image` is a file path (str/Path) or raw image bytes.
    Returns label AI / REAL / UNCERTAIN + confidence + method + signals.
    Without the ML model the label is always UNCERTAIN.
    """
    if isinstance(image, (bytes, bytearray)):
        import io
        import tempfile

        tmp = Path(tempfile.mktemp(suffix=".jpg"))
        tmp.write_bytes(bytes(image))
        try:
            return detect(tmp)
        finally:
            tmp.unlink(missing_ok=True)
    path = Path(image)
    if not path.exists():
        raise FileNotFoundError(f"Image not found: {path}")
    loaded = _load_model()
    if loaded is not None:
        try:
            return _detect_with_model(path)
        except Exception as exc:  # noqa: BLE001 - model failed: fall back
            _MODEL_ERROR = f"{type(exc).__name__}: {exc}"
    return {
        "label": LABEL_UNCERTAIN,
        "confidence": 0.0,
        "method": METHOD_HEURISTIC,
        "model": None,
        "signals": _heuristic_signals(path),
        "p_ai": None,
    }


def origin_word(label: str) -> str:
    """The origin axis in words: AI-GENERATED / REAL PHOTO / UNCERTAIN."""
    if label == LABEL_AI:
        return "AI-GENERATED"
    if label == LABEL_REAL:
        return "REAL PHOTO"
    return "UNCERTAIN"


def origin_summary(result: dict) -> str:
    """One-line origin axis for one-liners, e.g. 'AI-GENERATED (92%)'.

    UNCERTAIN carries no percentage — the model is not sure.
    """
    word = origin_word(result["label"])
    if result["label"] == LABEL_UNCERTAIN:
        return word
    return f"{word} ({result['confidence'] * 100:.0f}%)"


def format_ai_field(result: dict) -> str:
    """Compact QR form: <label>|<confidence 2dp>|<method>, e.g. AI|0.97|vit."""
    return f"{result['label']}|{result['confidence']:.2f}|{result['method']}"


def parse_ai_field(field: str) -> dict | None:
    """Parse a QR AI field back into a dict, or None if malformed."""
    parts = field.split("|")
    if len(parts) != 3:
        return None
    label, conf, method = parts
    if label not in (LABEL_AI, LABEL_REAL, LABEL_UNCERTAIN):
        return None
    if method not in (METHOD_MODEL, METHOD_HEURISTIC):
        return None
    try:
        confidence = float(conf)
    except ValueError:
        return None
    if not 0.0 <= confidence <= 1.0:
        return None
    return {"label": label, "confidence": confidence, "method": method}


def ai_mismatch(recorded: dict | None, fresh: dict) -> str | None:
    """Compare a recorded AI label with a fresh detection.

    Returns a human-readable reason when the fresh detection confidently
    contradicts the recorded label, else None. Only a recorded AI or
    REAL claim can be contradicted — an UNCERTAIN record claims nothing,
    and a low-confidence fresh detection claims nothing either.
    """
    if not recorded:
        return None
    if recorded["label"] not in (LABEL_AI, LABEL_REAL):
        return None
    if fresh["label"] not in (LABEL_AI, LABEL_REAL):
        return None
    if fresh["label"] == recorded["label"]:
        return None
    if fresh["confidence"] < HIGH_CONFIDENCE:
        return None
    rec = "AI-generated" if recorded["label"] == LABEL_AI else "real photo"
    now = "AI-generated" if fresh["label"] == LABEL_AI else "real photo"
    return (
        f"AI-detection mismatch: QR says {rec}, "
        f"detection now says {now} ({fresh['confidence']:.2f}, {fresh['method']})"
    )


def describe(result: dict) -> str:
    """Detailed one-line summary, e.g. 'AI-GENERATED (0.92, vit)'."""
    return f"{origin_word(result['label'])} ({result['confidence']:.2f}, {result['method']})"
