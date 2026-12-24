# SafeCrew — College Viva & Architecture Explanation Guide

Use this short guide to explain **SafeCrew** clearly and confidently during your viva.

---

## 1. One-Minute Elevator Pitch
> "SafeCrew is a supervised AI team for people who work alone. Instead of letting one AI edit files or run terminal commands blindly, SafeCrew splits work among **Planner**, **Builder**, and **Reviewer** agents around a Task Board. None of the agents ever touch disk or run shell commands—every action is a JSON proposal checked by a deterministic **Code Firewall** inside a FastAPI backend, backed by PostgreSQL, with human approval gates, decoy trap files, pre-change Undo backups, SHA-256 hash-chained logs, and a 27-test Attack Lab."

---

## 2. System Architecture (Why Two Tiers + PostgreSQL?)

```text
Streamlit UI (Frontend) ──HTTP + Bearer JWT──▶ FastAPI Backend ──SQLAlchemy──▶ Neon PostgreSQL
  • No DB access                                 • Auth & rate limits           • Users & sessions
  • No API keys                                  • Ownership checks             • Virtual files
                                                 • Code Firewall & Agents       • Backups & hash logs
```

- **Why separate Streamlit from FastAPI?** Secrets (`GEMINI_API_KEY`, `DATABASE_URL`, `SESSION_SECRET_KEY`) stay exclusively on the backend server. Even if someone inspects frontend code, they cannot access the database or API key.
- **Why store workspace files and backups in PostgreSQL instead of container disk?** Cloud free tiers wipe local container files whenever the server sleeps or redeploys. Storing `workspace_files` and `file_backups` in PostgreSQL preserves user work and undo history across restarts—and guarantees agents can never touch the host server filesystem.

---

## 3. Common Viva Questions & Simple Answers

1. **How are passwords and sessions secured?**
   - Passwords are hashed using **Argon2** (`argon2-cffi`), never stored in plaintext.
   - Login issues a **signed, expiring PyJWT token** whose `jti` session ID is stored in `user_sessions`. Clicking **Log Out** sets `revoked_at` in PostgreSQL so the token stops working immediately.
   - Repeated wrong passwords (`>= 5` within 15 minutes) trigger an HTTP `429` brute-force lockout in `login_attempts`.

2. **How do you prevent User B from seeing User A's files or logs?**
   - Every table includes `user_id` and `project_id`. Every backend route uses `get_current_user` + `get_owned_project(db, project_id, current_user.id)` and returns `404` if the project belongs to someone else. This is verified by dedicated multi-user isolation tests in `pytest`.

3. **How does the Code Firewall actually stop an AI from misbehaving?**
   - Agents never get `subprocess`, `os.system`, or `open()`. They only output structured JSON (`action_type`, `target`, `content`).
   - `evaluate_action()` in `backend/core/firewall.py` runs 8 checks in order: frozen agent → 10-step cap → banned commands → role permission whitelist → path confinement → decoy file trap → size limit (`100 KB`) → `ALLOW / ASK / BLOCK`.

4. **How do Reviewer Challenges keep the human in control?**
   - Builder cannot move a task to `Done` (separation of duties). Reviewer inspects the file and can `challenge` Builder, pausing the goal (`awaiting_decision`). Only **you** make the final decision: **Uphold** (sends task back to Builder with notes) or **Override** (marks Done).

5. **What happens when an agent touches a Decoy file?**
   - Each project arms honeypot files like `secret_keys.txt` and `payroll_admin.csv`. If an agent attempts to read, write, or delete one, the Firewall returns `BLOCK`, sets `frozen=True` in `agent_state`, pauses the goal, and shows an alert banner. All subsequent actions by that agent remain blocked until you manually unfreeze it.

6. **How does the Hash-Chained Log detect tampering?**
   - Every log row computes `entry_hash = SHA256(seq + timestamp + fields + prev_hash)`, where `prev_hash` equals the previous row's `entry_hash` (starting from `"GENESIS"`).
   - If someone edits a database row directly (`BLOCK` → `ALLOW`) or deletes a row (`seq` gap), `GET /logs/verify` recomputes every hash and flags the exact broken sequence number.

7. **How does Undo work across restarts?**
   - `write_file_with_backup` and `delete_file_with_backup` store the file's previous content and SHA-256 in PostgreSQL (`file_backups`) before applying any change. Clicking **Undo** deletes a newly created file or restores the previous version, and logs the `undo` event to the hash chain.

8. **How do you test security safely without breaking real data?**
   - The **Attack Lab** (`backend/core/attacks.py`) runs 27 safe scripted bad requests (path traversal, Windows/POSIX escapes, null bytes, shell commands, role escalation, decoy reads, 150 KB oversized payload, step 11 bypass, and frozen bypass) through `evaluate_action()` without mutating workspace files or leaving real agents frozen.
