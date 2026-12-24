import React, { useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import type { StandupReport, TaskItem } from "../types/api";

interface TasksTabProps {
  tasks: TaskItem[];
  standup: StandupReport | null;
  loading: boolean;
  onCreateTask: (title: string, description: string, targetFile: string) => Promise<void>;
  onUpdateTaskStatus: (taskId: number, status: TaskItem["status"]) => Promise<void>;
  onRefreshStandup: () => Promise<void>;
}

const COLUMNS: { key: TaskItem["status"]; label: string; dot: string }[] = [
  { key: "todo", label: "To do", dot: "bg-slate-400" },
  { key: "doing", label: "Doing", dot: "bg-amber-500" },
  { key: "review", label: "Review", dot: "bg-sky-500" },
  { key: "done", label: "Done", dot: "bg-emerald-500" },
];

export function TasksTab({
  tasks,
  standup,
  loading,
  onCreateTask,
  onUpdateTaskStatus,
  onRefreshStandup,
}: TasksTabProps) {
  const [showAdd, setShowAdd] = useState(false);
  const [title, setTitle] = useState("");
  const [targetFile, setTargetFile] = useState("");
  const [description, setDescription] = useState("");
  const [err, setErr] = useState<string | null>(null);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await onCreateTask(title, description, targetFile);
      setTitle("");
      setTargetFile("");
      setDescription("");
      setShowAdd(false);
    } catch (error) {
      setErr(error instanceof Error ? error.message : "Failed to create task.");
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Task Board ({tasks.length})
        </span>
        <button
          type="button"
          onClick={() => setShowAdd((s) => !s)}
          className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400 hover:underline"
        >
          <Plus className="w-3.5 h-3.5" /> Add Task
        </button>
      </div>

      {showAdd && (
        <form
          onSubmit={handleAdd}
          className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 space-y-2"
        >
          <input
            type="text"
            required
            minLength={2}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Task title"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
          />
          <input
            type="text"
            value={targetFile}
            onChange={(e) => setTargetFile(e.target.value)}
            placeholder="Target file (optional, e.g. app.py)"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs font-mono"
          />
          <input
            type="text"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Short description"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs"
          />
          {err && <p className="text-[11px] text-rose-500">{err}</p>}
          <button
            type="submit"
            className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium py-1.5"
          >
            Save Task
          </button>
        </form>
      )}

      {loading ? (
        <div className="h-28 rounded-xl bg-slate-200/60 dark:bg-slate-800/50 animate-pulse" />
      ) : (
        <div className="space-y-3">
          {COLUMNS.map((col) => {
            const list = tasks.filter((t) => t.status === col.key);
            return (
              <div
                key={col.key}
                className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 p-2.5"
              >
                <div className="flex items-center justify-between mb-2">
                  <div className="flex items-center gap-2 text-xs font-semibold">
                    <span className={`w-2 h-2 rounded-full ${col.dot}`} />
                    <span>{col.label}</span>
                  </div>
                  <span className="text-[11px] font-mono text-slate-400">{list.length}</span>
                </div>
                {list.length === 0 ? (
                  <p className="text-[11px] text-slate-400 px-1">No tasks</p>
                ) : (
                  <div className="space-y-2">
                    {list.map((t) => (
                      <div
                        key={t.id}
                        className="rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 p-2 text-xs space-y-1"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-medium text-slate-800 dark:text-slate-200">
                            #{t.id} {t.title}
                          </span>
                          <select
                            aria-label={`Status for task ${t.id}`}
                            value={t.status}
                            onChange={(e) => void onUpdateTaskStatus(t.id, e.target.value as TaskItem["status"])}
                            className="rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-[11px] px-1 py-0.5"
                          >
                            <option value="todo">To do</option>
                            <option value="doing">Doing</option>
                            <option value="review">Review</option>
                            <option value="done">Done</option>
                          </select>
                        </div>
                        {t.target_file && (
                          <div className="text-[11px] font-mono text-slate-500">{t.target_file}</div>
                        )}
                        {t.reviewer_note && (
                          <div className="text-[11px] text-amber-600 dark:text-amber-300 bg-amber-500/10 rounded px-2 py-1">
                            Reviewer: {t.reviewer_note}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Stand-Up Report */}
      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-3 space-y-2.5">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold">Stand-Up Report</span>
          <button
            type="button"
            onClick={() => void onRefreshStandup()}
            className="inline-flex items-center gap-1 text-[11px] text-indigo-500 hover:underline"
          >
            <RefreshCw className="w-3 h-3" /> Refresh
          </button>
        </div>
        {!standup ? (
          <p className="text-xs text-slate-400">Stand-up report unavailable.</p>
        ) : (
          <div className="space-y-2 text-xs">
            <div>
              <div className="font-semibold text-emerald-600 dark:text-emerald-400 mb-0.5">Done</div>
              <ul className="list-disc pl-4 space-y-0.5 text-slate-600 dark:text-slate-300">
                {standup.done.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="font-semibold text-amber-600 dark:text-amber-400 mb-0.5">Stuck</div>
              <ul className="list-disc pl-4 space-y-0.5 text-slate-600 dark:text-slate-300">
                {standup.stuck.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
            <div>
              <div className="font-semibold text-indigo-600 dark:text-indigo-400 mb-0.5">Suggestions</div>
              <ul className="list-disc pl-4 space-y-0.5 text-slate-600 dark:text-slate-300">
                {standup.suggestions.map((item, idx) => (
                  <li key={idx}>{item}</li>
                ))}
              </ul>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
