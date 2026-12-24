# SafeCrew — Step-by-Step Free-Tier Deployment Guide

Deploy **SafeCrew** on permanent free tiers (**\$0/month**):
1. **Neon** — Hosted PostgreSQL (free tier, does NOT expire after 30 days)
2. **Render** — FastAPI Backend Web Service (free tier)
3. **Vercel** *(recommended)* or **Render Static Site** — React + Vite + Tailwind Frontend (free tier)

> **Security Checklist:**
> - Store `DATABASE_URL`, `SESSION_SECRET_KEY`, and optional `GEMINI_API_KEY` **only** in Render's server Environment Variables.
> - Never commit `.env`, `frontend/.env`, or real credentials inside `.env.example`.
> - The React frontend only holds the public `VITE_API_URL` pointing to your FastAPI URL—zero database URLs or LLM keys.

---

## Step 1: Verify Git Hygiene & Push to GitHub
1. Confirm `.env`, `frontend/.env`, `frontend/node_modules/`, `frontend/dist/`, and `*.db` do not appear in `git status`.
2. Commit and push to GitHub:
   ```bash
   git add .
   git commit -m "SafeCrew React + FastAPI release"
   git push -u origin main
   ```

---

## Step 2: Create Hosted PostgreSQL on Neon (\$0)
1. Sign in at [neon.tech](https://neon.tech) (no credit card required).
2. Create a project named `safecrew` and copy the PostgreSQL connection string (`postgresql://...sslmode=require`).
3. When FastAPI starts, SQLAlchemy automatically creates all required tables (`users`, `user_sessions`, `login_attempts`, `daily_usage`, `projects`, `workspace_files`, `goals`, `goal_configs`, `tasks`, `messages`, `approvals`, `activity_log`, `agent_state`, `file_backups`).

---

## Step 3: Deploy FastAPI Backend on Render (\$0)
1. Sign in at [render.com](https://render.com) with GitHub and create a **Web Service** (`render.yaml` is included).
2. Configure:
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
   - **Instance Type**: **Free**
   - **Health Check Path**: `/health`
3. Set **Environment Variables** on Render:
   - `APP_ENV` = `production`
   - `DATABASE_URL` = *(your Neon PostgreSQL connection string)*
   - `SESSION_SECRET_KEY` = *(output of `python -c "import secrets; print(secrets.token_urlsafe(48))"`) *
   - `DEFAULT_AGENT_MODE` = `mock`
   - `GEMINI_API_KEY` = *(optional — leave blank for free Mock Mode)*
   - `BACKEND_CORS_ORIGINS` = `https://<your-vercel-app>.vercel.app` *(update with your exact frontend URL after Step 4)*
4. Confirm `https://<your-render-service>.onrender.com/health` returns `{"status":"ok","database":"connected",...}`.

> **Cold-Start Note:** Render free web services sleep after 15 minutes of inactivity and take ~30–60 seconds to wake up on the first request.

---

## Step 4: Deploy React + Vite Frontend on Vercel (\$0)
1. Sign in at [vercel.com](https://vercel.com) with GitHub and click **Add New → Project**.
2. Import your `safecrew` repository and set:
   - **Root Directory**: `frontend`
   - **Framework Preset**: `Vite`
   - **Build Command**: `npm run build`
   - **Output Directory**: `dist`
3. Add **Environment Variable** in Vercel (public frontend variable only):
   - `VITE_API_URL` = `https://<your-render-service>.onrender.com`
4. Click **Deploy**. Copy your live `https://<your-app>.vercel.app` URL into **`BACKEND_CORS_ORIGINS`** on Render and save (if supporting multiple origins, separate with commas: `https://<your-app>.vercel.app,http://localhost:5173`).

> **Alternative (Render Static Site, \$0):** On Render choose **New + → Static Site**, Root Directory `frontend`, Build Command `npm install && npm run build`, Publish Directory `dist`, and set `VITE_API_URL=https://<your-render-service>.onrender.com`.

---

## Step 5: Verify Deployed Backend via Smoke Script
```bash
python scripts/smoke_deploy.py --base-url https://<your-render-service>.onrender.com
```
