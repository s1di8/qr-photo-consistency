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
proof): the primary detector alone misses the cafe-outfit-man photo
(test_fixtures/cafe-outfit-man-ai.jpg, a photorealistic AI portrait
shown as a phone screenshot, p_ai 0.02 — called a real photo). V2.5
(2026-12-10) tried to fix that with a face-specialist veto, but the
veto was built on an inverted label index (see the SECOND_MODEL_ID
comment below) and does not work — the miss is still a confident
REAL. It also cannot prove a photo is real — it only says the image
does not look like the AI images it was trained on. Detection is a
signal, not proof; the integrity axis (signature + hashes) is what
proves the file is the signed one.

Set QR_AI_MODEL to a local model directory or another HF model id to
use a different (or pre-downloaded) model, e.g. for offline use or
tests. Set QR_AI_MODEL=off to skip the model and always use
heuristics.
"""
from __future__ import annotations

import os
import re
import warnings
from pathlib import Path

MODEL_ID = "manishpandey68/detection-of-ai-generated-images-through-ViT"
MODEL_LICENSE = "not stated on the model page (see module docstring)"
MODEL_BASE = "google/vit-base-patch16-224-in21k"

# V2.5 second opinion: a face specialist. The primary model confidently
# missed one photorealistic AI portrait (cafe-outfit-man, p_ai 0.02),
# and no threshold fixes a confident miss. This model is trained only
# on faces, so it gets a VETO, not a vote: it can only pull a confident
# REAL down to UNCERTAIN, never push anything to AI on its own. Same
# ViT interface — but NOT the same label order: its config puts FAKE
# at index 0 (id2label {0: FAKE, 1: REAL}), so the AI index is read
# from the config (see _ai_class_index), never assumed.
#
# CORRECTION 2026-12-10 (Bug 4): V2.5 originally assumed index 1 =
# FAKE for this model ("verified empirically" by reading probs[1] and
# calling it p_ai — circular). The config and the training dataset
# (desireemcv/face-real-vs-fake, class_label {0: FAKE, 1: REAL}) both
# say index 1 is REAL. The face model actually calls the cafe man
# REAL 0.92 (and real faces REAL 0.63-0.92) — it does NOT flag the AI
# portrait. The V2.5 veto only fired because the code misread P(REAL)
# as P(AI). With the index fixed, the veto no longer fires on the
# current fixtures and the cafe-man miss is back to a confident REAL
# (see TestFaceVeto). The veto code stays — correctly indexed, it
# fires if the face model ever confidently says AI — but the
# face-specialist fix for the cafe-man miss does NOT work; finding a
# verified face model (or another detector) is still open.
SECOND_MODEL_ID = "desireemcv/vit-face-real-vs-fake"

# The face model fires on images with no real face to judge (it was
# trained on face crops), so the veto only runs when a face detector
# (YuNet, OpenCV) actually finds a prominent face. Gate measured
# 2026-12-10 on local images (largest-face area fraction / score):
# cafe man 0.009 / 0.95, harvest 0.0021 / 0.72, jimbaran 0.0001 / 0.78,
# guitar 0.0009 / 0.67, jalan: no face. The 0.005 / 0.8 cut keeps the
# cafe-man fix while the harvest and Jimbaran photos stay untouched —
# set on this small set, so re-check it when new fixtures arrive.
FACE_MIN_FRACTION = 0.005
FACE_MIN_SCORE = 0.8
FACE_MODEL_DEFAULT = "~/.cache/qr-photo-consistency/face_detection_yunet_2023mar.onnx"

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

_SECOND_MODEL = None
_SECOND_MODEL_TRIED = False
_SECOND_MODEL_ERROR = None
_SECOND_MODEL_SOURCE = None


def _model_dir() -> str | None:
    """Where to load the model from, or None to skip it."""
    override = os.environ.get("QR_AI_MODEL")
    if override == "off":
        return None
    return override or MODEL_ID


def _second_model_dir() -> str | None:
    """Where to load the face-specialist model from, or None to skip it."""
    override = os.environ.get("QR_AI_SECOND_MODEL")
    if override == "off":
        return None
    return override or SECOND_MODEL_ID


def _ai_class_index(model) -> int:
    """Index of the AI/FAKE class, read from the model's config labels.

    Never assume an index: the primary model puts FAKE at 1
    (id2label {0: REAL, 1: FAKE}) while the face model puts FAKE at 0
    ({0: FAKE, 1: REAL}). V2.5 hardcoded index 1 for both and silently
    inverted the face model — its veto fired exactly when the face
    model was confident the photo was REAL. When no label names an AI
    class, fall back to 1 with a loud warning: a wrong index flips
    the verdict without any visible error.
    """
    id2label = getattr(model.config, "id2label", None) or {}
    for idx, label in id2label.items():
        if re.search(r"\b(fake|ai|synthetic)\b", str(label).lower()):
            return int(idx)
    warnings.warn(
        "ai_detect: model config labels do not name an AI/FAKE class "
        f"({dict(id2label)}); assuming the AI class is index 1 — "
        "verify this, a wrong index silently flips the verdict",
        UserWarning, stacklevel=2)
    return 1


def _load_vit(source: str):
    """Load a ViT image classifier from a local dir or HF id.

    Downloads only the files inference needs — the repo may also hold
    training checkpoints (optimizer.pt etc.) that would waste hundreds
    of MB. Prefers the local cache (no network round-trip: the hub
    check through this VM's proxy is very slow) and only downloads
    when the model is not cached yet. Returns ((model, processor,
    ai_index), resolved_source), or raises. ai_index is the AI/FAKE
    class index from the model's own config (see _ai_class_index).
    """
    import torch
    from transformers import ViTForImageClassification, ViTImageProcessor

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
    return (model, processor, _ai_class_index(model)), source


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
        _MODEL, _MODEL_SOURCE = _load_vit(source)
        return _MODEL
    except Exception as exc:  # noqa: BLE001 - model is best-effort
        _MODEL_ERROR = f"{type(exc).__name__}: {exc}"
        return None


def _load_second_model():
    """Load the face-specialist veto model. None if unavailable."""
    global _SECOND_MODEL, _SECOND_MODEL_TRIED, _SECOND_MODEL_ERROR
    global _SECOND_MODEL_SOURCE
    if _SECOND_MODEL_TRIED:
        return _SECOND_MODEL
    _SECOND_MODEL_TRIED = True
    source = _second_model_dir()
    if source is None:
        _SECOND_MODEL_ERROR = "second model disabled (QR_AI_SECOND_MODEL=off)"
        return None
    try:
        _SECOND_MODEL, _SECOND_MODEL_SOURCE = _load_vit(source)
        return _SECOND_MODEL
    except Exception as exc:  # noqa: BLE001 - model is best-effort
        _SECOND_MODEL_ERROR = f"{type(exc).__name__}: {exc}"
        return None


def model_status() -> dict:
    """Whether the ML detector is usable (loads it on first call)."""
    loaded = _load_model()
    return {
        "available": loaded is not None,
        "model": _MODEL_SOURCE if loaded else None,
        "error": _MODEL_ERROR,
    }


def second_model_status() -> dict:
    """Whether the face-specialist veto model is usable."""
    loaded = _load_second_model()
    return {
        "available": loaded is not None,
        "model": _SECOND_MODEL_SOURCE if loaded else None,
        "error": _SECOND_MODEL_ERROR,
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


def _detect_with_model(image_path: Path, loaded=None, source=None) -> dict:
    import torch
    from PIL import Image

    if loaded is None:
        loaded = _load_model()
        source = _MODEL_SOURCE or MODEL_ID
    model, processor, ai_index = loaded
    with Image.open(image_path) as img:
        image = img.convert("RGB")
    inputs = processor(images=image, return_tensors="pt")
    with torch.no_grad():
        logits = model(**inputs).logits
    probs = torch.softmax(logits, dim=-1)[0]
    # The AI/FAKE class index comes from the model's own config
    # (see _ai_class_index) — the two supported models disagree:
    # primary manishpandey68 puts FAKE at 1, the face model at 0.
    # Hardcoding 1 silently inverted the face model (Bug 4, 2026-12-10).
    p_ai = float(probs[ai_index])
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
        "model": source,
        "signals": _heuristic_signals(image_path),
        "p_ai": round(p_ai, 4),
    }


def _largest_face_fraction(image_path: Path) -> float | None:
    """Largest detected face as a fraction of image area, or None.

    YuNet (cv2.FaceDetectorYN) with the ONNX model cached under
    ~/.cache/qr-photo-consistency (QR_FACE_MODEL overrides the path,
    "off" disables the gate). Only faces scoring >= FACE_MIN_SCORE
    count. None means the gate is unavailable — the caller then
    skips the veto rather than guessing.
    """
    override = os.environ.get("QR_FACE_MODEL")
    if override == "off":
        return None
    model_path = override or os.path.expanduser(FACE_MODEL_DEFAULT)
    if not os.path.isfile(model_path):
        return None
    try:
        import cv2

        image = cv2.imread(str(image_path))
        if image is None:
            return None
        height, width = image.shape[:2]
        detector = cv2.FaceDetectorYN_create(model_path, "",
                                             (width, height))
        detector.setScoreThreshold(FACE_MIN_SCORE)
        _ok, faces = detector.detect(image)
        if faces is None or len(faces) == 0:
            return 0.0
        return max(float(f[2] * f[3]) / (width * height) for f in faces)
    except Exception:  # noqa: BLE001 - gate is best-effort
        return None


def _face_veto(primary: dict, image_path: Path) -> dict | None:
    """V2.5: let the face specialist veto a confident REAL call.

    Returns a replacement UNCERTAIN result when the primary model is
    confidently sure the photo is real but the face model is
    confidently sure it is AI-generated — the exact shape of the
    cafe-man miss (primary RL 0.98, face AI 0.92). The veto only
    runs when a face detector finds a prominent face (see
    _largest_face_fraction): without that gate the face model also
    vetoed real photos with tiny or no faces (harvest photo,
    face AI 0.87). Otherwise None: the veto never creates an AI
    call and never touches an AI or UNCERTAIN primary result, so it
    cannot add false AI verdicts. The second model loads only on
    this path, so AI/UNCERTAIN primaries pay no extra cost. Any
    load failure means no veto.
    """
    if primary["label"] != LABEL_REAL:
        return None
    fraction = _largest_face_fraction(image_path)
    if fraction is None or fraction < FACE_MIN_FRACTION:
        return None
    second = _load_second_model()
    if second is None:
        return None
    try:
        face = _detect_with_model(image_path, second,
                                  _SECOND_MODEL_SOURCE or SECOND_MODEL_ID)
    except Exception:  # noqa: BLE001 - veto is best-effort
        return None
    if face["label"] != LABEL_AI:
        return None
    p_ai = round((primary["p_ai"] + face["p_ai"]) / 2, 4)
    return {
        "label": LABEL_UNCERTAIN,
        "confidence": round(max(p_ai, 1.0 - p_ai), 4),
        "method": METHOD_MODEL,
        "model": primary["model"],
        "signals": [*primary["signals"], "face-model-disagrees",
                    f"face-fraction-{fraction:.3f}"],
        "p_ai": p_ai,
        "second_model": face["model"],
        "second_p_ai": face["p_ai"],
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
            result = _detect_with_model(path)
            # V2.5 face veto: a confident REAL the face specialist
            # disputes becomes UNCERTAIN instead of a confident miss.
            return _face_veto(result, path) or result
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
