"""Image hash: SHA-256 (exact bytes) + pHash (image content).

Why both?
- SHA-256 changes completely when a file is re-saved, compressed, or
  resized — even though the content is the same. That is what made the
  old V2 too brittle.
- pHash (perceptual hash, 64-bit) is resistant to re-encoding and resizing:
  JPEG quality 70 and 50% resize give distance 0 on our test image,
  while a flip, 20% crop, or covering a quarter of the image gives
  distances of 18-34. The threshold used: Hamming distance <= 8 = same content.

Here pHash is computed by hand with numpy (DCT 32x32 -> 8x8),
so the heavy `imagehash` / `scipy` libraries are not needed.
"""
from __future__ import annotations

import hashlib
import tempfile
import urllib.request
from pathlib import Path

PHASH_SAME_THRESHOLD = 8  # Hamming distance <= 8 counts as the same image content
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
    """64-bit perceptual hash as 16 hex characters."""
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
    """Download an image from a URL to a temporary file. HTTP(S) only, max 20 MB."""
    if not url.startswith(("http://", "https://")):
        raise ValueError("URL must be http:// or https://")
    req = urllib.request.Request(url, headers={"User-Agent": "qr-photo-consistency/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        content_type = resp.headers.get("Content-Type", "")
        if content_type and not content_type.startswith("image/"):
            raise ValueError(f"URL is not an image (Content-Type: {content_type})")
        data = resp.read(MAX_DOWNLOAD_BYTES + 1)
    if len(data) > MAX_DOWNLOAD_BYTES:
        raise ValueError("Image too large (max 20 MB)")
    suffix = Path(urllib.request.urlparse(url).path).suffix or ".jpg"
    tmp = Path(tempfile.mktemp(suffix=suffix))
    tmp.write_bytes(data)
    return tmp
