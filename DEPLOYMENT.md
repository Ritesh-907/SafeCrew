# SafeCrew — Step-by-Step Free-Tier Deployment Guide

This guide deploys **SafeCrew** using permanent free tiers (total **\$0/month**):
1. **Neon** — Hosted PostgreSQL (free tier, does NOT expire after 30 days)
2. **Render** — FastAPI Backend Web Service (free tier)
3. **Streamlit Community Cloud** — Streamlit Frontend (free tier)

> **Security Rule:** Put `DATABASE_URL`, `SESSION_SECRET_KEY`, and `GEMINI_API_KEY` **only** in Render's server environment variables. Never put DB credentials or LLM API keys into Streamlit secrets or Git.

---

## Step 1: Push Your Code to GitHub
1. Verify `.env` is ignored (`git status` must NOT show `.env` or `*.db`).
2. Commit and push to a GitHub repository:
   ```bash
   git add .
   git commit -m "SafeCrew Phase 1"
   git branch -M main
   git remote add origin https://github.com/<YOUR_USER>/safecrew.git
   git push -u origin main
   ```

---

## Step 2: Create Hosted PostgreSQL on Neon (Free)
1. Sign in at [neon.tech](https://neon.tech) (no credit card required).
2. Create a new project named `safecrew` (choose a region close to your Render region, e.g., US East or Singapore/Frankfurt).
3. Copy the **Connection String** (looks like `postgresql://user:pass@ep-xxxx.neon.tech/neondb?sslmode=require`).
4. Keep this handy for Step 3 (`SafeCrew` automatically converts `postgresql://` to `postgresql+psycopg://`).

---

## Step 3: Deploy FastAPI Backend on Render (Free)
1. Sign in at [render.com](https://render.com) with GitHub.
2. Click **New + → Web Service** and connect your `safecrew` GitHub repo (or use `render.yaml`).
3. Configure:
   - **Runtime**: Python 3
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
   - **Instance Type**: **Free** (`$0/month`)
   - **Health Check Path**: `/health`
4. Add **Environment Variables** in Render:
   - `APP_ENV` = `production`
   - `DATABASE_URL` = *(your Neon PostgreSQL connection string)*
   - `SESSION_SECRET_KEY` = *(generate locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`) *
   - `DEFAULT_AGENT_MODE` = `mock`
   - `GEMINI_API_KEY` = *(optional — only if you want Live Mode; leave empty to use free Mock Mode)*
   - `BACKEND_CORS_ORIGINS` = `https://<your-app-name>.streamlit.app` *(update after Step 4)*
5. Click **Create Web Service** and wait for deploy to finish.
6. Verify `https://<your-render-service>.onrender.com/health` returns:
   ```json
   {"status":"ok","database":"connected","default_mode":"mock"}
   ```

> **Note on Render Free Tier Sleep:** Free web services spin down after 15 minutes of inactivity and take ~30–60 seconds to wake up on the first request.

---

## Step 4: Deploy Streamlit Frontend on Streamlit Community Cloud (Free)
1. Sign in at [share.streamlit.io](https://share.streamlit.io) with GitHub.
2. Click **New app** and select your `safecrew` repository:
   - **Main file path**: `frontend/app.py`
3. Open **Advanced settings → Secrets** and add ONLY the backend URL:
   ```toml
   BACKEND_URL = "https://<your-render-service>.onrender.com"
   ```
4. Deploy the app, then copy your live Streamlit URL (e.g., `https://safecrew.streamlit.app`) into `BACKEND_CORS_ORIGINS` on Render and save.

---

## Step 5: Run the Phase 1 Test Deployment Smoke Check
From your local machine, run our automated deployment verifier against your live Render backend:

```bash
python scripts/smoke_deploy.py --base-url https://<your-render-service>.onrender.com
```

This tests `/health` (PostgreSQL connected), signup, login, project creation, DB file storage, Mock Builder execution, and verifies that a second user gets `404` when trying to read the first user's project.
