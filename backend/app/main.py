"""FastAPI entrypoint exposing Calendar CRUD API, Conflict Engine, and Streamable HTTP MCP."""

from __future__ import annotations

from contextlib import AsyncExitStack, asynccontextmanager
from datetime import datetime, timezone
from typing import Optional

from fastapi import Depends, FastAPI, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.auth import extract_bearer_token, require_backend_auth
from app.calendar_service import CalendarService, ConflictDetectedError
from app.config import Settings, get_settings
from app.db import FirestoreStore
from app.mcp_server import create_mcp_server, current_mcp_actor_email
from app.models import (
    CalendarEventOut,
    ConflictCheckRequest,
    ConflictCheckResponse,
    EventCreateRequest,
    EventListResponse,
    EventUpdateRequest,
    TokenSyncRequest,
)


def get_store(settings: Settings = Depends(get_settings)) -> FirestoreStore:
    return FirestoreStore(settings)


def get_calendar_service(
    settings: Settings = Depends(get_settings),
    store: FirestoreStore = Depends(get_store),
) -> CalendarService:
    return CalendarService(settings, store)


def create_app() -> FastAPI:
    """Application factory creating an isolated FastAPI + Streamable HTTP MCP instance."""
    mcp_server, mcp_http_app = create_mcp_server()
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        async with AsyncExitStack() as stack:
            await stack.enter_async_context(mcp_server.session_manager.run())
            yield

    application = FastAPI(
        title="Shared Google Calendar AI Backend & MCP Server",
        version="1.0.0",
        description="FastAPI + Firestore + Google Calendar API with timezone-aware conflict detection and Streamable HTTP MCP.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.get_cors_origins_list() or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def mcp_auth_middleware(request: Request, call_next):
        """Enforce environment-configured Bearer / user-scoped API key auth on MCP endpoints."""
        path = request.url.path
        if path.startswith("/mcp") or path.startswith("/u/"):
            if request.method == "OPTIONS":
                return await call_next(request)

            cfg = get_settings()
            token: Optional[str] = None

            if path.startswith("/mcp"):
                token = extract_bearer_token(
                    request.headers.get("authorization"),
                    request.headers.get("x-api-key"),
                ) or request.query_params.get("token")
            elif path.startswith("/u/"):
                parts = path.strip("/").split("/")
                if len(parts) >= 3 and parts[0] == "u" and parts[2] == "mcp":
                    token = parts[1]
                    rest = "/" + "/".join(parts[2:])
                    request.scope["path"] = rest
                    request.scope["raw_path"] = rest.encode("utf-8")

            if not token or not cfg.is_valid_mcp_token(token):
                return JSONResponse(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    content={"detail": "Unauthorized MCP request. Provide a valid Bearer token or user-scoped key."},
                )

            # Respond cleanly to URL-verification HEAD / non-SSE GET probes (e.g. Gemini Developer Mode)
            if request.method == "HEAD":
                return JSONResponse(
                    status_code=status.HTTP_200_OK,
                    content={"status": "ok", "protocol": "mcp", "transport": "streamable-http"},
                )
            if request.method == "GET":
                accept = request.headers.get("accept", "")
                if "text/event-stream" not in accept.lower():
                    return JSONResponse(
                        status_code=status.HTTP_200_OK,
                        content={
                            "status": "ok",
                            "protocol": "mcp",
                            "transport": "streamable-http",
                            "server": "Shared Google Calendar AI",
                        },
                    )

            actor_email = cfg.resolve_mcp_token_user(token)
            ctx_token = current_mcp_actor_email.set(actor_email)
            try:
                return await call_next(request)
            finally:
                current_mcp_actor_email.reset(ctx_token)

        return await call_next(request)

    @application.exception_handler(ConflictDetectedError)
    async def conflict_exception_handler(_request: Request, exc: ConflictDetectedError):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content=exc.response.model_dump(),
        )

    @application.get("/")
    def root():
        return {
            "service": "Shared Google Calendar AI Backend & MCP Server",
            "status": "ok",
            "docs": "/docs",
            "health": "/health",
            "endpoints": [
                "/health",
                "/events",
                "/events/check-conflict",
                "/conflicts",
                "/auth/status",
                "/mcp",
            ],
        }

    @application.get("/health")
    def health_check(
        cfg: Settings = Depends(get_settings),
        store: FirestoreStore = Depends(get_store),
    ):
        return {
            "status": "ok",
            "service": "shared-calendar-backend",
            "firestore_enabled": store.enabled,
            "calendar_configured": bool(cfg.google_calendar_id),
            "default_timezone": cfg.default_timezone,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    @application.post("/auth/sync-token", dependencies=[Depends(require_backend_auth)])
    def sync_user_token(
        payload: TokenSyncRequest,
        store: FirestoreStore = Depends(get_store),
    ):
        """Store or refresh a user's Google OAuth tokens in Firestore after web sign-in."""
        store.save_user_token(payload.model_dump())
        return {"status": "synced", "email": payload.email}

    @application.get("/auth/status")
    def auth_status(
        cfg: Settings = Depends(get_settings),
        store: FirestoreStore = Depends(get_store),
    ):
        """Return which shared users currently have active Google Calendar OAuth tokens stored."""
        tokens = store.list_user_tokens()
        connected_emails = {t["email"] for t in tokens if t.get("access_token") or t.get("refresh_token")}
        return {
            "users": [
                {
                    "role": "User A",
                    "email": cfg.user_a_email,
                    "name": cfg.user_a_name,
                    "connected": cfg.user_a_email.strip().lower() in connected_emails,
                },
                {
                    "role": "User B",
                    "email": cfg.user_b_email,
                    "name": cfg.user_b_name,
                    "connected": cfg.user_b_email.strip().lower() in connected_emails,
                },
            ]
        }

    @application.get("/events", response_model=EventListResponse)
    def list_events(
        start: Optional[str] = Query(default=None, description="ISO start bound"),
        end: Optional[str] = Query(default=None, description="ISO end bound"),
        tz: Optional[str] = Query(default=None, description="IANA timezone"),
        user_email: Optional[str] = Query(default=None),
        cfg: Settings = Depends(get_settings),
        service: CalendarService = Depends(get_calendar_service),
    ):
        target_tz = tz or cfg.default_timezone
        events = service.list_events(
            start_iso=start,
            end_iso=end,
            tz_name=target_tz,
            actor_email=user_email,
        )
        return EventListResponse(
            calendar_id=cfg.google_calendar_id,
            timezone=target_tz,
            count=len(events),
            synced_at=datetime.now(timezone.utc).isoformat(),
            events=events,
        )

    @application.post(
        "/events",
        response_model=CalendarEventOut,
        status_code=status.HTTP_201_CREATED,
        dependencies=[Depends(require_backend_auth)],
    )
    def create_event(
        payload: EventCreateRequest,
        service: CalendarService = Depends(get_calendar_service),
    ):
        return service.create_event(payload)

    @application.patch(
        "/events/{event_id}",
        response_model=CalendarEventOut,
        dependencies=[Depends(require_backend_auth)],
    )
    def update_event(
        event_id: str,
        payload: EventUpdateRequest,
        service: CalendarService = Depends(get_calendar_service),
    ):
        return service.update_event(event_id, payload)

    @application.delete(
        "/events/{event_id}",
        dependencies=[Depends(require_backend_auth)],
    )
    def delete_event(
        event_id: str,
        user_email: str = Query(..., description="Email of user deleting the event"),
        service: CalendarService = Depends(get_calendar_service),
    ):
        return service.delete_event(event_id, actor_email=user_email)

    @application.post("/events/check-conflict", response_model=ConflictCheckResponse)
    def check_conflict(
        payload: ConflictCheckRequest,
        user_email: Optional[str] = Query(default=None),
        service: CalendarService = Depends(get_calendar_service),
    ):
        return service.check_conflict(payload, actor_email=user_email)

    @application.get("/conflicts")
    def list_conflicts(
        limit: int = Query(default=20, ge=1, le=100),
        store: FirestoreStore = Depends(get_store),
    ):
        return {"items": store.list_conflict_logs(limit=limit)}

    application.mount("/", mcp_http_app)
    return application


app = create_app()
