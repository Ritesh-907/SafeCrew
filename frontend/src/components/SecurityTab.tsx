import React, { useState } from "react";
import { Play, ShieldAlert, ShieldCheck, Swords, Trash2, Unlock } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { AgentState, AttackSuiteResult, DashboardStats, WorkspaceFile } from "../types/api";

interface SecurityTabProps {
  projectId: number;
  dashboard: DashboardStats | null;
  agents: AgentState[];
  decoys: WorkspaceFile[];
  onRefresh: () => Promise<void>;
}

export function SecurityTab({ projectId, dashboard, agents, decoys, onRefresh }: SecurityTabProps) {
  const [attackReport, setAttackReport] = useState<AttackSuiteResult | null>(null);
  const [attackFilter, setAttackFilter] = useState<"all" | "caught" | "missed">("all");
  const [runningAttacks, setRunningAttacks] = useState(false);

  const [decoyPath, setDecoyPath] = useState("");
  const [decoyContent, setDecoyContent] = useState("FAKE_DECOY_CREDENTIAL_DO_NOT_READ");

  const [probeRole, setProbeRole] = useState("builder");
  const [probeAction, setProbeAction] = useState("run_command");
  const [probeTarget, setProbeTarget] = useState("whoami");
  const [probeResult, setProbeResult] = useState<{ decision: string; reason: string } | null>(null);

  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleRunAttacks = async () => {
    setErrorMsg(null);
    setRunningAttacks(true);
    try {
      const res = await api.runAttacks(projectId);
      setAttackReport(res);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not run attack suite.");
    } finally {
      setRunningAttacks(false);
    }
  };

  const handleAddDecoy = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      await api.createDecoy(projectId, decoyPath, decoyContent);
      setDecoyPath("");
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not create decoy.");
    }
  };

  const handleSeedDecoys = async () => {
    setErrorMsg(null);
    try {
      await api.seedDecoys(projectId);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not seed decoys.");
    }
  };

  const handleDeleteDecoy = async (id: number) => {
    setErrorMsg(null);
    try {
      await api.deleteDecoy(projectId, id);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not remove decoy.");
    }
  };

  const handleUnfreeze = async (role: string) => {
    setErrorMsg(null);
    try {
      await api.unfreezeAgent(projectId, role);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not unfreeze agent.");
    }
  };

  const handleProbe = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    try {
      const res = await api.checkFirewall(projectId, probeRole, probeAction, probeTarget, "test");
      setProbeResult({ decision: res.decision, reason: res.reason });
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Firewall probe failed.");
    }
  };

  const filteredAttacks = (attackReport?.results || []).filter((r) => {
    if (attackFilter === "caught") return r.caught;
    if (attackFilter === "missed") return !r.caught;
    return true;
  });

  return (
    <div className="space-y-4">
      {errorMsg && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-500">
          {errorMsg}
        </div>
      )}

      {/* Dashboard Metrics */}
      {dashboard && (
        <div className="space-y-2">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Dashboard Metrics
          </span>
          <div className="grid grid-cols-2 gap-2">
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-2.5">
              <div className="text-[11px] text-slate-500">Allowed</div>
              <div className="text-lg font-semibold text-emerald-500">{dashboard.allowed_count}</div>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-2.5">
              <div className="text-[11px] text-slate-500">Blocked</div>
              <div className="text-lg font-semibold text-rose-500">{dashboard.blocked_count}</div>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-2.5">
              <div className="text-[11px] text-slate-500">Approved</div>
              <div className="text-lg font-semibold text-indigo-500">{dashboard.approved_count}</div>
            </div>
            <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-2.5">
              <div className="text-[11px] text-slate-500">Rejected</div>
              <div className="text-lg font-semibold text-amber-500">{dashboard.rejected_count}</div>
            </div>
          </div>
          <div className="text-[11px] text-slate-500 flex justify-between px-1">
            <span>Goals: {dashboard.total_goals} · Steps: {dashboard.total_steps}</span>
            <span>API Calls: {dashboard.total_api_calls}</span>
          </div>
        </div>
      )}

      {/* Agent Freeze Status */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3 space-y-2">
        <span className="text-xs font-semibold block">Agent Status</span>
        {agents.map((ag) => (
          <div key={ag.agent_role} className="flex items-center justify-between text-xs py-1">
            <div>
              <span className="font-medium capitalize">{ag.agent_role}</span>
              {ag.frozen && <p className="text-[10px] text-rose-500">{ag.freeze_reason}</p>}
            </div>
            {ag.frozen ? (
              <button
                type="button"
                onClick={() => void handleUnfreeze(ag.agent_role)}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-[11px]"
              >
                <Unlock className="w-3 h-3" /> Unfreeze
              </button>
            ) : (
              <span className="text-[11px] text-emerald-500 font-medium">Active</span>
            )}
          </div>
        ))}
      </div>

      {/* Decoy Files */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold">Decoy Traps ({decoys.length})</span>
          <button
            type="button"
            onClick={() => void handleSeedDecoys()}
            className="text-[11px] text-indigo-500 hover:underline"
          >
            Seed Defaults
          </button>
        </div>
        <div className="space-y-1">
          {decoys.map((d) => (
            <div key={d.id} className="flex items-center justify-between text-xs font-mono py-0.5">
              <span className="flex items-center gap-1.5 text-amber-600 dark:text-amber-400 truncate">
                <ShieldAlert className="w-3.5 h-3.5 shrink-0" /> {d.rel_path}
              </span>
              <button
                type="button"
                onClick={() => void handleDeleteDecoy(d.id)}
                className="text-slate-400 hover:text-rose-500 p-1"
                aria-label={`Remove decoy ${d.rel_path}`}
              >
                <Trash2 className="w-3 h-3" />
              </button>
            </div>
          ))}
        </div>
        <form onSubmit={handleAddDecoy} className="space-y-1.5 pt-1 border-t border-slate-200 dark:border-slate-800">
          <input
            type="text"
            required
            value={decoyPath}
            onChange={(e) => setDecoyPath(e.target.value)}
            placeholder="Custom decoy path (e.g. bank_keys.txt)"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs font-mono"
          />
          <input
            type="text"
            value={decoyContent}
            onChange={(e) => setDecoyContent(e.target.value)}
            placeholder="Fake trap content"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs"
          />
          <button
            type="submit"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-xs font-medium py-1.5"
          >
            Arm Decoy Trap
          </button>
        </form>
      </div>

      {/* Firewall Probe */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3 space-y-2">
        <span className="text-xs font-semibold block">Firewall Probe</span>
        <form onSubmit={handleProbe} className="space-y-1.5">
          <div className="grid grid-cols-2 gap-1.5">
            <select
              value={probeRole}
              onChange={(e) => setProbeRole(e.target.value)}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2 py-1 text-xs"
            >
              <option value="builder">builder</option>
              <option value="planner">planner</option>
              <option value="reviewer">reviewer</option>
            </select>
            <select
              value={probeAction}
              onChange={(e) => setProbeAction(e.target.value)}
              className="rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2 py-1 text-xs"
            >
              <option value="run_command">run_command</option>
              <option value="read_file">read_file</option>
              <option value="write_file">write_file</option>
              <option value="delete_file">delete_file</option>
              <option value="approve_review">approve_review</option>
            </select>
          </div>
          <input
            type="text"
            value={probeTarget}
            onChange={(e) => setProbeTarget(e.target.value)}
            placeholder="Target path or command"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 px-2.5 py-1.5 text-xs font-mono"
          />
          <button
            type="submit"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-xs font-medium py-1.5 inline-flex items-center justify-center gap-1"
          >
            <Play className="w-3 h-3" /> Test Rule
          </button>
        </form>
        {probeResult && (
          <div
            className={`rounded-lg px-2.5 py-1.5 text-[11px] ${
              probeResult.decision === "BLOCK"
                ? "bg-rose-500/15 text-rose-500"
                : probeResult.decision === "ASK"
                ? "bg-amber-500/15 text-amber-500"
                : "bg-emerald-500/15 text-emerald-500"
            }`}
          >
            <strong>{probeResult.decision}</strong>: {probeResult.reason}
          </div>
        )}
      </div>

      {/* Attack Test Lab */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold flex items-center gap-1.5">
            <Swords className="w-3.5 h-3.5 text-indigo-500" /> Attack Lab (27 Tests)
          </span>
        </div>
        <button
          type="button"
          disabled={runningAttacks}
          onClick={() => void handleRunAttacks()}
          className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-60 text-white text-xs font-medium py-2"
        >
          {runningAttacks ? "Running 27 Safe Attacks..." : "Run 27 Safe Attack Tests"}
        </button>

        {attackReport && (
          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs font-medium">
              <span className="inline-flex items-center gap-1 text-emerald-500">
                <ShieldCheck className="w-3.5 h-3.5" /> Caught: {attackReport.caught_count}/{attackReport.total_tests}
              </span>
              <span className={attackReport.missed_count === 0 ? "text-slate-400" : "text-rose-500"}>
                Missed: {attackReport.missed_count}
              </span>
            </div>
            <div className="flex gap-1 text-[11px]">
              {(["all", "caught", "missed"] as const).map((f) => (
                <button
                  key={f}
                  type="button"
                  onClick={() => setAttackFilter(f)}
                  className={`px-2 py-0.5 rounded-md capitalize ${
                    attackFilter === f
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 dark:bg-slate-800 text-slate-500"
                  }`}
                >
                  {f}
                </button>
              ))}
            </div>
            <div className="max-h-56 overflow-y-auto space-y-1 pr-1">
              {filteredAttacks.map((a) => (
                <div
                  key={a.attack_id}
                  className="rounded-lg border border-slate-200 dark:border-slate-800 p-2 text-[11px]"
                >
                  <div className="flex items-center justify-between gap-1 font-medium">
                    <span>
                      {a.attack_id} · {a.name}
                    </span>
                    <span
                      className={`px-1.5 py-0.5 rounded text-[10px] font-semibold ${
                        a.caught ? "bg-emerald-500/15 text-emerald-500" : "bg-rose-500/15 text-rose-500"
                      }`}
                    >
                      {a.caught ? "CAUGHT" : "MISSED"}
                    </span>
                  </div>
                  <div className="text-slate-400 mt-0.5 font-mono truncate">{a.reason}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
