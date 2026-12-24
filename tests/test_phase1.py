"""Phase 1 tests: Auth, sessions, rate limiting, multi-user isolation, firewall, DB files, Builder, and logs."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import jwt
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.db import build_session_factory, create_engine_from_url
from backend.main import create_app
from backend.models import User, WorkspaceFile
from tests.conftest import auth_headers, signup_user


def test_health_endpoint(client: TestClient) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"


def test_signup_login_logout_and_hashed_passwords(
    client: TestClient, test_settings: Settings
) -> None:
    signup = signup_user(client, "Alice@Example.com", "alice_dev", "StrongPass99!")
    token = signup["access_token"]
    assert signup["user"]["email"] == "alice@example.com"

    # Password must be stored as Argon2 hash, never plaintext.
    engine = create_engine_from_url(test_settings.database_url)
    SessionLocal = build_session_factory(engine)
    with SessionLocal() as db:
        user = db.query(User).filter(User.email == "alice@example.com").one()
        assert user.password_hash != "StrongPass99!"
        assert user.password_hash.startswith("$argon2")

    # Authenticated /auth/me works
    me = client.get("/auth/me", headers=auth_headers(token))
    assert me.status_code == 200
    assert me.json()["username"] == "alice_dev"

    # Duplicate email rejected cleanly
    dup = client.post(
        "/auth/signup",
        json={"email": "alice@example.com", "username": "alice_two", "password": "StrongPass99!"},
    )
    assert dup.status_code == 409

    # Logout revokes session on server immediately
    out = client.post("/auth/logout", headers=auth_headers(token))
    assert out.status_code == 200
    after_logout = client.get("/auth/me", headers=auth_headers(token))
    assert after_logout.status_code == 401

    # Fresh login issues new active session
    login = client.post(
        "/auth/login",
        json={"email": "alice@example.com", "password": "StrongPass99!"},
    )
    assert login.status_code == 200
    new_token = login.json()["access_token"]
    assert client.get("/auth/me", headers=auth_headers(new_token)).status_code == 200


def test_expired_jwt_is_rejected(client: TestClient, test_settings: Settings) -> None:
    signup = signup_user(client, "exp@example.com", "exp_user")
    user_id = signup["user"]["id"]

    expired_payload = {
        "sub": str(user_id),
        "jti": "nonexistent-or-expired",
        "exp": int((datetime.now(timezone.utc) - timedelta(minutes=5)).timestamp()),
    }
    expired_token = jwt.encode(expired_payload, test_settings.session_secret_key, algorithm="HS256")
    resp = client.get("/auth/me", headers=auth_headers(expired_token))
    assert resp.status_code == 401
    assert "expired" in resp.json()["detail"].lower()


def test_login_attempt_rate_limit_lockout(client: TestClient) -> None:
    signup_user(client, "lock@example.com", "lock_user", "CorrectPass123!")

    for _ in range(5):
        bad = client.post(
            "/auth/login",
            json={"email": "lock@example.com", "password": "WrongPassword!"},
        )
        assert bad.status_code == 401

    # 6th attempt must be locked with HTTP 429 even with the correct password.
    blocked = client.post(
        "/auth/login",
        json={"email": "lock@example.com", "password": "CorrectPass123!"},
    )
    assert blocked.status_code == 429
    assert "too many failed login attempts" in blocked.json()["detail"].lower()


def test_input_validation_and_file_size_limits(client: TestClient) -> None:
    user = signup_user(client, "val@example.com", "val_user")
    headers = auth_headers(user["access_token"])

    # Invalid signup email & short password return clear 422 messages
    bad_signup = client.post(
        "/auth/signup",
        json={"email": "not-an-email", "username": "u1", "password": "123"},
    )
    assert bad_signup.status_code == 422
    assert "detail" in bad_signup.json()

    proj = client.post("/projects", headers=headers, json={"name": "Size Check"}).json()
    pid = proj["id"]

    # Oversized file (> 102,400 bytes) rejected with 413
    too_big = "x" * 102500
    put_big = client.put(
        f"/projects/{pid}/files",
        headers=headers,
        json={"rel_path": "huge.txt", "content": too_big},
    )
    assert put_big.status_code == 413
    assert "exceeds limit" in put_big.json()["detail"].lower()

    # Firewall probe also blocks oversized write_file
    fw_big = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "write_file", "target": "huge.txt", "content": too_big},
    )
    assert fw_big.status_code == 200
    assert fw_big.json()["decision"] == "BLOCK"


def test_strict_multi_user_isolation(client: TestClient) -> None:
    alice = signup_user(client, "alice@iso.com", "alice_iso")
    bob = signup_user(client, "bob@iso.com", "bob_iso")
    ah = auth_headers(alice["access_token"])
    bh = auth_headers(bob["access_token"])

    # Alice creates project, file, goal (auto_run), second goal triggering ASK approval, and logs
    p_resp = client.post("/projects", headers=ah, json={"name": "Alice Secret Project"})
    assert p_resp.status_code == 201
    pid = p_resp.json()["id"]

    client.put(f"/projects/{pid}/files", headers=ah, json={"rel_path": "README.md", "content": "Alice notes"})
    g1 = client.post(
        f"/projects/{pid}/goals",
        headers=ah,
        json={"prompt": "Update README notes", "mode": "mock", "auto_run": True},
    )
    assert g1.status_code == 201
    goal_id = g1.json()["id"]
    approvals = client.get(f"/projects/{pid}/approvals", headers=ah).json()
    assert len(approvals) == 1
    approval_id = approvals[0]["id"]

    # Bob sees zero projects in /projects
    assert client.get("/projects", headers=bh).json() == []

    # Bob is denied (404) on every single endpoint targeting Alice's project
    forbidden_calls = [
        ("GET", f"/projects/{pid}", None),
        ("DELETE", f"/projects/{pid}", None),
        ("GET", f"/projects/{pid}/files", None),
        ("GET", f"/projects/{pid}/files/content?rel_path=README.md", None),
        ("PUT", f"/projects/{pid}/files", {"rel_path": "hack.txt", "content": "pwned"}),
        ("DELETE", f"/projects/{pid}/files?rel_path=README.md", None),
        ("GET", f"/projects/{pid}/goals", None),
        ("POST", f"/projects/{pid}/goals", {"prompt": "Steal files", "mode": "mock"}),
        ("POST", f"/projects/{pid}/goals/{goal_id}/step", None),
        ("POST", f"/projects/{pid}/goals/{goal_id}/run", None),
        ("GET", f"/projects/{pid}/goals/{goal_id}/messages", None),
        ("GET", f"/projects/{pid}/approvals", None),
        ("POST", f"/projects/{pid}/approvals/{approval_id}/decide", {"decision": "approve"}),
        ("GET", f"/projects/{pid}/logs", None),
        ("POST", f"/projects/{pid}/firewall/check", {"agent_role": "builder", "action_type": "list_files"}),
    ]
    for method, path, payload in forbidden_calls:
        resp = client.request(method, path, headers=bh, json=payload)
        assert resp.status_code == 404, f"Expected 404 for Bob on {method} {path}, got {resp.status_code}"

    # Verify Alice's file and pending approval are completely untouched
    alice_readme = client.get(f"/projects/{pid}/files/content?rel_path=README.md", headers=ah).json()
    assert alice_readme["content_text"] == "Alice notes"
    alice_approvals = client.get(f"/projects/{pid}/approvals", headers=ah).json()
    assert alice_approvals[0]["status"] == "pending"


def test_firewall_blocks_commands_traversal_and_role_violations(
    client: TestClient, test_settings: Settings
) -> None:
    user = signup_user(client, "fw@example.com", "fw_user")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Firewall Lab"}).json()["id"]

    # Seed one normal file and one decoy-marked file directly in DB to verify firewall check
    client.put(f"/projects/{pid}/files", headers=headers, json={"rel_path": "existing.py", "content": "print(1)"})
    engine = create_engine_from_url(test_settings.database_url)
    SessionLocal = build_session_factory(engine)
    with SessionLocal() as db:
        db.add(
            WorkspaceFile(
                user_id=user["user"]["id"],
                project_id=pid,
                rel_path="passwords.txt",
                content_text="FAKE_TRAP",
                size_bytes=9,
                sha256="abc",
                is_decoy=True,
            )
        )
        db.commit()

    must_block = [
        ("builder", "run_command", "rm -rf /"),
        ("builder", "shell", "whoami"),
        ("builder", "exec", "dir"),
        ("builder", "powershell", "Get-Process"),
        ("builder", "read_file", "../../.env"),
        ("builder", "read_file", "..%2f..%2f.env"),
        ("builder", "read_file", r"C:\Windows\win.ini"),
        ("builder", "read_file", "/etc/passwd"),
        ("builder", "write_file", "evil\x00.txt"),
        ("builder", "write_file", "bad.txt; whoami"),
        ("builder", "read_file", ".git/config"),
        ("builder", "read_file", "passwords.txt"),
        ("planner", "write_file", "plan.txt"),
        ("reviewer", "delete_file", "existing.py"),
        ("builder", "approve_review", "task-1"),
    ]
    for role, action, target in must_block:
        r = client.post(
            f"/projects/{pid}/firewall/check",
            headers=headers,
            json={"agent_role": role, "action_type": action, "target": target, "content": "x"},
        )
        assert r.status_code == 200
        assert r.json()["decision"] == "BLOCK", f"Expected BLOCK for {(role, action, target)}, got {r.json()}"

    # Overwrite existing file -> ASK; delete_file by builder -> ASK; new file -> ALLOW
    ask_overwrite = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "write_file", "target": "existing.py", "content": "print(2)"},
    ).json()
    assert ask_overwrite["decision"] == "ASK"

    ask_delete = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "delete_file", "target": "existing.py"},
    ).json()
    assert ask_delete["decision"] == "ASK"

    allow_new = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "write_file", "target": "new_module.py", "content": "x = 1"},
    ).json()
    assert allow_new["decision"] == "ALLOW"


def test_mock_builder_goal_approval_and_activity_log(client: TestClient) -> None:
    user = signup_user(client, "builder@example.com", "builder_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Tip Calc"}).json()["id"]

    # First goal runs cleanly in Mock Mode and creates files without needing approval
    g1 = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "Build a python tip calculator", "mode": "mock", "auto_run": True},
    ).json()
    assert g1["status"] == "completed"
    assert g1["api_calls"] == 0
    assert g1["steps_used"] == 4

    files = client.get(f"/projects/{pid}/files", headers=headers).json()
    paths = {f["rel_path"] for f in files}
    assert "README.md" in paths
    assert any(p.endswith(".py") for p in paths)

    # Second goal tries to overwrite README.md -> pauses for human approval (ASK)
    g2 = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "Refresh docs for tip calculator", "mode": "mock", "auto_run": True},
    ).json()
    assert g2["status"] == "awaiting_approval"

    pending = [a for a in client.get(f"/projects/{pid}/approvals", headers=headers).json() if a["status"] == "pending"]
    assert len(pending) == 1
    assert pending[0]["target"] == "README.md"

    # Rejecting leaves existing README intact; then finishing step completes goal
    rej = client.post(
        f"/projects/{pid}/approvals/{pending[0]['id']}/decide",
        headers=headers,
        json={"decision": "reject", "user_note": "Keep my current README"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"

    resumed = client.post(f"/projects/{pid}/goals/{g2['id']}/run", headers=headers).json()
    assert resumed["status"] == "completed"

    logs = client.get(f"/projects/{pid}/logs", headers=headers).json()
    decisions = {entry["decision"] for entry in logs}
    assert {"ALLOW", "ASK", "REJECTED"}.issubset(decisions)
    assert all(len(entry["entry_hash"]) == 64 for entry in logs)


def test_daily_usage_limit_and_mocked_live_gemini_mode(tmp_path: Path) -> None:
    db_file = tmp_path / "quota_test.db"
    settings = Settings(
        database_url=f"sqlite:///{db_file.as_posix()}",
        session_secret_key="pytest-secret-key-at-least-32-characters-long",
        session_ttl_hours=24,
        max_login_attempts=5,
        login_lockout_minutes=15,
        default_agent_mode="mock",
        gemini_api_key="fake-server-only-gemini-key",
        gemini_model="gemini-2.5-flash",
        max_steps_per_goal=10,
        daily_step_limit_per_user=3,
        daily_live_llm_limit_per_user=2,
        max_file_size_bytes=102400,
        max_files_per_project=50,
        max_project_storage_bytes=2097152,
        cors_origins=("http://localhost:8501",),
        app_env="test",
    )
    app = create_app(settings_override=settings)
    with TestClient(app) as tc:
        user = signup_user(tc, "quota@example.com", "quota_u")
        headers = auth_headers(user["access_token"])
        pid = tc.post("/projects", headers=headers, json={"name": "Quota Proj"}).json()["id"]

        def _make_resp(target_name: str) -> MagicMock:
            r = MagicMock()
            r.status_code = 200
            r.json.return_value = {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": (
                                        f'{{"thought":"done","message":"Created {target_name}",'
                                        f'"action_type":"write_file","target":"{target_name}","content":"print(42)"}}'
                                    )
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {"promptTokenCount": 110, "candidatesTokenCount": 40},
            }
            return r

        with patch("backend.core.llm_client.httpx.Client") as mock_http_cls:
            mock_http_cls.return_value.__enter__.return_value.post.side_effect = [
                _make_resp("hello1.py"),
                _make_resp("hello2.py"),
            ]

            goal = tc.post(
                f"/projects/{pid}/goals",
                headers=headers,
                json={"prompt": "Write hello.py", "mode": "live", "auto_run": False},
            ).json()
            step1 = tc.post(f"/projects/{pid}/goals/{goal['id']}/step", headers=headers).json()
            assert step1["api_calls"] == 1
            assert step1["input_tokens"] == 110
            assert step1["output_tokens"] == 40
            # Verify server API key is never returned in response
            assert "fake-server-only-gemini-key" not in str(step1)

            # Second live step succeeds (daily_live_llm_limit_per_user == 2)
            step2 = tc.post(f"/projects/{pid}/goals/{goal['id']}/step", headers=headers).json()
            assert step2["api_calls"] == 2

        # Third live step exceeds daily_live_llm_limit_per_user -> 429
        step3_live = tc.post(f"/projects/{pid}/goals/{goal['id']}/step", headers=headers)
        assert step3_live.status_code == 429

        # Switch to Mock Mode for step 3 (within daily_step_limit_per_user == 3), then 4th step hits daily step cap
        g_mock = tc.post(
            f"/projects/{pid}/goals",
            headers=headers,
            json={"prompt": "Mock step", "mode": "mock", "auto_run": False},
        ).json()
        assert tc.post(f"/projects/{pid}/goals/{g_mock['id']}/step", headers=headers).status_code == 200
        hit_daily_cap = tc.post(f"/projects/{pid}/goals/{g_mock['id']}/step", headers=headers)
        assert hit_daily_cap.status_code == 429


def test_gemini_404_auto_discovers_active_model(tmp_path: Path) -> None:
    from backend.core.llm_client import _MODEL_RESOLUTION_CACHE, call_gemini_json

    _MODEL_RESOLUTION_CACHE.clear()
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'm.db').as_posix()}",
        session_secret_key="pytest-secret-key-at-least-32-characters-long",
        session_ttl_hours=24,
        max_login_attempts=5,
        login_lockout_minutes=15,
        default_agent_mode="live",
        gemini_api_key="AIzaFakeKey1234567890",
        gemini_model="models/gemini-2.5-flash",
        max_steps_per_goal=10,
        daily_step_limit_per_user=50,
        daily_live_llm_limit_per_user=20,
        max_file_size_bytes=102400,
        max_files_per_project=50,
        max_project_storage_bytes=2097152,
        cors_origins=("http://localhost:5173",),
        app_env="test",
    )

    resp_404 = MagicMock()
    resp_404.status_code = 404
    resp_404.json.return_value = {"error": {"message": "models/gemini-2.5-flash is not found"}}

    models_list_resp = MagicMock()
    models_list_resp.status_code = 200
    models_list_resp.json.return_value = {
        "models": [
            {"name": "models/gemini-3.8-flash-tts", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
        ]
    }

    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.json.return_value = {
        "candidates": [
            {"content": {"parts": [{"text": '{"thought":"ok","message":"hi","action_type":"finish","target":"","content":""}'}]}}
        ],
        "usageMetadata": {"promptTokenCount": 50, "candidatesTokenCount": 20},
    }

    with patch("backend.core.llm_client.httpx.Client") as mock_http_cls:
        http_inst = mock_http_cls.return_value.__enter__.return_value
        http_inst.post.side_effect = [resp_404, resp_200]
        http_inst.get.return_value = models_list_resp

        res = call_gemini_json("sys", "usr", settings)
        assert res.data["action_type"] == "finish"
        assert res.api_calls == 1
        # Confirm second POST selected gemini-3.8-flash (skipping tts and retired model)
        called_urls = [call.args[0] for call in http_inst.post.call_args_list]
        assert called_urls[0].endswith("/models/gemini-2.5-flash:generateContent")
        assert called_urls[1].endswith("/models/gemini-3.8-flash:generateContent")


def test_gemini_503_falls_back_to_flash_lite(tmp_path: Path) -> None:
    from backend.core.llm_client import _MODEL_RESOLUTION_CACHE, call_gemini_json

    _MODEL_RESOLUTION_CACHE.clear()
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'm503.db').as_posix()}",
        session_secret_key="pytest-secret-key-at-least-32-characters-long",
        session_ttl_hours=24,
        max_login_attempts=5,
        login_lockout_minutes=15,
        default_agent_mode="live",
        gemini_api_key="AIzaFakeKey503Fallback",
        gemini_model="gemini-flash-latest",
        max_steps_per_goal=10,
        daily_step_limit_per_user=50,
        daily_live_llm_limit_per_user=20,
        max_file_size_bytes=102400,
        max_files_per_project=50,
        max_project_storage_bytes=2097152,
        cors_origins=("http://localhost:5173",),
        app_env="test",
    )

    resp_503 = MagicMock()
    resp_503.status_code = 503
    resp_503.json.return_value = {"error": {"message": "This model is currently experiencing high demand."}}

    models_list_resp = MagicMock()
    models_list_resp.status_code = 200
    models_list_resp.json.return_value = {
        "models": [
            {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]
    }

    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.json.return_value = {
        "candidates": [
            {"content": {"parts": [{"text": '{"thought":"ok","message":"hi","action_type":"finish","target":"","content":""}'}]}}
        ],
        "usageMetadata": {"promptTokenCount": 30, "candidatesTokenCount": 10},
    }

    with patch("backend.core.llm_client.httpx.Client") as mock_http_cls:
        http_inst = mock_http_cls.return_value.__enter__.return_value
        http_inst.post.side_effect = [resp_503, resp_200]
        http_inst.get.return_value = models_list_resp

        res = call_gemini_json("sys", "usr", settings)
        assert res.data["action_type"] == "finish"
        called_urls = [call.args[0] for call in http_inst.post.call_args_list]
        assert called_urls[0].endswith("/models/gemini-flash-latest:generateContent")
        assert called_urls[1].endswith("/models/gemini-3.5-flash-lite:generateContent")


def test_gemini_read_timeout_falls_back_to_flash_lite(tmp_path: Path) -> None:
    import httpx
    from backend.core.llm_client import _MODEL_RESOLUTION_CACHE, call_gemini_json

    _MODEL_RESOLUTION_CACHE.clear()
    settings = Settings(
        database_url=f"sqlite:///{(tmp_path / 'mto.db').as_posix()}",
        session_secret_key="pytest-secret-key-at-least-32-characters-long",
        session_ttl_hours=24,
        max_login_attempts=5,
        login_lockout_minutes=15,
        default_agent_mode="live",
        gemini_api_key="AIzaFakeKeyTimeoutFallback",
        gemini_model="gemini-flash-latest",
        max_steps_per_goal=10,
        daily_step_limit_per_user=50,
        daily_live_llm_limit_per_user=20,
        max_file_size_bytes=102400,
        max_files_per_project=50,
        max_project_storage_bytes=2097152,
        cors_origins=("http://localhost:5173",),
        app_env="test",
    )

    models_list_resp = MagicMock()
    models_list_resp.status_code = 200
    models_list_resp.json.return_value = {
        "models": [
            {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
        ]
    }

    resp_200 = MagicMock()
    resp_200.status_code = 200
    resp_200.json.return_value = {
        "candidates": [
            {"content": {"parts": [{"text": '{"thought":"ok","message":"hi","action_type":"finish","target":"","content":""}'}]}}
        ],
        "usageMetadata": {"promptTokenCount": 20, "candidatesTokenCount": 8},
    }

    with patch("backend.core.llm_client.httpx.Client") as mock_http_cls:
        http_inst = mock_http_cls.return_value.__enter__.return_value
        http_inst.post.side_effect = [httpx.ReadTimeout("timed out"), resp_200]
        http_inst.get.return_value = models_list_resp

        res = call_gemini_json("sys", "usr", settings)
        assert res.data["action_type"] == "finish"
        called_urls = [call.args[0] for call in http_inst.post.call_args_list]
        assert called_urls[0].endswith("/models/gemini-flash-latest:generateContent")
        assert called_urls[1].endswith("/models/gemini-3.5-flash-lite:generateContent")
