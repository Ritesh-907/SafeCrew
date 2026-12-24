import React from "react";
import { Clock, FileCode2, ListTodo, Shield, X } from "lucide-react";
import type {
  AgentState,
  DashboardStats,
  FileBackup,
  HashVerifyResult,
  ReplayEvent,
  StandupReport,
  TaskItem,
  WorkspaceFile,
} from "../types/api";
import { FilesTab } from "./FilesTab";
import { SecurityTab } from "./SecurityTab";
import { TasksTab } from "./TasksTab";
import { TimelineTab } from "./TimelineTab";

export type InspectorTab = "tasks" | "files" | "timeline" | "security";

interface RightPanelProps {
  projectId: number | null;
  activeTab: InspectorTab;
  onSelectTab: (tab: InspectorTab) => void;
  onClose: () => void;
  loading: boolean;
  tasks: TaskItem[];
  standup: StandupReport | null;
  files: WorkspaceFile[];
  backups: FileBackup[];
  replayEvents: ReplayEvent[];
  hashVerify: HashVerifyResult | null;
  dashboard: DashboardStats | null;
  agents: AgentState[];
  decoys: WorkspaceFile[];
  onCreateTask: (title: string, description: string, targetFile: string) => Promise<void>;
  onUpdateTaskStatus: (taskId: number, status: TaskItem["status"]) => Promise<void>;
  onRefreshStandup: () => Promise<void>;
  onRefreshAll: () => Promise<void>;
}

const TABS: { id: InspectorTab; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { id: "tasks", label: "Tasks", icon: ListTodo },
  { id: "files", label: "Files", icon: FileCode2 },
  { id: "timeline", label: "Timeline", icon: Clock },
  { id: "security", label: "Security", icon: Shield },
];

export function RightPanel(props: RightPanelProps) {
  const { projectId, activeTab, onSelectTab, onClose } = props;

  return (
    <aside className="w-full sm:w-96 h-full flex flex-col border-l border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
      <div className="h-12 px-2 flex items-center justify-between border-b border-slate-200 dark:border-slate-800 shrink-0">
        <div className="flex items-center gap-1 overflow-x-auto">
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => onSelectTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium transition-colors whitespace-nowrap ${
                  active
                    ? "bg-indigo-600/10 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300"
                    : "text-slate-500 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
        <button
          type="button"
          onClick={onClose}
          title="Collapse panel"
          aria-label="Collapse right panel"
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-3.5">
        {projectId === null ? (
          <p className="text-xs text-slate-400 text-center py-8">Select a project to inspect Tasks, Files, Timeline, and Security.</p>
        ) : activeTab === "tasks" ? (
          <TasksTab
            tasks={props.tasks}
            standup={props.standup}
            loading={props.loading}
            onCreateTask={props.onCreateTask}
            onUpdateTaskStatus={props.onUpdateTaskStatus}
            onRefreshStandup={props.onRefreshStandup}
          />
        ) : activeTab === "files" ? (
          <FilesTab
            projectId={projectId}
            files={props.files}
            backups={props.backups}
            onRefresh={props.onRefreshAll}
          />
        ) : activeTab === "timeline" ? (
          <TimelineTab
            projectId={projectId}
            events={props.replayEvents}
            hashVerify={props.hashVerify}
            onRefresh={props.onRefreshAll}
          />
        ) : (
          <SecurityTab
            projectId={projectId}
            dashboard={props.dashboard}
            agents={props.agents}
            decoys={props.decoys}
            onRefresh={props.onRefreshAll}
          />
        )}
      </div>
    </aside>
  );
}
