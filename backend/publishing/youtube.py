"""YouTube Data API v3 resumable upload (official OAuth, quota-aware)."""

from __future__ import annotations

import json
import math
from pathlib import Path

import httpx

from .oauth import get_credentials

UPLOAD_URI = "https://youtube.googleapis.com/upload/youtube/v3/videos"
API_URI = "https://youtube.googleapis.com/youtube/v3/videos"
CHUNK = 8 * 1024 * 1024  # 8 MiB resumable chunks


class QuotaExceeded(RuntimeError):
    pass


def upload_video(
    file_path: str | Path,
    title: str,
    description: str = "",
    tags: list[str] | None = None,
    privacy: str = "private",
    has_paid_product_placement: bool = False,
) -> dict:
    """Official OAuth 2.0 resumable upload via videos.insert."""
    creds = get_credentials()
    if not creds or not creds.token:
        raise RuntimeError("Connect YouTube OAuth first (/api/publish/oauth/start)")
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(str(path))
    size = path.stat().st_size
    body = {
        "snippet": {"title": title[:100], "description": description[:5000],
                    "tags": [t[:30] for t in (tags or [])[:15]], "categoryId": "22"},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False},
        "paidProductPlacementDetails": {"hasPaidProductPlacement": bool(has_paid_product_placement)},
    }
    headers = {
        "Authorization": f"Bearer {creds.token}",
        "X-Upload-Content-Type": "video/mp4",
        "X-Upload-Content-Length": str(size),
        "Content-Type": "application/json; charset=UTF-8",
    }
    with httpx.Client(timeout=120.0) as client:
        init = client.post(
            UPLOAD_URI,
            params={"uploadType": "resumable",
                    "part": "snippet,status,paidProductPlacementDetails"},
            headers=headers,
            content=json.dumps(body),
        )
        if init.status_code == 403:
            reason = _error_reason(init.text)
            if "quota" in reason.lower() or "uploadLimit" in reason:
                raise QuotaExceeded(
                    "YouTube Video Uploads quota exceeded (100 uploads/day per project, "
                    "dedicated bucket). Retry after quota reset or use Export Bundle."
                )
            raise RuntimeError(f"YouTube OAuth/API error 403: {reason}")
        init.raise_for_status()
        location = init.headers.get("location")
        if not location:
            raise RuntimeError("YouTube did not return a resumable upload Location header")

        offset = 0
        with path.open("rb") as fh:
            while offset < size:
                chunk = fh.read(CHUNK)
                end = offset + len(chunk) - 1
                resp = client.put(
                    location,
                    headers={
                        "Authorization": f"Bearer {creds.token}",
                        "Content-Type": "video/mp4",
                        "Content-Range": f"bytes {offset}-{end}/{size}",
                    },
                    content=chunk,
                )
                if resp.status_code in (200, 201):
                    data = resp.json()
                    return {"video_id": data.get("id"),
                            "url": f"https://www.youtube.com/watch?v={data.get('id')}",
                            "status": data.get("status", {}).get("uploadStatus", "uploaded")}
                if resp.status_code == 308:
                    new_offset = int(resp.headers.get("range", f"bytes=0-{end}").split("-")[-1]) + 1
                    if new_offset <= offset:
                        raise RuntimeError("Upload stalled — no progress on resumable chunk")
                    offset = new_offset
                    continue
                if resp.status_code == 403:
                    raise QuotaExceeded(f"YouTube upload 403: {_error_reason(resp.text)}")
                raise RuntimeError(f"YouTube upload failed ({resp.status_code}): {resp.text[:500]}")
    raise RuntimeError("Upload ended without a response")


def _error_reason(text: str) -> str:
    try:
        err = json.loads(text).get("error", {})
        reasons = [e.get("reason", "") for e in err.get("errors", [])]
        return "; ".join(reasons) or err.get("message", text[:300])
    except ValueError:
        return text[:300]


def fetch_statistics(video_ids: list[str]) -> dict[str, dict]:
    """videos.list?part=statistics (up to 50 IDs per call). Missing metrics remain 'N/A'."""
    creds = get_credentials()
    if not creds or not creds.token:
        return {}
    result: dict[str, dict] = {}
    with httpx.Client(timeout=30.0) as client:
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i:i + 50]
            resp = client.get(
                API_URI,
                params={"part": "statistics", "id": ",".join(batch)},
                headers={"Authorization": f"Bearer {creds.token}"},
            )
            if resp.status_code != 200:
                continue
            for item in resp.json().get("items", []):
                stats = item.get("statistics", {})
                result[item["id"]] = {
                    "views": stats.get("viewCount", "N/A"),
                    "likes": stats.get("likeCount", "N/A"),
                    "comments": stats.get("commentCount", "N/A"),
                    "shares": "N/A",
                    "watch_time_sec": "N/A",
                    "avg_view_duration_sec": "N/A",
                    "retention_pct": "N/A",
                    "subscriber_delta": "N/A",
                }
    return result
