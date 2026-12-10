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
    raise SystemExit(check.returncode)


if __name__ == "__main__":
    main()
