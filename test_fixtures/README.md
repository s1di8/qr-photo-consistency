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
  the TikTok outfit content (brown leather jacket S ONE). The primary
  model alone calls it a real photo (p_ai ~0.02), but the second-opinion
  ensemble catches it AI-GENERATED (p_ai ~0.997) — see
  `test_ai_detect.py::TestSecondOpinion`. Verified live 2026-12-11:
  REAL • AI-GENERATED (100%).
- `jalan-bogor-narzo-real.jpg` — REAL. Street scene in Kabupaten
  Bogor after rain, taken by the user on his narzo 50 5G,
  2026-12-09 17:15 WIB. Camera EXIF intact (realme / narzo 50 5G).
  Detector (2026-12-09): REAL, conf 0.9966, p_ai 0.0034 — clean
  real-photo pass, good control fixture vs. the cafe-man miss.
