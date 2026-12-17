import React, { useState } from "react";
import { Cpu, FileCode2, GitBranch, Layers, Network, RefreshCw, Sparkles, Star } from "lucide-react";
import { api } from "../../api/client";
import type { NavTab, RepoAnalysis, Repository } from "../../types";

interface OverviewViewProps {
  repo: Repository | null;
  onNavigate: (tab: NavTab) => void;
  onRefreshRepo: () => void;
}

export const OverviewView: React.FC<OverviewViewProps> = ({ repo, onNavigate, onRefreshRepo }) => {
  const [analysis, setAnalysis] = useState<RepoAnalysis | null>(repo?.architecture_summary || null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  React.useEffect(() => {
    setAnalysis(repo?.architecture_summary || null);
  }, [repo?.id, repo?.architecture_summary]);

  if (!repo) {
    return (
      <div className="p-8 max-w-3xl mx-auto text-center space-y-4">
        <div className="w-14 h-14 mx-auto rounded-2xl bg-indigo-500/10 border border-indigo-500/30 flex items-center justify-center">
          <Sparkles className="w-7 h-7 text-indigo-400" />
        </div>
        <h2 className="text-xl font-bold text-slate-900 dark:text-white">Welcome to DevPilot</h2>
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Connect a GitHub repository to unlock repository-aware RAG chat, AST code exploration,
          static + AI code reviews, bug detection, documentation, and unit test generation.
        </p>
        <button
          type="button"
          onClick={() => onNavigate("repositories")}
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-sm font-medium cursor-pointer"
        >
          Connect a Repository
        </button>
      </div>
    );
  }

  const runAnalysis = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await api.analyzeRepo(repo.id);
      setAnalysis(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to analyze architecture");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900 dark:text-white">{repo.full_name}</h1>
          <p className="text-sm text-slate-600 dark:text-slate-400 mt-0.5">
            {repo.description || "No description provided"}
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            type="button"
            onClick={onRefreshRepo}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-slate-200 dark:border-slate-800 text-xs font-medium text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-900 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Sync &amp; Re-index
          </button>
          <button
            type="button"
            onClick={runAnalysis}
            disabled={loading}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-medium text-white cursor-pointer"
          >
            <Cpu className="w-3.5 h-3.5" />
            {loading ? "Analyzing Architecture..." : "Run Architecture Agent"}
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Indexed Files</span>
            <FileCode2 className="w-4 h-4 text-indigo-400" />
          </div>
          <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">
            {repo.indexed_files_count}
          </div>
          <div className="text-[11px] text-slate-500 mt-1">{repo.indexed_chunks_count} AST chunks</div>
        </div>
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Default Branch</span>
            <GitBranch className="w-4 h-4 text-cyan-400" />
          </div>
          <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2 font-mono">
            {repo.default_branch}
          </div>
          <div className="text-[11px] text-slate-500 mt-1 font-mono">
            {repo.last_commit_sha ? repo.last_commit_sha.slice(0, 8) : "pending sync"}
          </div>
        </div>
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Primary Language</span>
            <Layers className="w-4 h-4 text-emerald-400" />
          </div>
          <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">{repo.language}</div>
          <div className="text-[11px] text-slate-500 mt-1">
            {repo.is_private ? "Private repository" : "Public repository"}
          </div>
        </div>
        <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>GitHub Stars</span>
            <Star className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">{repo.stars_count}</div>
          <div className="text-[11px] text-slate-500 mt-1">{repo.forks_count} forks</div>
        </div>
      </div>

      {error && (
        <div className="p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {analysis ? (
        <div className="space-y-4">
          <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-2">
                <Network className="w-4 h-4 text-indigo-400" />
                Architecture Overview
              </h2>
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-500/10 text-indigo-400 border border-indigo-500/20">
                {analysis.generated_by}
              </span>
            </div>
            <p className="text-sm text-slate-700 dark:text-slate-300 leading-relaxed whitespace-pre-wrap">
              {analysis.overview}
            </p>
            {analysis.tech_stack.length > 0 && (
              <div className="flex flex-wrap gap-1.5 pt-1">
                {analysis.tech_stack.map((tech) => (
                  <span
                    key={tech}
                    className="px-2 py-0.5 rounded-md text-xs font-mono bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300"
                  >
                    {tech}
                  </span>
                ))}
              </div>
            )}
          </div>

          <div className="grid md:grid-cols-2 gap-4">
            <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Major Modules</h3>
              <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
                {analysis.modules.map((mod) => (
                  <div
                    key={mod.name}
                    className="p-3 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800"
                  >
                    <div className="text-xs font-semibold text-indigo-500 dark:text-indigo-400 font-mono">
                      {mod.name}
                    </div>
                    <div className="text-xs text-slate-600 dark:text-slate-300 mt-1">
                      {mod.responsibility}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-1.5 font-mono truncate">
                      {mod.key_files.join(", ")}
                    </div>
                  </div>
                ))}
              </div>
            </div>

            <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-3">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-white">
                Mermaid Architecture Diagram &amp; Edges ({analysis.dependency_edges.length})
              </h3>
              <pre className="p-3 rounded-lg bg-slate-950 text-cyan-300 text-xs font-mono overflow-x-auto max-h-80">
                {analysis.architecture_diagram_mermaid}
              </pre>
            </div>
          </div>
        </div>
      ) : (
        <div className="p-6 rounded-xl border border-dashed border-slate-300 dark:border-slate-800 text-center space-y-2">
          <p className="text-sm text-slate-600 dark:text-slate-400">
            Click <strong>Run Architecture Agent</strong> to inspect modules, entry points, and dependency graphs.
          </p>
        </div>
      )}
    </div>
  );
};
