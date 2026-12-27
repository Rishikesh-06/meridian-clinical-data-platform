# Meridian — Demo Video Recording Checklist

> **Note:** Antigravity cannot record screen/audio or upload videos externally. Follow this manual workflow to produce a clean shareable video link.

## Pre-Recording Setup
- [ ] Start FastAPI backend: `python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000`
- [ ] Start Vite frontend: `Set-Location frontend; npm run dev -- --host 127.0.0.1 --port 5173`
- [ ] Open `http://127.0.0.1:5173` in a clean browser profile (no personal bookmarks, extensions, or notifications).
- [ ] Set display/recording resolution to **1920 × 1080** at 100% browser zoom (F11 fullscreen optional).
- [ ] Close/hide terminals containing local paths, `.secrets/`, or `dataset/`.
- [ ] Enable Do Not Disturb.
- [ ] Test microphone levels (clear voice, minimal background noise).

## Recording Workflow
- [ ] Record with OBS Studio / Windows Snipping Tool / Loom at 30fps.
- [ ] Follow [DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md) and [DEMO_VIDEO_SHOTLIST.md](DEMO_VIDEO_SHOTLIST.md).
- [ ] Target **3:20 – 3:50** total runtime.
- [ ] Do not open `.secrets/hmac_key`, `dataset/*.csv`, or private DuckDB files on camera.

## Post-Recording & Upload
- [ ] Watch full recording to verify readable charts, clean audio, and zero leaked local paths/secrets.
- [ ] Upload as **Unlisted** (YouTube) or **Anyone with link can view** (Loom / Google Drive).
- [ ] Test the shareable link in an Incognito window before pasting into the hackathon form.
- [ ] Record final URL in `SUBMISSION_CHECKLIST.md`.
