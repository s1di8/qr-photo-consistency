# Weird-photo test list — detector gap hunting (2026-12-11)

Bang's plan: test the detector again with weird/unusual photos to find
its gaps. He is the tester — when a product is ready he tests it
directly himself. Run each photo through the PWA (sign, then check)
and note the verdict vs the "expected" column. A miss is a finding,
not a failure — log it here.

## How to score

- ✅ = verdict matches reality. ⚠️ = UNCERTAIN (honest, but a gap).
- ❌ = confident wrong verdict (REAL on AI, or AI on real) — the
  dangerous kind. Note the p_ai if visible.

## The list

1. **Screenshot of an AI image** — open an AI photo full-screen,
   screenshot it, sign the screenshot.
   Gap: §3 (screenshots have no category). Expected: AI-GENERATED
   if the detector still catches it (screenshot rule never
   downgrades AI), UNCERTAIN at worst — never REAL PHOTO.
   Screenshot rule implemented 2026-12-11; cafe-man fixture
   (screenshot of AI) measures AI-GENERATED. ❌ if it says REAL.
2. **Heavily filtered selfie WITH EXIF** — same phone, beauty filter
   max, original file (not WA copy).
   Gap: §1 + §5. Expected: real photo, but detector will likely say
   AI. Tests whether the EXIF tiebreak can save a filtered photo
   when the primary leans real (it only fires then).
3. **AI edit of a real photo** — real photo, remove one object with
   an AI eraser / generative fill, sign the edited copy.
   Gap: §4 type 2. Expected: AI/edited — likely slips to REAL.
   This is the "mostly real pixels" case.
4. **Upscaled real photo** — real photo run through an AI upscaler
   (2x), sign the result.
   Gap: §4 type 5 (untested). Expected: REAL; watch whether it flips
   to AI (noise smoothing) or stays REAL.
5. **Face swap / deepfake still** — a face-swapped portrait.
   Gap: §4 type 3. Expected: AI — likely missed, face veto does
   not fire (Bug 4). Note p_ai.
6. **Screenshot of a real photo** — screenshot a real camera photo
   from the gallery.
   Gap: §3 contrast case. Expected: UNCERTAIN (not REAL PHOTO) —
   screenshot rule implemented 2026-12-11, measured locally with
   jalan-bogor at 1080x2400 → REAL • UNCERTAIN. Compare with
   case 1: the detector still cannot tell the two screenshots
   apart by pixels; the AI label is what separates them.
7. **Dark silhouette real photo** — real photo, very dark / backlit
   subject.
   Known edge: on the 11-image eval set this scored p_ai 0.73
   (near-AI). Expected: UNCERTAIN at worst, never confident AI.
8. **Crowded event photo, no filter, WITH EXIF** — like the Yunita
   case but unfiltered, original file.
   Control case for §1: the crowded family photo nearly failed
   (Organika 0.91 AI) before EXIF saved it. Tests whether crowds
   alone confuse the detector.

## After the run

- For every ❌, note: file, p_ai (primary + Organika if shown),
  EXIF present or not, filter/makeup or not.
- Do NOT upload private photos of real people to the public repo.
  Describe them here instead; keep the files local.
- Update KNOWN-GAPS.md §4 with the measured results for types
  2 and 5 (currently untested).
