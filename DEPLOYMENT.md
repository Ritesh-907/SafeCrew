# SafeCrew — Step-by-Step Free-Tier Deployment Guide

This guide deploys **SafeCrew** using permanent free tiers (**\$0/month**):
1. **Neon** — Hosted PostgreSQL (free tier, does NOT expire after 30 days unlike Render Postgres)
2. **Render** — FastAPI Backend Web Service (free tier)
3. **Streamlit Community Cloud** — Streamlit Frontend (free tier)

> **Security Checklist:**
> - Store `DATABASE_URL`, `SESSION_SECRET_KEY`, and optional `GEMINI_API_KEY` **only** in Render's server Environment Variables.
> - Never commit `.env` or put real credentials inside `.env.example`.
> - Never place DB credentials or `GEMINI_API_KEY` in Streamlit secrets.

---

## Step 1: Verify Git Hygiene & Push to GitHub
1. Confirm `.env` and `*.db` do not appear in `git status`, and `.env.example` contains only placeholder text.
2. Commit and push to GitHub:
   ```bash
   git add .
   git commit -m "SafeCrew complete release"
   git push -u origin main
   ```

---

## Step 2: Create Hosted PostgreSQL on Neon (\$0)
1. Sign in at [neon.tech](https://neon.tech) (no credit card required).
2. Create a project named `safecrew` and copy the PostgreSQL connection string (`postgresql://...sslmode=require`).
3. When FastAPI starts, `SQLAlchemy` automatically creates all tables (`users`, `user_sessions`, `login_attempts`, `daily_usage`, `projects`, `workspace_files`, `goals`, `goal_configs`, `tasks`, `messages`, `approvals`, `activity_log`, `agent_state`, `file_backups`).

---

## Step 3: Deploy FastAPI Backend on Render (\$0)
1. Sign in at [render.com](https://render.com) and create a **Web Service** connected to your GitHub repo (`render.yaml` is included).
2. Settings:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
   - **Instance Type**: **Free**
   - **Health Check Path**: `/health`
3. Set **Environment Variables** in Render:
   - `APP_ENV` = `production`
   - `DATABASE_URL` = *(your Neon PostgreSQL connection string)*
   - `SESSION_SECRET_KEY` = *(output of `python -c "import secrets; print(secrets.token_urlsafe(48))"`) *
   - `DEFAULT_AGENT_MODE` = `mock`
   - `GEMINI_API_KEY` = *(optional — leave blank to stay on 100% free Mock Mode)*
   - `BACKEND_CORS_ORIGINS` = `https://<your-app>.streamlit.app`
4. Confirm `https://<your-render-service>.onrender.com/health` returns `{"status":"ok","database":"connected",...}`.

> **Cold-Start Note:** Render free web services sleep after 15 minutes of inactivity and take ~30–60 seconds to wake up. Hit `/health` right before starting a live demo!

---

## Step 4: Deploy Streamlit Frontend on Streamlit Community Cloud (\$0)
1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub.
2. Click **New app** → select your repository → **Main file path**: `frontend/app.py`.
3. Under **Advanced settings → Secrets**, set ONLY:
   ```toml
   BACKEND_URL = "https://<your-render-service>.onrender.com"
   ```
4. Deploy and copy your `.streamlit.app` URL back into `BACKEND_CORS_ORIGINS` on Render.

---

## Step 5: Verify Deployed Backend via Smoke Script
```bash
python scripts/smoke_deploy.py --base-url https://<your-render-service>.onrender.com
```
