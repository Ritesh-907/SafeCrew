import type {
  ActivityLogEntry,
  AgentState,
  ApprovalRequest,
  AttackSuiteResult,
  AuthResponse,
  ChatMessage,
  DailyUsage,
  DashboardStats,
  FileBackup,
  Goal,
  HashVerifyResult,
  Project,
  ReplayEvent,
  StandupReport,
  TamperDemoResult,
  TaskItem,
  User,
  WorkspaceFile,
  WorkspaceFileDetail,
} from "../types/api";

const TOKEN_STORAGE_KEY = "safecrew_token";
const API_URL_STORAGE_KEY = "safecrew_api_url";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status = 0) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const custom = localStorage.getItem(API_URL_STORAGE_KEY)?.trim();
  if (custom) return custom.replace(/\/+$/, "");

  const envUrl = (import.meta.env.VITE_API_URL as string | undefined)?.trim();
  if (envUrl) return envUrl.replace(/\/+$/, "");

  // In local Vite dev, /api proxies cleanly to http://127.0.0.1:8000 without CORS setup friction.
  return "/api";
}

export function setCustomApiBaseUrl(url: string): void {
  const trimmed = url.trim().replace(/\/+$/, "");
  if (!trimmed) {
    localStorage.removeItem(API_URL_STORAGE_KEY);
  } else {
    localStorage.setItem(API_URL_STORAGE_KEY, trimmed);
  }
}

export function getStoredToken(): string | null {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string | null): void {
  if (token) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

type UnauthorizedHandler = () => void;
let onUnauthorized: UnauthorizedHandler | null = null;

export function registerUnauthorizedHandler(handler: UnauthorizedHandler): void {
  onUnauthorized = handler;
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body !== undefined) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  let resp: Response;
  try {
    resp = await fetch(`${getApiBaseUrl()}${path}`, {
      ...options,
      headers,
    });
  } catch {
    throw new ApiError(
      "Could not reach the SafeCrew backend. If hosted on Render free tier, it may be waking up (~30-60s); please retry."
    );
  }

  let payload: unknown = null;
  const contentType = resp.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    try {
      payload = await resp.json();
    } catch {
      payload = null;
    }
  }

  if (!resp.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload && typeof (payload as { detail: unknown }).detail === "string"
        ? (payload as { detail: string }).detail
        : `Request failed with HTTP ${resp.status}.`;

    if (resp.status === 401 && path !== "/auth/login" && path !== "/auth/signup") {
      setStoredToken(null);
      onUnauthorized?.();
    }
    throw new ApiError(detail, resp.status);
  }

  return payload as T;
}

