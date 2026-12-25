"""5-sheet Excel workbook, dashboard JSON, and structured feedback."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from ..analytics.feedback import structured_feedback
from ..analytics.workbook import read_dashboard, sync_workbook
from ..config import WORKBOOK_PATH

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
def summary():
    return read_dashboard()


@router.get("/feedback")
def feedback():
    return structured_feedback()


@router.post("/workbook/sync")
def sync():
    path = sync_workbook()
    return {"workbook": str(path), "exists": Path(path).is_file()}


@router.get("/workbook")
def download_workbook():
    if not WORKBOOK_PATH.is_file():
        sync_workbook()
    return FileResponse(
        WORKBOOK_PATH,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename="emc2_tracker.xlsx",
    )
