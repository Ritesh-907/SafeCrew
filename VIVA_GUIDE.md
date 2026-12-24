# SafeCrew — College Viva & Architecture Explanation Guide

Use this short guide to explain **SafeCrew** clearly and confidently during your viva.

---

## 1. One-Minute Elevator Pitch
> "SafeCrew is a supervised AI team for people who work alone. It uses a modern **React + Vite + Tailwind** editor-style UI talking to a **FastAPI** backend and **PostgreSQL**. Three agents—**Planner**, **Builder**, and **Reviewer**—collaborate in a group chat while a deterministic **Code Firewall** checks every action. Agents never touch disk or run shell commands, risky edits pause for inline human approval with before/after diffs, decoy files freeze rogue agents, every edit is backed up for Undo, and a SHA-256 hash chain detects log tampering."

---

## 2. System Architecture

```text
React + Vite + Tailwind UI (Vercel) ──HTTPS + Bearer JWT──▶ FastAPI Backend (Render) ──SQLAlchemy──▶ Neon PostgreSQL
  • 3-pane AI editor layout                                   • Auth, Argon2 & rate limits          • Users & sessions
  • No DB access or LLM keys                                  • Strict user_id checks               • Virtual workspace files
  • Only knows VITE_API_URL                                   • Code Firewall, Agents & Logs        • Backups, decoys & hashes
```

- **Why keep secrets only on the FastAPI backend?** Anything shipped in React (`frontend/`) runs inside the user's browser and can be inspected via DevTools. Keeping `GEMINI_API_KEY`, `DATABASE_URL`, and `SESSION_SECRET_KEY` strictly in Render server environment variables protects all credentials.
- **Why store workspace files and backups in PostgreSQL?** Cloud free tiers wipe local container disks when instances sleep or redeploy. Storing `workspace_files` and `file_backups` in PostgreSQL preserves files and Undo snapshots across restarts and isolates agents from the host filesystem.

---

## 3. Common Viva Questions & Simple Answers

1. **How are passwords and sessions secured?**
   - Passwords are hashed with **Argon2** (`argon2-cffi`).
   - Login issues a **signed, expiring PyJWT token** linked to a `user_sessions` row in PostgreSQL. Clicking **Log Out** sets `revoked_at` in the DB so the token fails immediately (`401`).
   - Five wrong login attempts in 15 minutes trigger an HTTP `429` lockout (`login_attempts`).

2. **How do you guarantee User B cannot see User A's projects or files?**
   - Every table stores `user_id` and `project_id`. Every backend route runs `get_current_user` and `get_owned_project(db, project_id, current_user.id)`, returning `404` for unauthorized IDs. Both backend `pytest` tests and browser tests verify this isolation.

3. **How does the Code Firewall protect the system?**
   - Agents never get `subprocess`, `os.system`, or direct file handles—only structured JSON proposals.
   - `evaluate_action()` in `backend/core/firewall.py` runs 8 checks in order: frozen agent → 10-step cap → banned system commands → role permission matrix → workspace path validation → decoy trap check → `100 KB` file size cap → `ALLOW / ASK / BLOCK`.

4. **How do inline Approve/Reject cards and Reviewer Challenges work?**
   - Overwriting an existing file or deleting a file returns `ASK` and renders an inline card inside the chat showing **Current vs. Proposed** file content before you approve or reject.
   - Builder cannot move tasks to `Done`. Reviewer inspects deliverables and can raise a `challenge`; only **you** decide whether to **Uphold** (send back to Builder) or **Override** (mark Done).

5. **How do Decoy Files, Undo, and Hash Chaining work?**
   - **Decoys**: Touching armed trap files (`secret_keys.txt`, `payroll_admin.csv`) blocks the action, freezes that agent in `agent_state`, and flashes a red alert banner until you manually unfreeze it.
   - **Undo**: Every `create`, `overwrite`, and `delete` saves the prior file content in `file_backups`; clicking **Undo** restores the exact prior state and logs the undo.
   - **Hash Chain**: Each `activity_log` row computes `entry_hash = SHA256(seq + fields + prev_hash)`. Modifying or deleting any row breaks the chain, caught by `GET /logs/verify`.

6. **How do you prove the Firewall catches real attacks?**
   - The **Attack Lab** (`backend/core/attacks.py`) safely runs **27 scripted bad requests** (traversal, host escapes, null bytes, shell commands, role escalation, decoys, oversized payload, step-cap bypass, frozen bypass) through `evaluate_action()` without altering workspace files, showing `27 / 27` caught.
