# Shared Google Calendar System — Real-Time Conflict Detection & Gemini MCP

> **Live Frontend (Vercel):** https://shared-calendar-web-peach.vercel.app  
> **Live Backend & MCP API (Vercel):** https://shared-calendar-api-kappa.vercel.app  
> **Health Check:** https://shared-calendar-api-kappa.vercel.app/health

A production-ready **Multi-User Shared Google Calendar** system featuring:
- **FastAPI + Firebase Firestore Backend** synchronized two-way with Google Calendar API (`GET /events`, `POST /events`, `PATCH /events/{id}`, `DELETE /events/{id}`), enforcing timezone-aware conflict detection and computing smart working-hour alternative slots.
- **Remote Stateless Streamable HTTP MCP Server + `SKILL.md`** designed for **Google Gemini Web (`gemini.google.com/devmode`)** (plus `stdio` bridge support for Claude Desktop), enabling voice-driven event scheduling, rescheduling, cancellation, and conversational conflict resolution across multiple users.
- **Next.js (App Router) + Tailwind CSS Frontend on Vercel** with Google OAuth Sign-In, Day/Week shared calendar view, color-coded user badges, live 4-second auto-sync polling + manual Refresh, manual CRUD with live conflict warnings & 1-click alternative slot booking, and a real-time Firestore Conflict Audit Log (**strictly zero frontend AI chatbots**).

---

## Architecture Overview

```text
+-----------------------------------+       HTTPS / Streamable HTTP (/mcp)
| Google Gemini (gemini.google.com) |----------------------------------------+
|  Voice Commands + SKILL.md        |                                        |
+-----------------------------------+                                        v
                                                              +-----------------------------+
+-----------------------------------+   Next.js API Proxy     | FastAPI Backend + MCPServer |
| Next.js Frontend (Vercel)         |------------------------>|  - Conflict Engine (ZoneInfo|
|  - Google Sign-In (NextAuth)      |   Bearer BACKEND_API_KEY|  - Slot Generator (9AM-6PM) |
|  - Day/Week View & 4s Live Sync   |                         |  - Stateless /mcp endpoint  |
|  - Manual Conflict Alerts         |                         +--------------+--------------+
|  - NO frontend AI chatbot         |                                        |
+-----------------------------------+                          +-------------+-------------+
                                                               |                           |
                                                               v                           v
                                                    +--------------------+      +--------------------+
                                                    | Google Calendar API|      | Firebase Firestore |
                                                    | (Shared Calendar)  |      | (Events, Tokens,   |
                                                    +--------------------+      |  Conflict Logs)    |
                                                                                +--------------------+
```

---

## Repository Structure

```text
├── .agents/skills/shared-calendar/SKILL.md   # Gemini / Claude workflow & conflict dialogue skill
├── backend/
│   ├── app/
│   │   ├── main.py                           # FastAPI app, Bearer/user-scoped auth middleware, /mcp mount
│   │   ├── config.py                         # Environment settings (env vars or local JSON credentials)
│   │   ├── conflict_engine.py                # Pure timezone-aware overlap & alternative slot engine
│   │   ├── calendar_service.py               # Google Calendar API v3 CRUD + Firestore metadata sync
│   │   ├── auth.py                           # API key auth + Google OAuth token auto-refresh
│   │   ├── db.py                             # Firebase Firestore persistence (tokens, events, conflict logs)
│   │   ├── mcp_server.py                     # MCP 2.x Streamable HTTP tools (add, edit, remove, list, free slots)
│   │   └── models.py                         # Pydantic v2 schemas
│   ├── tests/
│   │   ├── test_conflict_engine.py           # Unit tests for boundaries, timezones, and slot calculation
│   │   └── test_api.py                       # Integration tests for REST CRUD, 409 conflicts, and /mcp JSON-RPC
│   ├── requirements.txt
│   └── vercel.json
├── frontend/
│   ├── src/app/                              # Next.js App Router pages & NextAuth/API proxy routes
│   ├── src/components/                       # Header, CalendarGrid, EventModal, ConflictLogDrawer
│   └── src/lib/                              # NextAuth Google provider, timezone helpers, types
├── mcp/
│   ├── stdio_bridge.py                       # Optional local stdio MCP bridge for Claude Desktop
│   ├── claude_desktop_config.example.json
│   └── gemini_devmode_setup.md
├── docs/
│   ├── AI_CODE_EVALUATION_REPORT.md
│   └── VIDEO_DEMO_SCRIPT.md
└── .env.example
```

