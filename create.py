"""Create a QR from an image — one command, no required flags.

Usage:
    python3 create.py photo.jpg
    python3 create.py photo.jpg --v1        # plain QR (unsigned)

Result: photo.qr.png + photo.qr.txt next to the image.
Default: signed V2 QR. Keys (private.pem / public.pem)
are created automatically in this folder if missing — private.pem must NOT
be shared or uploaded to the repo (already in .gitignore).

After the QR is created, it is re-checked automatically with check.py.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], capture_output=True, text=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a QR from an image")
    parser.add_argument("image", help="Image file (JPG/PNG)")
    parser.add_argument("--v1", action="store_true",
                        help="Plain QR without a signature (default: signed V2)")
    parser.add_argument("--label", action="store_true",
                        help="Also write a labeled copy of the photo "
                             "(<stem>.labeled.<ext>): an 'Image generated "
                             "by AI' stripe for AI photos, a corner "
                             "watermark for real photos. The signed "
                             "original is never modified; UNCERTAIN "
                             "verdicts get no label.")
    args = parser.parse_args()

    image = Path(args.image)
    if not image.exists():
        print(f"Image not found: {image}")
        raise SystemExit(1)

    out_png = image.with_suffix("").with_suffix(".qr.png")
    out_txt = image.with_suffix("").with_suffix(".qr.txt")
    if args.v1:
        result = run(str(ROOT / "make_qr.py"), "--image", str(image),
                     "--output", str(out_png))
    else:
        result = run(str(ROOT / "sign_qr.py"), "--image", str(image),
                     "--private-key", str(Path.cwd() / "private.pem"),
                     "--output", str(out_png), "--qr-file", str(out_txt))
        if result.returncode != 0:
            print(result.stdout, end="")
            print(result.stderr, end="", file=sys.stderr)
            raise SystemExit(result.returncode)
    if result.returncode != 0:
        print(result.stdout, end="")
        print(result.stderr, end="", file=sys.stderr)
        raise SystemExit(result.returncode)

    print(f"QR created: {out_png}")
    if not args.v1:
        print(f"QR content: {out_txt}")

    check = run(str(ROOT / "check.py"), str(image), str(out_png))
    print(f"Recheck: {check.stdout.strip()}")
    if args.label and check.returncode == 0:
        _label_copy(image, check.stdout, out_txt, args.v1)
    raise SystemExit(check.returncode)


def _label_copy(image: Path, recheck_stdout: str, qr_txt: Path, is_v1: bool) -> None:
    """Write the labeled copy for --label (see label_image.py).

    Reuses the recheck's verdict line ("REAL • AI-GENERATED (100%)")
    and the QR text's device/date/time — no extra model load.
    """
    from label_image import (
        device_display_name,
        format_photo_time,
        label_image,
    )

    line = recheck_stdout.strip().splitlines()[-1] if recheck_stdout.strip() else ""
    if " • " not in line:
        print("Labeling skipped: could not read the recheck verdict.")
        raise SystemExit(1)
    origin = line.split(" • ", 1)[1].strip()
    if origin.startswith("AI-GENERATED"):
        verdict = "AI"
    elif origin.startswith("EDITED"):
        verdict = "EDITED"
    elif origin.startswith("REAL PHOTO"):
        verdict = "REAL"
    else:
        print("No label: verdict is UNCERTAIN, nothing stamped.")
        return

    device = photo_time = None
    if not is_v1 and qr_txt.exists():
        parts = qr_txt.read_text().strip().split("|")
        # V2: V2|<device>|...|<DDMMYYYY>|<HHMM>|...
        if len(parts) >= 9 and parts[0] == "V2":
            device = device_display_name(parts[1])
            photo_time = format_photo_time(parts[7], parts[8])
    try:
        labeled = label_image(image, verdict, device=device, photo_time=photo_time)
    except Exception as exc:  # noqa: BLE001 - explicit flag, fail loudly
        print(f"Labeling failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
    if labeled == image:
        print("No label: nothing to stamp for this verdict.")
    else:
        print(f"Labeled copy: {labeled}")


if __name__ == "__main__":
    main()
