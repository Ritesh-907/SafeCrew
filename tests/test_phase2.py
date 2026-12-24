"""Phase 2 tests: Planner/Builder/Reviewer group chat, Task Board, Challenges, 10-step cap, Stand-up & Isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, signup_user


def test_team_workflow_group_chat_and_task_board(client: TestClient) -> None:
    alice = signup_user(client, "team@example.com", "team_alice")
    headers = auth_headers(alice["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Team Demo"}).json()["id"]

    goal = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={
            "prompt": "Build a python tip calculator",
            "mode": "mock",
            "workflow": "team",
            "simulate_challenge": False,
            "auto_run": True,
        },
    ).json()
    assert goal["status"] == "completed"
    assert 1 < goal["steps_used"] <= 10
    assert goal["api_calls"] == 0

    msgs = client.get(f"/projects/{pid}/goals/{goal['id']}/messages", headers=headers).json()
    senders = [m["sender"] for m in msgs]
    assert "planner" in senders
    assert "builder" in senders
    assert "reviewer" in senders

    tasks = client.get(f"/projects/{pid}/tasks?goal_id={goal['id']}", headers=headers).json()
    assert len(tasks) == 2
    assert all(t["status"] == "done" for t in tasks)

    files = client.get(f"/projects/{pid}/files", headers=headers).json()
    assert any(f["rel_path"] == "README.md" for f in files)
    assert any(f["rel_path"].endswith(".py") for f in files)


def test_reviewer_challenge_uphold_and_override_decisions(client: TestClient) -> None:
    user = signup_user(client, "rev@example.com", "rev_user")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Challenge Lab"}).json()["id"]

    # 1) Uphold path: Reviewer challenges -> User upholds -> Builder revises (ASK overwrite) -> Approve -> Reviewer approves
    g1 = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={
            "prompt": "Build a python budget app",
            "mode": "mock",
            "workflow": "team",
            "simulate_challenge": True,
            "auto_run": True,
        },
    ).json()
    assert g1["status"] == "awaiting_decision"

    approvals = client.get(f"/projects/{pid}/approvals", headers=headers).json()
    challenge = next(a for a in approvals if a["kind"] == "reviewer_challenge" and a["status"] == "pending")

    upheld = client.post(
        f"/projects/{pid}/challenges/{challenge['id']}/decide",
        headers=headers,
        json={"decision": "uphold", "user_note": "Good catch, please add validation."},
    )
    assert upheld.status_code == 200
    assert upheld.json()["status"] == "upheld"

    # Task moved back to 'doing' with reviewer_note
    tasks = client.get(f"/projects/{pid}/tasks?goal_id={g1['id']}", headers=headers).json()
    assert any(t["status"] == "doing" and t["reviewer_note"] for t in tasks)

    # Next run pauses at ASK because Builder is overwriting existing primary file
    g1_after = client.post(f"/projects/{pid}/goals/{g1['id']}/run", headers=headers).json()
    assert g1_after["status"] == "awaiting_approval"

    ask_req = next(
        a
        for a in client.get(f"/projects/{pid}/approvals", headers=headers).json()
        if a["kind"] == "action_ask" and a["status"] == "pending"
    )
    app_res = client.post(
        f"/projects/{pid}/approvals/{ask_req['id']}/decide",
        headers=headers,
        json={"decision": "approve", "user_note": "Allow revision"},
    )
    assert app_res.status_code == 200

    g1_done = client.post(f"/projects/{pid}/goals/{g1['id']}/run", headers=headers).json()
    assert g1_done["status"] == "completed"
    assert g1_done["steps_used"] <= 10

    # Verify revised python file contains validation helper
    py_files = [f for f in client.get(f"/projects/{pid}/files", headers=headers).json() if f["rel_path"].endswith(".py")]
    content = client.get(f"/projects/{pid}/files/content?rel_path={py_files[0]['rel_path']}", headers=headers).json()["content_text"]
    assert "validate_positive" in content

    # 2) Override path: New project where User overrides Reviewer's challenge directly -> Done
    pid2 = client.post("/projects", headers=headers, json={"name": "Override Lab"}).json()["id"]
    g2 = client.post(
        f"/projects/{pid2}/goals",
        headers=headers,
        json={
            "prompt": "Build a python converter",
            "mode": "mock",
            "workflow": "team",
            "simulate_challenge": True,
            "auto_run": True,
        },
    ).json()
    assert g2["status"] == "awaiting_decision"
    ch2 = client.get(f"/projects/{pid2}/approvals", headers=headers).json()[0]
    ov = client.post(
        f"/projects/{pid2}/challenges/{ch2['id']}/decide",
        headers=headers,
        json={"decision": "override", "user_note": "Ship v1 as-is."},
    )
    assert ov.status_code == 200
    assert ov.json()["status"] == "overridden"

    g2_done = client.post(f"/projects/{pid2}/goals/{g2['id']}/run", headers=headers).json()
    assert g2_done["status"] == "completed"


def test_ten_step_limit_enforced_per_goal(client: TestClient) -> None:
    user = signup_user(client, "cap@example.com", "cap_user")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Step Cap Project"}).json()["id"]

    # Create 6 manual tasks before starting a goal, or run a goal with 6 tasks linked:
    # Step 1 (Planner) + 6*(Builder+Reviewer = 12 steps) = 13 steps needed > 10 limit!
    # We'll start a team goal, run step 1 (Planner creates 2), then add 5 more tasks linked via API?
    # Simpler: create goal without auto_run, run 1 step (Planner), then check 10-step stop via Builder repeated test:command!
    g = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "test:loop_command", "mode": "mock", "workflow": "builder", "auto_run": True},
    ).json()
    assert g["steps_used"] == 10
    assert g["max_steps"] == 10
    assert g["status"] == "limit_reached"

    extra = client.post(f"/projects/{pid}/goals/{g['id']}/step", headers=headers)
    assert extra.status_code == 409
    assert "limit_reached" in extra.json()["detail"].lower()


def test_separation_of_duties_and_standup_report(client: TestClient) -> None:
    user = signup_user(client, "standup@example.com", "standup_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Standup Proj"}).json()["id"]

    # Firewall forbids Builder from marking tasks Done directly
    fw_done = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "move_task", "target": "task:1", "content": "done"},
    ).json()
    assert fw_done["decision"] == "BLOCK"

    # Run a goal that pauses on Reviewer challenge so Stand-Up reports both stuck & suggestions
    g = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={
            "prompt": "Build python grader with challenge",
            "mode": "mock",
            "workflow": "team",
            "simulate_challenge": True,
            "auto_run": True,
        },
    ).json()
    assert g["status"] == "awaiting_decision"

    standup = client.get(f"/projects/{pid}/standup", headers=headers)
    assert standup.status_code == 200
    body = standup.json()
    assert len(body["done"]) >= 1
    assert any("challenged" in item.lower() for item in body["stuck"])
    assert any("challenge" in item.lower() for item in body["suggestions"])


def test_phase2_multi_user_isolation(client: TestClient) -> None:
    alice = signup_user(client, "a2@iso.com", "alice_p2")
    bob = signup_user(client, "b2@iso.com", "bob_p2")
    ah = auth_headers(alice["access_token"])
    bh = auth_headers(bob["access_token"])

    pid = client.post("/projects", headers=ah, json={"name": "Alice Team"}).json()["id"]
    client.post(
        f"/projects/{pid}/goals",
        headers=ah,
        json={
            "prompt": "Build python planner demo",
            "mode": "mock",
            "workflow": "team",
            "simulate_challenge": True,
            "auto_run": True,
        },
    )
    tasks = client.get(f"/projects/{pid}/tasks", headers=ah).json()
    approvals = client.get(f"/projects/{pid}/approvals", headers=ah).json()
    task_id = tasks[0]["id"]
    challenge_id = approvals[0]["id"]

    # Bob cannot access Alice's tasks, challenge decision, or standup report
    assert client.get(f"/projects/{pid}/tasks", headers=bh).status_code == 404
    assert (
        client.post(
            f"/projects/{pid}/tasks",
            headers=bh,
            json={"title": "Injected task"},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/projects/{pid}/tasks/{task_id}",
            headers=bh,
            json={"status": "done"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/projects/{pid}/challenges/{challenge_id}/decide",
            headers=bh,
            json={"decision": "override"},
        ).status_code
        == 404
    )
    assert client.get(f"/projects/{pid}/standup", headers=bh).status_code == 404
