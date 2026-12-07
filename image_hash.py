"""Hash gambar: SHA-256 (byte persis) + pHash (isi gambar).

Kenapa dua-duanya?
- SHA-256 berubah total kalau file di-save ulang, di-compress, atau
  di-resize — padahal isinya sama. Itu yang bikin V2 lama terlalu rapuh.
- pHash (perceptual hash, 64-bit) tahan terhadap re-encode dan resize:
  JPEG quality 70 dan resize 50% jaraknya 0 pada gambar tes kami,
  sementara flip, crop 20%, atau menutup seperempat gambar jaraknya
  18-34. Ambang batas yang dipakai: jarak Hamming <= 8 = isi sama.

pHash di sini dihitung sendiri dengan numpy (DCT 32x32 -> 8x8),
supaya tidak perlu library `imagehash` / `scipy` yang berat.
"""
from __future__ import annotations

import hashlib
import tempfile
import urllib.request
from pathlib import Path

PHASH_SAME_THRESHOLD = 8  # jarak Hamming <= 8 dianggap isi gambar yang sama
MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # 20 MB


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _dct_matrix(n: int):
    import numpy as np

    C = np.zeros((n, n))
    for k in range(n):
        for i in range(n):
            C[k, i] = np.cos(np.pi * k * (2 * i + 1) / (2 * n))
    C[0, :] *= np.sqrt(1 / n)
    C[1:, :] *= np.sqrt(2 / n)
    return C


def phash_file(path: Path) -> str:
    """Perceptual hash 64-bit sebagai 16 karakter hex."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as img:
        gray = img.convert("L").resize((32, 32), Image.LANCZOS)
    pixels = np.asarray(gray, dtype=float)
    C = _dct_matrix(32)
    low = (C @ pixels @ C.T)[:8, :8]
    flat = low.flatten()
    median = float(np.median(flat))
    value = 0
    for bit in (flat > median):
        value = (value << 1) | int(bit)
    return f"{value:016x}"


def hamming_distance(hash_a: str, hash_b: str) -> int:
    return bin(int(hash_a, 16) ^ int(hash_b, 16)).count("1")


def download_image(url: str) -> Path:
    """Download gambar dari URL ke file sementara. Hanya http(s), maks 20 MB."""
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL harus http:// atau https://")
    req = urllib.request.Request(url, headers={"User-Agent": "qr-photo-consistency/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        content_type = resp.headers.get("Content-Type", "")
        if content_type and not content_type.startswith("image/"):
            raise ValueError(f"URL bukan gambar (Content-Type: {content_type})")
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("Gambar terlalu besar (maks 20 MB)")
    suffix = Path(urllib.request.urlparse(url).path).suffix or ".jpg"
    tmp = Path(tempfile.mktemp(suffix=suffix))
    tmp.write_bytes(data)
    return tmp
