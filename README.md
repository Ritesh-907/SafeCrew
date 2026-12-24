# SafeCrew — Supervised AI Team for Solo Builders

**SafeCrew** is a multi-user, cloud-ready supervised AI team platform built with a **FastAPI** backend, a **React + Vite + Tailwind CSS** frontend, **PostgreSQL** (with SQLite local fallback), **Google Gemini API + offline Mock Mode**, and **pytest + Playwright** tests.

Three specialized agents (**Planner**, **Builder**, **Reviewer**) collaborate in a group chat around a Kanban Task Board while a deterministic **Code Firewall** checks every action before touching your virtual workspace files.

---

## Implemented Features (All 14)

1. **Planner, Builder & Reviewer Group Chat** — Distinct agent names, avatars, and role colors, Markdown + code blocks with Copy buttons, typing indicator, and fixed bottom composer (`Enter` sends, `Shift+Enter` adds a newline).
2. **Task Board (`To do`, `Doing`, `Review`, `Done`)** — Interactive Kanban panel in the collapsible right inspector.
3. **Stand-Up Report (`Done`, `Stuck`, `Suggestions`)** — Live project digest generated from tasks, approvals, frozen agents, and blocks.
4. **Reviewer Challenges with Final Human Decision** — Inline chat challenge cards let you **Uphold** (send back to Builder) or **Override** (mark Done).
5. **Code Firewall (`ALLOW` / `ASK` / `BLOCK`)** — Inline **Approve / Reject** diff cards in chat showing what will change, and clear red **Blocked** cards with exact reasons.
6. **Zero Direct Disk or Shell Access** — Agents output structured JSON proposals only; no `subprocess` or shell runner exists in `backend/`.
7. **Strict Workspace Confinement** — Virtual DB-backed workspace per `(user_id, project_id)` rejecting `..`, drive letters, UNC paths, URL-encoded escapes, null bytes, and `.env`/`.git`/`.key` names.
8. **Honeypot Decoy Files & Agent Freeze** — Touching armed decoys (`secret_keys.txt`, `payroll_admin.csv`, `passwords.txt`, or custom decoys) blocks the action, freezes the offending agent, and alerts you until unfrozen.
9. **SHA-256 Hash-Chained Activity Log & Replay Timeline** — Every log entry links `prev_hash → entry_hash` to detect tampering, plus a step-by-step Replay Timeline scrubber with file diffs.
10. **Persistent Backups & Undo** — Every file `create`, `overwrite`, and `delete` stores a snapshot in PostgreSQL (`file_backups`) so Undo survives server restarts.
11. **10-Step Budget & API Usage Tracking** — Hard cap of `10` steps per goal, daily per-user step/live-call quotas, and live token/call counters.
12. **Zero-Cost Mock Mode** — Works offline without any API key (`0` live calls) across Planner, Builder, Reviewer, challenges, approvals, and decoys.
13. **Security Dashboard** — Live metrics for **Allowed**, **Blocked**, **Approved**, and **Rejected** actions.
14. **Safe Attack Test Lab (27 Scripted Bad Requests)** — Tests traversal, host escapes, banned commands, role escalation, decoys, oversized payloads, step-cap bypass, and frozen bypass—showing Caught vs. Missed.

---

## Local Setup & Run

1. Copy `.env.example` to `.env` (never commit `.env` or put real keys into `.env.example`):
   ```bash
   cp .env.example .env
   ```
2. Install Python backend dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Install React frontend dependencies:
   ```bash
   cd frontend
   npm install
   cd ..
   ```
4. Start the FastAPI backend (Terminal 1):
   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```
5. Start the React + Vite frontend (Terminal 2):
   ```bash
   cd frontend
   npm run dev
   ```
   Open `http://localhost:5173`.
6. Run automated tests:
   ```bash
   pytest -v
   ```

See [DEPLOYMENT.md](DEPLOYMENT.md) for free-tier cloud deployment (Neon + Render + Vercel) and [VIVA_GUIDE.md](VIVA_GUIDE.md) for viva preparation notes.
