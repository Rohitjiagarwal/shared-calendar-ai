"""Authentication helpers for API bearer verification and Google OAuth credentials."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import Header, HTTPException, status
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from app.config import Settings, get_settings
from app.db import FirestoreStore

logger = logging.getLogger(__name__)

GOOGLE_SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]


def extract_bearer_token(authorization: Optional[str], x_api_key: Optional[str]) -> Optional[str]:
    """Extract bearer token from Authorization header or X-API-Key header."""
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
    if x_api_key:
        return x_api_key.strip()
    return None


def require_backend_auth(
    authorization: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
) -> str:
    """FastAPI dependency enforcing valid Backend API Key or MCP Bearer token."""
    settings = get_settings()
    token = extract_bearer_token(authorization, x_api_key)
    if not token or not settings.is_valid_mcp_token(token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token / API key.",
        )
    return token


def build_google_credentials(
    token_record: dict,
    settings: Settings,
    store: FirestoreStore,
) -> Credentials:
    """Construct Google OAuth Credentials and auto-refresh if expired."""
    expiry_dt: Optional[datetime] = None
    expires_at = token_record.get("expires_at")
    if isinstance(expires_at, (int, float)) and expires_at > 0:
        # google.oauth2.credentials.Credentials expects a naive UTC datetime for expiry
        expiry_dt = datetime.fromtimestamp(expires_at, tz=timezone.utc).replace(tzinfo=None)

    creds = Credentials(
        token=token_record.get("access_token"),
        refresh_token=token_record.get("refresh_token"),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        scopes=GOOGLE_SCOPES,
        expiry=expiry_dt,
    )

    if (not creds.valid or creds.expired) and creds.refresh_token:
        try:
            creds.refresh(Request())
            store.save_user_token(
                {
                    "email": token_record["email"],
                    "access_token": creds.token,
                    "refresh_token": creds.refresh_token,
                    "expires_at": (
                        int(creds.expiry.replace(tzinfo=timezone.utc).timestamp())
                        if creds.expiry
                        else None
                    ),
                }
            )
        except Exception as exc:
            logger.error("Failed refreshing Google OAuth token for %s: %s", token_record.get("email"), exc)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Google OAuth token expired for {token_record.get('email')}. Please sign in again on the web app.",
            ) from exc

    return creds


def get_credentials_for_actor(
    actor_email: Optional[str],
    settings: Settings,
    store: FirestoreStore,
    allow_fallback: bool = True,
) -> tuple[Credentials, str]:
    """Resolve Google Credentials for `actor_email`, with optional fallback to another active user."""
    normalized = actor_email.strip().lower() if actor_email else ""
    if normalized:
        record = store.get_user_token(normalized)
        if record and (record.get("access_token") or record.get("refresh_token")):
            return build_google_credentials(record, settings, store), normalized

    if allow_fallback:
        # Prefer User A (calendar owner) first, then any stored token
        for candidate_email in [settings.user_a_email.strip().lower(), settings.user_b_email.strip().lower()]:
            if not candidate_email:
                continue
            record = store.get_user_token(candidate_email)
            if record and (record.get("access_token") or record.get("refresh_token")):
                return build_google_credentials(record, settings, store), candidate_email

        for record in store.list_user_tokens():
            if record.get("access_token") or record.get("refresh_token"):
                return build_google_credentials(record, settings, store), record["email"]

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=(
            "No active Google OAuth token found in Firestore. "
            "Please sign in with Google on the web app once so Calendar access is authorized."
        ),
    )
