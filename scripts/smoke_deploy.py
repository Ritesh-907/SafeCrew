"""Automated deployment smoke check against a local or live SafeCrew FastAPI URL."""

from __future__ import annotations

import argparse
import sys
import uuid

import httpx


def run_smoke_check(base_url: str) -> None:
    url = base_url.rstrip("/")
    suffix = uuid.uuid4().hex[:8]
    alice_email = f"alice_{suffix}@example.com"
    bob_email = f"bob_{suffix}@example.com"

    with httpx.Client(timeout=60.0) as client:
        # 1. Health & DB check
        r = client.get(f"{url}/health")
        assert r.status_code == 200, f"/health failed: {r.status_code} {r.text}"
        health = r.json()
        assert health.get("database") == "connected", f"DB not connected: {health}"
        print(f"[PASS] /health -> {health}")

        # 2. Signup Alice & Bob
        r_a = client.post(
            f"{url}/auth/signup",
            json={"email": alice_email, "username": f"alice_{suffix}", "password": "Password123!"},
        )
        assert r_a.status_code == 201, f"Alice signup failed: {r_a.status_code} {r_a.text}"
        alice_token = r_a.json()["access_token"]

        r_b = client.post(
            f"{url}/auth/signup",
            json={"email": bob_email, "username": f"bob_{suffix}", "password": "Password123!"},
        )
        assert r_b.status_code == 201, f"Bob signup failed: {r_b.status_code} {r_b.text}"
        bob_token = r_b.json()["access_token"]
        print("[PASS] Two users signed up with Argon2 + JWT sessions")

        alice_headers = {"Authorization": f"Bearer {alice_token}"}
        bob_headers = {"Authorization": f"Bearer {bob_token}"}

        # 3. Alice creates project + runs Mock Builder goal
        p = client.post(
            f"{url}/projects",
            headers=alice_headers,
            json={"name": "Smoke Deploy Project", "description": "Phase 1 check"},
        )
        assert p.status_code == 201, f"Create project failed: {p.text}"
        project_id = p.json()["id"]

        g = client.post(
            f"{url}/projects/{project_id}/goals",
            headers=alice_headers,
            json={"prompt": "Write python smoke notes", "mode": "mock", "auto_run": True},
        )
        assert g.status_code == 201, f"Create goal failed: {g.text}"
        assert g.json()["status"] == "completed", f"Unexpected goal status: {g.json()}"
        print(f"[PASS] Alice Mock Builder completed goal #{g.json()['id']}")

        # 4. Cross-user isolation check
        r_iso = client.get(f"{url}/projects/{project_id}", headers=bob_headers)
        assert r_iso.status_code == 404, f"Isolation leak! Expected 404, got {r_iso.status_code}"
        r_iso_files = client.get(f"{url}/projects/{project_id}/files", headers=bob_headers)
        assert r_iso_files.status_code == 404, f"File leak! Expected 404, got {r_iso_files.status_code}"
        print("[PASS] Bob blocked (404) from Alice's project and files")

        # 5. Logout invalidates token
        r_out = client.post(f"{url}/auth/logout", headers=alice_headers)
        assert r_out.status_code == 200
        r_after = client.get(f"{url}/projects", headers=alice_headers)
        assert r_after.status_code == 401, f"Revoked token still accepted: {r_after.status_code}"
        print("[PASS] Logout immediately invalidated session token")


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify a deployed SafeCrew FastAPI instance.")
    parser.add_argument("--base-url", required=True, help="FastAPI base URL (e.g. https://safecrew-api.onrender.com)")
    args = parser.parse_args()
    run_smoke_check(args.base_url)
    print("All deployment smoke checks passed!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
