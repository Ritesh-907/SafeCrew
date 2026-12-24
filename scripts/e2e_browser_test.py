"""End-to-end Playwright browser test verifying React + Vite + FastAPI integration."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"


def wait_for_http(url: str, timeout_s: float = 30.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError(f"Server did not become ready at {url} within {timeout_s}s")


def main() -> int:
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "e2e.db"
        backend_env = os.environ.copy()
        backend_env["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
        backend_env["SESSION_SECRET_KEY"] = "e2e-playwright-secret-key-at-least-32-chars"
        backend_env["BACKEND_CORS_ORIGINS"] = "http://127.0.0.1:5179,http://localhost:5179"

        frontend_env = os.environ.copy()
        frontend_env["VITE_PROXY_TARGET"] = "http://127.0.0.1:8771"

        backend_log = (Path(tmpdir) / "backend.log").open("w", encoding="utf-8")
        frontend_log = (Path(tmpdir) / "frontend.log").open("w", encoding="utf-8")

        backend_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8771"],
            cwd=str(ROOT),
            env=backend_env,
            stdout=backend_log,
            stderr=subprocess.STDOUT,
        )
        vite_cmd = "npx.cmd" if os.name == "nt" else "npx"
        frontend_proc = subprocess.Popen(
            [vite_cmd, "vite", "--host", "127.0.0.1", "--port", "5179"],
            cwd=str(FRONTEND_DIR),
            env=frontend_env,
            stdout=frontend_log,
            stderr=subprocess.STDOUT,
        )

        try:
            wait_for_http("http://127.0.0.1:8771/health")
            wait_for_http("http://127.0.0.1:5179")
            print("[PASS] Backend (8771) and Vite React UI (5179) started")

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)

                # --- Context 1: Alice ---
                ctx_a = browser.new_context(viewport={"width": 1366, "height": 860})
                page_a = ctx_a.new_page()
                page_a.goto("http://127.0.0.1:5179")

                # 1. Signup Alice -> Logout -> Failed login -> Valid login
                page_a.get_by_role("button", name="Sign Up").click()
                page_a.locator("#auth-email").fill("alice@e2e.com")
                page_a.locator("#auth-username").fill("alice_e2e")
                page_a.locator("#auth-password").fill("Password123!")
                page_a.get_by_role("button", name="Create Account").click()
                page_a.get_by_text("alice_e2e").wait_for(timeout=10000)

                page_a.get_by_role("button", name="Log out").click()
                page_a.get_by_role("button", name="Log In").first.wait_for(timeout=5000)

                page_a.locator("#auth-email").fill("alice@e2e.com")
                page_a.locator("#auth-password").fill("WrongPass!")
                page_a.locator("form button[type='submit']").click()
                page_a.get_by_text("Invalid email or password.").wait_for(timeout=5000)

                page_a.locator("#auth-password").fill("Password123!")
                page_a.locator("form button[type='submit']").click()
                page_a.get_by_text("alice_e2e").wait_for(timeout=10000)
                print("[PASS] Auth lifecycle (signup, logout, wrong password error, login)")

                # 2. Theme toggle + create project
                page_a.get_by_role("button", name="Toggle dark/light theme").click()
                assert "dark" not in (page_a.locator("html").get_attribute("class") or "")
                page_a.get_by_role("button", name="Toggle dark/light theme").click()
                assert "dark" in (page_a.locator("html").get_attribute("class") or "")

                page_a.get_by_role("button", name="New").click()
                page_a.get_by_placeholder("Project name...").fill("Alice E2E Workspace")
                page_a.get_by_role("button", name="Create").click()
                page_a.get_by_text("/ Alice E2E Workspace").wait_for(timeout=10000)
                print("[PASS] Project creation and dark/light theme toggle")

                # 3. Group Chat: Shift+Enter newline + Enter submit -> Planner/Builder/Reviewer messages
                composer = page_a.locator("textarea").last
                composer.click()
                composer.type("Build a python tip calculator")
                composer.press("Shift+Enter")
                composer.type("with clean docs")
                assert "\n" in composer.input_value(), "Shift+Enter should add a newline"
                composer.press("Enter")

                page_a.get_by_text("Goal #1").first.wait_for(timeout=15000)
                page_a.get_by_text("completed").first.wait_for(timeout=15000)
                page_a.get_by_text("Planner", exact=True).last.wait_for(timeout=5000)
                page_a.get_by_text("Builder", exact=True).last.wait_for(timeout=5000)
                page_a.get_by_text("Reviewer", exact=True).last.wait_for(timeout=5000)
                print("[PASS] Group chat Enter/Shift+Enter + Planner/Builder/Reviewer flow")

                # 4. Red Blocked card + Inline Approve/Reject card with diff preview on README overwrite
                page_a.get_by_role("button", name="+ New Goal").click()
                page_a.locator("select[aria-label='Agent Workflow']").select_option("builder")
                composer = page_a.locator("textarea").last
                composer.click()
                composer.fill("test:command")
                composer.press("Enter")
                page_a.get_by_text("Goal #2").first.wait_for(timeout=15000)
                page_a.get_by_test_id("blocked-card").first.wait_for(timeout=15000)
                print("[PASS] Blocked action rendered as red Firewall Blocked card")

                # 5. Goal #2 paused on README.md overwrite -> verify diff preview & click Approve
                approve_btn = page_a.get_by_role("button", name="Approve").first
                approve_btn.wait_for(timeout=15000)
                page_a.get_by_text("What will change in").first.wait_for(timeout=5000)
                approve_btn.click()
                page_a.get_by_text("APPROVED").first.wait_for(timeout=15000)
                print("[PASS] Inline Approve card showed file diff and executed upon approval")

                # 6. Right Panel Tabs: Tasks, Files & Undo, Timeline, Security (27 Attacks)
                page_a.get_by_role("button", name="Tasks").click()
                page_a.get_by_text("Stand-Up Report").wait_for(timeout=5000)

                page_a.get_by_role("button", name="Files").click()
                page_a.get_by_text("README.md").first.wait_for(timeout=5000)
                undo_btn = page_a.get_by_role("button", name="Undo").first
                undo_btn.wait_for(timeout=5000)
                undo_btn.click()
                page_a.get_by_text("Undid overwrite on README.md").wait_for(timeout=10000)
                print("[PASS] Undo reverted file change in Files tab")

                page_a.get_by_role("button", name="Timeline").click()
                page_a.get_by_text("Hash-Chain Integrity").wait_for(timeout=5000)
                page_a.get_by_text("Verified").first.wait_for(timeout=5000)

                page_a.get_by_role("button", name="Security").click()
                page_a.get_by_role("button", name="Run 27 Safe Attack Tests").click()
                page_a.get_by_text("Caught: 27/27").wait_for(timeout=10000)
                print("[PASS] Timeline hash verification & Security 27/27 Attack Lab")

                # Collapsible right panel & mobile viewport check
                page_a.get_by_role("button", name="Collapse right panel").click()
                page_a.get_by_role("button", name="Inspector").wait_for(timeout=5000)
                page_a.set_viewport_size({"width": 375, "height": 812})
                page_a.get_by_role("button", name="Open projects sidebar").wait_for(timeout=5000)
                print("[PASS] Collapsible right panel & mobile responsive layout")

                # --- Context 2: Bob (Strict User Separation) ---
                ctx_b = browser.new_context(viewport={"width": 1280, "height": 800})
                page_b = ctx_b.new_page()
                page_b.goto("http://127.0.0.1:5179")
                page_b.get_by_role("button", name="Sign Up").click()
                page_b.locator("#auth-email").fill("bob@e2e.com")
                page_b.locator("#auth-username").fill("bob_e2e")
                page_b.locator("#auth-password").fill("Password123!")
                page_b.get_by_role("button", name="Create Account").click()
                page_b.get_by_text("bob_e2e").wait_for(timeout=10000)

                # Bob must NOT see Alice's project anywhere in UI
                assert page_b.get_by_text("Alice E2E Workspace").count() == 0
                assert page_b.get_by_text("No projects yet").count() >= 1

                # Direct API probe from Bob's browser session targeting Alice's project #1 must return 404
                iso_status = page_b.evaluate(
                    """async () => {
                        const tok = sessionStorage.getItem('safecrew_token');
                        const r = await fetch('/api/projects/1/files', {
                            headers: { Authorization: 'Bearer ' + tok }
                        });
                        return r.status;
                    }"""
                )
                assert iso_status == 404, f"Expected 404 for Bob on Alice project, got {iso_status}"
                print("[PASS] Strict user separation (Bob cannot see or access Alice's workspace)")

                browser.close()
        finally:
            for proc in (backend_proc, frontend_proc):
                if os.name == "nt":
                    subprocess.run(
                        ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
                else:
                    proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
            backend_log.close()
            frontend_log.close()

    print("All React + FastAPI Playwright E2E checks passed!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
