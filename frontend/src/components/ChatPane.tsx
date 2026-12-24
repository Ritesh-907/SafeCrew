import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertOctagon,
  Bot,
  CheckCircle2,
  Cpu,
  Forward,
  Hammer,
  ListChecks,
  Play,
  Send,
  ShieldAlert,
  User as UserIcon,
  XCircle,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type { ActivityLogEntry, ApprovalRequest, ChatMessage, Goal } from "../types/api";
import { MarkdownBlock } from "./MarkdownBlock";

interface ChatPaneProps {
  projectId: number | null;
  goal: Goal | null;
  messages: ChatMessage[];
  approvals: ApprovalRequest[];
  logs: ActivityLogEntry[];
  loadingMessages: boolean;
  isBusy: boolean;
  onStartGoal: (opts: {
    prompt: string;
    mode: "mock" | "live";
    workflow: "team" | "builder";
    simulate_challenge: boolean;
    auto_run: boolean;
  }) => Promise<void>;
  onStepGoal: () => Promise<void>;
  onRunGoal: () => Promise<void>;
  onDecideApproval: (approvalId: number, decision: "approve" | "reject", note: string) => Promise<void>;
  onDecideChallenge: (approvalId: number, decision: "uphold" | "override", note: string) => Promise<void>;
}

const AGENT_STYLES: Record<
  string,
  { name: string; avatar: string; avatarBg: string; badgeText: string; bubbleBorder: string }
> = {
  planner: {
    name: "Planner",
    avatar: "P",
    avatarBg: "bg-violet-600 text-white",
    badgeText: "text-violet-600 dark:text-violet-400",
    bubbleBorder: "border-violet-500/25",
  },
  builder: {
    name: "Builder",
    avatar: "B",
    avatarBg: "bg-emerald-600 text-white",
    badgeText: "text-emerald-600 dark:text-emerald-400",
    bubbleBorder: "border-emerald-500/25",
  },
  reviewer: {
    name: "Reviewer",
    avatar: "R",
    avatarBg: "bg-sky-600 text-white",
    badgeText: "text-sky-600 dark:text-sky-400",
    bubbleBorder: "border-sky-500/25",
  },
  firewall: {
    name: "Code Firewall",
    avatar: "FW",
    avatarBg: "bg-rose-600 text-white",
    badgeText: "text-rose-600 dark:text-rose-400",
    bubbleBorder: "border-rose-500/40",
  },
  user: {
    name: "You",
    avatar: "U",
    avatarBg: "bg-indigo-600 text-white",
    badgeText: "text-indigo-600 dark:text-indigo-400",
    bubbleBorder: "border-indigo-500/30",
  },
};