---

## Core Conflict & Slot Resolution Rules

1. **Strict Half-Open Interval Overlap:** Two bookings $[A_{start}, A_{end})$ and $[B_{start}, B_{end})$ conflict iff $A_{start} < B_{end} \land B_{start} < A_{end}$ (normalized to UTC via `zoneinfo.ZoneInfo`). Back-to-back meetings (`14:00–15:00` and `15:00–16:00`) are explicitly permitted.
2. **Self-Exclusion on Edits (`PATCH /events/{id}`):** Rescheduling an existing event excludes its own `event_id` from overlap checks.
3. **All-Day Event Safety:** Google Calendar all-day events (`date` fields without `dateTime`) are normalized to local midnight boundaries so they never crash parsing.
4. **Smart Alternative Slot Generation:** On conflict (`HTTP 409`), the engine inspects busy intervals within working hours (`09:00–18:00` in the requested timezone), filters out past slots on the current day, and returns **2–4 open slots** ranked by proximity to the user's requested time (falling back cleanly to the next working day if today is full).

---

## Local Development Setup

### 1. Backend (FastAPI + MCP)
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env   # Fill in GCP Client ID/Secret, Shared Calendar ID, Firebase path, and random tokens
uvicorn app.main:app --reload --port 8000
```

Run automated tests:
```bash
cd backend
pytest -v
```

### 2. Frontend (Next.js)
```bash
cd frontend
npm install
cp .env.example .env.local  # Set NEXTAUTH_SECRET, GOOGLE_CLIENT_ID/SECRET, BACKEND_API_URL, BACKEND_API_KEY
npm run dev
```
Open [http://localhost:3000](http://localhost:3000).

---

## Connecting to Google Gemini (`gemini.google.com/devmode`)

1. Ensure your backend is deployed over HTTPS (`https://shared-calendar-api-kappa.vercel.app`).
2. Open [gemini.google.com/devmode](https://gemini.google.com/devmode) as **User A** (and in a second Chrome profile as **User B**).
3. Click **+ Create new** and enter your user-scoped Streamable HTTP MCP URL:
   - With Bearer Header support: `https://shared-calendar-api-kappa.vercel.app/mcp` (`Authorization: Bearer <MCP_TOKEN_USER_A>`)
   - Or via User-Scoped Key URL: `https://shared-calendar-api-kappa.vercel.app/u/<MCP_TOKEN_USER_A>/mcp` (for User A) and `/u/<MCP_TOKEN_USER_B>/mcp` (for User B).
4. Load `.agents/skills/shared-calendar/SKILL.md` as your skill/instructions context and test voice commands:
   - *"Schedule a 1-hour architecture review tomorrow at 2:30 PM IST."*
   - *"Move my architecture review to 4:30 PM."*
   - *"Cancel the architecture review tomorrow."*

See [mcp/gemini_devmode_setup.md](mcp/gemini_devmode_setup.md) for detailed instructions and Claude Desktop fallback config.

---

## Reviewer Demo Access (Security Note)

- **No Gmail passwords are stored or shared.**
- Reviewers can open the live Vercel frontend to view live shared calendar events and conflict logs, or sign in with Google once added as an OAuth Test User in GCP.
- End-to-end multi-user execution across both User A and User B accounts is demonstrated in the accompanying split-screen demo video.
