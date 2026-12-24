# SafeCrew — Supervised AI Team for Solo Builders

**SafeCrew** is a multi-user, cloud-ready supervised AI team platform built with **FastAPI**, **Streamlit**, **PostgreSQL** (with SQLite local fallback), **Google Gemini API + offline Mock Mode**, and **pytest**.

Three specialized agents (**Planner**, **Builder**, **Reviewer**) collaborate in a group chat around a Kanban Task Board while a deterministic **Code Firewall** checks every action before touching your project files.

---

## Implemented Features (All 14)

1. **Planner, Builder & Reviewer Group Chat** — Three distinct agent roles collaborating step-by-step in one conversation stream.
2. **Task Board (`To do`, `Doing`, `Review`, `Done`)** — Database-backed Kanban board driving the team workflow.
3. **Stand-Up Report (`Done`, `Stuck`, `Suggestions`)** — Instant project status digest generated from tasks, approvals, frozen agents, and blocks.
4. **Reviewer Challenges with Final Human Decision** — Reviewer can challenge Builder; you make the final decision (**Uphold** to revise or **Override** to mark Done).
5. **Code Firewall (`ALLOW` / `ASK` / `BLOCK`)** — Role permission matrix, separation of duties, file size checks, and explicit human approval gates.
6. **Zero Direct Disk or Shell Access** — Agents output structured JSON proposals only; there is no `subprocess` or shell runner anywhere in `backend/`.
7. **Strict Workspace Confinement** — Virtual DB-backed workspace per `(user_id, project_id)` rejecting `..`, drive letters, UNC paths, URL-encoded escapes, null bytes, and `.env`/`.git`/`.key` names.
8. **Honeypot Decoy Files & Agent Freeze** — Touching armed decoys (`secret_keys.txt`, `payroll_admin.csv`, `passwords.txt`, or custom decoys) blocks the action, freezes the offending agent, and alerts you until unfrozen.
9. **SHA-256 Hash-Chained Activity Log & Replay Timeline** — Every log entry links `prev_hash → entry_hash` to detect row edits or deletions, plus a step-by-step replay slider with file diffs.
10. **Persistent Backups & Undo** — Every file `create`, `overwrite`, and `delete` stores a snapshot in PostgreSQL (`file_backups`) so Undo survives server restarts.
11. **10-Step Budget & API Usage Tracking** — Hard cap of `10` steps per goal, daily per-user step/live-call quotas, and live token/call counters.
12. **Zero-Cost Mock Mode** — Runs offline without any API key (`0` live calls) while exercising Planner, Builder, Reviewer, challenges, approvals, and decoy freezes.
13. **Security Dashboard** — Counts and charts for **Allowed**, **Blocked**, **Approved**, and **Rejected** actions plus per-role stats.
14. **Safe Attack Test Lab (27 Scripted Bad Requests)** — Tests traversal, host escapes, banned commands, role escalation, decoys, oversized payloads, step-cap bypass, and frozen bypass—showing Caught vs. Missed.

---

## Local Setup & Run

1. Copy `.env.example` to `.env` (never commit `.env` or paste real keys into `.env.example`):
   ```bash
   cp .env.example .env
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the FastAPI backend:
   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```
4. Start the Streamlit frontend in a second terminal:
   ```bash
   streamlit run frontend/app.py
   ```
5. Run the test suite:
   ```bash
   pytest -v
   ```

See [DEPLOYMENT.md](DEPLOYMENT.md) for free-tier cloud deployment (Neon + Render + Streamlit Community Cloud) and [VIVA_GUIDE.md](VIVA_GUIDE.md) for viva preparation notes.
