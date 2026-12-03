# Connecting to Google Gemini Developer Mode (`gemini.google.com/devmode`)

## Prerequisites
1. Both the **FastAPI Backend** and **Next.js Frontend** are deployed on Vercel (HTTPS).
2. At least one user (ideally both **User A** `rohitags2004@gmail.com` and **User B** `rohitag177@gmail.com`) has signed into the Vercel frontend once with Google so their OAuth refresh tokens are stored in Firestore (`user_tokens`).
3. Ensure **Gemini Activity / History** is turned **ON** in `gemini.google.com` Settings.

---

## Step-by-Step Setup in Gemini (`gemini.google.com/devmode`)

### User A Profile (`rohitags2004@gmail.com`)
1. Open [gemini.google.com/devmode](https://gemini.google.com/devmode) in User A's Chrome profile.
2. Click **Choose an app** → **+ Create new**.
3. Configure the MCP Server:
   - **Name:** `Shared Calendar (User A)`
   - **MCP Server URL:**
     - If configuring Bearer Header in the Authentication tab:
       `https://shared-calendar-api-kappa.vercel.app/mcp` with header `Authorization: Bearer <MCP_TOKEN_USER_A>`
     - If connecting without custom header inputs:
       `https://shared-calendar-api-kappa.vercel.app/u/<MCP_TOKEN_USER_A>/mcp`
4. Save and verify in the **Tool schemas** tab that all 6 tools appear:
   - `get_calendar_context`
   - `list_calendar_events`
   - `add_calendar_event`
   - `edit_calendar_event`
   - `remove_calendar_event`
   - `find_free_slots`

### User B Profile (`rohitag177@gmail.com`)
Repeat the same steps in User B's Chrome profile using `<MCP_TOKEN_USER_B>` so every voice command automatically attributes events to User B (`rohitag177@gmail.com`).

---

## Optional: Claude Desktop (Stdio Bridge)
Copy `mcp/claude_desktop_config.example.json` into your Claude Desktop config file, replace `BACKEND_URL`, `BACKEND_API_KEY`, and `MCP_USER_EMAIL`, and restart Claude Desktop.
