"""Cek gambar + QR, jawabannya cuma satu baris: ASLI / PALSU / MERAGUKAN.

Cara pakai (paling gampang):
    python3 cek.py foto.jpg foto.qr.png
    python3 cek.py foto.jpg "V2|...isi QR..."
    python3 cek.py https://contoh.com/foto.jpg https://contoh.com/foto.qr.png

Gambar bisa file lokal atau URL. QR bisa file PNG/JPG, URL, file .txt,
atau teks mentah. V1 dan V2 dikenali otomatis; kunci publik dicari
sendiri (public.pem, kalau tidak ada pakai demo-public.pem).

Keluar: ASLI -> kode 0, yang lain -> kode 1.
Tambah --detail untuk melihat output lengkap pemeriksaannya.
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
    """Baca isi QR dari file PNG/JPG, URL, file .txt, atau teks mentah."""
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
    parser = argparse.ArgumentParser(description="Cek asli/palsu gambar + QR")
    parser.add_argument("gambar", help="File gambar atau URL gambar")
    parser.add_argument("qr", help="File/URL/teks QR")
    parser.add_argument("--detail", action="store_true",
                        help="Tampilkan output lengkap pemeriksaan")
    args = parser.parse_args()

    qr_text = resolve_qr(args.qr)
    if not qr_text:
        print("PALSU — QR tidak bisa dibaca")
        raise SystemExit(1)

    if qr_text.startswith("V2|"):
        script, extra = "verify_signed.py", []
        key = find_public_key()
        if key is None:
            print("MERAGUKAN — kunci publik tidak ditemukan (public.pem)")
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

    verdict, reason = "MERAGUKAN", ""
    for line in result.stdout.splitlines():
        if line.startswith("Hasil:"):
            text = line[len("Hasil:"):].strip()
            if text.startswith("ASLI"):
                verdict = "ASLI"
            elif "DIPALSUKAN" in text:
                verdict = "PALSU"
            elif "MERAGUKAN" in text:
                verdict = "MERAGUKAN"
            elif "FORMAT QR SALAH" in text:
                verdict = "FORMAT QR SALAH"
            reason = text.split("—", 1)[-1].strip() if "—" in text else text
            break
    if verdict == "MERAGUKAN" and not reason and result.stdout.strip():
        reason = result.stdout.strip().splitlines()[-1]

    print(verdict if not reason or verdict == "ASLI" else f"{verdict} — {reason}")
    raise SystemExit(0 if verdict == "ASLI" else 1)


if __name__ == "__main__":
    main()
