"""End-to-end smoke check against a short local sample video (not part of pytest by default)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from backend.main import app

SAMPLE = Path("tmp_work/sample_speech_12s.mp4")
if not SAMPLE.is_file():
    raise SystemExit("Generate tmp_work/sample_speech_12s.mp4 first")

with TestClient(app) as c:
    def show(label, r):
        print(f"\n=== {label} [{r.status_code}] ===")
        try:
            print(json.dumps(r.json(), indent=2, ensure_ascii=False)[:1400])
        except Exception:
            print(r.text[:400])
        assert r.status_code < 400, f"{label} failed: {r.text[:600]}"
        return r.json()

    c.post("/api/system/kill-switch", json={"active": False})
    health = show("health", c.get("/api/health"))
    assert health["ffmpeg"] and health["ffprobe"]
    proj = c.get("/api/projects").json()[0]
    pid = proj["id"]

    # 1. Local source upload
    with SAMPLE.open("rb") as fh:
        s = show("upload local", c.post("/api/sources/upload", data={"project_id": pid},
                                        files={"file": ("sample_speech_12s.mp4", fh, "video/mp4")}))
    sid = s["id"]
    show("probe", c.get(f"/api/sources/{sid}/probe"))

    # 2. Word-level transcription
    tr = show("transcribe", c.post(f"/api/sources/{sid}/transcribe"))
    assert len(tr["words"]) > 5, "Expected speech words in sample"

    # 3. Strict threshold gate (only funny >= 50%)
    c.patch(f"/api/projects/{pid}", json={"allowed_genres": ["funny"], "min_confidence_pct": 50.0})
    cand = show("candidates", c.post("/api/clips/candidates", json={"source_id": sid, "project_id": pid}))

    # 4. Export clip with captions + optional Erster Mond watermark
    wm = next(p for p in c.get("/api/watermarks").json() if p["name"] == "Erster Mond")
    clip = show("export clip", c.post("/api/clips", json={
        "project_id": pid, "source_id": sid, "start_sec": 0.5, "end_sec": 6.0,
        "aspect_ratio": "9:16", "crop_mode": "blurred_bg",
        "captions_enabled": True, "watermark_enabled": True,
        "watermark_preset_id": wm["id"], "normalize_audio": True,
        "use_smart_boundaries": True, "pad_pre": 0.3, "pad_post": 0.3,
    }))
    assert "(" in clip["filename"] and clip["filename"].endswith(".mp4")
    assert Path(clip["output_path"]).is_file()
    assert Path(clip["thumb_path"]).is_file()
    assert Path(clip["ass_path"]).is_file()
    assert clip["quality_overall"] > 0

    # 5. Watermark live preview
    prev = c.post("/api/watermarks/preview", json={
        "source_id": sid, "time_sec": 1.0, "aspect_ratio": "9:16",
        "preset": {"name": "Test", "text": "ERSTER MOND", "opacity_pct": 80,
                   "position": "top_right", "animation": "fade", "show_sec": 3, "every_sec": 10},
    })
    assert prev.status_code == 200 and prev.headers["content-type"] == "image/png"
    print("\n=== watermark preview === PNG bytes:", len(prev.content))

    # 6. Research suggestions ([VERIFIED] / [CREATIVE])
    sug = show("research", c.post("/api/research", json={"clip_id": clip["id"]}))
    assert any(f.startswith("[VERIFIED]") for f in sug["verified_facts"])

    # 7. Montage with countdown slides
    mont = show("montage", c.post("/api/compilations", json={
        "project_id": pid, "title": "Smoke Compilation", "clip_ids": [clip["id"]],
        "aspect": "9:16", "slide_sec": 1.0, "countdown": True,
    }))
    assert Path(mont["output_path"]).is_file()

    # 8. Queue + guardrail block (rights not confirmed) + export bundle fallback
    q = show("queue (strict guardrails)", c.post("/api/publish/queue", json={"clip_id": clip["id"], "project_id": pid, "approved": True}))
    # Relax guardrails deliberately to verify the queue + Export Bundle fallback path
    c.patch(f"/api/projects/{pid}/guardrails", json={
        "rights_confirmed": True, "approval_threshold_pct": 50.0,
        "duplicate_check_enabled": False,
    })
    q2 = show("queue (approved)", c.post("/api/publish/queue", json={"clip_id": clip["id"], "project_id": pid, "approved": True}))
    if q2.get("queued"):
        show("publisher (no OAuth -> fallback)", c.post("/api/publish/run"))
        show("export bundle", c.post(f"/api/publish/export-bundle/{q2['item']['id']}"))

    # 9. Excel 5 sheets
    wb = c.get("/api/analytics/workbook")
    assert wb.status_code == 200
    from openpyxl import load_workbook
    import io
    book = load_workbook(io.BytesIO(wb.content))
    print("\n=== excel sheets ===", book.sheetnames, "clips rows:", book["Clips"].max_row)
    assert len(book.sheetnames) == 5

    # 10. TTL dry-run + kill switch
    c.put(f"/api/projects/{pid}/retention", json={"hours": 1})
    show("ttl preview", c.get(f"/api/projects/{pid}/retention/preview"))
    show("kill switch ON", c.post("/api/system/kill-switch", json={"active": True}))
    blocked = c.post("/api/system/clean-temp?dry_run=false")
    print("\n=== cleanup blocked by kill switch ===", blocked.status_code)
    assert blocked.status_code == 423
    show("kill switch OFF", c.post("/api/system/kill-switch", json={"active": False}))
    print("\nALL E2E CHECKS PASSED")
