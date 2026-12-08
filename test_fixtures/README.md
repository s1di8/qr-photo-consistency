# Test fixtures (V2.3)

Photos the user sent for detector testing (2026-12-08). Labels come
from the user, not from independent verification.

- `jimbaran-2016-real.jpg` — REAL. A real 2016 phone photo of a
  silhouette at Jimbaran, shown as a Google Photos screenshot. No
  camera EXIF (screenshots strip it) — the REAL label must not rely
  on EXIF.
- `guitar-sunset-ai.jpg` — AI (likely). A man playing guitar at
  sunset; treated as AI-generated for testing.
- `cafe-outfit-man-ai.jpg` — AI. The AI-generated reference man from
  the TikTok outfit content (brown leather jacket S ONE). KNOWN MISS:
  the current detector calls it a real photo (p_ai ~0.02) — see
  `test_ai_detect.py::test_cafe_man_known_miss`. Detector deep-dive
  is V2.5 work (Thu 2026-12-10).
