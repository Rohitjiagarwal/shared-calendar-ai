# Split-Screen Voice Demo Script (3–5 Minutes)

## Screen Layout
Arrange your screen into the exact 3-pane layout before recording:
- **Left Half:** `gemini.google.com` (with Developer Mode MCP connected)
- **Top-Right:** `calendar.google.com` (Shared Calendar visible)
- **Bottom-Right:** Your live Vercel Frontend Web App (NO AI chatbot inside)

---

## Pre-Recording Checklist (30 Seconds)
1. Ensure **User A** (`rohitags2004@gmail.com`) and **User B** (`rohitag177@gmail.com`) have each signed into the Vercel frontend once (both show **"Ready"** in the header).
2. Clear any old test events on tomorrow's date so the calendar looks clean.
3. Enable Windows Voice Typing (`Win + H`) or Gemini mic input.

---

## Walkthrough Script

### 0:00 – 0:30 | Intro & Architecture
> *"Hi, I'm Rohit, and this is my Multi-User Shared Google Calendar System with Real-Time Conflict Detection and Gemini MCP integration. On the left is Google Gemini connected to my cloud FastAPI MCP server; top-right is the official Google Calendar; and bottom-right is my Next.js frontend deployed on Vercel—with zero frontend AI chatbots."*

### 0:30 – 1:15 | Voice Command 1: Add Event (User A)
- *(In Gemini as User A, use voice input):*
  **"Schedule a 1-hour Architecture Review tomorrow at 2:30 PM IST."**
- Point out as Gemini calls `add_calendar_event`:
  - Top-right `calendar.google.com` updates with **Architecture Review (2:30–3:30 PM)**.
  - Bottom-right Vercel UI auto-syncs within 4 seconds showing the indigo **User A** badge and **MCP** tag.

### 1:15 – 2:15 | Voice Command 2: Cross-User Conflict & AI Resolution (User B)
- *(Switch to User B's Gemini window/profile, use voice input):*
  **"Schedule a 1-hour Design Sync tomorrow at 2:00 PM IST."**
- Point out Gemini's proactive conflict alert:
  - *"That overlaps with User A's Architecture Review from 2:30 PM to 3:30 PM IST. Here are open slots..."*
- *(Voice reply to Gemini):*
  **"Book the 3:30 PM slot instead."**
- Point out **Design Sync (3:30–4:30 PM)** appearing with the emerald **User B** badge on both Google Calendar and the Vercel UI (and note back-to-back 2:30–3:30 and 3:30–4:30 works cleanly!).

### 2:15 – 3:00 | Voice Command 3: Edit / Reschedule Event
- *(Voice command in Gemini):*
  **"Move my Design Sync to 5:00 PM tomorrow."**
- Show Gemini calling `edit_calendar_event` (preserving the 1-hour duration -> 5:00–6:00 PM) and both Google Calendar + Vercel UI updating immediately.

### 3:00 – 3:40 | Voice Command 4: Remove / Cancel Event
- *(Voice command in Gemini):*
  **"Cancel the Design Sync tomorrow."**
- Show Gemini calling `remove_calendar_event` and the event disappearing from both right-hand windows.

### 3:40 – 4:25 | Manual Conflict Alert & One-Click Resolution on Vercel UI
- On the **bottom-right Vercel UI** (signed in as User B), click the **2:00 PM** cell tomorrow to schedule **"Client Demo (2:00–3:00 PM)"**.
- Show the **real-time red conflict banner** identifying **User A's Architecture Review (2:30–3:30 PM)** and the **one-click alternative slot chips**.
- Click an alternative slot (e.g., **03:30 PM – 04:30 PM IST**) to book it in one click, and briefly open the **Conflicts** drawer to show the live Firestore Conflict Audit Log.

### 4:25 – 4:45 | Wrap-Up
> *"That completes full bi-directional synchronization across Gemini MCP, Google Calendar, FastAPI, Firestore, and Vercel across both users. Thank you!"*
