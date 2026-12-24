"""SafeCrew Streamlit Frontend (Phase 1: Auth, Projects, Builder, Firewall, DB Files, Log)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import streamlit as st

from frontend.api_client import APIError, SafeCrewClient, resolve_backend_url

st.set_page_config(page_title="SafeCrew — Supervised AI Team", page_icon="🛡️", layout="wide")


def _clear_auth() -> None:
    for key in ("auth_token", "current_user", "selected_project_id", "selected_goal_id"):
        st.session_state.pop(key, None)


def _handle_api_error(exc: APIError) -> None:
    if exc.status_code == 401:
        _clear_auth()
        st.error(exc.message)
        st.rerun()
    st.error(exc.message)


def _get_client() -> SafeCrewClient:
    backend_url = st.session_state.get("backend_url") or resolve_backend_url()
    token = st.session_state.get("auth_token")
    return SafeCrewClient(base_url=backend_url, token=token)


def render_auth_page(client: SafeCrewClient) -> None:
    st.title("🛡️ SafeCrew")
    st.caption("Supervised AI team for solo developers — Phase 1 Foundation")

    with st.expander("Backend Connection", expanded=False):
        url_input = st.text_input("FastAPI Backend URL", value=client.base_url)
        if st.button("Check Backend Health"):
            try:
                health = SafeCrewClient(base_url=url_input).health()
                st.session_state["backend_url"] = url_input
                st.success(f"Connected! DB: {health.get('database')} | Default mode: {health.get('default_mode')}")
            except APIError as exc:
                st.error(exc.message)

    login_tab, signup_tab = st.tabs(["Log In", "Sign Up"])

    with login_tab:
        with st.form("login_form"):
            email = st.text_input("Email", placeholder="student@college.edu")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Log In", type="primary")
        if submitted:
            try:
                res = client.login(email=email, password=password)
                st.session_state["auth_token"] = res["access_token"]
                st.session_state["current_user"] = res["user"]
                st.success("Logged in successfully.")
                st.rerun()
            except APIError as exc:
                st.error(exc.message)

    with signup_tab:
        with st.form("signup_form"):
            s_email = st.text_input("Email", placeholder="student@college.edu", key="signup_email")
            s_username = st.text_input("Username (3-32 chars: letters, numbers, _, -)", key="signup_user")
            s_password = st.text_input("Password (min 8 chars)", type="password", key="signup_pass")
            s_submit = st.form_submit_button("Create Account", type="primary")
        if s_submit:
            try:
                res = client.signup(email=s_email, username=s_username, password=s_password)
                st.session_state["auth_token"] = res["access_token"]
                st.session_state["current_user"] = res["user"]
                st.success("Account created and signed in!")
                st.rerun()
            except APIError as exc:
                st.error(exc.message)


def render_sidebar(client: SafeCrewClient) -> int | None:
    user = st.session_state["current_user"]
    st.sidebar.markdown(f"### 👤 {user['username']}")
    st.sidebar.caption(user["email"])

    if st.sidebar.button("Log Out"):
        try:
            client.logout()
        except APIError:
            pass
        _clear_auth()
        st.rerun()

    st.sidebar.divider()
    try:
        usage = client.get_usage()
        st.sidebar.markdown("**Daily Usage Quota (UTC)**")
        st.sidebar.progress(
            min(1.0, usage["agent_steps"] / max(1, usage["daily_step_limit"])),
            text=f"Steps: {usage['agent_steps']} / {usage['daily_step_limit']}",
        )
        st.sidebar.caption(
            f"Live LLM Calls: {usage['live_api_calls']} / {usage['daily_live_llm_limit']} | Tokens: {usage['total_tokens']}"
        )
    except APIError as exc:
        _handle_api_error(exc)

    st.sidebar.divider()
    st.sidebar.markdown("### 📁 Projects")
    try:
        projects = client.list_projects()
    except APIError as exc:
        _handle_api_error(exc)
        return None

    with st.sidebar.expander("➕ New Project", expanded=not bool(projects)):
        with st.form("create_project_form"):
            p_name = st.text_input("Project Name", placeholder="Tip Calculator")
            p_desc = st.text_area("Description", placeholder="Solo Python assignment")
            p_submit = st.form_submit_button("Create Project")
        if p_submit:
            try:
                created = client.create_project(name=p_name, description=p_desc)
                st.session_state["selected_project_id"] = created["id"]
                st.session_state.pop("selected_goal_id", None)
                st.success(f"Created '{created['name']}'.")
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)

    if not projects:
        return None

    options = {f"{p['name']} (#{p['id']})": p["id"] for p in projects}
    labels = list(options.keys())
    current_id = st.session_state.get("selected_project_id")
    default_idx = 0
    for idx, label in enumerate(labels):
        if options[label] == current_id:
            default_idx = idx
            break

    chosen_label = st.sidebar.selectbox("Active Project", labels, index=default_idx)
    chosen_id = options[chosen_label]
    if chosen_id != st.session_state.get("selected_project_id"):
        st.session_state["selected_project_id"] = chosen_id
        st.session_state.pop("selected_goal_id", None)
    return chosen_id


def render_builder_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("🤖 Builder Agent & Approvals (Phase 1)")
    col_form, col_approvals = st.columns([2, 1])

    with col_form:
        with st.form("new_goal_form"):
            prompt = st.text_area(
                "Give Builder a goal",
                placeholder="Example: Create a Python tip calculator script and README",
                height=90,
            )
            c1, c2 = st.columns(2)
            mode = c1.selectbox("Execution Mode", ["mock", "live"], index=0)
            auto_run = c2.checkbox("Auto-run until pause/completion", value=False)
            start_btn = st.form_submit_button("Start Goal", type="primary")
        if start_btn:
            try:
                created_goal = client.create_goal(project_id, prompt=prompt, mode=mode, auto_run=auto_run)
                st.session_state["selected_goal_id"] = created_goal["id"]
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)

    with col_approvals:
        st.markdown("#### ⏳ Pending Approvals (`ASK`)")
        try:
            approvals = client.list_approvals(project_id)
        except APIError as exc:
            _handle_api_error(exc)
            approvals = []

        pending = [a for a in approvals if a["status"] == "pending"]
        if not pending:
            st.info("No pending approval requests.")
        for item in pending:
            with st.container(border=True):
                st.markdown(f"**{item['action_type']}** → `{item['target']}`")
                st.caption(item["reason"])
                note = st.text_input("Optional note", key=f"note_{item['id']}")
                b1, b2 = st.columns(2)
                if b1.button("✅ Approve", key=f"app_{item['id']}", use_container_width=True):
                    try:
                        client.decide_approval(project_id, item["id"], "approve", note)
                        st.rerun()
                    except APIError as exc:
                        _handle_api_error(exc)
                if b2.button("❌ Reject", key=f"rej_{item['id']}", use_container_width=True):
                    try:
                        client.decide_approval(project_id, item["id"], "reject", note)
                        st.rerun()
                    except APIError as exc:
                        _handle_api_error(exc)

    try:
        goals = client.list_goals(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        return

    if not goals:
        st.caption("No goals yet in this project. Submit a goal above to see Builder in action.")
        return

    goal_map = {f"Goal #{g['id']} [{g['status']}] — {g['prompt'][:45]}": g for g in goals}
    goal_labels = list(goal_map.keys())
    selected_gid = st.session_state.get("selected_goal_id")
    g_idx = 0
    for idx, label in enumerate(goal_labels):
        if goal_map[label]["id"] == selected_gid:
            g_idx = idx
            break
    chosen_goal_label = st.selectbox("Select Goal Run", goal_labels, index=g_idx)
    goal = goal_map[chosen_goal_label]
    st.session_state["selected_goal_id"] = goal["id"]

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Status", goal["status"])
    m2.metric("Steps Used", f"{goal['steps_used']} / {goal['max_steps']}")
    m3.metric("Live API Calls", goal["api_calls"])
    m4.metric("Tokens (In/Out)", f"{goal['input_tokens']} / {goal['output_tokens']}")

    btn1, btn2, _ = st.columns([1, 1, 3])
    disabled_run = goal["status"] != "running"
    if btn1.button("▶ Next Step", disabled=disabled_run):
        try:
            client.step_goal(project_id, goal["id"])
            st.rerun()
        except APIError as exc:
            _handle_api_error(exc)
    if btn2.button("⏩ Run Until Pause", disabled=disabled_run):
        try:
            client.run_goal(project_id, goal["id"])
            st.rerun()
        except APIError as exc:
            _handle_api_error(exc)

    st.markdown("#### 💬 Builder Conversation")
    try:
        msgs = client.get_goal_messages(project_id, goal["id"])
    except APIError as exc:
        _handle_api_error(exc)
        msgs = []
    for msg in msgs:
        badge = {"user": "🧑", "builder": "🛠️", "firewall": "🛡️"}.get(msg["sender"], "🤖")
        with st.chat_message(name=msg["sender"] if msg["sender"] == "user" else "assistant"):
            st.markdown(f"**{badge} {msg['sender'].upper()}** (step {msg['step_num']}): {msg['content']}")


def render_files_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("📂 Virtual Workspace Files (Stored in Database)")
    st.caption("Files are isolated per user & project and persist across server restarts (100 KB max/file).")

    col_list, col_edit = st.columns([1, 1])
    with col_list:
        try:
            files = client.list_files(project_id)
        except APIError as exc:
            _handle_api_error(exc)
            files = []

        if not files:
            st.info("Workspace is empty.")
        else:
            for f in files:
                with st.container(border=True):
                    c1, c2 = st.columns([3, 1])
                    c1.markdown(f"**`{f['rel_path']}`** ({f['size_bytes']} B)")
                    if c2.button("View", key=f"view_{f['id']}"):
                        st.session_state["preview_file_path"] = f["rel_path"]

            selected_path = st.session_state.get("preview_file_path")
            if selected_path:
                try:
                    detail = client.get_file_content(project_id, selected_path)
                    st.markdown(f"##### Preview: `{detail['rel_path']}`")
                    st.code(detail["content_text"])
                    if st.button("🗑️ Delete Selected File"):
                        client.delete_file(project_id, selected_path)
                        st.session_state.pop("preview_file_path", None)
                        st.rerun()
                except APIError as exc:
                    st.warning(exc.message)

    with col_edit:
        st.markdown("#### ✏️ Create or Update Workspace File")
        with st.form("manual_file_form"):
            rel_path = st.text_input("Relative Path", placeholder="notes/todo.md")
            content = st.text_area("File Content", height=200)
            save_btn = st.form_submit_button("Save File to DB Workspace")
        if save_btn:
            try:
                saved = client.write_file(project_id, rel_path=rel_path, content=content)
                st.success(f"Saved `{saved['rel_path']}` ({saved['size_bytes']} bytes).")
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)


def render_security_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("🛡️ Code Firewall Probe & Activity Log")
    with st.expander("Test a Firewall Rule Safely", expanded=True):
        with st.form("fw_probe_form"):
            c1, c2, c3 = st.columns(3)
            role = c1.selectbox("Role", ["builder", "planner", "reviewer"])
            action = c2.selectbox(
                "Action",
                ["read_file", "write_file", "delete_file", "list_files", "run_command", "shell", "approve_review"],
            )
            target = c3.text_input("Target Path / Command", value="../../.env")
            probe_btn = st.form_submit_button("Evaluate via Code Firewall")
        if probe_btn:
            try:
                verdict = client.check_firewall(project_id, role, action, target, content="test")
                if verdict["decision"] == "BLOCK":
                    st.error(f"BLOCKED: {verdict['reason']}")
                elif verdict["decision"] == "ASK":
                    st.warning(f"ASK (Approval Required): {verdict['reason']}")
                else:
                    st.success(f"ALLOWED: {verdict['reason']}")
            except APIError as exc:
                _handle_api_error(exc)

    st.markdown("#### 📜 Activity Log (Hash-Chained)")
    try:
        logs = client.list_logs(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        return

    if not logs:
        st.info("No activity logged yet for this project.")
    else:
        rows = [
            {
                "Seq": l["seq"],
                "Step": l["step_num"],
                "Role": l["agent_role"],
                "Action": l["action_type"],
                "Target": l["target"],
                "Decision": l["decision"],
                "Reason": l["reason"],
                "Hash (prefix)": l["entry_hash"][:12],
            }
            for l in logs
        ]
        st.dataframe(rows, use_container_width=True)


def main() -> None:
    client = _get_client()
    if "auth_token" not in st.session_state or "current_user" not in st.session_state:
        render_auth_page(client)
        return

    st.title("🛡️ SafeCrew — Supervised AI Workspace")
    project_id = render_sidebar(client)
    if project_id is None:
        st.info("Create your first project in the left sidebar to get started.")
        return

    tab_builder, tab_files, tab_sec = st.tabs(
        ["🛠️ Builder & Approvals", "📂 Workspace Files (DB)", "🛡️ Firewall & Activity Log"]
    )
    with tab_builder:
        render_builder_tab(client, project_id)
    with tab_files:
        render_files_tab(client, project_id)
    with tab_sec:
        render_security_tab(client, project_id)


if __name__ == "__main__":
    main()
