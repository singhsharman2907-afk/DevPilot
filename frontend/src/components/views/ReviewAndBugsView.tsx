import React, { useEffect, useState } from "react";
import { AlertTriangle, Bug, CheckCircle2, ShieldAlert, Wrench } from "lucide-react";
import { api } from "../../api/client";
import type { CodeReview, RepoFileNode, Repository, Severity } from "../../types";

interface ReviewAndBugsViewProps {
  mode: "review" | "bugs";
  repo: Repository | null;
  onOpenFileInExplorer: (path: string) => void;
}

const SEVERITY_STYLES: Record<Severity, string> = {
  Critical: "bg-rose-500/15 text-rose-400 border-rose-500/30",
  High: "bg-orange-500/15 text-orange-400 border-orange-500/30",
  Medium: "bg-amber-500/15 text-amber-400 border-amber-500/30",
  Low: "bg-sky-500/15 text-sky-400 border-sky-500/30",
  Informational: "bg-slate-500/15 text-slate-400 border-slate-500/30",
};

export const ReviewAndBugsView: React.FC<ReviewAndBugsViewProps> = ({
  mode,
  repo,
  onOpenFileInExplorer,
}) => {
  const [scope, setScope] = useState<"repository" | "file" | "function">("repository");
  const [files, setFiles] = useState<RepoFileNode[]>([]);
  const [targetPath, setTargetPath] = useState("");
  const [targetSymbol, setTargetSymbol] = useState("");
  const [reviews, setReviews] = useState<CodeReview[]>([]);
  const [activeReview, setActiveReview] = useState<CodeReview | null>(null);
  const [severityFilter, setSeverityFilter] = useState<string>("ALL");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!repo) return;
    void (async () => {
      try {
        const [tree, revs] = await Promise.all([api.getTree(repo.id), api.listReviews(repo.id)]);
        setFiles(tree);
        const filteredRevs = revs.filter((r) => r.mode === mode);
        setReviews(filteredRevs);
        setActiveReview(filteredRevs[0] || null);
      } catch {
        // ignore initial fetch issues
      }
    })();
  }, [repo?.id, mode]);

  if (!repo) {
    return <div className="text-sm text-slate-500">Select or connect a repository first.</div>;
  }

  const runAnalysis = async () => {
    setRunning(true);
    setError("");
    try {
      const payload = {
        scope,
        target_path: scope === "repository" ? "" : targetPath,
        target_symbol: scope === "function" ? targetSymbol : "",
      };
      const created =
        mode === "bugs" ? await api.runBugs(repo.id, payload) : await api.runReview(repo.id, payload);
      setReviews((prev) => [created, ...prev]);
      setActiveReview(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Analysis failed");
    } finally {
      setRunning(false);
    }
  };

  const visibleFindings = (activeReview?.findings || []).filter(
    (f) => severityFilter === "ALL" || f.severity === severityFilter
  );

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
            {mode === "bugs" ? (
              <Bug className="w-5 h-5 text-rose-400" />
            ) : (
              <ShieldAlert className="w-5 h-5 text-indigo-400" />
            )}
            {mode === "bugs" ? "Bug & Vulnerability Analysis" : "AI Code Review"}
          </h1>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Distinguishes deterministic <strong>Static Analysis</strong> findings from <strong>AI Agent</strong> insights.
          </p>
        </div>
      </div>

      <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 flex flex-wrap items-end gap-3">
        <div>
          <label className="block text-[11px] font-medium text-slate-500 mb-1">Scope</label>
          <select
            value={scope}
            onChange={(e) => setScope(e.target.value as "repository" | "file" | "function")}
            className="px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
          >
            <option value="repository">Repository-wide</option>
            <option value="file">Single File</option>
            <option value="function">Function / Symbol</option>
          </select>
        </div>

        {scope !== "repository" && (
          <div className="min-w-[220px] flex-1">
            <label className="block text-[11px] font-medium text-slate-500 mb-1">Target File</label>
            <select
              value={targetPath}
              onChange={(e) => setTargetPath(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs font-mono text-slate-900 dark:text-white"
            >
              <option value="">Select file...</option>
              {files.map((f) => (
                <option key={f.path} value={f.path}>
                  {f.path}
                </option>
              ))}
            </select>
          </div>
        )}

        {scope === "function" && (
          <div className="min-w-[180px]">
            <label className="block text-[11px] font-medium text-slate-500 mb-1">Function Name</label>
            <input
              type="text"
              value={targetSymbol}
              onChange={(e) => setTargetSymbol(e.target.value)}
              placeholder="e.g. authenticate_user"
              className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs font-mono text-slate-900 dark:text-white"
            />
          </div>
        )}

        <button
          type="button"
          onClick={() => void runAnalysis()}
          disabled={running || (scope !== "repository" && !targetPath)}
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white cursor-pointer"
        >
          {running
            ? "Scanning..."
            : mode === "bugs"
              ? "Run Bug Detection Agent"
              : "Run Code Review Agent"}
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {activeReview ? (
        <div className="grid lg:grid-cols-12 gap-4">
          <div className="lg:col-span-4 space-y-3">
            <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-slate-500">Quality Score</span>
                <span className="text-2xl font-bold text-indigo-500">{activeReview.quality_score}/100</span>
              </div>
              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                {activeReview.summary}
              </p>
            </div>

            <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-2">
              <div className="text-xs font-semibold text-slate-900 dark:text-white">Review History</div>
              <div className="space-y-1.5 max-h-64 overflow-y-auto">
                {reviews.map((r) => (
                  <button
                    key={r.id}
                    type="button"
                    onClick={() => setActiveReview(r)}
                    className={`w-full text-left p-2 rounded-lg text-xs border transition cursor-pointer ${
                      activeReview.id === r.id
                        ? "bg-indigo-600/10 border-indigo-500/40 text-indigo-400"
                        : "border-transparent hover:bg-slate-100 dark:hover:bg-slate-800/60 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    <div className="font-medium truncate">
                      {r.scope}: {r.target_path || "Repository-wide"}
                    </div>
                    <div className="text-[11px] text-slate-500">
                      {r.findings.length} findings · Score {r.quality_score}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          </div>

          <div className="lg:col-span-8 space-y-3">
            <div className="flex flex-wrap items-center gap-1.5">
              {["ALL", "Critical", "High", "Medium", "Low", "Informational"].map((sev) => (
                <button
                  key={sev}
                  type="button"
                  onClick={() => setSeverityFilter(sev)}
                  className={`px-2.5 py-1 rounded-lg text-xs font-medium cursor-pointer ${
                    severityFilter === sev
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 dark:bg-slate-900 text-slate-600 dark:text-slate-300"
                  }`}
                >
                  {sev}
                </button>
              ))}
            </div>

            {visibleFindings.length === 0 ? (
              <div className="p-8 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 text-center space-y-2">
                <CheckCircle2 className="w-8 h-8 text-emerald-400 mx-auto" />
                <div className="text-sm font-medium text-slate-900 dark:text-white">
                  No findings match this filter
                </div>
              </div>
            ) : (
              visibleFindings.map((f) => (
                <div
                  key={f.id}
                  className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${SEVERITY_STYLES[f.severity]}`}>
                        {f.severity}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                          f.source === "static_analysis"
                            ? "bg-cyan-500/10 text-cyan-400 border border-cyan-500/20"
                            : "bg-purple-500/10 text-purple-400 border border-purple-500/20"
                        }`}
                      >
                        {f.source === "static_analysis" ? "Confirmed Static Analysis" : "AI Potential Issue"}
                      </span>
                    </div>
                    {f.file_path && (
                      <button
                        type="button"
                        onClick={() => onOpenFileInExplorer(f.file_path)}
                        className="text-xs font-mono text-indigo-400 hover:underline cursor-pointer"
                      >
                        {f.file_path}:{f.start_line}
                      </button>
                    )}
                  </div>
                  <div className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-1.5">
                    <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />
                    {f.title}
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{f.description}</p>
                  {f.evidence && (
                    <pre className="p-2.5 rounded-lg bg-slate-950 text-slate-300 text-xs font-mono overflow-x-auto">
                      {f.evidence}
                    </pre>
                  )}
                  {f.suggested_fix && (
                    <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-300 flex items-start gap-2">
                      <Wrench className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                      <span>{f.suggested_fix}</span>
                    </div>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      ) : (
        <div className="p-8 rounded-xl border border-dashed border-slate-300 dark:border-slate-800 text-center text-xs text-slate-500">
          Run an analysis above to inspect static findings, security checks, and AI review suggestions.
        </div>
      )}
    </div>
  );
};
