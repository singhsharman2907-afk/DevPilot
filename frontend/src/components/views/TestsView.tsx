import React, { useEffect, useState } from "react";
import { FlaskConical, ShieldCheck } from "lucide-react";
import { api } from "../../api/client";
import type { GeneratedTest, RepoFileNode, Repository } from "../../types";
import { MonacoCodeViewer } from "../MonacoCodeViewer";

interface TestsViewProps {
  repo: Repository | null;
  darkMode: boolean;
}

export const TestsView: React.FC<TestsViewProps> = ({ repo, darkMode }) => {
  const [files, setFiles] = useState<RepoFileNode[]>([]);
  const [filePath, setFilePath] = useState("");
  const [functionName, setFunctionName] = useState("");
  const [tests, setTests] = useState<GeneratedTest[]>([]);
  const [activeTest, setActiveTest] = useState<GeneratedTest | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!repo) return;
    void (async () => {
      try {
        const [tree, list] = await Promise.all([api.getTree(repo.id), api.listTests(repo.id)]);
        const codeFiles = tree.filter((f) =>
          ["python", "javascript", "typescript", "tsx"].includes(f.language)
        );
        setFiles(codeFiles);
        if (codeFiles[0]) setFilePath(codeFiles[0].path);
        setTests(list);
        setActiveTest(list[0] || null);
      } catch {
        // ignore
      }
    })();
  }, [repo?.id]);

  if (!repo) {
    return <div className="text-sm text-slate-500">Select or connect a repository first.</div>;
  }

  const handleGenerate = async () => {
    if (!filePath) return;
    setLoading(true);
    setError("");
    try {
      const created = await api.generateTests(repo.id, {
        file_path: filePath,
        function_name: functionName,
      });
      setTests((prev) => [created, ...prev]);
      setActiveTest(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Test generation failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <FlaskConical className="w-5 h-5 text-cyan-400" />
          Unit Test Generation Agent
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
          Generates pytest, Vitest, or Jest suites covering normal, boundary, invalid, exception, and mocked cases.
        </p>
      </div>

      <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-300 flex items-center gap-2">
        <ShieldCheck className="w-4 h-4 shrink-0" />
        Security boundary: Generated tests are displayed for human review only. Untrusted repository code is never executed on DevPilot servers.
      </div>

      <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 flex flex-wrap items-end gap-3">
        <div className="flex-1 min-w-[240px]">
          <label className="block text-[11px] font-medium text-slate-500 mb-1">Source File (Python / JS / TS)</label>
          <select
            value={filePath}
            onChange={(e) => setFilePath(e.target.value)}
            className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs font-mono text-slate-900 dark:text-white"
          >
            {files.length === 0 && <option value="">No supported Python/JS/TS files indexed</option>}
            {files.map((f) => (
              <option key={f.path} value={f.path}>
                {f.path} ({f.language})
              </option>
            ))}
          </select>
        </div>

        <div className="min-w-[200px]">
          <label className="block text-[11px] font-medium text-slate-500 mb-1">Function Name (optional)</label>
          <input
            type="text"
            value={functionName}
            onChange={(e) => setFunctionName(e.target.value)}
            placeholder="Auto-select primary symbol"
            className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs font-mono text-slate-900 dark:text-white"
          />
        </div>

        <button
          type="button"
          onClick={() => void handleGenerate()}
          disabled={loading || !filePath}
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white cursor-pointer"
        >
          {loading ? "Generating Suite..." : "Generate Unit Tests"}
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {activeTest && (
        <div className="grid lg:grid-cols-12 gap-4">
          <div className="lg:col-span-4 space-y-3">
            <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-2">
              <div className="text-xs font-semibold text-slate-900 dark:text-white">
                Edge Cases Covered ({activeTest.framework})
              </div>
              <ul className="list-disc pl-4 space-y-1 text-xs text-slate-600 dark:text-slate-300">
                {activeTest.edge_cases.map((ec, i) => (
                  <li key={i}>{ec}</li>
                ))}
              </ul>
            </div>

            <div className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-1.5 max-h-64 overflow-y-auto">
              <div className="text-xs font-semibold text-slate-900 dark:text-white mb-1">Generated Suites</div>
              {tests.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setActiveTest(t)}
                  className={`w-full text-left p-2 rounded-lg text-xs cursor-pointer ${
                    activeTest.id === t.id
                      ? "bg-indigo-600/15 text-indigo-400"
                      : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
                  }`}
                >
                  <div className="font-mono truncate">{t.file_path}</div>
                  <div className="text-[11px] text-slate-500">
                    {t.function_name} · {t.framework}
                  </div>
                </button>
              ))}
            </div>
          </div>

          <div className="lg:col-span-8">
            <MonacoCodeViewer
              code={activeTest.test_code}
              language={activeTest.language}
              fileName={`test_${activeTest.function_name || "suite"} (${activeTest.framework})`}
              height="480px"
              darkMode={darkMode}
            />
          </div>
        </div>
      )}
    </div>
  );
};
