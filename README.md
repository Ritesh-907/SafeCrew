# SafeCrew — Supervised AI Team for Solo Developers

SafeCrew lets a solo user supervise AI agents through a deterministic **Code Firewall**, **DB-backed virtual workspace**, **per-user data isolation**, and a **hash-chained audit log**.

## Current Status: Phase 1 Complete
- FastAPI backend + Streamlit frontend separation (no secrets or DB credentials in frontend).
- Argon2 password hashing + revocable PyJWT sessions + brute-force login lockout.
- Strict `user_id` ownership checks on every route.
- Hosted PostgreSQL support (with SQLite local dev fallback) storing workspace files per user/project.
- Builder agent (Mock Mode + optional server-side Google Gemini API), Code Firewall (`ALLOW`/`ASK`/`BLOCK`), and Activity Log.

## Quick Local Run
1. Copy `.env.example` to `.env` and fill `SESSION_SECRET_KEY` (leave `GEMINI_API_KEY` blank for Mock Mode).
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Start the FastAPI backend:
   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```
4. In a second terminal, start the Streamlit frontend:
   ```bash
   streamlit run frontend/app.py
   ```
5. Run automated tests:
   ```bash
   pytest -v
   ```

See [DEPLOYMENT.md](DEPLOYMENT.md) for the step-by-step free-tier online deployment guide (Neon + Render + Streamlit Community Cloud).
