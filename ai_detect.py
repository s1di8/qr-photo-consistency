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
1b. Second opinion (ensemble, method "vit"): a second detector
   (Organika/sdxl-detector, a Swin classifier trained on
   SDXL-generated images, labels artificial/human) always runs
   alongside the primary, and p_ai is the MAX of the two — the
   models fail on different images (the primary misses one
   photorealistic AI portrait, the second misses a non-SDXL AI
   photo), so the max-rule catches both while real photos stay
   safe on the measured fixtures. The old face-specialist veto
   (V2.5) was dropped: the face model never separated AI from real
   faces (p_ai 0.08 on the AI portrait) and the veto only ever
   fired because of an inverted label index. The second model is
   CC-BY-NC-3.0 — fine for demo/testing, not for commercial
   shipping (same flag as the primary's missing license).
2. Heuristic signals (weak, supporting only, method "heur"): camera
   EXIF present or not, and similar file facts. These NEVER produce an
   AI or REAL verdict on their own — without the model the result is
   always UNCERTAIN, with the signals listed for a human to read.
   (A real photo can easily have no EXIF: screenshots, chat-app
   recompression, crops. And an AI image can carry fake EXIF.)
3. Screenshot rule (2026-12-11): a screenshot is not a camera photo,
   so a REAL verdict on a screenshot-suspect image (no camera EXIF,
   screen-shaped pixels) is downgraded to UNCERTAIN — "not
   AI-generated" is not the same claim as "real camera photo". An
   AI verdict is never downgraded. See SCREEN_ASPECT_MIN below.
4. EDITED rule (2026-12-11): an AI verdict on a photo WITH camera
   EXIF becomes EDITED — measured cases are real photos with a
   beauty filter/edit, whose smoothed skin reads as AI to the
   models. AI without camera EXIF stays AI-GENERATED, so the catch
   is preserved. See LABEL_EDITED below.

Call thresholds (chosen on the local 11-image eval set, 2026-12-08):
the model outputs p_ai, the probability the image is AI-generated.
    p_ai >= 0.75  -> AI-generated
    p_ai <= 0.25  -> real photo
    in between    -> UNCERTAIN (the model is not sure; a human decides)
The thresholds are deliberately wide: a 0.5 cut would have called
a real dark-silhouette photo AI-generated (p_ai 0.73). "High
confidence" for the verify-time mismatch rule is >= 0.75, which
every AI/REAL call satisfies by construction.

Known limits (measured 2026-12-08 and 2026-12-10, local set: 5
fixtures — 2 AI, 3 real — so treat these as indicative, not proof):
the primary detector alone misses the cafe-outfit-man photo
(test_fixtures/cafe-outfit-man-ai.jpg, a photorealistic AI portrait
shown as a phone screenshot, p_ai 0.02 — called a real photo). The
V4 ensemble (2026-12-10) fixes that measured miss: the second model
rates the same photo AI 0.997, so the max-rule verdict is
AI-GENERATED. V2.5 (2026-12-10) had tried a face-specialist veto
instead, but the veto was built on an inverted label index and the
face model never separated AI from real faces — it was dropped.
Detection still cannot prove a photo is real — it only says the
image does not look like the AI images it was trained on.
Detection is a signal, not proof; the integrity axis (signature +
hashes) is what proves the file is the signed one.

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

# V4 second opinion: an ensemble, not a veto. The primary model
# confidently missed one photorealistic AI portrait (cafe-outfit-man,
# p_ai 0.02), and no threshold fixes a confident miss. The second
# model is a general AI detector (Organika/sdxl-detector, a Swin
# classifier trained on SDXL-generated images), so it gets a VOTE,
# not a veto: p_ai is the max of the two models' p_ai, and the
# verdict comes from the usual 0.25/0.75 band. The two models fail
# on different images — the primary misses cafe-man (0.02) but
# catches the guitar photo (0.99); the second catches cafe-man
# (0.997) but misses the guitar (0.12) — so the max-rule catches
# both, and on the measured fixtures no real photo crosses 0.75
# (jimbaran stays UNCERTAIN at 0.73, same as with the primary
# alone; jalan and harvest stay REAL).
#
# The V2.5 face specialist (desireemcv/vit-face-real-vs-fake) was
# dropped: it never separated AI from real faces (p_ai 0.08 on the
# AI portrait, 0.08-0.28 on real faces) and its veto only ever fired
# because V2.5 read its label index backwards. Its YuNet face gate
# went with it.
#
# Label order: Organika's config puts the AI class at index 0
# (id2label {0: "artificial", 1: "human"}), so the AI index is read
# from the config (see _ai_class_index), never assumed — and the
# regex there must match "artificial", or the index silently falls
# back to 1 and inverts the model (the exact Bug-4 failure mode).
# License: CC-BY-NC-3.0 — fine for demo/testing, not for commercial
# shipping.
SECOND_MODEL_ID = "Organika/sdxl-detector"

# Label codes used inside the V2.3 QR (short, to keep the QR small).
LABEL_AI = "AI"
LABEL_REAL = "RL"
LABEL_UNCERTAIN = "UN"
# EDITED (2026-12-11, Bang's design): the detector says AI but the
# photo carries camera EXIF — measured cases are real photos with a
# beauty filter / edit (Yunita's filtered selfie, both models AI;
# a DecoPic cat-filter photo, AI 93% with EXIF match; synthetic
# beauty-filtered selfie, primary p_ai 0.955). Smoothing skin reads
# as AI to the models, but the camera evidence says a real photo was
# altered, so the honest origin is EDITED — not AI-GENERATED, and
# not REAL PHOTO either. AI without camera EXIF stays AI-GENERATED
# (cafe-man, guitar): generated/downloaded images have no camera
# EXIF, so the catch is preserved. Residual hole, accepted: an AI
# image with faked camera EXIF lands EDITED instead of AI — still a
# warning label, never a clean REAL PHOTO, and the device-match
# check still runs against the faked EXIF.
LABEL_EDITED = "ED"

# Method codes used inside the V2.3 QR.
METHOD_MODEL = "vit"    # the ViT detector below
METHOD_HEURISTIC = "heur"  # no model available, signals only

# p_ai cut-offs for a confident call (see module docstring).
AI_CALL_THRESHOLD = 0.75
REAL_CALL_THRESHOLD = 0.25

# Screenshot rule (Bang's decision, 2026-12-10): a screenshot is not
# a camera photo, so it must not be stamped REAL PHOTO — it gets
# UNCERTAIN. Measured trigger: a slot-game win screenshot signed
# REAL • REAL PHOTO (89%), and a screenshot OF an AI image could
# launder AI into REAL the same way. There is no screenshot
# category in the models, so this is a heuristic, honestly labelled
# with the "screenshot-suspect" signal: no camera EXIF AND
# screen-shaped pixels — aspect ratio >= 1.95 (modern phones are
# ~19.5:9 to 21:9; camera photos are 4:3 / 3:2 / 16:9) or an exact
# common screen resolution (16:9 screens included). Camera EXIF
# exempts a photo outright: the narzo shoots 1464x3264 (aspect
# 2.23) and those are real camera photos. Accepted cost: a real
# tall photo shared through chat (EXIF stripped) also lands
# UNCERTAIN instead of REAL PHOTO — without camera evidence it
# cannot be told apart from a screenshot, and REAL PHOTO is a
# claim we should not make blind. An AI verdict is never
# downgraded: a screenshot of an AI image stays AI-GENERATED, the
# stronger and safer label.
SCREEN_ASPECT_MIN = 1.95
SCREEN_RESOLUTIONS = {
    (1080, 2400), (1080, 2340), (1080, 2280), (1080, 2160),
    (1080, 1920), (1440, 3200), (1440, 3040), (1440, 2960),
    (1440, 2560), (1170, 2532), (1179, 2556), (1290, 2796),
    (1242, 2688), (1284, 2778), (828, 1792), (750, 1334),
    (720, 1600), (720, 1560), (720, 1440), (720, 1280),
}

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
    """Where to load the second-opinion model from, or None to skip it."""
    override = os.environ.get("QR_AI_SECOND_MODEL")
    if override == "off":
        return None
    return override or SECOND_MODEL_ID


def _ai_class_index(model) -> int:
    """Index of the AI/FAKE class, read from the model's config labels.

    Never assume an index: the primary model puts FAKE at 1
    (id2label {0: REAL, 1: FAKE}) while the second model puts its AI
    class at 0 ({0: "artificial", 1: "human"}). V2.5 hardcoded index
    1 for both and silently inverted the face model — its veto fired
    exactly when the face model was confident the photo was REAL.
    The regex must name every AI label the supported models use,
    including "artificial": without it the Organika index falls back
    to 1 with a warning and the model is silently inverted — the
    exact Bug-4 failure mode. When no label names an AI class, fall
    back to 1 with a loud warning: a wrong index flips the verdict
    without any visible error.
    """
    id2label = getattr(model.config, "id2label", None) or {}
    for idx, label in id2label.items():
        if re.search(r"\b(fake|ai|synthetic|artificial|generated)\b",
                     str(label).lower()):
            return int(idx)
    warnings.warn(
        "ai_detect: model config labels do not name an AI/FAKE class "
        f"({dict(id2label)}); assuming the AI class is index 1 — "
        "verify this, a wrong index silently flips the verdict",
        UserWarning, stacklevel=2)
    return 1


def _load_classifier(source: str):
    """Load an image classifier from a local dir or HF id.

    Downloads only the files inference needs — the repo may also hold
    training checkpoints (optimizer.pt etc.) that would waste hundreds
    of MB. Prefers the local cache (no network round-trip: the hub
    check through this VM's proxy is very slow) and only downloads
    when the model is not cached yet. Returns ((model, processor,
    ai_index), resolved_source), or raises. ai_index is the AI/FAKE
    class index from the model's own config (see _ai_class_index).
    Uses the Auto classes: the primary is a ViT, the second model is
    a Swin, and the ViT-only loader fails on a Swin config.
    """
    import torch
    from transformers import AutoImageProcessor, AutoModelForImageClassification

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
    processor = AutoImageProcessor.from_pretrained(source)
    model = AutoModelForImageClassification.from_pretrained(source)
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
        _MODEL, _MODEL_SOURCE = _load_classifier(source)
        return _MODEL
    except Exception as exc:  # noqa: BLE001 - model is best-effort
        _MODEL_ERROR = f"{type(exc).__name__}: {exc}"
        return None


def _load_second_model():
    """Load the second-opinion ensemble model. None if unavailable."""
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
        _SECOND_MODEL, _SECOND_MODEL_SOURCE = _load_classifier(source)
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
    """Whether the second-opinion ensemble model is usable."""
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


def _screenshot_suspect(signals: list[str]) -> bool:
    """Screen-shaped pixels with no camera EXIF (see SCREEN_* above)."""
    if "has-camera-exif" in signals:
        return False
    for signal in signals:
        if signal.startswith("size-"):
            try:
                w, h = (int(x) for x in signal[5:].split("x"))
            except ValueError:
                return False
            if (w, h) in SCREEN_RESOLUTIONS or (h, w) in SCREEN_RESOLUTIONS:
                return True
            return max(w, h) / max(1, min(w, h)) >= SCREEN_ASPECT_MIN
    return False


def _apply_edited_rule(result: dict) -> dict:
    """AI verdict + camera EXIF -> EDITED (see LABEL_EDITED above).

    Runs after the ensemble/tiebreaker: a tiebreak result is RL/UN,
    never AI, so it passes through untouched. Scores stay as
    measured — confidence still says how strongly the pixels look
    AI, the label now says what that most likely means given the
    camera evidence.
    """
    if result["label"] != LABEL_AI:
        return result
    if "has-camera-exif" not in result["signals"]:
        return result
    result = dict(result)
    result["label"] = LABEL_EDITED
    result["signals"] = list(result["signals"]) + ["edited-filtered"]
    return result


def _apply_screenshot_rule(result: dict) -> dict:
    """Downgrade REAL -> UNCERTAIN without camera evidence.

    The detector scores stay untouched (p_ai is what the models
    said); only the label changes, because "not AI-generated" is
    not the same claim as "real camera photo". AI and UNCERTAIN
    verdicts pass through with the signal added for the detail view.

    Widened 2026-12-13 (Bang's live APK test): an AI Spider-Man
    wallpaper (webp, no camera EXIF, not screen-shaped) signed
    REAL • REAL PHOTO (93%) — illustration-style AI slips past
    both models. REAL PHOTO is a provenance claim, so it now
    requires camera EXIF outright, not just non-screenshot shape.
    Accepted cost: a real photo shared through chat (EXIF
    stripped) lands UNCERTAIN instead of REAL PHOTO.
    """
    screenshot = _screenshot_suspect(result["signals"])
    no_camera = "has-camera-exif" not in result["signals"]
    if not screenshot and not no_camera:
        return result
    result = dict(result)
    extra = []
    if screenshot:
        extra.append("screenshot-suspect")
    if no_camera:
        extra.append("no-camera-evidence")
    result["signals"] = list(result["signals"]) + extra
    if result["label"] == LABEL_REAL:
        result["label"] = LABEL_UNCERTAIN
        p_ai = result.get("p_ai")
        result["confidence"] = (
            round(max(p_ai, 1.0 - p_ai), 4) if p_ai is not None else 0.0)
    return result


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
    # primary manishpandey68 puts FAKE at 1, Organika puts
    # "artificial" at 0. Hardcoding 1 silently inverted the old face
    # model (Bug 4, 2026-12-10).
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


def _second_opinion(primary: dict, image_path: Path) -> dict | None:
    """V4: the second detector votes — p_ai is the max of the two.

    Returns a replacement result built from max(primary p_ai,
    second p_ai) under the usual 0.25/0.75 band. The second model
    always runs when it loads: it catches the AI portrait the
    primary confidently misses (cafe-man: primary 0.02, second
    0.997), and the max-rule keeps real photos safe because the
    second model is near-zero on them. A "second-model-ai" signal
    marks verdicts the primary alone would have missed, so the
    detail output can say why the photo is AI. Returns None when
    the second model cannot load — then the primary result stands.

    EXIF tiebreaker (V4.1, widened in V4.2): the models can
    strongly disagree in either direction. The red-shirt
    selfie showed Organika false-positiving a real photo
    (primary 0.003, second 0.93) while cafe-man is the mirror
    image (primary 0.02, second 0.997). The only evidence
    separating them is camera EXIF: the real selfie has it,
    the AI portrait has none. So when the primary leans real
    (p_ai < 0.5) and the second says AI (p_ai >= 0.75) but the
    photo carries camera EXIF, the primary verdict is returned
    as-is and marked with the "exif-tiebreak" signal. Without
    camera EXIF the max-rule stands (cafe-man stays AI). V4.2
    widened the condition from a confident primary REAL call
    (p_ai <= 0.25) because the 1647 selfie scored primary 0.33
    on its untouched original — UNCERTAIN, leaning real —
    while Organika said 0.94 AI, so the old rule still let the
    live PWA call it AI. One direction only: a primary AI call
    is never overruled, and an uncertain primary is never
    upgraded to REAL — it stays UNCERTAIN.
    """
    second = _load_second_model()
    if second is None:
        return None
    try:
        other = _detect_with_model(image_path, second,
                                   _SECOND_MODEL_SOURCE or SECOND_MODEL_ID)
    except Exception:  # noqa: BLE001 - second opinion is best-effort
        return None
    if (primary["p_ai"] < 0.5
            and other["p_ai"] >= AI_CALL_THRESHOLD
            and "has-camera-exif" in primary["signals"]):
        signals = list(primary["signals"])
        signals.append("exif-tiebreak")
        return {
            "label": primary["label"],
            "confidence": primary["confidence"],
            "method": primary["method"],
            "model": primary["model"],
            "signals": signals,
            "p_ai": primary["p_ai"],
            "second_model": other["model"],
            "second_p_ai": other["p_ai"],
        }
    p_ai = round(max(primary["p_ai"], other["p_ai"]), 4)
    if p_ai >= AI_CALL_THRESHOLD:
        label, confidence = LABEL_AI, p_ai
    elif p_ai <= REAL_CALL_THRESHOLD:
        label, confidence = LABEL_REAL, 1.0 - p_ai
    else:
        # In between: the ensemble leans one way but not enough to
        # call it. Confidence is the probability of the nearest call.
        label, confidence = LABEL_UNCERTAIN, max(p_ai, 1.0 - p_ai)
    signals = list(primary["signals"])
    if other["label"] == LABEL_AI and primary["label"] != LABEL_AI:
        signals.append("second-model-ai")
    return {
        "label": label,
        "confidence": round(confidence, 4),
        "method": METHOD_MODEL,
        "model": primary["model"],
        "signals": signals,
        "p_ai": p_ai,
        "second_model": other["model"],
        "second_p_ai": other["p_ai"],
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
            # V4 ensemble: the second detector votes — p_ai is the
            # max of the two, so the cafe-man miss is caught.
            result = _second_opinion(result, path) or result
            return _apply_screenshot_rule(_apply_edited_rule(result))
        except Exception as exc:  # noqa: BLE001 - model failed: fall back
            _MODEL_ERROR = f"{type(exc).__name__}: {exc}"
    return _apply_screenshot_rule({
        "label": LABEL_UNCERTAIN,
        "confidence": 0.0,
        "method": METHOD_HEURISTIC,
        "model": None,
        "signals": _heuristic_signals(path),
        "p_ai": None,
    })


def origin_word(label: str) -> str:
    """The origin axis in words: AI-GENERATED / REAL PHOTO / EDITED /
    UNCERTAIN."""
    if label == LABEL_AI:
        return "AI-GENERATED"
    if label == LABEL_REAL:
        return "REAL PHOTO"
    if label == LABEL_EDITED:
        return "EDITED"
    return "UNCERTAIN"


def origin_summary(result: dict) -> str:
    """One-line origin axis for one-liners, e.g. 'AI-GENERATED (92%)'.

    UNCERTAIN carries no percentage — the model is not sure.
    """
    word = origin_word(result["label"])
    if result["label"] == LABEL_UNCERTAIN:
        return word
    return f"{word} ({result['confidence'] * 100:.0f}%)"


def explain(result: dict, device: str | None = None) -> str:
    """One short, neutral English sentence saying WHY this label.

    For the result card / API "explanation" field: laypeople should
    not just see a verdict, they should see the evidence behind it
    (Bang, 2026-12-12). Authenticity only — the wording never
    accuses the person. `device` is the camera model when known
    (EXIF or QR); "UNKNOWN"/empty counts as unknown. Percentage
    formatting matches origin_summary (whole percent).
    """
    label = result.get("label", LABEL_UNCERTAIN)
    signals = list(result.get("signals") or [])
    has_exif = "has-camera-exif" in signals
    no_exif = "no-camera-exif" in signals
    screenshot = "screenshot-suspect" in signals
    if device and str(device).strip().upper() == "UNKNOWN":
        device = None
    pct = f"{(result.get('confidence') or 0) * 100:.0f}%"

    if label == LABEL_REAL:
        if device:
            text = (f"Camera photo from {device}; "
                    "no AI patterns detected.")
        elif has_exif:
            text = ("Camera photo with camera data present; "
                    "no AI patterns detected.")
        elif no_exif:
            text = ("No AI patterns detected, but no camera "
                    "data was found in the file.")
        else:
            text = "No AI patterns were detected in this photo."
    elif label == LABEL_EDITED:
        if device:
            text = (f"Camera photo from {device}, but AI-style "
                    "filtering or editing was detected.")
        else:
            text = ("Camera data is present, but AI-style "
                    "filtering or editing was detected.")
    elif label == LABEL_AI:
        if no_exif:
            text = ("No camera data found, and AI patterns "
                    f"were detected ({pct}).")
        elif has_exif:
            text = ("AI patterns were detected "
                    f"({pct}), even though camera data is present.")
        else:
            text = f"AI patterns were detected in this image ({pct})."
    elif screenshot:
        text = ("This looks like a screenshot, so where the "
                "photo came from cannot be confirmed.")
    else:
        text = ("Not enough evidence to confirm whether this "
                "photo is real, edited, or AI-generated.")
    if screenshot and label != LABEL_UNCERTAIN:
        text += " It also looks like a screenshot."
    return text


def format_ai_field(result: dict) -> str:
    """Compact QR form: <label>|<confidence 2dp>|<method>, e.g. AI|0.97|vit."""
    return f"{result['label']}|{result['confidence']:.2f}|{result['method']}"


def parse_ai_field(field: str) -> dict | None:
    """Parse a QR AI field back into a dict, or None if malformed."""
    parts = field.split("|")
    if len(parts) != 3:
        return None
    label, conf, method = parts
    if label not in (LABEL_AI, LABEL_REAL, LABEL_UNCERTAIN, LABEL_EDITED):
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
    contradicts the recorded label, else None. Only a recorded AI,
    REAL, or EDITED claim can be contradicted — an UNCERTAIN record
    claims nothing, and a low-confidence fresh detection claims
    nothing either.
    """
    if not recorded:
        return None
    claims = (LABEL_AI, LABEL_REAL, LABEL_EDITED)
    if recorded["label"] not in claims:
        return None
    if fresh["label"] not in claims:
        return None
    if fresh["label"] == recorded["label"]:
        return None
    if fresh["confidence"] < HIGH_CONFIDENCE:
        return None
    words = {LABEL_AI: "AI-generated", LABEL_REAL: "real photo",
             LABEL_EDITED: "edited/filtered"}
    rec = words[recorded["label"]]
    now = words[fresh["label"]]
    return (
        f"AI-detection mismatch: QR says {rec}, "
        f"detection now says {now} ({fresh['confidence']:.2f}, {fresh['method']})"
    )


def describe(result: dict) -> str:
    """Detailed one-line summary, e.g. 'AI-GENERATED (0.92, vit)'."""
    return f"{origin_word(result['label'])} ({result['confidence']:.2f}, {result['method']})"
