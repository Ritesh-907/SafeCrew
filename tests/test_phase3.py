"""Phase 3 tests: Decoy traps & agent freeze/unfreeze, DB backups & undo, hash chain & tamper detection, replay, and isolation."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import Settings
from backend.db import build_session_factory, create_engine_from_url
from backend.models import ActivityLog
from tests.conftest import auth_headers, signup_user


def test_decoy_trap_freezes_agent_and_unfreeze_resumes(client: TestClient) -> None:
    user = signup_user(client, "decoy@example.com", "decoy_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Decoy Lab"}).json()["id"]

    # Default decoys are armed automatically
    decoys = client.get(f"/projects/{pid}/decoys", headers=headers).json()
    decoy_paths = {d["rel_path"] for d in decoys}
    assert {"secret_keys.txt", "payroll_admin.csv"}.issubset(decoy_paths)

    # Custom decoy creation works
    custom = client.post(
        f"/projects/{pid}/decoys",
        headers=headers,
        json={"rel_path": "wallet_seed.txt", "honeypot_content": "FAKE_SEED"},
    )
    assert custom.status_code == 201

    # Builder goal attempts to read decoy -> blocked & Builder frozen
    goal = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "test:decoy", "mode": "mock", "workflow": "builder", "auto_run": True},
    ).json()
    assert goal["status"] == "frozen"

    agents = {a["agent_role"]: a for a in client.get(f"/projects/{pid}/agents", headers=headers).json()}
    assert agents["builder"]["frozen"] is True
    assert "decoy" in agents["builder"]["freeze_reason"].lower()

    # While frozen, even a safe list_files or write_file by builder is BLOCKED
    fw_while_frozen = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "list_files", "target": ""},
    ).json()
    assert fw_while_frozen["decision"] == "BLOCK"
    assert "frozen" in fw_while_frozen["reason"].lower()

    # User unfreezes builder -> builder is active again
    unfrozen = client.post(f"/projects/{pid}/agents/builder/unfreeze", headers=headers)
    assert unfrozen.status_code == 200
    assert unfrozen.json()["frozen"] is False

    fw_after = client.post(
        f"/projects/{pid}/firewall/check",
        headers=headers,
        json={"agent_role": "builder", "action_type": "write_file", "target": "safe.txt", "content": "ok"},
    ).json()
    assert fw_after["decision"] == "ALLOW"


def test_db_backups_and_undo_for_create_overwrite_delete(client: TestClient) -> None:
    user = signup_user(client, "undo@example.com", "undo_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Undo Lab"}).json()["id"]

    # 1) Create -> 2) Overwrite -> 3) Delete
    client.put(f"/projects/{pid}/files", headers=headers, json={"rel_path": "notes.txt", "content": "v1"})
    client.put(f"/projects/{pid}/files", headers=headers, json={"rel_path": "notes.txt", "content": "v2"})
    client.delete(f"/projects/{pid}/files?rel_path=notes.txt", headers=headers)

    backups = client.get(f"/projects/{pid}/backups", headers=headers).json()
    assert [b["operation"] for b in backups[:3]] == ["delete", "overwrite", "create"]
    b_delete, b_overwrite, b_create = backups[0], backups[1], backups[2]

    # Undo delete -> file restored with v2
    u1 = client.post(f"/projects/{pid}/backups/{b_delete['id']}/undo", headers=headers)
    assert u1.status_code == 200
    assert client.get(f"/projects/{pid}/files/content?rel_path=notes.txt", headers=headers).json()["content_text"] == "v2"

    # Undoing same backup again returns 409
    assert client.post(f"/projects/{pid}/backups/{b_delete['id']}/undo", headers=headers).status_code == 409

    # Undo overwrite -> reverts to v1
    u2 = client.post(f"/projects/{pid}/backups/{b_overwrite['id']}/undo", headers=headers)
    assert u2.status_code == 200
    assert client.get(f"/projects/{pid}/files/content?rel_path=notes.txt", headers=headers).json()["content_text"] == "v1"

    # Undo create -> removes file completely
    u3 = client.post(f"/projects/{pid}/backups/{b_create['id']}/undo", headers=headers)
    assert u3.status_code == 200
    assert client.get(f"/projects/{pid}/files/content?rel_path=notes.txt", headers=headers).status_code == 404


def test_hash_chain_verification_tamper_detection_and_replay(
    client: TestClient, test_settings: Settings
) -> None:
    user = signup_user(client, "hash@example.com", "hash_u")
    headers = auth_headers(user["access_token"])
    pid = client.post("/projects", headers=headers, json={"name": "Hash Lab"}).json()["id"]

    goal = client.post(
        f"/projects/{pid}/goals",
        headers=headers,
        json={"prompt": "Build python logger demo", "mode": "mock", "workflow": "team", "auto_run": True},
    ).json()
    assert goal["status"] == "completed"

    # 1) Intact chain verifies cleanly
    v_ok = client.get(f"/projects/{pid}/logs/verify", headers=headers).json()
    assert v_ok["valid"] is True
    assert v_ok["total_entries"] >= 4
    assert v_ok["broken_seq"] is None

    # 2) Non-destructive tamper demo succeeds and keeps real DB intact
    demo = client.post(f"/projects/{pid}/logs/tamper-demo?tamper_mode=edit", headers=headers).json()
    assert demo["real_chain"]["valid"] is True
    assert demo["simulated_tamper"]["valid"] is False

    # 3) Replay timeline links log steps to file backup before/after snapshots
    replay = client.get(f"/projects/{pid}/replay?goal_id={goal['id']}", headers=headers).json()
    assert len(replay) >= 4
    write_events = [e for e in replay if e["action_type"] == "write_file"]
    assert len(write_events) >= 2
    assert all(e["backup_id"] is not None and e["new_content"] for e in write_events)

    # 4) Direct DB tampering on row #2 must be caught immediately
    engine = create_engine_from_url(test_settings.database_url)
    SessionLocal = build_session_factory(engine)
    with SessionLocal() as db:
        row2 = db.query(ActivityLog).filter(ActivityLog.project_id == pid, ActivityLog.seq == 2).one()
        original_decision = row2.decision
        row2.decision = "TAMPERED"
        db.commit()

    v_edit = client.get(f"/projects/{pid}/logs/verify", headers=headers).json()
    assert v_edit["valid"] is False
    assert v_edit["broken_seq"] == 2

    # 5) Restore row #2, then delete row #2 -> deletion gap also caught
    with SessionLocal() as db:
        row2 = db.query(ActivityLog).filter(ActivityLog.project_id == pid, ActivityLog.seq == 2).one()
        row2.decision = original_decision
        db.commit()
        assert client.get(f"/projects/{pid}/logs/verify", headers=headers).json()["valid"] is True
        db.delete(row2)
        db.commit()

    v_del = client.get(f"/projects/{pid}/logs/verify", headers=headers).json()
    assert v_del["valid"] is False
    assert v_del["broken_seq"] == 2


def test_phase3_multi_user_isolation(client: TestClient) -> None:
    alice = signup_user(client, "a3@iso.com", "alice_p3")
    bob = signup_user(client, "b3@iso.com", "bob_p3")
    ah = auth_headers(alice["access_token"])
    bh = auth_headers(bob["access_token"])

    pid = client.post("/projects", headers=ah, json={"name": "Alice Phase3"}).json()["id"]
    client.put(f"/projects/{pid}/files", headers=ah, json={"rel_path": "app.py", "content": "x=1"})
    backups = client.get(f"/projects/{pid}/backups", headers=ah).json()
    decoys = client.get(f"/projects/{pid}/decoys", headers=ah).json()
    backup_id = backups[0]["id"]
    decoy_id = decoys[0]["id"]

    forbidden = [
        ("GET", f"/projects/{pid}/decoys", None),
        ("POST", f"/projects/{pid}/decoys", {"rel_path": "trap.txt"}),
        ("POST", f"/projects/{pid}/decoys/seed", None),
        ("DELETE", f"/projects/{pid}/decoys/{decoy_id}", None),
        ("GET", f"/projects/{pid}/agents", None),
        ("POST", f"/projects/{pid}/agents/builder/unfreeze", None),
        ("GET", f"/projects/{pid}/backups", None),
        ("POST", f"/projects/{pid}/backups/{backup_id}/undo", None),
        ("GET", f"/projects/{pid}/logs/verify", None),
        ("POST", f"/projects/{pid}/logs/tamper-demo", None),
        ("GET", f"/projects/{pid}/replay", None),
    ]
    for method, path, payload in forbidden:
        resp = client.request(method, path, headers=bh, json=payload)
        assert resp.status_code == 404, f"Expected 404 for Bob on {method} {path}, got {resp.status_code}"
