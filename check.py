"""Check image + QR — the answer is one line, two axes.

    INTEGRITY • ORIGIN
    e.g.  REAL • REAL PHOTO (99%)
          REAL • AI-GENERATED (92%)
          UNCERTAIN • AI-GENERATED (92%) — AI-detection mismatch: ...

Integrity (REAL / FAKE / UNCERTAIN) says whether the file is the
signed one. Origin (REAL PHOTO / AI-GENERATED / UNCERTAIN, from
detection only) says what the photo is. REAL is never the whole
answer: an AI image signed at creation verifies as
REAL • AI-GENERATED, not just REAL.

Usage (easiest):
    python3 check.py photo.jpg photo.qr.png
    python3 check.py photo.jpg "V2|...QR content..."
    python3 check.py https://example.com/photo.jpg https://example.com/photo.qr.png

The image can be a local file or a URL. The QR can be a PNG/JPG file,
a URL, a .txt file, or raw text. V1 and V2 are detected automatically;
the public key is found on its own (public.pem, falling back to
demo-public.pem).

Add --detail to see the full check output, including the recorded
and fresh AI labels with confidence and method.

Exit: REAL -> code 0, anything else -> code 1.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT))


def is_url(value: str) -> bool:
    return value.startswith(("http://", "https://"))


def resolve_qr(value: str) -> str | None:
    """Read QR content from a PNG/JPG file, URL, .txt file, or raw text."""
    if is_url(value):
        if value.lower().endswith((".png", ".jpg", ".jpeg")):
            from qr_scan import decode_qr_url

            return decode_qr_url(value)
        import urllib.request

        return urllib.request.urlopen(value, timeout=20).read().decode().strip()
    path = Path(value)
    if path.exists():
        if path.suffix.lower() in (".png", ".jpg", ".jpeg"):
            from qr_scan import decode_qr_image

            return decode_qr_image(path)
        return path.read_text().strip()
    return value.strip() or None


def find_public_keys() -> list[Path]:
    """All public keys we know, in preference order (deduplicated)."""
    keys: list[Path] = []
    for candidate in (Path.cwd() / "public.pem", ROOT / "public.pem",
                      ROOT / "demo-public.pem"):
        if candidate.exists() and candidate not in keys:
            keys.append(candidate)
    return keys


def parse_verify_output(stdout: str) -> tuple[str, str, str, str]:
    """Pull (verdict, reason, origin, ai_detail) from a verifier's output."""
    verdict, reason, origin, ai_detail = "UNCERTAIN", "", "", ""
    for line in stdout.splitlines():
        if line.startswith("AI detection now:"):
            ai_detail = line[len("AI detection now:"):].strip()
        if line.startswith("Result:"):
            text = line[len("Result:"):].strip()
            if " • " in text:
                # Two-axis form: "REAL • REAL PHOTO (99%) — reason"
                head, _, rest = text.partition(" • ")
                verdict = head.strip()
                origin, _, reason = rest.partition(" — ")
                origin = origin.strip()
                reason = reason.strip()
            else:
                if text.startswith("REAL"):
                    verdict = "REAL"
                elif "FAKE" in text:
                    verdict = "FAKE"
                elif "UNCERTAIN" in text:
                    verdict = "UNCERTAIN"
                elif "INVALID QR FORMAT" in text:
                    verdict = "INVALID QR FORMAT"
                reason = text.split("—", 1)[-1].strip() if "—" in text else text
            break
    if verdict == "UNCERTAIN" and not reason and stdout.strip():
        reason = stdout.strip().splitlines()[-1]
    return verdict, reason, origin, ai_detail


def detect_origin(image: str) -> tuple[str, str]:
    """Run detection in-process; returns (origin summary, detail line).

    Used for V1 checks, whose verifier prints no detection. Returns
    ("", "") when detection is unavailable.
    """
    try:
        from ai_detect import describe, detect, origin_summary

        target = image
        if is_url(target):
            from image_hash import download_image

            target = download_image(target)
        result = detect(target)
        return origin_summary(result), describe(result)
    except Exception:  # noqa: BLE001 - detection is best-effort here
        return "", ""


def main() -> None:
    parser = argparse.ArgumentParser(description="Check whether an image + QR is real or fake")
    parser.add_argument("image", help="Image file or image URL")
    parser.add_argument("qr", help="QR file/URL/text")
    parser.add_argument("--detail", action="store_true",
                        help="Show the full check output")
    args = parser.parse_args()

    qr_text = resolve_qr(args.qr)
    if not qr_text:
        print("FAKE — QR could not be read")
        raise SystemExit(1)

    image_args = ["--url", args.image] if is_url(args.image) else ["--image", args.image]
    if qr_text.startswith("V2|"):
        script = "verify_signed.py"
        keys = find_public_keys()
        if not keys:
            print("UNCERTAIN — public key not found (public.pem)")
            raise SystemExit(1)
        # A repo can hold more than one key (your own public.pem and
        # the demo key). A wrong key fails the signature, so retry
        # with the next key instead of calling the photo FAKE.
        verdict, reason, origin, ai_detail = "UNCERTAIN", "", "", ""
        result = None
        for i, key in enumerate(keys):
            result = subprocess.run(
                [sys.executable, str(ROOT / script), *image_args,
                 "--qr", qr_text, "--public-key", str(key)],
                capture_output=True, text=True)
            verdict, reason, origin, ai_detail = parse_verify_output(result.stdout)
            if not (verdict == "FAKE" and "invalid signature" in reason
                    and i < len(keys) - 1):
                break
    else:
        script = "verify_image.py"
        result = subprocess.run(
            [sys.executable, str(ROOT / script), *image_args, "--qr", qr_text],
            capture_output=True, text=True)
        verdict, reason, origin, ai_detail = parse_verify_output(result.stdout)

    if args.detail and result is not None:
        print(result.stdout, end="")
        print(result.stderr, end="", file=sys.stderr)

    if not origin and script == "verify_image.py":
        # V1 checks print no detection — run it here so that REAL is
        # never the whole answer about a photo.
        origin, ai_detail = detect_origin(args.image)
        if args.detail and ai_detail:
            print(f"AI detection now: {ai_detail}")

    if origin:
        line = f"{verdict} • {origin}"
        if verdict != "REAL" and reason:
            line += f" — {reason}"
    elif reason and verdict != "REAL":
        line = f"{verdict} — {reason}"
    else:
        line = verdict
    print(line)
    raise SystemExit(0 if verdict == "REAL" else 1)


if __name__ == "__main__":
    main()
