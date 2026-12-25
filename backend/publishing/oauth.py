"""Local OAuth 2.0 for YouTube with Windows DPAPI token encryption."""

from __future__ import annotations

import base64
import json
import os
import time
from urllib.parse import urlencode

import httpx
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from ..db import get_conn, now_iso

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"


def _dpapi_protect(data: bytes) -> bytes:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

        crypt32 = ctypes.windll.crypt32
        in_blob = DATA_BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)),
                                                   ctypes.POINTER(ctypes.c_ubyte)))
        out_blob = DATA_BLOB()
        if not crypt32.CryptProtectData(ctypes.byref(in_blob), None, None, None, None, 0,
                                        ctypes.byref(out_blob)):
            raise RuntimeError("Windows DPAPI encryption failed")
        raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        crypt32.LocalFree(out_blob.pbData)
        return raw
    return base64.b64encode(data)  # non-Windows fallback (local-only warning in docs)


def _dpapi_unprotect(data: bytes) -> bytes:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]

        crypt32 = ctypes.windll.crypt32
        buf = ctypes.create_string_buffer(data, len(data))
        in_blob = DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)))
        out_blob = DATA_BLOB()
        if not crypt32.CryptUnprotectData(ctypes.byref(in_blob), None, None, None, None, 0,
                                          ctypes.byref(out_blob)):
            raise RuntimeError("Windows DPAPI decryption failed")
        raw = ctypes.string_at(out_blob.pbData, out_blob.cbData)
        crypt32.LocalFree(out_blob.pbData)
        return raw
    return base64.b64decode(data)


def oauth_configured() -> bool:
    return bool(os.getenv("YOUTUBE_CLIENT_ID") and os.getenv("YOUTUBE_CLIENT_SECRET"))


def redirect_uri() -> str:
    return os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8000/api/publish/oauth/callback")


def authorization_url(state: str = "emc2-local") -> str:
    if not oauth_configured():
        raise RuntimeError("Set YOUTUBE_CLIENT_ID and YOUTUBE_CLIENT_SECRET in .env first")
    params = {
        "client_id": os.getenv("YOUTUBE_CLIENT_ID"),
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return GOOGLE_AUTH_URL + "?" + urlencode(params)


def exchange_code(code: str) -> dict:
    if not oauth_configured():
        raise RuntimeError("OAuth is not configured")
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": os.getenv("YOUTUBE_CLIENT_ID"),
            "client_secret": os.getenv("YOUTUBE_CLIENT_SECRET"),
            "redirect_uri": redirect_uri(),
            "grant_type": "authorization_code",
        })
        resp.raise_for_status()
        data = resp.json()
    save_tokens(data)
    return {"connected": True, "expires_in": data.get("expires_in")}


def save_tokens(data: dict) -> None:
    blob = _dpapi_protect(json.dumps(data).encode("utf-8"))
    with get_conn() as conn:
        conn.execute("""
            INSERT INTO oauth_tokens(provider,account_label,encrypted_blob,expires_at,scopes,updated_at)
            VALUES ('youtube','YouTube account',?,?,?,?)
            ON CONFLICT(provider) DO UPDATE SET
                encrypted_blob=excluded.encrypted_blob, expires_at=excluded.expires_at,
                scopes=excluded.scopes, updated_at=excluded.updated_at
        """, (blob, time.time() + float(data.get("expires_in", 3600)),
              ",".join(SCOPES), now_iso()))


def get_credentials() -> Credentials | None:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM oauth_tokens WHERE provider='youtube'").fetchone()
    if not row:
        return None
    data = json.loads(_dpapi_unprotect(row["encrypted_blob"]).decode("utf-8"))
    creds = Credentials(
        token=data.get("access_token"),
        refresh_token=data.get("refresh_token"),
        token_uri=GOOGLE_TOKEN_URL,
        client_id=os.getenv("YOUTUBE_CLIENT_ID"),
        client_secret=os.getenv("YOUTUBE_CLIENT_SECRET"),
        scopes=SCOPES,
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        save_tokens({"access_token": creds.token, "refresh_token": creds.refresh_token,
                     "expires_in": 3600})
    return creds
