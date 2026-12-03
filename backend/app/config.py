"""Application configuration loaded from environment variables."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Typed environment configuration for the FastAPI backend & MCP server."""

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(ROOT_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_client_id: str = Field(default="")
    google_client_secret: str = Field(default="")
    google_calendar_id: str = Field(default="")

    user_a_email: str = Field(default="rohitags2004@gmail.com")
    user_a_name: str = Field(default="Rohit Agarwal (User A)")
    user_b_email: str = Field(default="rohitag177@gmail.com")
    user_b_name: str = Field(default="Rohit B (User B)")

    firebase_credentials_path: Optional[str] = Field(default=None)
    firebase_credentials_json: Optional[str] = Field(default=None)

    backend_api_key: str = Field(default="")
    mcp_token_user_a: str = Field(default="")
    mcp_token_user_b: str = Field(default="")
    mcp_bearer_token: str = Field(default="")

    default_timezone: str = Field(default="Asia/Kolkata")
    work_start_hour: int = Field(default=9)
    work_end_hour: int = Field(default=18)

    cors_origins: str = Field(default="http://localhost:3000")

    def get_cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def get_firebase_credentials_dict(self) -> Optional[dict]:
        """Return Firebase service account credentials dict from JSON env or file."""
        if self.firebase_credentials_json:
            raw = self.firebase_credentials_json.strip()
            return json.loads(raw)

        candidates = []
        if self.firebase_credentials_path:
            p = Path(self.firebase_credentials_path)
            candidates.append(p if p.is_absolute() else (BACKEND_DIR / p))
            candidates.append(ROOT_DIR / p)

        # Fallback discovery for local dev if path wasn't explicitly set
        for search_dir in (BACKEND_DIR, ROOT_DIR):
            candidates.extend(sorted(search_dir.glob("*firebase-adminsdk*.json")))

        for candidate in candidates:
            if candidate.exists() and candidate.is_file():
                return json.loads(candidate.read_text(encoding="utf-8"))
        return None

    def resolve_user_name(self, email: str, fallback: Optional[str] = None) -> str:
        """Map known User A / User B emails to clean display names."""
        normalized = email.strip().lower()
        if normalized == self.user_a_email.strip().lower():
            return fallback or self.user_a_name
        if normalized == self.user_b_email.strip().lower():
            return fallback or self.user_b_name
        return fallback or normalized.split("@")[0]

    def resolve_mcp_token_user(self, token: str) -> Optional[str]:
        """Return the email bound to a user-scoped MCP token, or None if admin/unrecognized."""
        if not token:
            return None
        if self.mcp_token_user_a and token == self.mcp_token_user_a:
            return self.user_a_email.strip().lower()
        if self.mcp_token_user_b and token == self.mcp_token_user_b:
            return self.user_b_email.strip().lower()
        return None

    def is_valid_mcp_token(self, token: str) -> bool:
        """Check whether a bearer/URL token matches any configured MCP or backend token."""
        if not token:
            return False
        valid_tokens = {
            t
            for t in (
                self.mcp_token_user_a,
                self.mcp_token_user_b,
                self.mcp_bearer_token,
                self.backend_api_key,
            )
            if t
        }
        return token in valid_tokens


@lru_cache
def get_settings() -> Settings:
    """Cached Settings instance."""
    return Settings()
