import React, { useState } from "react";
import { FolderGit2, LogOut, MessageSquare, Plus, ShieldCheck, Trash2, User as UserIcon, X } from "lucide-react";
import type { DailyUsage, Goal, Project, User } from "../types/api";

interface SidebarProps {
  user: User;
  usage: DailyUsage | null;
  projects: Project[];
  selectedProjectId: number | null;
  goals: Goal[];
  selectedGoalId: number | null;
  loadingProjects: boolean;
  onSelectProject: (id: number) => void;
  onCreateProject: (name: string, description: string) => Promise<void>;
  onDeleteProject: (id: number) => Promise<void>;
  onSelectGoal: (id: number | null) => void;
  onLogout: () => Promise<void>;
  onCloseMobile?: () => void;
}

export function Sidebar({
  user,
  usage,
  projects,
  selectedProjectId,
  goals,
  selectedGoalId,
  loadingProjects,
  onSelectProject,
  onCreateProject,
  onDeleteProject,
  onSelectGoal,
  onLogout,
  onCloseMobile,
}: SidebarProps) {
  const [showNewForm, setShowNewForm] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setCreating(true);
    try {
      await onCreateProject(name, description);
      setName("");
      setDescription("");
      setShowNewForm(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not create project.");
    } finally {
      setCreating(false);
    }
  };

  const stepRatio = usage ? Math.min(1, usage.agent_steps / Math.max(1, usage.daily_step_limit)) : 0;

  return (
    <aside className="w-64 h-full flex flex-col border-r border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 select-none">
      {/* Brand */}
      <div className="h-14 px-4 flex items-center justify-between border-b border-slate-200 dark:border-slate-800 shrink-0">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-indigo-600 text-white flex items-center justify-center shadow-sm">
            <ShieldCheck className="w-4 h-4" />
          </div>
          <div>
            <span className="font-semibold text-sm tracking-tight block leading-none">SafeCrew</span>
            <span className="text-[11px] text-slate-500 dark:text-slate-400">Supervised AI Studio</span>
          </div>
        </div>
        {onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close sidebar"
            className="lg:hidden p-1.5 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* Projects & Goal Threads */}
      <div className="flex-1 overflow-y-auto p-3 space-y-5">
        <div>
          <div className="flex items-center justify-between px-1 mb-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Projects
            </span>
            <button
              type="button"
              onClick={() => {
                setShowNewForm((v) => !v);
                setFormError(null);
              }}
              className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400 hover:text-indigo-500"
            >
              <Plus className="w-3.5 h-3.5" /> New
            </button>
          </div>

          {showNewForm && (
            <form
              onSubmit={handleCreate}
              className="mb-3 p-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-950 space-y-2"
            >
              <input
                type="text"
                required
                minLength={2}
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Project name..."
                className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              <input
                type="text"
                maxLength={200}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Short description (optional)"
                className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs focus:outline-none focus:ring-2 focus:ring-indigo-500"
              />
              {formError && <p className="text-[11px] text-rose-500">{formError}</p>}
              <div className="flex gap-1.5">
                <button
                  type="submit"
                  disabled={creating}
                  className="flex-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium py-1.5 disabled:opacity-60"
                >
                  {creating ? "Creating..." : "Create"}
                </button>
                <button
                  type="button"
                  onClick={() => setShowNewForm(false)}
                  className="px-2.5 rounded-lg border border-slate-200 dark:border-slate-700 text-xs"
                >
                  Cancel
                </button>
              </div>
            </form>
          )}

          {loadingProjects ? (
            <p className="text-xs text-slate-500 px-2 py-2">Loading projects...</p>
          ) : projects.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-300 dark:border-slate-700 p-3 text-xs text-slate-500 text-center">
              No projects yet. Click <strong>+ New</strong> to create one.
            </div>
          ) : (
            <ul className="space-y-1">
              {projects.map((p) => {
                const active = p.id === selectedProjectId;
                return (
                  <li key={p.id} className="group flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => {
                        onSelectProject(p.id);
                        onCloseMobile?.();
                      }}
                      className={`flex-1 flex items-center gap-2 px-2.5 py-2 rounded-lg text-left text-xs font-medium transition-colors truncate ${
                        active
                          ? "bg-indigo-600/10 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300 border border-indigo-500/30"
                          : "text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/70"
                      }`}
                    >
                      <FolderGit2 className="w-3.5 h-3.5 shrink-0" />
                      <span className="truncate">{p.name}</span>
                    </button>
                    {active && (
                      <button
                        type="button"
                        title="Delete project"
                        aria-label={`Delete ${p.name}`}
                        onClick={() => onDeleteProject(p.id)}
                        className="p-1.5 rounded-lg text-slate-400 hover:text-rose-500 hover:bg-rose-500/10 transition-colors"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {selectedProjectId !== null && (
          <div>
            <div className="flex items-center justify-between px-1 mb-2">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Goal Threads
              </span>
              <button
                type="button"
                onClick={() => {
                  onSelectGoal(null);
                  onCloseMobile?.();
                }}
                className="text-[11px] text-indigo-600 dark:text-indigo-400 hover:underline"
              >
                + New Goal
              </button>
            </div>
            {goals.length === 0 ? (
              <p className="text-xs text-slate-500 px-2">Start a goal in the chat bar below.</p>
            ) : (
              <ul className="space-y-1">
                {goals.map((g) => {
                  const active = g.id === selectedGoalId;
                  return (
                    <li key={g.id}>
                      <button
                        type="button"
                        onClick={() => {
                          onSelectGoal(g.id);
                          onCloseMobile?.();
                        }}
                        className={`w-full flex items-start gap-2 px-2.5 py-2 rounded-lg text-left text-xs transition-colors ${
                          active
                            ? "bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-white font-medium"
                            : "text-slate-600 dark:text-slate-400 hover:bg-slate-100/70 dark:hover:bg-slate-800/40"
                        }`}
                      >
                        <MessageSquare className="w-3.5 h-3.5 mt-0.5 shrink-0" />
                        <div className="min-w-0 flex-1">
                          <div className="truncate">{g.prompt}</div>
                          <div className="text-[10px] text-slate-400 flex items-center justify-between mt-0.5">
                            <span>{g.status}</span>
                            <span>
                              {g.steps_used}/{g.max_steps}
                            </span>
                          </div>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        )}
      </div>

      {/* User menu & daily quota */}
      <div className="p-3 border-t border-slate-200 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-950/50 space-y-2.5 shrink-0">
        {usage && (
          <div className="space-y-1">
            <div className="flex justify-between text-[11px] text-slate-500 dark:text-slate-400">
              <span>Daily Steps (UTC)</span>
              <span>
                {usage.agent_steps}/{usage.daily_step_limit}
              </span>
            </div>
            <div className="h-1.5 w-full rounded-full bg-slate-200 dark:bg-slate-800 overflow-hidden">
              <div
                className="h-full bg-indigo-600 transition-all"
                style={{ width: `${Math.round(stepRatio * 100)}%` }}
              />
            </div>
            <div className="flex justify-between text-[10px] text-slate-400">
              <span>
                Live API: {usage.live_api_calls}/{usage.daily_live_llm_limit}
              </span>
              <span>Tokens: {usage.total_tokens}</span>
            </div>
          </div>
        )}

        <div className="flex items-center justify-between gap-2 pt-1">
          <div className="flex items-center gap-2 min-w-0">
            <div className="w-7 h-7 rounded-full bg-indigo-600/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
              <UserIcon className="w-3.5 h-3.5" />
            </div>
            <div className="min-w-0">
              <div className="text-xs font-medium truncate">{user.username}</div>
              <div className="text-[10px] text-slate-500 dark:text-slate-400 truncate">{user.email}</div>
            </div>
          </div>
          <button
            type="button"
            onClick={onLogout}
            title="Log out"
            aria-label="Log out"
            className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-700 text-slate-500 hover:text-rose-500 hover:border-rose-500/40 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>
    </aside>
  );
}
