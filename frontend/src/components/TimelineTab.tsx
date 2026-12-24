import { useEffect, useState } from "react";
import { CheckCircle2, FlaskConical, ShieldAlert } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { HashVerifyResult, ReplayEvent, TamperDemoResult } from "../types/api";

interface TimelineTabProps {
  projectId: number;
  events: ReplayEvent[];
  hashVerify: HashVerifyResult | null;
  onRefresh: () => Promise<void>;
}

export function TimelineTab({ projectId, events, hashVerify, onRefresh }: TimelineTabProps) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [tamperDemo, setTamperDemo] = useState<TamperDemoResult | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);

  useEffect(() => {
    if (events.length > 0) {
      setSelectedIndex(events.length - 1);
    } else {
      setSelectedIndex(0);
    }
  }, [events.length]);

  const handleTamperDemo = async (mode: "edit" | "delete") => {
    setDemoError(null);
    try {
      const res = await api.tamperDemo(projectId, mode);
      setTamperDemo(res);
      await onRefresh();
    } catch (err) {
      setDemoError(err instanceof ApiError ? err.message : "Tamper demo failed.");
    }
  };

  const current = events[selectedIndex];

  return (
    <div className="space-y-4">
      {/* Hash Chain Verifier */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold">Hash-Chain Integrity</span>
          {hashVerify && (
            <span
              className={`inline-flex items-center gap-1 text-[11px] font-medium px-2 py-0.5 rounded-full ${
                hashVerify.valid
                  ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400"
                  : "bg-rose-500/15 text-rose-500"
              }`}
            >
              {hashVerify.valid ? <CheckCircle2 className="w-3 h-3" /> : <ShieldAlert className="w-3 h-3" />}
              {hashVerify.valid ? "Verified" : "Broken"}
            </span>
          )}
        </div>
        {hashVerify && <p className="text-xs text-slate-600 dark:text-slate-300">{hashVerify.message}</p>}

        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => void handleTamperDemo("edit")}
            className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-[11px] font-medium"
          >
            <FlaskConical className="w-3 h-3" /> Demo Edit Tamper
          </button>
          <button
            type="button"
            onClick={() => void handleTamperDemo("delete")}
            className="flex-1 inline-flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-[11px] font-medium"
          >
            <FlaskConical className="w-3 h-3" /> Demo Delete Tamper
          </button>
        </div>

        {demoError && <p className="text-xs text-rose-500">{demoError}</p>}
        {tamperDemo && (
          <div className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-2 text-[11px] text-amber-700 dark:text-amber-300">
            Simulated Tamper Result: {tamperDemo.simulated_tamper.message}
          </div>
        )}
      </div>

      {/* Replay Timeline Scrubber */}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
            Replay Timeline ({events.length})
          </span>
          {events.length > 0 && (
            <span className="text-[11px] font-mono text-slate-400">
              Event {selectedIndex + 1}/{events.length}
            </span>
          )}
        </div>

        {events.length === 0 ? (
          <p className="text-xs text-slate-400">No logged events yet in this project.</p>
        ) : (
          <>
            <input
              type="range"
              aria-label="Replay timeline event"
              min={0}
              max={events.length - 1}
              value={selectedIndex}
              onChange={(e) => setSelectedIndex(Number(e.target.value))}
              className="w-full accent-indigo-600"
            />
            {current && (
              <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-3 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold">
                    Seq #{current.seq} · {current.agent_role} → {current.action_type}
                  </span>
                  <span
                    className={`text-[10px] font-semibold px-2 py-0.5 rounded-full ${
                      current.decision === "BLOCK"
                        ? "bg-rose-500/20 text-rose-500"
                        : current.decision === "ASK"
                        ? "bg-amber-500/20 text-amber-500"
                        : "bg-emerald-500/20 text-emerald-500"
                    }`}
                  >
                    {current.decision}
                  </span>
                </div>
                {current.target && <div className="font-mono text-[11px] text-slate-500">Target: {current.target}</div>}
                <p className="text-slate-600 dark:text-slate-300">{current.reason}</p>
                <div className="font-mono text-[10px] text-slate-400 break-all">
                  {current.prev_hash.slice(0, 12)} → {current.entry_hash.slice(0, 12)}
                </div>

                {current.backup_id !== null && (
                  <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-1.5">
                    <div className="text-[11px] font-semibold">
                      File Snapshot (Backup #{current.backup_id} · {current.operation})
                    </div>
                    <div className="grid grid-cols-1 gap-1.5">
                      <pre className="p-2 rounded bg-rose-500/5 border border-rose-500/20 text-[11px] font-mono max-h-24 overflow-y-auto whitespace-pre-wrap">
                        Before: {current.previous_content || "(new file)"}
                      </pre>
                      <pre className="p-2 rounded bg-emerald-500/5 border border-emerald-500/20 text-[11px] font-mono max-h-24 overflow-y-auto whitespace-pre-wrap">
                        After: {current.new_content || "(deleted)"}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}
