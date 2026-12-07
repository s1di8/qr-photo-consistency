"""Check image + QR, the answer is just one line: REAL / FAKE / UNCERTAIN.

Usage (easiest):
    python3 cek.py photo.jpg photo.qr.png
    python3 cek.py photo.jpg "V2|...QR content..."
    python3 cek.py https://example.com/photo.jpg https://example.com/photo.qr.png

The image can be a local file or a URL. The QR can be a PNG/JPG file,
a URL, a .txt file, or raw text. V1 and V2 are detected automatically;
the public key is found on its own (public.pem, falling back to
demo-public.pem).

Exit: REAL -> code 0, anything else -> code 1.
Add --detail to see the full check output.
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


def find_public_key() -> Path | None:
    for candidate in (Path.cwd() / "public.pem", ROOT / "public.pem",
                      ROOT / "demo-public.pem"):
        if candidate.exists():
            return candidate
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Check whether an image + QR is real or fake")
    parser.add_argument("gambar", help="Image file or image URL")
    parser.add_argument("qr", help="QR file/URL/text")
    parser.add_argument("--detail", action="store_true",
                        help="Show the full check output")
    args = parser.parse_args()

    qr_text = resolve_qr(args.qr)
    if not qr_text:
        print("FAKE — QR could not be read")
        raise SystemExit(1)

    if qr_text.startswith("V2|"):
        script, extra = "verify_signed.py", []
        key = find_public_key()
        if key is None:
            print("UNCERTAIN — public key not found (public.pem)")
            raise SystemExit(1)
        extra = ["--public-key", str(key)]
    else:
        script, extra = "verify_image.py", []

    image_args = ["--url", args.gambar] if is_url(args.gambar) else ["--image", args.gambar]
    result = subprocess.run(
        [sys.executable, str(ROOT / script), *image_args, "--qr", qr_text, *extra],
        capture_output=True, text=True)

    if args.detail:
        print(result.stdout, end="")
        print(result.stderr, end="", file=sys.stderr)

    verdict, reason = "UNCERTAIN", ""
    for line in result.stdout.splitlines():
        if line.startswith("Result:"):
            text = line[len("Result:"):].strip()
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
    if verdict == "UNCERTAIN" and not reason and result.stdout.strip():
        reason = result.stdout.strip().splitlines()[-1]

    print(verdict if not reason or verdict == "REAL" else f"{verdict} — {reason}")
    raise SystemExit(0 if verdict == "REAL" else 1)


if __name__ == "__main__":
    main()
