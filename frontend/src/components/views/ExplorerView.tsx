import React, { useEffect, useState } from "react";
import { FileCode, GitBranch, GitCommit, Search } from "lucide-react";
import { api } from "../../api/client";
import type { BranchInfo, CommitInfo, RepoFileContent, RepoFileNode, Repository } from "../../types";
import { MonacoCodeViewer } from "../MonacoCodeViewer";

interface ExplorerViewProps {
  repo: Repository | null;
  darkMode: boolean;
  initialFilePath?: string;
}

export const ExplorerView: React.FC<ExplorerViewProps> = ({
  repo,
  darkMode,
  initialFilePath,
}) => {
  const [files, setFiles] = useState<RepoFileNode[]>([]);
  const [filter, setFilter] = useState("");
  const [selectedFile, setSelectedFile] = useState<RepoFileContent | null>(null);
  const [branches, setBranches] = useState<BranchInfo[]>([]);
  const [commits, setCommits] = useState<CommitInfo[]>([]);
  const [loadingFile, setLoadingFile] = useState(false);

  useEffect(() => {
    if (!repo) return;
    void (async () => {
      try {
        const tree = await api.getTree(repo.id);
        setFiles(tree);
        const target = initialFilePath || tree[0]?.path;
        if (target) {
          setLoadingFile(true);
          const content = await api.getFile(repo.id, target);
          setSelectedFile(content);
          setLoadingFile(false);
        }
        const [br, cm] = await Promise.allSettled([
          api.getBranches(repo.id),
          api.getCommits(repo.id),
        ]);
        if (br.status === "fulfilled") setBranches(br.value);
        if (cm.status === "fulfilled") setCommits(cm.value);
      } catch {
        setLoadingFile(false);
      }
    })();
  }, [repo?.id, initialFilePath]);

  if (!repo) {
    return <div className="text-sm text-slate-500">Select or connect a repository first.</div>;
  }

  const openFile = async (path: string) => {
    setLoadingFile(true);
    try {
      const content = await api.getFile(repo.id, path);
      setSelectedFile(content);
    } finally {
      setLoadingFile(false);
    }
  };

  const filtered = files.filter((f) => f.path.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div className="grid lg:grid-cols-12 gap-4">
      <div className="lg:col-span-4 space-y-4">
        <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-3">
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              placeholder="Filter repository files..."
              className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
            />
          </div>
          <div className="max-h-96 overflow-y-auto space-y-1 pr-1">
            {filtered.map((f) => (
              <button
                key={f.path}
                type="button"
                onClick={() => void openFile(f.path)}
                className={`w-full text-left px-2.5 py-1.5 rounded-lg text-xs font-mono flex items-center justify-between gap-2 transition cursor-pointer ${
                  selectedFile?.path === f.path
                    ? "bg-indigo-600/15 text-indigo-400 border border-indigo-500/30"
                    : "text-slate-700 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/70"
                }`}
              >
                <span className="truncate flex items-center gap-1.5">
                  <FileCode className="w-3.5 h-3.5 shrink-0 text-slate-400" />
                  {f.path}
                </span>
                <span className="text-[10px] text-slate-500 shrink-0">{f.symbols_count} sym</span>
              </button>
            ))}
          </div>
        </div>

        <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-2.5">
          <div className="text-xs font-semibold text-slate-900 dark:text-white flex items-center gap-1.5">
            <GitBranch className="w-3.5 h-3.5 text-cyan-400" />
            Branches ({branches.length})
          </div>
          <div className="flex flex-wrap gap-1.5">
            {branches.slice(0, 8).map((b) => (
              <span
                key={b.name}
                className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[11px] font-mono text-slate-600 dark:text-slate-300"
              >
                {b.name}
              </span>
            ))}
          </div>
          <div className="text-xs font-semibold text-slate-900 dark:text-white flex items-center gap-1.5 pt-2">
            <GitCommit className="w-3.5 h-3.5 text-indigo-400" />
            Recent Commits
          </div>
          <div className="space-y-1.5 max-h-40 overflow-y-auto">
            {commits.slice(0, 6).map((c) => (
              <div key={c.sha} className="text-[11px] border-l-2 border-indigo-500/40 pl-2">
                <div className="text-slate-800 dark:text-slate-200 truncate">{c.message}</div>
                <div className="text-slate-500 font-mono">
                  {c.sha.slice(0, 7)} · {c.author}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="lg:col-span-8 space-y-4">
        {loadingFile ? (
          <div className="p-8 text-center text-xs text-slate-400">Loading source file...</div>
        ) : selectedFile ? (
          <>
            <MonacoCodeViewer
              code={selectedFile.content}
              language={selectedFile.language}
              fileName={selectedFile.path}
              height="460px"
              darkMode={darkMode}
            />
            <div className="grid sm:grid-cols-2 gap-4">
              <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-white mb-2">
                  Extracted AST Symbols ({selectedFile.symbols.length})
                </h3>
                <div className="space-y-1.5 max-h-44 overflow-y-auto">
                  {selectedFile.symbols.map((s, i) => (
                    <div key={`${s.name}-${i}`} className="text-xs font-mono flex justify-between text-slate-600 dark:text-slate-300">
                      <span className="truncate">{s.name}</span>
                      <span className="text-slate-500 shrink-0">
                        {s.kind} L{s.start_line}-{s.end_line}
                      </span>
                    </div>
                  ))}
                  {selectedFile.symbols.length === 0 && (
                    <div className="text-xs text-slate-500">No function/class symbols extracted.</div>
                  )}
                </div>
              </div>
              <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
                <h3 className="text-xs font-semibold text-slate-900 dark:text-white mb-2">
                  Module Imports ({selectedFile.imports.length})
                </h3>
                <div className="flex flex-wrap gap-1.5 max-h-44 overflow-y-auto">
                  {selectedFile.imports.map((imp) => (
                    <span
                      key={imp}
                      className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[11px] font-mono text-slate-700 dark:text-slate-300"
                    >
                      {imp}
                    </span>
                  ))}
                  {selectedFile.imports.length === 0 && (
                    <div className="text-xs text-slate-500">No imports detected.</div>
                  )}
                </div>
              </div>
            </div>
          </>
        ) : (
          <div className="p-8 text-center text-xs text-slate-500">Select a file from the repository tree.</div>
        )}
      </div>
    </div>
  );
};
