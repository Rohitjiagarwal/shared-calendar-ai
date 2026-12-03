"""Firebase Firestore persistence layer for events metadata, OAuth tokens, and conflict logs."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Optional

import firebase_admin
from firebase_admin import credentials, firestore

from app.config import Settings

logger = logging.getLogger(__name__)


class FirestoreStore:
    """Wrapper around Firebase Firestore for shared calendar state."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = self._init_client(settings)

    @staticmethod
    def _init_client(settings: Settings) -> Optional[Any]:
        creds_dict = settings.get_firebase_credentials_dict()
        if not creds_dict:
            logger.warning("Firebase credentials not configured; Firestore persistence disabled.")
            return None

        if not firebase_admin._apps:
            cred = credentials.Certificate(creds_dict)
            firebase_admin.initialize_app(cred)
        return firestore.client()

    @property
    def enabled(self) -> bool:
        return self._client is not None

    # ---- User OAuth Tokens ----

    def save_user_token(self, token_data: dict[str, Any]) -> None:
        if not self._client:
            return
        email = token_data["email"].strip().lower()
        doc_ref = self._client.collection("user_tokens").document(email)
        existing = doc_ref.get()
        existing_data = existing.to_dict() if existing.exists else {}

        merged = {
            **existing_data,
            **{k: v for k, v in token_data.items() if v is not None},
            "email": email,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        # Never erase an existing refresh_token if Google omitted it on re-login
        if not merged.get("refresh_token") and existing_data.get("refresh_token"):
            merged["refresh_token"] = existing_data["refresh_token"]

        doc_ref.set(merged)

    def get_user_token(self, email: str) -> Optional[dict[str, Any]]:
        if not self._client:
            return None
        doc = self._client.collection("user_tokens").document(email.strip().lower()).get()
        return doc.to_dict() if doc.exists else None

    def list_user_tokens(self) -> list[dict[str, Any]]:
        if not self._client:
            return []
        return [doc.to_dict() for doc in self._client.collection("user_tokens").stream() if doc.exists]

    # ---- Calendar Events Metadata ----

    def upsert_event_metadata(self, event_id: str, data: dict[str, Any]) -> None:
        if not self._client:
            return
        doc_ref = self._client.collection("calendar_events").document(event_id)
        doc_ref.set(
            {
                **data,
                "id": event_id,
                "deleted": False,
                "synced_at": datetime.now(timezone.utc).isoformat(),
            },
            merge=True,
        )

    def get_event_metadata(self, event_id: str) -> Optional[dict[str, Any]]:
        if not self._client:
            return None
        doc = self._client.collection("calendar_events").document(event_id).get()
        return doc.to_dict() if doc.exists else None

    def get_all_event_metadata(self) -> dict[str, dict[str, Any]]:
        if not self._client:
            return {}
        result: dict[str, dict[str, Any]] = {}
        for doc in self._client.collection("calendar_events").stream():
            if doc.exists:
                data = doc.to_dict()
                if not data.get("deleted", False):
                    result[doc.id] = data
        return result

    def mark_event_deleted(self, event_id: str, deleted_by: str) -> None:
        if not self._client:
            return
        doc_ref = self._client.collection("calendar_events").document(event_id)
        doc_ref.set(
            {
                "id": event_id,
                "deleted": True,
                "deleted_by": deleted_by,
                "deleted_at": datetime.now(timezone.utc).isoformat(),
            },
            merge=True,
        )

    # ---- Conflict Logs ----

    def log_conflict(self, conflict_entry: dict[str, Any]) -> str:
        created_at = datetime.now(timezone.utc).isoformat()
        payload = {
            **conflict_entry,
            "created_at": created_at,
        }
        if not self._client:
            return f"local-{created_at}"
        _, doc_ref = self._client.collection("conflict_logs").add(payload)
        return doc_ref.id

    def list_conflict_logs(self, limit: int = 25) -> list[dict[str, Any]]:
        if not self._client:
            return []
        query = (
            self._client.collection("conflict_logs")
            .order_by("created_at", direction=firestore.Query.DESCENDING)
            .limit(limit)
        )
        items: list[dict[str, Any]] = []
        for doc in query.stream():
            data = doc.to_dict()
            data["id"] = doc.id
            items.append(data)
        return items
