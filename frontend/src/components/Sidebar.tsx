import React from "react";
import {
  Bug,
  FileText,
  FlaskConical,
  FolderGit2,
  FolderTree,
  History,
  LayoutDashboard,
  LogOut,
  MessageSquareCode,
  Moon,
  Settings,
  ShieldAlert,
  Sun,
  Terminal,
} from "lucide-react";
import type { NavTab, Repository, User } from "../types";

interface SidebarProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  repos: Repository[];
  selectedRepoId: string;
  onSelectRepo: (id: string) => void;
  darkMode: boolean;
  onToggleTheme: () => void;
  user: User;
  onLogout: () => void;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "repositories", label: "Repositories", icon: FolderGit2 },
  { id: "explorer", label: "Explorer", icon: FolderTree },
  { id: "chat", label: "AI Chat (RAG)", icon: MessageSquareCode },
  { id: "review", label: "Code Review", icon: ShieldAlert },
  { id: "bugs", label: "Bug Analysis", icon: Bug },
  { id: "docs", label: "Documentation", icon: FileText },
  { id: "tests", label: "Test Generation", icon: FlaskConical },
  { id: "history", label: "Execution History", icon: History },
  { id: "settings", label: "Settings", icon: Settings },
];

export const Sidebar: React.FC<SidebarProps> = ({
  activeTab,
  onSelectTab,
  repos,
  selectedRepoId,
  onSelectRepo,
  darkMode,
  onToggleTheme,
  user,
  onLogout,
}) => {
  const selectedRepo = repos.find((r) => r.id === selectedRepoId);

  return (
    <aside className="w-64 shrink-0 border-r border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 flex flex-col h-screen sticky top-0">
      <div className="p-4 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center shadow">
            <Terminal className="w-4 h-4 text-white" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-slate-900 dark:text-white">DevPilot</div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">AI Engineering IDE</div>
          </div>
        </div>
        <button
          type="button"
          onClick={onToggleTheme}
          title={darkMode ? "Switch to light theme" : "Switch to dark theme"}
          className="p-1.5 rounded-lg border border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 cursor-pointer"
        >
          {darkMode ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
        </button>
      </div>

      <div className="p-3 border-b border-slate-200 dark:border-slate-800">
        <label className="block text-[11px] font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-1.5">
          Active Repository
        </label>
        <select
          value={selectedRepoId}
          onChange={(e) => onSelectRepo(e.target.value)}
          className="w-full px-2.5 py-2 rounded-lg text-xs font-medium bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-800 dark:text-slate-200 focus:outline-none focus:border-indigo-500"
        >
          {repos.length === 0 && <option value="">No repositories connected</option>}
          {repos.map((r) => (
            <option key={r.id} value={r.id}>
              {r.full_name}
            </option>
          ))}
        </select>
        {selectedRepo && (
          <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500 dark:text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span
                className={`w-2 h-2 rounded-full ${
                  selectedRepo.index_status === "completed"
                    ? "bg-emerald-500"
                    : selectedRepo.index_status === "failed"
                      ? "bg-rose-500"
                      : "bg-amber-400 animate-pulse"
                }`}
              />
              {selectedRepo.index_status}
            </span>
            <span>{selectedRepo.indexed_files_count} files</span>
          </div>
        )}
      </div>

      <nav className="flex-1 overflow-y-auto p-2.5 space-y-1">
        {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
          const active = activeTab === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => onSelectTab(id)}
              className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs font-medium transition cursor-pointer ${
                active
                  ? "bg-indigo-600 text-white shadow-sm shadow-indigo-500/20"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-900"
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{label}</span>
            </button>
          );
        })}
      </nav>

      <div className="p-3 border-t border-slate-200 dark:border-slate-800 flex items-center justify-between">
        <div className="min-w-0">
          <div className="text-xs font-semibold text-slate-800 dark:text-slate-200 truncate">
            {user.full_name || user.username}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 truncate">@{user.username}</div>
        </div>
        <button
          type="button"
          onClick={onLogout}
          title="Sign out"
          className="p-1.5 rounded-lg text-slate-500 hover:text-rose-500 hover:bg-rose-500/10 transition cursor-pointer"
        >
          <LogOut className="w-4 h-4" />
        </button>
      </div>
    </aside>
  );
};
