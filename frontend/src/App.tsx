import { useCallback, useEffect, useMemo, useState } from "react";
import { Menu, Moon, PanelRightClose, PanelRightOpen, ShieldAlert, Sun, Unlock } from "lucide-react";
import { api, ApiError } from "./api/client";
import { AuthScreen } from "./components/AuthScreen";
import { ChatPane } from "./components/ChatPane";
import { InspectorTab, RightPanel } from "./components/RightPanel";
import { Sidebar } from "./components/Sidebar";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ThemeProvider, useTheme } from "./context/ThemeContext";
import type {
  ActivityLogEntry,
  AgentState,
  ApprovalRequest,
  ChatMessage,
  DailyUsage,
  DashboardStats,
  FileBackup,
  Goal,
  HashVerifyResult,
  Project,
  ReplayEvent,
  StandupReport,
  TaskItem,
  WorkspaceFile,
} from "./types/api";

function WorkspaceShell() {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();

  const [projects, setProjects] = useState<Project[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(true);
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null);
  const [usage, setUsage] = useState<DailyUsage | null>(null);

  const [goals, setGoals] = useState<Goal[]>([]);
  const [selectedGoalId, setSelectedGoalId] = useState<number | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  const [approvals, setApprovals] = useState<ApprovalRequest[]>([]);
  const [logs, setLogs] = useState<ActivityLogEntry[]>([]);
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [standup, setStandup] = useState<StandupReport | null>(null);
  const [files, setFiles] = useState<WorkspaceFile[]>([]);
  const [backups, setBackups] = useState<FileBackup[]>([]);
  const [replayEvents, setReplayEvents] = useState<ReplayEvent[]>([]);
  const [hashVerify, setHashVerify] = useState<HashVerifyResult | null>(null);
  const [dashboard, setDashboard] = useState<DashboardStats | null>(null);
  const [agents, setAgents] = useState<AgentState[]>([]);
  const [decoys, setDecoys] = useState<WorkspaceFile[]>([]);

  const [loadingPanel, setLoadingPanel] = useState(false);
  const [isBusy, setIsBusy] = useState(false);
  const [globalError, setGlobalError] = useState<string | null>(null);

  const [rightOpen, setRightOpen] = useState(true);
  const [activeTab, setActiveTab] = useState<InspectorTab>("tasks");
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [mobileRightOpen, setMobileRightOpen] = useState(false);

  const refreshUsageAndProjects = useCallback(async () => {
    const [u, pList] = await Promise.all([api.usage(), api.listProjects()]);
    setUsage(u);
    setProjects(pList);
    setSelectedProjectId((prev) => {
      if (prev !== null && pList.some((p) => p.id === prev)) return prev;
      return pList[0]?.id ?? null;
    });
  }, []);

  useEffect(() => {
    setLoadingProjects(true);
    refreshUsageAndProjects()
      .catch((err) => setGlobalError(err instanceof ApiError ? err.message : "Failed to load workspace."))
      .finally(() => setLoadingProjects(false));
  }, [refreshUsageAndProjects]);

  const refreshProjectData = useCallback(async (pid: number) => {
    setLoadingPanel(true);
    try {
      const [
        goalList,
        approvalList,
        logList,
        taskList,
        standupData,
        fileList,
        backupList,
        replayList,
        verifyData,
        dashData,
        agentList,
        decoyList,
        usageData,
      ] = await Promise.all([
        api.listGoals(pid),
        api.listApprovals(pid),
        api.listLogs(pid),
        api.listTasks(pid),
        api.getStandup(pid),
        api.listFiles(pid),
        api.listBackups(pid),
        api.getReplay(pid),
        api.verifyLogs(pid),
        api.getDashboard(pid),
        api.listAgents(pid),
        api.listDecoys(pid),
        api.usage(),
      ]);

      setGoals(goalList);
      setApprovals(approvalList);
      setLogs(logList);
      setTasks(taskList);
      setStandup(standupData);
      setFiles(fileList);
      setBackups(backupList);
      setReplayEvents(replayList);
      setHashVerify(verifyData);
      setDashboard(dashData);
      setAgents(agentList);
      setDecoys(decoyList);
      setUsage(usageData);

      setSelectedGoalId((prev) => {
        if (prev !== null && goalList.some((g) => g.id === prev)) return prev;
        return goalList[0]?.id ?? null;
      });
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Failed to load project state.");
    } finally {
      setLoadingPanel(false);
    }
  }, []);

  useEffect(() => {
    if (selectedProjectId === null) {
      setGoals([]);
      setSelectedGoalId(null);
      setMessages([]);
      return;
    }
    void refreshProjectData(selectedProjectId);
  }, [selectedProjectId, refreshProjectData]);

  const refreshMessages = useCallback(async (pid: number, gid: number) => {
    setLoadingMessages(true);
    try {
      const msgs = await api.listMessages(pid, gid);
      setMessages(msgs);
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Failed to load messages.");
    } finally {
      setLoadingMessages(false);
    }
  }, []);

  useEffect(() => {
    if (selectedProjectId === null || selectedGoalId === null) {
      setMessages([]);
      return;
    }
    void refreshMessages(selectedProjectId, selectedGoalId);
  }, [selectedProjectId, selectedGoalId, refreshMessages]);

  const activeProject = useMemo(
    () => projects.find((p) => p.id === selectedProjectId) || null,
    [projects, selectedProjectId]
  );
  const activeGoal = useMemo(
    () => goals.find((g) => g.id === selectedGoalId) || null,
    [goals, selectedGoalId]
  );

  const handleCreateProject = async (name: string, description: string) => {
    const created = await api.createProject(name, description);
    await refreshUsageAndProjects();
    setSelectedProjectId(created.id);
    setSelectedGoalId(null);
  };

  const handleDeleteProject = async (id: number) => {
    setGlobalError(null);
    try {
      await api.deleteProject(id);
      if (selectedProjectId === id) {
        setSelectedProjectId(null);
        setSelectedGoalId(null);
      }
      await refreshUsageAndProjects();
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Failed to delete project.");
    }
  };

  const stepGoalLoop = async (pid: number, initialGoal: Goal) => {
    let current = initialGoal;
    while (current.status === "running" && current.steps_used < current.max_steps) {
      current = await api.stepGoal(pid, current.id);
      await Promise.all([refreshProjectData(pid), refreshMessages(pid, current.id)]);
    }
  };

  const handleStartGoal = async (opts: {
    prompt: string;
    mode: "mock" | "live";
    workflow: "team" | "builder";
    simulate_challenge: boolean;
    auto_run: boolean;
  }) => {
    if (selectedProjectId === null) return;
    setGlobalError(null);
    setIsBusy(true);
    try {
      // In Live mode, step one API call per HTTP request so slow LLM turns stream incrementally and avoid proxy timeouts.
      if (opts.mode === "live" && opts.auto_run) {
        const created = await api.createGoal(selectedProjectId, { ...opts, auto_run: false });
        setSelectedGoalId(created.id);
        await Promise.all([refreshProjectData(selectedProjectId), refreshMessages(selectedProjectId, created.id)]);
        try {
          await stepGoalLoop(selectedProjectId, created);
        } catch (err) {
          setGlobalError(err instanceof ApiError ? err.message : "Live step paused due to an API error.");
        }
      } else {
        const created = await api.createGoal(selectedProjectId, opts);
        setSelectedGoalId(created.id);
        await Promise.all([refreshProjectData(selectedProjectId), refreshMessages(selectedProjectId, created.id)]);
      }
    } finally {
      setIsBusy(false);
    }
  };

  const handleStepGoal = async () => {
    if (selectedProjectId === null || selectedGoalId === null) return;
    setGlobalError(null);
    setIsBusy(true);
    try {
      await api.stepGoal(selectedProjectId, selectedGoalId);
      await Promise.all([
        refreshProjectData(selectedProjectId),
        refreshMessages(selectedProjectId, selectedGoalId),
      ]);
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Step execution failed.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleRunGoal = async () => {
    if (selectedProjectId === null || selectedGoalId === null) return;
    setGlobalError(null);
    setIsBusy(true);
    try {
      if (activeGoal?.mode === "live") {
        await stepGoalLoop(selectedProjectId, activeGoal);
      } else {
        await api.runGoal(selectedProjectId, selectedGoalId);
        await Promise.all([
          refreshProjectData(selectedProjectId),
          refreshMessages(selectedProjectId, selectedGoalId),
        ]);
      }
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Goal run failed.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleDecideApproval = async (approvalId: number, decision: "approve" | "reject", note: string) => {
    if (selectedProjectId === null) return;
    setGlobalError(null);
    setIsBusy(true);
    try {
      await api.decideApproval(selectedProjectId, approvalId, decision, note);
      await refreshProjectData(selectedProjectId);
      if (selectedGoalId !== null) {
        await refreshMessages(selectedProjectId, selectedGoalId);
      }
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Approval action failed.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleDecideChallenge = async (approvalId: number, decision: "uphold" | "override", note: string) => {
    if (selectedProjectId === null) return;
    setGlobalError(null);
    setIsBusy(true);
    try {
      await api.decideChallenge(selectedProjectId, approvalId, decision, note);
      await refreshProjectData(selectedProjectId);
      if (selectedGoalId !== null) {
        await refreshMessages(selectedProjectId, selectedGoalId);
      }
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Challenge decision failed.");
    } finally {
      setIsBusy(false);
    }
  };

  const handleUnfreeze = async (role: string) => {
    if (selectedProjectId === null) return;
    setGlobalError(null);
    try {
      await api.unfreezeAgent(selectedProjectId, role);
      await refreshProjectData(selectedProjectId);
    } catch (err) {
      setGlobalError(err instanceof ApiError ? err.message : "Failed to unfreeze agent.");
    }
  };

  const frozenAgents = agents.filter((a) => a.frozen);

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Top Bar */}
      <header className="h-12 px-3 border-b border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => setMobileSidebarOpen(true)}
            aria-label="Open projects sidebar"
            className="lg:hidden p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <Menu className="w-4 h-4" />
          </button>
          <span className="text-xs font-semibold text-indigo-600 dark:text-indigo-400 lg:hidden">SafeCrew</span>
          {activeProject && (
            <span className="text-xs font-medium text-slate-600 dark:text-slate-300 truncate">
              / {activeProject.name}
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle dark/light theme"
            className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 transition-colors"
          >
            {theme === "dark" ? <Sun className="w-4 h-4 text-amber-400" /> : <Moon className="w-4 h-4 text-slate-600" />}
          </button>

          {/* Desktop panel toggle */}
          <button
            type="button"
            onClick={() => setRightOpen((o) => !o)}
            aria-label="Toggle inspector panel"
            className="hidden lg:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-xs font-medium"
          >
            {rightOpen ? <PanelRightClose className="w-3.5 h-3.5" /> : <PanelRightOpen className="w-3.5 h-3.5" />}
            <span>{rightOpen ? "Hide Panel" : "Inspector"}</span>
          </button>

          {/* Mobile inspector button */}
          <button
            type="button"
            onClick={() => setMobileRightOpen(true)}
            aria-label="Open mobile inspector"
            className="lg:hidden inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 text-xs font-medium"
          >
            <PanelRightOpen className="w-3.5 h-3.5" />
            <span>Panel</span>
          </button>
        </div>
      </header>

      {/* Global Error / Freeze Alerts */}
      {globalError && (
        <div className="px-4 py-2 bg-rose-500/15 border-b border-rose-500/30 text-xs text-rose-600 dark:text-rose-300 flex items-center justify-between gap-2">
          <span>{globalError}</span>
          <button type="button" onClick={() => setGlobalError(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {frozenAgents.map((ag) => (
        <div
          key={ag.agent_role}
          className="px-4 py-2 bg-rose-600 text-white text-xs flex flex-wrap items-center justify-between gap-2"
        >
          <span className="flex items-center gap-2 font-medium">
            <ShieldAlert className="w-4 h-4 shrink-0" />
            SECURITY ALERT: {ag.agent_role.toUpperCase()} IS FROZEN — {ag.freeze_reason}
          </span>
          <button
            type="button"
            onClick={() => void handleUnfreeze(ag.agent_role)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-white text-rose-700 font-semibold text-xs hover:bg-rose-50"
          >
            <Unlock className="w-3 h-3" /> Unfreeze {ag.agent_role}
          </button>
        </div>
      ))}

      {/* 3-Pane Body */}
      <div className="flex-1 flex min-h-0 relative">
        {/* Desktop Sidebar */}
        <div className="hidden lg:block h-full shrink-0">
          <Sidebar
            user={user!}
            usage={usage}
            projects={projects}
            selectedProjectId={selectedProjectId}
            goals={goals}
            selectedGoalId={selectedGoalId}
            loadingProjects={loadingProjects}
            onSelectProject={(id) => {
              setSelectedProjectId(id);
              setSelectedGoalId(null);
            }}
            onCreateProject={handleCreateProject}
            onDeleteProject={handleDeleteProject}
            onSelectGoal={(gid) => setSelectedGoalId(gid)}
            onLogout={logout}
          />
        </div>

        {/* Mobile Sidebar Drawer */}
        {mobileSidebarOpen && (
          <div className="fixed inset-0 z-40 lg:hidden flex">
            <div className="h-full z-10">
              <Sidebar
                user={user!}
                usage={usage}
                projects={projects}
                selectedProjectId={selectedProjectId}
                goals={goals}
                selectedGoalId={selectedGoalId}
                loadingProjects={loadingProjects}
                onSelectProject={(id) => {
                  setSelectedProjectId(id);
                  setSelectedGoalId(null);
                }}
                onCreateProject={handleCreateProject}
                onDeleteProject={handleDeleteProject}
                onSelectGoal={(gid) => setSelectedGoalId(gid)}
                onLogout={logout}
                onCloseMobile={() => setMobileSidebarOpen(false)}
              />
            </div>
            <div className="flex-1 bg-black/50" onClick={() => setMobileSidebarOpen(false)} />
          </div>
        )}

        {/* Center Group Chat */}
        <ChatPane
          projectId={selectedProjectId}
          goal={activeGoal}
          messages={messages}
          approvals={approvals}
          logs={logs}
          loadingMessages={loadingMessages}
          isBusy={isBusy}
          onStartGoal={handleStartGoal}
          onStepGoal={handleStepGoal}
          onRunGoal={handleRunGoal}
          onDecideApproval={handleDecideApproval}
          onDecideChallenge={handleDecideChallenge}
        />

        {/* Desktop Right Panel */}
        {rightOpen && (
          <div className="hidden lg:block h-full shrink-0">
            <RightPanel
              projectId={selectedProjectId}
              activeTab={activeTab}
              onSelectTab={setActiveTab}
              onClose={() => setRightOpen(false)}
              loading={loadingPanel}
              tasks={tasks}
              standup={standup}
              files={files}
              backups={backups}
              replayEvents={replayEvents}
              hashVerify={hashVerify}
              dashboard={dashboard}
              agents={agents}
              decoys={decoys}
              onCreateTask={async (title, desc, tf) => {
                if (selectedProjectId === null) return;
                await api.createTask(selectedProjectId, title, desc, tf);
                await refreshProjectData(selectedProjectId);
              }}
              onUpdateTaskStatus={async (taskId, status) => {
                if (selectedProjectId === null) return;
                await api.updateTaskStatus(selectedProjectId, taskId, status);
                await refreshProjectData(selectedProjectId);
              }}
              onRefreshStandup={async () => {
                if (selectedProjectId === null) return;
                setStandup(await api.getStandup(selectedProjectId));
              }}
              onRefreshAll={async () => {
                if (selectedProjectId !== null) await refreshProjectData(selectedProjectId);
              }}
            />
          </div>
        )}

        {/* Mobile Right Panel Drawer */}
        {mobileRightOpen && (
          <div className="fixed inset-0 z-40 lg:hidden flex justify-end">
            <div className="flex-1 bg-black/50" onClick={() => setMobileRightOpen(false)} />
            <div className="h-full z-10 w-full max-w-sm">
              <RightPanel
                projectId={selectedProjectId}
                activeTab={activeTab}
                onSelectTab={setActiveTab}
                onClose={() => setMobileRightOpen(false)}
                loading={loadingPanel}
                tasks={tasks}
                standup={standup}
                files={files}
                backups={backups}
                replayEvents={replayEvents}
                hashVerify={hashVerify}
                dashboard={dashboard}
                agents={agents}
                decoys={decoys}
                onCreateTask={async (title, desc, tf) => {
                  if (selectedProjectId === null) return;
                  await api.createTask(selectedProjectId, title, desc, tf);
                  await refreshProjectData(selectedProjectId);
                }}
                onUpdateTaskStatus={async (taskId, status) => {
                  if (selectedProjectId === null) return;
                  await api.updateTaskStatus(selectedProjectId, taskId, status);
                  await refreshProjectData(selectedProjectId);
                }}
                onRefreshStandup={async () => {
                  if (selectedProjectId === null) return;
                  setStandup(await api.getStandup(selectedProjectId));
                }}
                onRefreshAll={async () => {
                  if (selectedProjectId !== null) await refreshProjectData(selectedProjectId);
                }}
              />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

function RootRouter() {
  const { user, loading } = useAuth();
  if (loading) {
    return (
      <div className="h-screen w-screen flex items-center justify-center bg-slate-950 text-slate-300 text-sm">
        Loading SafeCrew...
      </div>
    );
  }
  return user ? <WorkspaceShell /> : <AuthScreen />;
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <RootRouter />
      </AuthProvider>
    </ThemeProvider>
  );
}
