# AI Code Evaluation & Testing Report

## 1. AI Assistants Used & Prompting Strategy
- **Assistant:** Google Antigravity Agentic Coding Assistant (IDE + Terminal + Test Runner).
- **Prompting & Engineering Workflow:**
  1. **Architecture-First Decomposition:** Split the system into a pure, side-effect-free conflict & slot calculation module (`backend/app/conflict_engine.py`), a Google Calendar + Firestore coordinator (`backend/app/calendar_service.py`), a FastAPI + `MCPServer` entrypoint (`backend/app/main.py`, `backend/app/mcp_server.py`), and a Next.js App Router frontend (`frontend/`).
  2. **Strict Guardrails:** Explicitly constrained the frontend to have **zero AI chatbot widgets or prompt boxes**, routing all natural-language and voice scheduling exclusively through `gemini.google.com/devmode` via the Streamable HTTP `/mcp` server and `.agents/skills/shared-calendar/SKILL.md`.
  3. **Test-Driven Verification:** Executed `pytest` immediately after scaffolding the backend and MCP server, catching real SDK and lifecycle issues before deploying.

---

## 2. Bugs & Edge Cases Caught and Fixed

| # | Issue / Edge Case | How It Surfaced | Fix Applied |
|---|---|---|---|
| 1 | **`mcp 2.x` Breaking SDK Migration (`FastMCP` removed)** | `pytest` collection failed with `ModuleNotFoundError: No module named 'mcp.server.fastmcp'` on `mcp==2.3.0`. | Inspected installed `mcp 2.3.0` signatures; migrated to `from mcp.server.mcpserver import MCPServer` and moved `stateless_http=True, json_response=True` into `server.streamable_http_app(...)`. |
| 2 | **`StreamableHTTPSessionManager.run()` Single-Use `RuntimeError`** | Multi-test `TestClient` runs raised `RuntimeError: StreamableHTTPSessionManager .run() can only be called once per instance`. | Introduced `create_mcp_server()` and `create_app()` factories so each ASGI lifespan initializes an isolated `MCPServer` and session manager. |
| 3 | **DNS Rebinding Protection Blocking Cloud Hosts** | `TransportSecuritySettings` defaults to `enable_dns_rebinding_protection=True` with empty `allowed_hosts`, which blocks `*.vercel.app` `Host` headers. | Explicitly configured `TransportSecuritySettings(enable_dns_rebinding_protection=False)` while enforcing Bearer / user-scoped API key auth in `mcp_auth_middleware`. |
| 4 | **OAuth `refresh_token` Overwrite on Re-Login** | Google OAuth often omits `refresh_token` after initial consent, risking token loss on subsequent sign-ins. | Added merge preservation in `FirestoreStore.save_user_token()` so existing `refresh_token` values are never overwritten by `None`. |
| 5 | **Google Calendar All-Day Events (`date` vs `dateTime`)** | Google Calendar returns `start.date` (`YYYY-MM-DD`) instead of `start.dateTime` for all-day entries. | Added explicit all-day date parsing in `parse_event_bounds()` and `CalendarGrid.tsx` so all-day events block properly without throwing ISO parsing errors. |
| 6 | **Back-to-Back Boundaries & `PATCH` Self-Conflicts** | Rescheduling an event by 30 minutes overlaps its own previous slot, and adjacent meetings (`14:00–15:00` vs `15:00–16:00`) must not conflict. | Enforced strict half-open UTC overlap (`a_start < b_end and b_start < a_end`) and passed `exclude_event_id` during `PATCH /events/{id}`. |
| 7 | **Natural-Language Voice Edits Without Event IDs** | Voice commands like *"Move my architecture review to 4:30 PM"* do not include Google Calendar's opaque `event_id`. | Enhanced `edit_calendar_event` and `remove_calendar_event` MCP tools to support `title_query` + `target_date` resolution and automatically preserve original duration when `new_end_time` is omitted. |
| 8 | **Gemini Developer Mode `HEAD` URL Probe `405` Error** | Gemini's *"Connect to an MCP server"* dialog sends a `HEAD` request to validate the endpoint URL; Starlette's default MCP route returned `405 Method Not Allowed`. | Added `HEAD` and non-SSE `GET` probe responses (`200 OK`) plus `OPTIONS` CORS pass-through inside `mcp_auth_middleware` while preserving Streamable HTTP `POST`/`SSE` behavior. |

---

## 3. Automated Unit & Integration Test Results

Executed `pytest -v` in `backend/` (`12 passed in 3.14s`):

- **Conflict Engine Unit Tests (`tests/test_conflict_engine.py`):**
  - `test_back_to_back_boundaries_do_not_conflict` — **PASSED** (14:00–15:00 & 15:00–16:00 allowed)
  - `test_partial_overlap_across_users` — **PASSED** (2:00–3:00 PM vs 2:30–3:30 PM flagged with User A attribution)
  - `test_cross_timezone_overlap_ist_and_utc` — **PASSED** (14:30–15:30 IST detected against 09:15–10:15 UTC)
  - `test_exclude_self_on_patch_edit` — **PASSED** (self-overlap excluded during `PATCH`)
  - `test_all_day_event_blocks_day_without_crashing` — **PASSED**
  - `test_alternative_slots_generated_same_day_working_hours` — **PASSED** (>=2 conflict-free 09:00–18:00 slots returned)
  - `test_alternative_slots_spill_to_next_day_if_day_is_full` — **PASSED**
  - `test_validate_time_range_rejects_invalid_inputs` — **PASSED**
  - `test_intervals_overlap_symmetry` — **PASSED**

- **FastAPI + Streamable HTTP MCP Integration Tests (`tests/test_api.py`):**
  - `test_crud_and_cross_user_conflict_flow` — **PASSED** (401 auth guard, 201 create, 409 conflict + Firestore conflict log + >=2 alternatives, booking chosen slot, `PATCH` conflict & success, `GET`, `DELETE`)
  - `test_mcp_auth_middleware_rejects_unauthorized` — **PASSED** (401 on missing/invalid Bearer token or `/u/{key}/mcp` URL)
  - `test_mcp_streamable_http_tools_and_conflict_flow` — **PASSED** (MCP `initialize`, `tools/list`, `add_calendar_event`, cross-user `/u/{key}/mcp` conflict, `edit_calendar_event` duration-preserving reschedule, `remove_calendar_event` by title)

- **Frontend Production Build (`frontend/`):**
  - `npm run build` (`Next.js 15.5.29`) — **PASSED** (TypeScript strict mode, linting, and static/route bundle generation succeeded with zero errors).