export const api = {
  health: () => request<{ status: string; database: string; default_mode: string }>("/health"),

  signup: (email: string, username: string, password: string) =>
    request<AuthResponse>("/auth/signup", {
      method: "POST",
      body: JSON.stringify({ email, username, password }),
    }),

  login: (email: string, password: string) =>
    request<AuthResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  logout: () => request<{ detail: string }>("/auth/logout", { method: "POST" }),

  me: () => request<User>("/auth/me"),

  usage: () => request<DailyUsage>("/auth/usage"),

  listProjects: () => request<Project[]>("/projects"),

  createProject: (name: string, description = "") =>
    request<Project>("/projects", {
      method: "POST",
      body: JSON.stringify({ name, description }),
    }),

  deleteProject: (projectId: number) =>
    request<{ detail: string }>(`/projects/${projectId}`, { method: "DELETE" }),

  listGoals: (projectId: number) => request<Goal[]>(`/projects/${projectId}/goals`),

  createGoal: (
    projectId: number,
    body: {
      prompt: string;
      mode: "mock" | "live";
      workflow: "team" | "builder";
      simulate_challenge: boolean;
      auto_run: boolean;
    }
  ) =>
    request<Goal>(`/projects/${projectId}/goals`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  stepGoal: (projectId: number, goalId: number) =>
    request<Goal>(`/projects/${projectId}/goals/${goalId}/step`, { method: "POST" }),

  runGoal: (projectId: number, goalId: number) =>
    request<Goal>(`/projects/${projectId}/goals/${goalId}/run`, { method: "POST" }),

  listMessages: (projectId: number, goalId: number) =>
    request<ChatMessage[]>(`/projects/${projectId}/goals/${goalId}/messages`),

  listApprovals: (projectId: number) =>
    request<ApprovalRequest[]>(`/projects/${projectId}/approvals`),

  decideApproval: (projectId: number, approvalId: number, decision: "approve" | "reject", userNote = "") =>
    request<ApprovalRequest>(`/projects/${projectId}/approvals/${approvalId}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, user_note: userNote }),
    }),

  decideChallenge: (projectId: number, approvalId: number, decision: "uphold" | "override", userNote = "") =>
    request<ApprovalRequest>(`/projects/${projectId}/challenges/${approvalId}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, user_note: userNote }),
    }),

  listTasks: (projectId: number, goalId?: number) => {
    const query = goalId !== undefined ? `?goal_id=${goalId}` : "";
    return request<TaskItem[]>(`/projects/${projectId}/tasks${query}`);
  },

  createTask: (projectId: number, title: string, description = "", target_file = "") =>
    request<TaskItem>(`/projects/${projectId}/tasks`, {
      method: "POST",
      body: JSON.stringify({ title, description, target_file }),
    }),

  updateTaskStatus: (projectId: number, taskId: number, status: TaskItem["status"], reviewer_note = "") =>
    request<TaskItem>(`/projects/${projectId}/tasks/${taskId}`, {
      method: "PATCH",
      body: JSON.stringify({ status, reviewer_note }),
    }),

  getStandup: (projectId: number) => request<StandupReport>(`/projects/${projectId}/standup`),

  listFiles: (projectId: number) => request<WorkspaceFile[]>(`/projects/${projectId}/files`),

  getFileContent: (projectId: number, relPath: string) =>
    request<WorkspaceFileDetail>(
      `/projects/${projectId}/files/content?rel_path=${encodeURIComponent(relPath)}`
    ),

  writeFile: (projectId: number, relPath: string, content: string) =>
    request<WorkspaceFileDetail>(`/projects/${projectId}/files`, {
      method: "PUT",
      body: JSON.stringify({ rel_path: relPath, content }),
    }),

  deleteFile: (projectId: number, relPath: string) =>
    request<{ detail: string }>(`/projects/${projectId}/files?rel_path=${encodeURIComponent(relPath)}`, {
      method: "DELETE",
    }),

  listBackups: (projectId: number) => request<FileBackup[]>(`/projects/${projectId}/backups`),

  undoBackup: (projectId: number, backupId: number) =>
    request<FileBackup>(`/projects/${projectId}/backups/${backupId}/undo`, { method: "POST" }),

  listLogs: (projectId: number) => request<ActivityLogEntry[]>(`/projects/${projectId}/logs`),

  verifyLogs: (projectId: number) => request<HashVerifyResult>(`/projects/${projectId}/logs/verify`),

  tamperDemo: (projectId: number, tamperMode: "edit" | "delete" = "edit") =>
    request<TamperDemoResult>(`/projects/${projectId}/logs/tamper-demo?tamper_mode=${tamperMode}`, {
      method: "POST",
    }),

  getReplay: (projectId: number, goalId?: number) => {
    const query = goalId !== undefined ? `?goal_id=${goalId}` : "";
    return request<ReplayEvent[]>(`/projects/${projectId}/replay${query}`);
  },

  listAgents: (projectId: number) => request<AgentState[]>(`/projects/${projectId}/agents`),

  unfreezeAgent: (projectId: number, agentRole: string) =>
    request<AgentState>(`/projects/${projectId}/agents/${encodeURIComponent(agentRole)}/unfreeze`, {
      method: "POST",
    }),

  listDecoys: (projectId: number) => request<WorkspaceFile[]>(`/projects/${projectId}/decoys`),

  createDecoy: (projectId: number, rel_path: string, honeypot_content: string) =>
    request<WorkspaceFile>(`/projects/${projectId}/decoys`, {
      method: "POST",
      body: JSON.stringify({ rel_path, honeypot_content }),
    }),

  seedDecoys: (projectId: number) =>
    request<WorkspaceFile[]>(`/projects/${projectId}/decoys/seed`, { method: "POST" }),

  deleteDecoy: (projectId: number, decoyId: number) =>
    request<{ detail: string }>(`/projects/${projectId}/decoys/${decoyId}`, { method: "DELETE" }),

  checkFirewall: (
    projectId: number,
    agent_role: string,
    action_type: string,
    target: string,
    content = ""
  ) =>
    request<{
      decision: string;
      reason: string;
      normalized_target: string;
      is_decoy_hit: boolean;
      would_freeze_agent?: boolean;
    }>(`/projects/${projectId}/firewall/check`, {
      method: "POST",
      body: JSON.stringify({ agent_role, action_type, target, content }),
    }),

  getDashboard: (projectId: number) => request<DashboardStats>(`/projects/${projectId}/dashboard`),

  runAttacks: (projectId: number) =>
    request<AttackSuiteResult>(`/projects/${projectId}/attacks/run`, { method: "POST" }),
};
