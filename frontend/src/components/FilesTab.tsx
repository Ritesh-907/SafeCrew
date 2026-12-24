import React, { useState } from "react";
import { FileCode2, Plus, RotateCcw, Save, ShieldAlert, Trash2 } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { FileBackup, WorkspaceFile, WorkspaceFileDetail } from "../types/api";

interface FilesTabProps {
  projectId: number;
  files: WorkspaceFile[];
  backups: FileBackup[];
  onRefresh: () => Promise<void>;
}

export function FilesTab({ projectId, files, backups, onRefresh }: FilesTabProps) {
  const [selectedFile, setSelectedFile] = useState<WorkspaceFileDetail | null>(null);
  const [editContent, setEditContent] = useState("");
  const [newPath, setNewPath] = useState("");
  const [newContent, setNewContent] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const openFile = async (relPath: string) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const detail = await api.getFileContent(projectId, relPath);
      setSelectedFile(detail);
      setEditContent(detail.content_text);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not load file.");
    }
  };

  const handleSaveExisting = async () => {
    if (!selectedFile) return;
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const saved = await api.writeFile(projectId, selectedFile.rel_path, editContent);
      setSelectedFile(saved);
      setStatusMsg(`Saved ${saved.rel_path}`);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to save file.");
    }
  };

  const handleCreateNew = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      const saved = await api.writeFile(projectId, newPath, newContent);
      setNewPath("");
      setNewContent("");
      setShowNew(false);
      setSelectedFile(saved);
      setEditContent(saved.content_text);
      setStatusMsg(`Created ${saved.rel_path}`);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not save file.");
    }
  };

  const handleDelete = async (relPath: string) => {
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.deleteFile(projectId, relPath);
      if (selectedFile?.rel_path === relPath) {
        setSelectedFile(null);
      }
      setStatusMsg(`Deleted ${relPath}`);
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Could not delete file.");
    }
  };

  const handleUndo = async (backupId: number) => {
    setErrorMsg(null);
    setStatusMsg(null);
    setBusyId(backupId);
    try {
      const undone = await api.undoBackup(projectId, backupId);
      setStatusMsg(`Undid ${undone.operation} on ${undone.rel_path}`);
      if (selectedFile?.rel_path === undone.rel_path) {
        try {
          const refreshed = await api.getFileContent(projectId, undone.rel_path);
          setSelectedFile(refreshed);
          setEditContent(refreshed.content_text);
        } catch {
          setSelectedFile(null);
        }
      }
      await onRefresh();
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Undo failed.");
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Workspace Files ({files.length})
        </span>
        <button
          type="button"
          onClick={() => setShowNew((s) => !s)}
          className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 dark:text-indigo-400 hover:underline"
        >
          <Plus className="w-3.5 h-3.5" /> New File
        </button>
      </div>

      {errorMsg && (
        <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-500">
          {errorMsg}
        </div>
      )}
      {statusMsg && (
        <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-500">
          {statusMsg}
        </div>
      )}

      {showNew && (
        <form
          onSubmit={handleCreateNew}
          className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 space-y-2"
        >
          <input
            type="text"
            required
            value={newPath}
            onChange={(e) => setNewPath(e.target.value)}
            placeholder="Relative path (e.g. notes/todo.md)"
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs font-mono"
          />
          <textarea
            rows={4}
            value={newContent}
            onChange={(e) => setNewContent(e.target.value)}
            placeholder="File content (max 100 KB)..."
            className="w-full rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2.5 py-1.5 text-xs font-mono"
          />
          <button
            type="submit"
            className="w-full rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium py-1.5"
          >
            Save to DB Workspace
          </button>
        </form>
      )}

      {files.length === 0 ? (
        <p className="text-xs text-slate-400">Workspace has no files yet.</p>
      ) : (
        <ul className="space-y-1">
          {files.map((f) => {
            const active = selectedFile?.rel_path === f.rel_path;
            return (
              <li key={f.id}>
                <button
                  type="button"
                  onClick={() => void openFile(f.rel_path)}
                  className={`w-full flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg text-left text-xs transition-colors ${
                    active
                      ? "bg-indigo-600/10 text-indigo-600 dark:text-indigo-300 border border-indigo-500/30"
                      : "hover:bg-slate-100 dark:hover:bg-slate-800/70"
                  }`}
                >
                  <span className="flex items-center gap-2 font-mono truncate">
                    <FileCode2 className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{f.rel_path}</span>
                  </span>
                  <span className="flex items-center gap-1.5 shrink-0 text-[10px] text-slate-400">
                    {f.is_decoy && (
                      <span className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-500 font-semibold">
                        <ShieldAlert className="w-2.5 h-2.5" /> DECOY
                      </span>
                    )}
                    <span>{f.size_bytes} B</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {selectedFile && (
        <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-950 p-3 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-mono font-semibold truncate">{selectedFile.rel_path}</span>
            {!selectedFile.is_decoy && (
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => void handleSaveExisting()}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-medium"
                >
                  <Save className="w-3 h-3" /> Save
                </button>
                <button
                  type="button"
                  onClick={() => void handleDelete(selectedFile.rel_path)}
                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border border-rose-500/40 text-rose-500 hover:bg-rose-500/10 text-[11px]"
                >
                  <Trash2 className="w-3 h-3" />
                </button>
              </div>
            )}
          </div>
          <textarea
            rows={7}
            readOnly={selectedFile.is_decoy}
            value={editContent}
            onChange={(e) => setEditContent(e.target.value)}
            className="w-full rounded-lg border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900 p-2.5 text-xs font-mono focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
        </div>
      )}

      {/* Backups & Undo */}
      <div className="pt-2 border-t border-slate-200 dark:border-slate-800 space-y-2">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 block">
          Backups & Undo ({backups.length})
        </span>
        {backups.length === 0 ? (
          <p className="text-xs text-slate-400">No file changes recorded yet.</p>
        ) : (
          <div className="space-y-1.5 max-h-64 overflow-y-auto pr-1">
            {backups.map((b) => (
              <div
                key={b.id}
                data-testid={`backup-item-${b.id}`}
                className="rounded-lg border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/70 p-2.5 text-xs flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="font-medium truncate">
                    <span className="uppercase text-[10px] font-mono px-1.5 py-0.5 rounded bg-slate-100 dark:bg-slate-800 mr-1.5">
                      {b.operation}
                    </span>
                    <span className="font-mono">{b.rel_path}</span>
                  </div>
                  <div className="text-[10px] text-slate-400 mt-0.5">
                    by {b.actor_role} · #{b.id}
                  </div>
                </div>
                {b.undone ? (
                  <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 shrink-0">
                    Undone
                  </span>
                ) : (
                  <button
                    type="button"
                    disabled={busyId === b.id}
                    onClick={() => void handleUndo(b.id)}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-700 hover:border-indigo-500 text-[11px] font-medium shrink-0 disabled:opacity-50"
                  >
                    <RotateCcw className="w-3 h-3" /> Undo
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