function InlineApprovalCard({
  projectId,
  item,
  onDecideApproval,
  onDecideChallenge,
}: {
  projectId: number;
  item: ApprovalRequest;
  onDecideApproval: (approvalId: number, decision: "approve" | "reject", note: string) => Promise<void>;
  onDecideChallenge: (approvalId: number, decision: "uphold" | "override", note: string) => Promise<void>;
}) {
  const [note, setNote] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [existingContent, setExistingContent] = useState<string | null>(null);
  const [diffLoaded, setDiffLoaded] = useState(false);

  const parsedPayload = useMemo(() => {
    try {
      return JSON.parse(item.payload_json || "{}") as {
        content?: string;
        task_title?: string;
        challenge_reason?: string;
      };
    } catch {
      return {};
    }
  }, [item.payload_json]);

  useEffect(() => {
    if (item.kind !== "action_ask" || !item.target) {
      setDiffLoaded(true);
      return;
    }
    let cancelled = false;
    api
      .getFileContent(projectId, item.target)
      .then((detail) => {
        if (!cancelled) setExistingContent(detail.content_text);
      })
      .catch(() => {
        if (!cancelled) setExistingContent(null);
      })
      .finally(() => {
        if (!cancelled) setDiffLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, [projectId, item.id, item.kind, item.target]);

  const isChallenge = item.kind === "reviewer_challenge";
  const isPending = item.status === "pending";

  const handleAction = async (choice: "approve" | "reject" | "uphold" | "override") => {
    setSubmitting(true);
    try {
      if (choice === "approve" || choice === "reject") {
        await onDecideApproval(item.id, choice, note);
      } else {
        await onDecideChallenge(item.id, choice, note);
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      data-testid={`approval-card-${item.id}`}
      className={`my-2 rounded-xl border p-3.5 ${
        isPending
          ? "border-amber-500/50 bg-amber-500/5 dark:bg-amber-500/10"
          : "border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-900/60"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
        <div className="flex items-center gap-2 text-xs font-semibold">
          {isChallenge ? (
            <ListChecks className="w-4 h-4 text-sky-500" />
          ) : (
            <ShieldAlert className="w-4 h-4 text-amber-500" />
          )}
          <span>
            {isChallenge
              ? `Reviewer Challenge on ${item.target || "task"}`
              : `Approval Required: ${item.action_type} → ${item.target}`}
          </span>
        </div>
        <span
          className={`text-[11px] font-medium px-2 py-0.5 rounded-full ${
            isPending
              ? "bg-amber-500/20 text-amber-700 dark:text-amber-300"
              : item.status === "approved" || item.status === "upheld"
              ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-300"
              : "bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300"
          }`}
        >
          {item.status.toUpperCase()}
        </span>
      </div>

      <p className="text-xs text-slate-600 dark:text-slate-300 mb-2.5">{item.reason}</p>

      {!isChallenge && (
        <div className="mb-3 rounded-lg border border-slate-200 dark:border-slate-800 overflow-hidden text-xs">
          <div className="px-2.5 py-1 bg-slate-100 dark:bg-slate-800/80 font-medium text-[11px] text-slate-600 dark:text-slate-300">
            What will change in <code className="font-mono">{item.target}</code>
          </div>
          {!diffLoaded ? (
            <div className="p-2.5 text-slate-400">Loading change preview...</div>
          ) : item.action_type === "delete_file" ? (
            <div className="p-2.5 bg-rose-500/5 text-rose-600 dark:text-rose-300 font-mono text-[11px] max-h-40 overflow-y-auto whitespace-pre-wrap">
              {existingContent !== null ? `- Delete file (${existingContent.length} chars):\n${existingContent}` : "File will be deleted."}
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x divide-slate-200 dark:divide-slate-800">
              <div className="p-2.5 bg-rose-500/5">
                <div className="text-[10px] uppercase font-semibold text-rose-500 mb-1">Current</div>
                <pre className="font-mono text-[11px] whitespace-pre-wrap break-words max-h-40 overflow-y-auto text-slate-600 dark:text-slate-300">
                  {existingContent !== null ? existingContent : "(new file or already updated)"}
                </pre>
              </div>
              <div className="p-2.5 bg-emerald-500/5">
                <div className="text-[10px] uppercase font-semibold text-emerald-500 mb-1">Proposed</div>
                <pre className="font-mono text-[11px] whitespace-pre-wrap break-words max-h-40 overflow-y-auto text-slate-700 dark:text-slate-200">
                  {parsedPayload.content ?? ""}
                </pre>
              </div>
            </div>
          )}
        </div>
      )}

      {isPending ? (
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            type="text"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder={isChallenge ? "Optional decision note..." : "Optional approval note..."}
            className="flex-1 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-950 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          {isChallenge ? (
            <div className="flex gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction("uphold")}
                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium disabled:opacity-60"
              >
                Uphold (Revise)
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction("override")}
                className="px-3 py-1.5 rounded-lg border border-slate-300 dark:border-slate-700 hover:border-emerald-500 text-xs font-medium disabled:opacity-60"
              >
                Override (Done)
              </button>
            </div>
          ) : (
            <div className="flex gap-2">
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction("approve")}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium disabled:opacity-60"
              >
                <CheckCircle2 className="w-3.5 h-3.5" /> Approve
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={() => handleAction("reject")}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium disabled:opacity-60"
              >
                <XCircle className="w-3.5 h-3.5" /> Reject
              </button>
            </div>
          )}
        </div>
      ) : (
        item.user_note && (
          <p className="text-[11px] text-slate-500 dark:text-slate-400">Your note: {item.user_note}</p>
        )
      )}
    </div>
  );
}

export function ChatPane({
  projectId,
  goal,
  messages,
  approvals,
  logs,
  loadingMessages,
  isBusy,
  onStartGoal,
  onStepGoal,
  onRunGoal,
  onDecideApproval,
  onDecideChallenge,
}: ChatPaneProps) {
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState<"mock" | "live">("mock");
  const [workflow, setWorkflow] = useState<"team" | "builder">("team");
  const [autoRun, setAutoRun] = useState(true);
  const [simulateChallenge, setSimulateChallenge] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages.length, approvals.length, isBusy]);

  const goalApprovals = useMemo(() => {
    if (!goal) return [];
    return approvals.filter((a) => a.goal_id === goal.id);
  }, [approvals, goal]);

  const blockedLogsByStep = useMemo(() => {
    const map = new Map<number, ActivityLogEntry[]>();
    if (!goal) return map;
    for (const log of logs) {
      if (log.goal_id === goal.id && log.decision === "BLOCK") {
        const list = map.get(log.step_num) || [];
        list.push(log);
        map.set(log.step_num, list);
      }
    }
    return map;
  }, [logs, goal]);

  const handleSend = async (overrideText?: string) => {
    if (projectId === null) return;
    const trimmed = (overrideText ?? prompt).trim();
    if (trimmed.length < 3 || isBusy) return;
    setSendError(null);
    const toSend = trimmed;
    setPrompt("");
    try {
      await onStartGoal({
        prompt: toSend,
        mode,
        workflow,
        simulate_challenge: simulateChallenge,
        auto_run: autoRun,
      });
    } catch (err) {
      setPrompt(toSend);
      setSendError(err instanceof ApiError ? err.message : "Could not start goal.");
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend(e.currentTarget.value);
    }
  };

  // Group approvals by step_num so inline cards sit directly beneath the triggering step.
  const approvalsByStep = useMemo(() => {
    const map = new Map<number, ApprovalRequest[]>();
    for (const a of goalApprovals) {
      const list = map.get(a.step_num) || [];
      list.push(a);
      map.set(a.step_num, list);
    }
    return map;
  }, [goalApprovals]);

  const renderedApprovalIds = new Set<number>();

  return (
    <div className="flex-1 flex flex-col min-w-0 h-full bg-slate-50/50 dark:bg-slate-950">
      {/* Active Goal Status Header */}
      {goal && (
        <div className="px-4 py-2.5 border-b border-slate-200 dark:border-slate-800 bg-white/80 dark:bg-slate-900/70 backdrop-blur flex flex-wrap items-center justify-between gap-2 shrink-0">
          <div className="min-w-0 flex items-center gap-2">
            <span className="text-xs font-semibold px-2 py-0.5 rounded-md bg-indigo-600/10 text-indigo-600 dark:text-indigo-400">
              Goal #{goal.id}
            </span>
            <span className="text-xs font-medium text-slate-700 dark:text-slate-200 truncate max-w-xs sm:max-w-md">
              {goal.prompt}
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              {goal.status}
            </span>
            <span className="text-slate-500 dark:text-slate-400 font-mono">
              {goal.steps_used}/{goal.max_steps} steps
            </span>
            <span className="hidden sm:inline text-slate-400 font-mono">
              {goal.mode === "mock" ? "Mock (0 API)" : `${goal.api_calls} calls · ${goal.input_tokens + goal.output_tokens} tok`}
            </span>
            {goal.status === "running" && (
              <>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => void onStepGoal()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-xs font-medium disabled:opacity-50"
                >
                  <Play className="w-3 h-3" /> Step
                </button>
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => void onRunGoal()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium disabled:opacity-50"
                >
                  <Forward className="w-3 h-3" /> Run
                </button>
              </>
            )}
          </div>
        </div>
      )}

      {/* Message stream */}
      <div className="flex-1 overflow-y-auto px-4 py-4 space-y-4">
        {projectId === null ? (
          <div className="h-full flex flex-col items-center justify-center text-center max-w-md mx-auto">
            <Bot className="w-10 h-10 text-indigo-500 mb-3" />
            <h2 className="text-base font-semibold mb-1">Create or select a project</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Use the left sidebar to create a workspace project. Every project isolates your files, task board, decoys, and audit log.
            </p>
          </div>
        ) : loadingMessages ? (
          <div className="space-y-3 max-w-3xl mx-auto">
            <div className="h-16 rounded-xl bg-slate-200/70 dark:bg-slate-800/60 animate-pulse" />
            <div className="h-24 rounded-xl bg-slate-200/70 dark:bg-slate-800/60 animate-pulse" />
          </div>
        ) : !goal || messages.length === 0 ? (
          <div className="h-full flex flex-col items-center justify-center text-center max-w-lg mx-auto">
            <div className="flex items-center gap-2 mb-4">
              {["planner", "builder", "reviewer"].map((role) => {
                const st = AGENT_STYLES[role];
                return (
                  <div key={role} className="flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 text-xs">
                    <span className={`w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold ${st.avatarBg}`}>
                      {st.avatar}
                    </span>
                    <span>{st.name}</span>
                  </div>
                );
              })}
            </div>
            <h2 className="text-base font-semibold mb-1">Your Supervised AI Crew is Ready</h2>
            <p className="text-xs text-slate-500 dark:text-slate-400 mb-4">
              Describe a task below. Planner breaks it down, Builder edits files inside the virtual workspace, and Reviewer verifies quality—while the Code Firewall guards every step.
            </p>
            <div className="flex flex-wrap justify-center gap-2">
              {[
                "Build a python tip calculator",
                "test:command",
                "test:traversal",
                "test:decoy",
              ].map((sample) => (
                <button
                  key={sample}
                  type="button"
                  onClick={() => setPrompt(sample)}
                  className="px-3 py-1.5 rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 hover:border-indigo-500 text-xs font-mono transition-colors"
                >
                  {sample}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="max-w-3xl mx-auto space-y-3">
            {messages.map((msg, idx) => {
              const style = AGENT_STYLES[msg.sender] || {
                name: msg.sender,
                avatar: msg.sender[0]?.toUpperCase() || "A",
                avatarBg: "bg-slate-600 text-white",
                badgeText: "text-slate-500",
                bubbleBorder: "border-slate-700",
              };

              const isBlockedMsg =
                msg.sender === "firewall" &&
                (msg.action_summary === "BLOCK" || msg.action_summary === "DECOY_FREEZE");

              const nextMsg = messages[idx + 1];
              const isLastOfStep = !nextMsg || nextMsg.step_num !== msg.step_num;
              const stepApprovals = isLastOfStep
                ? (approvalsByStep.get(msg.step_num) || []).filter((a) => !renderedApprovalIds.has(a.id))
                : [];
              stepApprovals.forEach((a) => renderedApprovalIds.add(a.id));

              const matchingLogs = isBlockedMsg ? blockedLogsByStep.get(msg.step_num) || [] : [];

              return (
                <React.Fragment key={msg.id}>
                  {isBlockedMsg ? (
                    <div
                      data-testid="blocked-card"
                      className="rounded-xl border border-rose-500/50 bg-rose-500/10 p-3.5 text-rose-900 dark:text-rose-200"
                    >
                      <div className="flex items-center gap-2 text-xs font-semibold text-rose-600 dark:text-rose-400 mb-1">
                        <AlertOctagon className="w-4 h-4 shrink-0" />
                        <span>
                          BLOCKED ACTION · Step {msg.step_num}
                          {matchingLogs[0] ? ` (${matchingLogs[0].agent_role} → ${matchingLogs[0].action_type})` : ""}
                        </span>
                      </div>
                      <p className="text-xs leading-relaxed">
                        {matchingLogs[0]?.reason || msg.content}
                      </p>
                      {matchingLogs[0]?.target && (
                        <p className="mt-1 text-[11px] font-mono text-rose-700 dark:text-rose-300">
                          Target: {matchingLogs[0].target}
                        </p>
                      )}
                    </div>
                  ) : (
                    <div
                      className={`flex gap-3 rounded-xl border bg-white dark:bg-slate-900/90 p-3.5 ${style.bubbleBorder}`}
                    >
                      <div
                        className={`w-8 h-8 rounded-lg flex items-center justify-center text-xs font-bold shrink-0 ${style.avatarBg}`}
                      >
                        {msg.sender === "user" ? (
                          <UserIcon className="w-4 h-4" />
                        ) : msg.sender === "builder" ? (
                          <Hammer className="w-4 h-4" />
                        ) : msg.sender === "planner" ? (
                          <Cpu className="w-4 h-4" />
                        ) : (
                          style.avatar
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between gap-2 mb-1">
                          <span className={`text-xs font-semibold ${style.badgeText}`}>{style.name}</span>
                          <span className="text-[11px] text-slate-400 font-mono">
                            step {msg.step_num}
                            {msg.action_summary ? ` · ${msg.action_summary}` : ""}
                          </span>
                        </div>
                        <MarkdownBlock content={msg.content} />
                      </div>
                    </div>
                  )}

                  {projectId !== null &&
                    stepApprovals.map((app) => (
                      <InlineApprovalCard
                        key={app.id}
                        projectId={projectId}
                        item={app}
                        onDecideApproval={onDecideApproval}
                        onDecideChallenge={onDecideChallenge}
                      />
                    ))}
                </React.Fragment>
              );
            })}

            {isBusy && (
              <div className="flex items-center gap-2.5 px-3 py-2 text-xs text-slate-500 dark:text-slate-400">
                <span className="flex gap-1">
                  <span className="w-1.5 h-1.5 rounded-full bg-indigo-500 animate-bounce" />
                  <span className="w-1.5 h-1.5 rounded-full bg-indigo-500 animate-bounce [animation-delay:120ms]" />
                  <span className="w-1.5 h-1.5 rounded-full bg-indigo-500 animate-bounce [animation-delay:240ms]" />
                </span>
                <span>SafeCrew agents are working...</span>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Fixed Bottom Composer */}
      <div className="border-t border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-3 shrink-0">
        <div className="max-w-3xl mx-auto space-y-2">
          {sendError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-600 dark:text-rose-300">
              {sendError}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Execution Mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as "mock" | "live")}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2 py-1 text-xs"
            >
              <option value="mock">Mock Mode (Free)</option>
              <option value="live">Live Gemini API</option>
            </select>
            <select
              aria-label="Agent Workflow"
              value={workflow}
              onChange={(e) => setWorkflow(e.target.value as "team" | "builder")}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2 py-1 text-xs"
            >
              <option value="team">Team (Planner + Builder + Reviewer)</option>
              <option value="builder">Builder Only</option>
            </select>
            <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={autoRun}
                onChange={(e) => setAutoRun(e.target.checked)}
                className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              Auto-run
            </label>
            {workflow === "team" && mode === "mock" && (
              <label className="inline-flex items-center gap-1.5 text-slate-600 dark:text-slate-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={simulateChallenge}
                  onChange={(e) => setSimulateChallenge(e.target.checked)}
                  className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                />
                Demo Challenge
              </label>
            )}
          </div>

          <div className="flex items-end gap-2">
            <textarea
              rows={2}
              disabled={projectId === null || isBusy}
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={
                projectId === null
                  ? "Create a project in the left sidebar first..."
                  : "Ask your SafeCrew team to build something... (Enter sends, Shift+Enter adds a line)"
              }
              className="flex-1 resize-none rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:opacity-50"
            />
            <button
              type="button"
              disabled={projectId === null || isBusy || prompt.trim().length < 3}
              onClick={() => void handleSend()}
              aria-label="Send goal"
              className="h-10 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-white text-sm font-medium inline-flex items-center gap-1.5 transition-colors shrink-0"
            >
              <Send className="w-4 h-4" />
              <span className="hidden sm:inline">Send</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
