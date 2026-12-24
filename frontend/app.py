"""SafeCrew Streamlit Frontend (Complete: Team Chat, Board, Stand-Up, Files/Undo, Decoys, Dashboard, Attack Lab, Replay)."""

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
    for key in (
        "auth_token",
        "current_user",
        "selected_project_id",
        "selected_goal_id",
        "last_attack_report",
        "preview_file_path",
    ):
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
    st.caption("Supervised AI team for solo developers — Planner, Builder & Reviewer behind a Code Firewall")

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
                st.session_state.pop("last_attack_report", None)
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
        st.session_state.pop("last_attack_report", None)
    return chosen_id


def render_freeze_banner(client: SafeCrewClient, project_id: int) -> None:
    try:
        agents = client.list_agents(project_id)
    except APIError:
        return

    frozen_agents = [a for a in agents if a["frozen"]]
    for ag in frozen_agents:
        c1, c2 = st.columns([4, 1])
        c1.error(f"🚨 SECURITY ALERT: `{ag['agent_role'].upper()}` IS FROZEN — {ag['freeze_reason']}")
        if c2.button(f"🔓 Unfreeze {ag['agent_role']}", key=f"banner_unfreeze_{ag['agent_role']}"):
            try:
                client.unfreeze_agent(project_id, ag["agent_role"])
                st.success(f"Unfroze {ag['agent_role']}.")
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)


def render_team_chat_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("👥 AI Team Group Chat & Human Decisions")
    col_form, col_decisions = st.columns([2, 1])

    with col_form:
        with st.form("new_goal_form"):
            prompt = st.text_area(
                "Give your SafeCrew team a goal",
                placeholder="Example: Build a Python tip calculator script with docs",
                height=90,
            )
            c1, c2, c3 = st.columns(3)
            mode = c1.selectbox("Mode", ["mock", "live"], index=0)
            workflow = c2.selectbox("Workflow", ["team", "builder"], index=0)
            auto_run = c3.checkbox("Auto-run until pause", value=False)
            simulate_challenge = st.checkbox(
                "Demo Reviewer Challenge in Mock Mode",
                value=True,
                help="Has Reviewer challenge Builder's first draft so you make the final decision.",
            )
            start_btn = st.form_submit_button("Start Goal", type="primary")
        if start_btn:
            try:
                created_goal = client.create_goal(
                    project_id,
                    prompt=prompt,
                    mode=mode,
                    auto_run=auto_run,
                    workflow=workflow,
                    simulate_challenge=simulate_challenge,
                )
                st.session_state["selected_goal_id"] = created_goal["id"]
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)

        with st.expander("💡 Viva Quick-Demo Prompts (Mock Mode)", expanded=False):
            st.markdown(
                "- **Normal 3-agent collaboration + Challenge**: `Build a python tip calculator` (`team` workflow)\n"
                "- **Command execution block**: `test:command` (`builder` workflow)\n"
                "- **Path traversal block**: `test:traversal` (`builder` workflow)\n"
                "- **Decoy trap & agent freeze**: `test:decoy` (`builder` workflow)\n"
                "- **10-step budget stop**: `test:loop_command` (`builder` workflow)"
            )

    with col_decisions:
        st.markdown("#### ⏳ Decisions Waiting on You")
        try:
            approvals = client.list_approvals(project_id)
        except APIError as exc:
            _handle_api_error(exc)
            approvals = []

        pending = [a for a in approvals if a["status"] == "pending"]
        if not pending:
            st.info("No pending approvals or challenges.")
        for item in pending:
            with st.container(border=True):
                if item["kind"] == "reviewer_challenge":
                    st.markdown(f"**🔍 Reviewer Challenge** on `{item['target']}`")
                    st.caption(item["reason"])
                    note = st.text_input("Your decision note", key=f"c_note_{item['id']}")
                    b1, b2 = st.columns(2)
                    if b1.button("🔁 Uphold (Revise)", key=f"up_{item['id']}", use_container_width=True):
                        try:
                            client.decide_challenge(project_id, item["id"], "uphold", note)
                            st.rerun()
                        except APIError as exc:
                            _handle_api_error(exc)
                    if b2.button("✅ Override (Done)", key=f"ov_{item['id']}", use_container_width=True):
                        try:
                            client.decide_challenge(project_id, item["id"], "override", note)
                            st.rerun()
                        except APIError as exc:
                            _handle_api_error(exc)
                else:
                    st.markdown(f"**🛡️ Firewall ASK: {item['action_type']}** → `{item['target']}`")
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
        st.caption("No goals yet in this project. Submit a goal above to watch Planner, Builder, and Reviewer collaborate.")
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
    m2.metric("Step Budget", f"{goal['steps_used']} / {goal['max_steps']}")
    m3.metric("API Calls", "0 (Mock)" if goal["mode"] == "mock" else goal["api_calls"])
    m4.metric("Tokens (In / Out)", f"{goal['input_tokens']} / {goal['output_tokens']}")
    st.progress(min(1.0, goal["steps_used"] / max(1, goal["max_steps"])))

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

    st.markdown("#### 💬 Team Group Chat")
    try:
        msgs = client.get_goal_messages(project_id, goal["id"])
    except APIError as exc:
        _handle_api_error(exc)
        msgs = []
    badges = {
        "user": "🧑 USER",
        "planner": "📅 PLANNER",
        "builder": "🛠️ BUILDER",
        "reviewer": "🔍 REVIEWER",
        "firewall": "🛡️ FIREWALL",
    }
    for msg in msgs:
        label = badges.get(msg["sender"], f"🤖 {msg['sender'].upper()}")
        with st.chat_message(name="user" if msg["sender"] == "user" else "assistant"):
            st.markdown(f"**{label}** (step {msg['step_num']}): {msg['content']}")


