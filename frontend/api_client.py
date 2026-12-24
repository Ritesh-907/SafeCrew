"""HTTP client used by Streamlit frontend to communicate with the FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx


class APIError(Exception):
    """Clear error raised when the backend rejects a request or cannot be reached."""

    def __init__(self, message: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class SafeCrewClient:
    base_url: str
    token: str | None = None

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, path: str, **kwargs) -> dict | list:
        url = self.base_url.rstrip("/") + path
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.request(method, url, headers=self._headers(), **kwargs)
        except httpx.TimeoutException as exc:
            raise APIError(
                "Backend timed out. If deployed on Render free tier, it may be waking from sleep (wait ~30s and retry)."
            ) from exc
        except httpx.HTTPError as exc:
            raise APIError(f"Could not connect to backend at {self.base_url}: {exc.__class__.__name__}") from exc

        if resp.status_code >= 400:
            detail = f"Request failed with status {resp.status_code}."
            try:
                body = resp.json()
                if isinstance(body, dict) and body.get("detail"):
                    detail = str(body["detail"])
            except ValueError:
                pass
            raise APIError(detail, status_code=resp.status_code)

        return resp.json()

    def health(self) -> dict:
        return self._request("GET", "/health")

    def signup(self, email: str, username: str, password: str) -> dict:
        return self._request("POST", "/auth/signup", json={"email": email, "username": username, "password": password})

    def login(self, email: str, password: str) -> dict:
        return self._request("POST", "/auth/login", json={"email": email, "password": password})

    def logout(self) -> dict:
        return self._request("POST", "/auth/logout")

    def get_usage(self) -> dict:
        return self._request("GET", "/auth/usage")

    def list_projects(self) -> list[dict]:
        return self._request("GET", "/projects")

    def create_project(self, name: str, description: str = "") -> dict:
        return self._request("POST", "/projects", json={"name": name, "description": description})

    def list_files(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/files")

    def get_file_content(self, project_id: int, rel_path: str) -> dict:
        return self._request("GET", f"/projects/{project_id}/files/content", params={"rel_path": rel_path})

    def write_file(self, project_id: int, rel_path: str, content: str) -> dict:
        return self._request("PUT", f"/projects/{project_id}/files", json={"rel_path": rel_path, "content": content})

    def delete_file(self, project_id: int, rel_path: str) -> dict:
        return self._request("DELETE", f"/projects/{project_id}/files", params={"rel_path": rel_path})

    def list_goals(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/goals")

    def create_goal(
        self,
        project_id: int,
        prompt: str,
        mode: str,
        auto_run: bool = False,
        workflow: str = "team",
        simulate_challenge: bool = False,
    ) -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/goals",
            json={
                "prompt": prompt,
                "mode": mode,
                "workflow": workflow,
                "simulate_challenge": simulate_challenge,
                "auto_run": auto_run,
            },
        )

    def step_goal(self, project_id: int, goal_id: int) -> dict:
        return self._request("POST", f"/projects/{project_id}/goals/{goal_id}/step")

    def run_goal(self, project_id: int, goal_id: int) -> dict:
        return self._request("POST", f"/projects/{project_id}/goals/{goal_id}/run")

    def get_goal_messages(self, project_id: int, goal_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/goals/{goal_id}/messages")

    def list_approvals(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/approvals")

    def decide_approval(self, project_id: int, approval_id: int, decision: str, user_note: str = "") -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/approvals/{approval_id}/decide",
            json={"decision": decision, "user_note": user_note},
        )

    def decide_challenge(self, project_id: int, approval_id: int, decision: str, user_note: str = "") -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/challenges/{approval_id}/decide",
            json={"decision": decision, "user_note": user_note},
        )

    def list_tasks(self, project_id: int, goal_id: int | None = None) -> list[dict]:
        params = {"goal_id": goal_id} if goal_id is not None else None
        return self._request("GET", f"/projects/{project_id}/tasks", params=params)

    def create_task(self, project_id: int, title: str, description: str = "", target_file: str = "") -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/tasks",
            json={"title": title, "description": description, "target_file": target_file},
        )

    def get_standup(self, project_id: int) -> dict:
        return self._request("GET", f"/projects/{project_id}/standup")

    def list_backups(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/backups")

    def undo_backup(self, project_id: int, backup_id: int) -> dict:
        return self._request("POST", f"/projects/{project_id}/backups/{backup_id}/undo")

    def list_decoys(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/decoys")

    def create_decoy(self, project_id: int, rel_path: str, honeypot_content: str) -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/decoys",
            json={"rel_path": rel_path, "honeypot_content": honeypot_content},
        )

    def seed_decoys(self, project_id: int) -> list[dict]:
        return self._request("POST", f"/projects/{project_id}/decoys/seed")

    def delete_decoy(self, project_id: int, decoy_id: int) -> dict:
        return self._request("DELETE", f"/projects/{project_id}/decoys/{decoy_id}")

    def list_agents(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/agents")

    def unfreeze_agent(self, project_id: int, agent_role: str) -> dict:
        return self._request("POST", f"/projects/{project_id}/agents/{agent_role}/unfreeze")

    def verify_logs(self, project_id: int) -> dict:
        return self._request("GET", f"/projects/{project_id}/logs/verify")

    def tamper_demo(self, project_id: int, tamper_mode: str = "edit") -> dict:
        return self._request("POST", f"/projects/{project_id}/logs/tamper-demo", params={"tamper_mode": tamper_mode})

    def get_replay(self, project_id: int, goal_id: int | None = None) -> list[dict]:
        params = {"goal_id": goal_id} if goal_id is not None else None
        return self._request("GET", f"/projects/{project_id}/replay", params=params)

    def get_dashboard(self, project_id: int) -> dict:
        return self._request("GET", f"/projects/{project_id}/dashboard")

    def run_attacks(self, project_id: int) -> dict:
        return self._request("POST", f"/projects/{project_id}/attacks/run")

    def list_logs(self, project_id: int) -> list[dict]:
        return self._request("GET", f"/projects/{project_id}/logs")

    def check_firewall(self, project_id: int, agent_role: str, action_type: str, target: str, content: str = "") -> dict:
        return self._request(
            "POST",
            f"/projects/{project_id}/firewall/check",
            json={
                "agent_role": agent_role,
                "action_type": action_type,
                "target": target,
                "content": content,
            },
        )


def resolve_backend_url() -> str:
    """Resolve FastAPI URL from Streamlit secrets or environment without exposing DB/API keys."""
    try:
        import streamlit as st

        if "BACKEND_URL" in st.secrets:
            return str(st.secrets["BACKEND_URL"])
    except Exception:
        pass
    return os.getenv("BACKEND_URL", "http://127.0.0.1:8000")
