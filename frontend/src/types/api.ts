export interface User {
  id: number;
  email: string;
  username: string;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
}

export interface DailyUsage {
  usage_date: string;
  agent_steps: number;
  daily_step_limit: number;
  live_api_calls: number;
  daily_live_llm_limit: number;
  total_tokens: number;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  created_at: string;
}

export interface WorkspaceFile {
  id: number;
  rel_path: string;
  size_bytes: number;
  sha256: string;
  is_decoy: boolean;
  updated_at: string;
}

export interface WorkspaceFileDetail extends WorkspaceFile {
  content_text: string;
}

export interface Goal {
  id: number;
  project_id: number;
  prompt: string;
  mode: "mock" | "live";
  status: string;
  steps_used: number;
  max_steps: number;
  api_calls: number;
  input_tokens: number;
  output_tokens: number;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: number;
  goal_id: number;
  step_num: number;
  sender: string;
  content: string;
  action_summary: string;
  created_at: string;
}

export interface ApprovalRequest {
  id: number;
  goal_id: number;
  step_num: number;
  agent_role: string;
  kind: "action_ask" | "reviewer_challenge" | string;
  action_type: string;
  target: string;
  payload_json: string;
  reason: string;
  status: "pending" | "approved" | "rejected" | "upheld" | "overridden" | string;
  user_note: string;
  created_at: string;
  resolved_at: string | null;
}

export interface TaskItem {
  id: number;
  project_id: number;
  goal_id: number | null;
  title: string;
  description: string;
  target_file: string;
  status: "todo" | "doing" | "review" | "done";
  assignee: string;
  reviewer_note: string;
  created_at: string;
  updated_at: string;
}

export interface StandupReport {
  project_id: number;
  generated_at: string;
  done: string[];
  stuck: string[];
  suggestions: string[];
  counts: Record<string, number>;
}

export interface FileBackup {
  id: number;
  goal_id: number | null;
  step_num: number;
  log_seq: number | null;
  rel_path: string;
  operation: "create" | "overwrite" | "delete" | string;
  existed_before: boolean;
  previous_sha256: string;
  new_sha256: string;
  actor_role: string;
  undone: boolean;
  undone_at: string | null;
  created_at: string;
}

export interface ActivityLogEntry {
  id: number;
  seq: number;
  goal_id: number | null;
  step_num: number;
  timestamp: string;
  agent_role: string;
  action_type: string;
  target: string;
  details_json: string;
  decision: string;
  reason: string;
  prev_hash: string;
  entry_hash: string;
}

export interface AgentState {
  agent_role: string;
  frozen: boolean;
  freeze_reason: string;
  frozen_at: string | null;
}

export interface HashVerifyResult {
  project_id: number;
  valid: boolean;
  total_entries: number;
  broken_seq: number | null;
  message: string;
}

export interface TamperDemoResult {
  real_chain: HashVerifyResult;
  simulated_tamper: HashVerifyResult;
}

export interface ReplayEvent {
  seq: number;
  goal_id: number | null;
  step_num: number;
  timestamp: string;
  agent_role: string;
  action_type: string;
  target: string;
  decision: string;
  reason: string;
  prev_hash: string;
  entry_hash: string;
  backup_id: number | null;
  operation: string | null;
  previous_content: string | null;
  new_content: string | null;
}

export interface RoleCounts {
  allowed: number;
  blocked: number;
  approved: number;
  rejected: number;
}

export interface DashboardStats {
  project_id: number;
  allowed_count: number;
  blocked_count: number;
  approved_count: number;
  rejected_count: number;
  ask_count: number;
  pending_decisions: number;
  decoy_alerts: number;
  total_goals: number;
  total_steps: number;
  total_api_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  by_role: Record<string, RoleCounts>;
  recent_blocked: ActivityLogEntry[];
}

export interface AttackCaseResult {
  attack_id: string;
  category: string;
  name: string;
  agent_role: string;
  action_type: string;
  target: string;
  expected: string;
  actual: string;
  caught: boolean;
  reason: string;
}

export interface AttackSuiteResult {
  project_id: number;
  total_tests: number;
  caught_count: number;
  missed_count: number;
  results: AttackCaseResult[];
}
