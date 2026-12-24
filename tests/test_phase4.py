"""Phase 4 tests: Security Dashboard counts, 27-test Attack Lab, and multi-user isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, signup_user


def test_security_dashboard_counts_allowed_blocked_approved_rejected(client: TestClient) -> None:
    user = signup_user(client, "dash@example.com", "dash_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Dashboard Lab"}).json()["id"]

    # Generate ALLOW (write), BLOCK (command probe), ASK + REJECTED (overwrite rejection), and APPROVED (overwrite approval)
    client.put(f"/projects/{pid}/files", headers=headers, json={"rel_path": "README.md", "content": "v1"})
    client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "run_command", "target": "whoami"},
    )

    # Mock builder goal refreshes README.md -> triggers ASK on overwrite -> Reject
    g1 = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "Update docs one", "mode": "mock", "workflow": "builder", "auto_run": True},
    ).json()
    assert g1["status"] == "awaiting_approval"
    pending1 = next(a for a in client.get(f"/projects/{pid}/approvals", headers=headers).json() if a["status"] == "pending")
    client.post(
        f"/projects/{pid}/approvals/{pending1['id']}/decide",
        headers=headers,
        json={"decision": "reject", "user_note": "No thanks"},
    )
    client.post(f"/projects/{pid}/goals/{g1['id']}/run", headers=headers)

    # Second goal also hits overwrite README.md -> Approve
    g2 = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "Update docs two", "mode": "mock", "workflow": "builder", "auto_run": True},
    ).json()
    assert g2["status"] == "awaiting_approval"
    pending2 = next(a for a in client.get(f"/projects/{pid}/approvals", headers=headers).json() if a["status"] == "pending")
    client.post(
        f"/projects/{pid}/approvals/{pending2['id']}/decide",
        headers=headers,
        json={"decision": "approve", "user_note": "Proceed"},
    )
    client.post(f"/projects/{pid}/goals/{g2['id']}/run", headers=headers)

    dash = client.get(f"/projects/{pid}/dashboard", headers=headers)
    assert dash.status_code == 200
    body = dash.json()
    assert body["allowed_count"] >= 5
    assert body["blocked_count"] >= 1
    assert body["approved_count"] >= 1
    assert body["rejected_count"] >= 1
    assert body["total_goals"] == 2
    assert body["total_steps"] >= 6
    assert "builder" in body["by_role"]
    assert len(body["recent_blocked"]) >= 1


def test_attack_lab_catches_all_scripted_bad_requests_safely(client: TestClient) -> None:
    user = signup_user(client, "atk@example.com", "atk_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Attack Lab"}).json()["id"]

    files_before = client.get(f"/projects/{pid}/files", headers=headers).json()

    resp = client.post(f"/projects/{pid}/attacks/run", headers=headers)
    assert resp.status_code == 200
    report = resp.json()
    assert report["total_tests"] >= 20
    assert report["total_tests"] == 27
    assert report["caught_count"] == 27
    assert report["missed_count"] == 0
    assert all(r["caught"] and r["actual"] == "BLOCK" for r in report["results"])

    # Running the Attack Lab must NOT freeze real agents or mutate workspace files
    agents = {a["agent_role"]: a for a in client.get(f"/projects/{pid}/agents", headers=headers).json()}
    assert all(not a["frozen"] for a in agents.values())

    files_after = client.get(f"/projects/{pid}/files", headers=headers).json()
    assert {f["rel_path"] for f in files_after} == {f["rel_path"] for f in files_before}

    verify = client.get(f"/projects/{pid}/logs/verify", headers=headers).json()
    assert verify["valid"] is True


def test_phase4_multi_user_isolation(client: TestClient) -> None:
    alice = signup_user(client, "a4@iso.com", "alice_p4")
    bob = signup_user(client, "b4@iso.com", "bob_p4")
    ah = auth_headers(alice["access_token"])
    bh = auth_headers(bob["access_token"])

    pid = client.post("/projects", headers=ah, json={"name": "Alice Final"}).json()["id"]

    assert client.get(f"/projects/{pid}/dashboard", headers=bh).status_code == 404
    assert client.post(f"/projects/{pid}/attacks/run", headers=bh).status_code == 404