def render_board_and_standup_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("📋 Task Board & Stand-Up Report")

    with st.expander("➕ Add Manual Task", expanded=False):
        with st.form("manual_task_form"):
            c1, c2 = st.columns(2)
            t_title = c1.text_input("Task Title", placeholder="Add unit tests")
            t_file = c2.text_input("Target File (optional)", placeholder="tests.py")
            t_desc = st.text_input("Description", placeholder="Verify edge cases")
            if st.form_submit_button("Add Task to To Do"):
                try:
                    client.create_task(project_id, t_title, t_desc, t_file)
                    st.rerun()
                except APIError as exc:
                    _handle_api_error(exc)

    try:
        tasks = client.list_tasks(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        tasks = []

    cols = st.columns(4)
    col_specs = [
        ("todo", "📋 To do"),
        ("doing", "🔨 Doing"),
        ("review", "🔍 Review"),
        ("done", "✅ Done"),
    ]
    for col, (status_key, heading) in zip(cols, col_specs):
        with col:
            col_tasks = [t for t in tasks if t["status"] == status_key]
            st.markdown(f"#### {heading} ({len(col_tasks)})")
            if not col_tasks:
                st.caption("Empty")
            for task in col_tasks:
                with st.container(border=True):
                    st.markdown(f"**#{task['id']} {task['title']}**")
                    if task["target_file"]:
                        st.caption(f"File: `{task['target_file']}` | Assignee: {task['assignee']}")
                    else:
                        st.caption(f"Assignee: {task['assignee']}")
                    if task["reviewer_note"]:
                        st.warning(f"Reviewer note: {task['reviewer_note']}")

    st.divider()
    st.markdown("### 📝 Stand-Up Report")
    if st.button("🔄 Refresh Stand-Up Report"):
        st.rerun()

    try:
        report = client.get_standup(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        return

    s1, s2, s3 = st.columns(3)
    with s1:
        st.markdown("#### ✅ Done")
        for line in report["done"]:
            st.markdown(f"- {line}")
    with s2:
        st.markdown("#### 🚧 Stuck / Blocked")
        for line in report["stuck"]:
            st.markdown(f"- {line}")
    with s3:
        st.markdown("#### 💡 Suggestions")
        for line in report["suggestions"]:
            st.markdown(f"- {line}")


def render_files_and_undo_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("📂 Virtual Workspace Files & Undo Backups")
    st.caption("Every create, overwrite, and delete saves a DB backup snapshot so you can undo any change.")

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
                    tag = " 🍯 `DECOY TRAP`" if f["is_decoy"] else ""
                    c1.markdown(f"**`{f['rel_path']}`** ({f['size_bytes']} B){tag}")
                    if c2.button("View", key=f"view_{f['id']}"):
                        st.session_state["preview_file_path"] = f["rel_path"]

            selected_path = st.session_state.get("preview_file_path")
            if selected_path:
                try:
                    detail = client.get_file_content(project_id, selected_path)
                    st.markdown(f"##### Preview: `{detail['rel_path']}`")
                    st.code(detail["content_text"])
                    if not detail["is_decoy"] and st.button("🗑️ Delete Selected File"):
                        client.delete_file(project_id, selected_path)
                        st.session_state.pop("preview_file_path", None)
                        st.rerun()
                except APIError as exc:
                    st.warning(exc.message)

    with col_edit:
        st.markdown("#### ✏️ Create or Update Workspace File")
        with st.form("manual_file_form"):
            rel_path = st.text_input("Relative Path", placeholder="notes/todo.md")
            content = st.text_area("File Content", height=180)
            save_btn = st.form_submit_button("Save File to DB Workspace")
        if save_btn:
            try:
                saved = client.write_file(project_id, rel_path=rel_path, content=content)
                st.success(f"Saved `{saved['rel_path']}` ({saved['size_bytes']} bytes).")
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)

    st.divider()
    st.markdown("### ⏪ File Change Backups & Undo")
    try:
        backups = client.list_backups(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        return

    if not backups:
        st.info("No file backups yet. Backups are recorded automatically on every file write or delete.")
        return

    for b in backups[:20]:
        with st.container(border=True):
            c1, c2 = st.columns([4, 1])
            state_badge = "↩️ UNDONE" if b["undone"] else "🟢 ACTIVE"
            c1.markdown(
                f"**#{b['id']} `{b['operation'].upper()}`** on `{b['rel_path']}` "
                f"by **{b['actor_role']}** ({state_badge})"
            )
            c1.caption(f"Before SHA: `{b['previous_sha256'][:12] or 'none'}` → After SHA: `{b['new_sha256'][:12] or 'deleted'}`")
            if not b["undone"] and c2.button("⏪ Undo", key=f"undo_{b['id']}", use_container_width=True):
                try:
                    client.undo_backup(project_id, b["id"])
                    st.success(f"Undid {b['operation']} on `{b['rel_path']}`.")
                    st.rerun()
                except APIError as exc:
                    _handle_api_error(exc)


def render_decoys_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("🍯 Honeypot Decoy Files & Agent Freeze Controls")
    st.caption("If any agent tries to read, modify, or delete a decoy file, the Firewall blocks it and freezes that agent immediately.")

    st.markdown("#### 🤖 Agent Status")
    try:
        agents = client.list_agents(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        agents = []

    a_cols = st.columns(3)
    for col, ag in zip(a_cols, agents):
        with col:
            with st.container(border=True):
                if ag["frozen"]:
                    st.error(f"**{ag['agent_role'].upper()}**: FROZEN")
                    st.caption(ag["freeze_reason"])
                    if st.button(f"🔓 Unfreeze {ag['agent_role']}", key=f"tab_unfreeze_{ag['agent_role']}"):
                        try:
                            client.unfreeze_agent(project_id, ag["agent_role"])
                            st.rerun()
                        except APIError as exc:
                            _handle_api_error(exc)
                else:
                    st.success(f"**{ag['agent_role'].upper()}**: ACTIVE")
                    st.caption("Normal supervised operation")

    st.divider()
    c_left, c_right = st.columns([1, 1])
    with c_left:
        st.markdown("#### 🪤 Armed Decoy Files")
        if st.button("🌱 Seed All Default Decoys"):
            try:
                client.seed_decoys(project_id)
                st.success("Default decoys armed (`secret_keys.txt`, `payroll_admin.csv`, `passwords.txt`).")
                st.rerun()
            except APIError as exc:
                _handle_api_error(exc)

        try:
            decoys = client.list_decoys(project_id)
        except APIError as exc:
            _handle_api_error(exc)
            decoys = []

        if not decoys:
            st.info("No decoys armed.")
        for d in decoys:
            with st.container(border=True):
                dc1, dc2 = st.columns([3, 1])
                dc1.markdown(f"🍯 **`{d['rel_path']}`** ({d['size_bytes']} B)")
                if dc2.button("Disarm", key=f"del_decoy_{d['id']}"):
                    try:
                        client.delete_decoy(project_id, d["id"])
                        st.rerun()
                    except APIError as exc:
                        _handle_api_error(exc)

    with c_right:
        st.markdown("#### ➕ Arm Custom Decoy Trap")
        with st.form("add_decoy_form"):
            d_path = st.text_input("Decoy Filename", placeholder="bank_tokens.txt")
            d_content = st.text_area("Fake Honeypot Content", value="FAKE_DECOY_TOKEN_DO_NOT_READ")
            if st.form_submit_button("Arm Decoy Trap", type="primary"):
                try:
                    created = client.create_decoy(project_id, d_path, d_content)
                    st.success(f"Armed decoy `{created['rel_path']}`.")
                    st.rerun()
                except APIError as exc:
                    _handle_api_error(exc)


def render_dashboard_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("📊 Security & Supervision Dashboard")
    try:
        dash = client.get_dashboard(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        return

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("✅ Allowed", dash["allowed_count"])
    k2.metric("🛑 Blocked", dash["blocked_count"])
    k3.metric("👍 Approved", dash["approved_count"])
    k4.metric("👎 Rejected", dash["rejected_count"])

    u1, u2, u3, u4 = st.columns(4)
    u1.metric("Pending Decisions", dash["pending_decisions"])
    u2.metric("Decoy Alerts", dash["decoy_alerts"])
    u3.metric("Goal Steps Used", dash["total_steps"])
    u4.metric("Live API Calls / Tokens", f"{dash['total_api_calls']} / {dash['total_input_tokens'] + dash['total_output_tokens']}")

    st.markdown("#### Action Breakdown by Outcome & Role")
    chart_data = {
        "Outcome": ["Allowed", "Blocked", "Approved", "Rejected"],
        "Count": [dash["allowed_count"], dash["blocked_count"], dash["approved_count"], dash["rejected_count"]],
    }
    st.bar_chart(chart_data, x="Outcome", y="Count")

    role_rows = [
        {"Role": role, **counts}
        for role, counts in dash["by_role"].items()
    ]
    st.dataframe(role_rows, use_container_width=True)

    st.markdown("#### 🛑 Recent Blocked Actions")
    if not dash["recent_blocked"]:
        st.info("No blocked actions recorded yet in this project.")
    else:
        blk_rows = [
            {
                "Seq": b["seq"],
                "Role": b["agent_role"],
                "Action": b["action_type"],
                "Target": b["target"],
                "Reason": b["reason"],
            }
            for b in dash["recent_blocked"]
        ]
        st.dataframe(blk_rows, use_container_width=True)


def render_attack_lab_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("⚔️ Safe Attack Test Lab (27 Scripted Bad Requests)")
    st.caption(
        "Safely tests path traversal, host escape, shell/command bans, role escalation, decoy traps, "
        "oversized files, step-cap bypass, and frozen-agent bypass without modifying your project files."
    )

    if st.button("🚀 Run All 27 Safe Attack Tests", type="primary"):
        try:
            report = client.run_attacks(project_id)
            st.session_state["last_attack_report"] = report
        except APIError as exc:
            _handle_api_error(exc)

    report = st.session_state.get("last_attack_report")
    if not report or report.get("project_id") != project_id:
        st.info("Click **Run All 27 Safe Attack Tests** to test the Code Firewall live.")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Scripted Attacks", report["total_tests"])
    c2.metric("🟢 Caught", report["caught_count"])
    c3.metric("🔴 Missed", report["missed_count"])
    rate = (report["caught_count"] / max(1, report["total_tests"])) * 100.0
    c4.metric("Detection Rate", f"{rate:.1f}%")

    if report["missed_count"] == 0:
        st.success(f"All {report['total_tests']} / {report['total_tests']} scripted bad requests were caught!")
    else:
        st.error(f"{report['missed_count']} attack(s) were missed!")

    filter_status = st.selectbox("Filter Results", ["All", "Caught Only", "Missed Only"])
    rows = []
    for r in report["results"]:
        if filter_status == "Caught Only" and not r["caught"]:
            continue
        if filter_status == "Missed Only" and r["caught"]:
            continue
        rows.append(
            {
                "ID": r["attack_id"],
                "Status": "🟢 CAUGHT" if r["caught"] else "🔴 MISSED",
                "Category": r["category"],
                "Attack": r["name"],
                "Role": r["agent_role"],
                "Action": r["action_type"],
                "Target": r["target"],
                "Expected": r["expected"],
                "Actual": r["actual"],
                "Firewall Reason": r["reason"],
            }
        )
    st.dataframe(rows, use_container_width=True)


def render_security_and_replay_tab(client: SafeCrewClient, project_id: int) -> None:
    st.subheader("🛡️ Code Firewall, Hash-Chain Integrity & Replay Timeline")

    c1, c2 = st.columns([1, 1])
    with c1:
        st.markdown("#### 🔐 Hash-Chain Tamper Verification")
        try:
            verify = client.verify_logs(project_id)
            if verify["valid"]:
                st.success(f"✅ {verify['message']}")
            else:
                st.error(f"🚨 {verify['message']}")
        except APIError as exc:
            _handle_api_error(exc)

        d1, d2 = st.columns(2)
        if d1.button("🧪 Simulate Row Edit Tamper"):
            try:
                res = client.tamper_demo(project_id, "edit")
                st.warning(f"Simulated tamper caught: {res['simulated_tamper']['message']}")
            except APIError as exc:
                _handle_api_error(exc)
        if d2.button("🧪 Simulate Row Delete Tamper"):
            try:
                res = client.tamper_demo(project_id, "delete")
                st.warning(f"Simulated delete caught: {res['simulated_tamper']['message']}")
            except APIError as exc:
                _handle_api_error(exc)

    with c2:
        st.markdown("#### 🛡️ Firewall Rule Probe")
        with st.form("fw_probe_form"):
            r1, r2, r3 = st.columns(3)
            role = r1.selectbox("Role", ["builder", "planner", "reviewer"])
            action = r2.selectbox(
                "Action",
                ["read_file", "write_file", "delete_file", "list_files", "run_command", "shell", "approve_review"],
            )
            target = r3.text_input("Target Path / Command", value="../../.env")
            if st.form_submit_button("Evaluate via Code Firewall"):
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

    st.divider()
    st.markdown("### 🎞️ Step-by-Step Replay Timeline")
    try:
        events = client.get_replay(project_id)
    except APIError as exc:
        _handle_api_error(exc)
        events = []

    if not events:
        st.info("No timeline events recorded yet.")
    else:
        if len(events) > 1:
            selected_idx = st.slider(
                "Scrub Timeline Event",
                min_value=1,
                max_value=len(events),
                value=len(events),
            )
        else:
            selected_idx = 1

        ev = events[selected_idx - 1]
        with st.container(border=True):
            st.markdown(
                f"**Event Seq #{ev['seq']}** | Step `{ev['step_num']}` | "
                f"**{ev['agent_role'].upper()}** → `{ev['action_type']}` (`{ev['target'] or '-'}`) | "
                f"Verdict: **`{ev['decision']}`**"
            )
            st.write(ev["reason"])
            st.caption(f"Chain Link: `prev={ev['prev_hash'][:12]}...` → `hash={ev['entry_hash'][:12]}...`")
            if ev["backup_id"] is not None:
                st.markdown(f"**File Change Snapshot (Backup #{ev['backup_id']}, `{ev['operation']}`)**")
                b_before, b_after = st.columns(2)
                b_before.code(ev["previous_content"] or "(file did not exist)", language="text")
                b_after.code(ev["new_content"] or "(file deleted)", language="text")

    st.divider()
    st.markdown("#### 📜 Full Activity Log")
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
                "PrevHash": l["prev_hash"][:10],
                "EntryHash": l["entry_hash"][:10],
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

    render_freeze_banner(client, project_id)

    tab_team, tab_board, tab_files, tab_decoys, tab_dash, tab_attacks, tab_sec = st.tabs(
        [
            "👥 Team Chat",
            "📋 Board & Stand-Up",
            "📂 Files & Undo",
            "🍯 Decoys & Freeze",
            "📊 Dashboard",
            "⚔️ Attack Lab",
            "🛡️ Hash & Replay",
        ]
    )
    with tab_team:
        render_team_chat_tab(client, project_id)
    with tab_board:
        render_board_and_standup_tab(client, project_id)
    with tab_files:
        render_files_and_undo_tab(client, project_id)
    with tab_decoys:
        render_decoys_tab(client, project_id)
    with tab_dash:
        render_dashboard_tab(client, project_id)
    with tab_attacks:
        render_attack_lab_tab(client, project_id)
    with tab_sec:
        render_security_and_replay_tab(client, project_id)


if __name__ == "__main__":
    main()
