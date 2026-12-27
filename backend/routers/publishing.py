"""Publishing queue, YouTube OAuth, scheduler, metrics polling & export bundles."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse

from ..analytics.workbook import sync_workbook
from ..db import get_conn
from ..models import QueuePublishIn
from ..publishing import metrics, oauth, scheduler

router = APIRouter(prefix="/api/publish", tags=["publishing"])


@router.get("/oauth/status")
def oauth_status():
    return {"configured": oauth.oauth_configured(),
            "connected": oauth.get_credentials() is not None,
            "redirect_uri": oauth.redirect_uri()}


@router.get("/oauth/start")
def oauth_start():
    try:
        return {"authorization_url": oauth.authorization_url()}
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.get("/oauth/callback", response_class=HTMLResponse)
def oauth_callback(code: str, state: str = ""):
    try:
        result = oauth.exchange_code(code)
        return f"""<html><body style="background:#0B0D10;color:#C9A227;font-family:Consolas;padding:48px">
        <h1>EMC² — YouTube connected</h1><p>{result}</p>
        <p>You can close this tab and return to the console.</p></body></html>"""
    except Exception as exc:
        return HTMLResponse(
            f"<html><body style='background:#0B0D10;color:#E6E8EC;font-family:Consolas;padding:48px'>"
            f"<h1>Connection failed</h1><pre>{exc}</pre></body></html>",
            status_code=400,
        )


@router.get("/queue")
def list_queue(project_id: int | None = None):
    with get_conn() as conn:
        if project_id:
            rows = conn.execute("SELECT * FROM publish_queue WHERE project_id=? ORDER BY id DESC",
                                (project_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM publish_queue ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


@router.post("/queue")
def add_to_queue(body: QueuePublishIn):
    return scheduler.queue_clip(body.project_id, body.clip_id, body.platform,
                                body.scheduled_at, body.approved, body.description)


@router.post("/run")
def run_publisher(project_id: int | None = None):
    return scheduler.publish_due(project_id)


@router.post("/export-bundle/{queue_id}")
def export_bundle(queue_id: int):
    try:
        return scheduler.export_bundle(queue_id)
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.post("/metrics/refresh")
def refresh_metrics():
    try:
        return metrics.refresh_metrics()
    except Exception as exc:
        raise HTTPException(400, str(exc))


@router.get("/performance")
def list_performance():
    with get_conn() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM performance ORDER BY id DESC LIMIT 300")]
