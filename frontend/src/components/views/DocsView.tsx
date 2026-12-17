import React, { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { Check, Copy, FileText } from "lucide-react";
import { api } from "../../api/client";
import type { DocumentationOutput, RepoFileNode, Repository } from "../../types";

interface DocsViewProps {
  repo: Repository | null;
}

export const DocsView: React.FC<DocsViewProps> = ({ repo }) => {
  const [docType, setDocType] = useState<"readme" | "architecture" | "module" | "setup">("readme");
  const [targetPath, setTargetPath] = useState("");
  const [files, setFiles] = useState<RepoFileNode[]>([]);
  const [docs, setDocs] = useState<DocumentationOutput[]>([]);
  const [activeDoc, setActiveDoc] = useState<DocumentationOutput | null>(null);
  const [loading, setLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!repo) return;
    void (async () => {
      try {
        const [tree, list] = await Promise.all([api.getTree(repo.id), api.listDocs(repo.id)]);
        setFiles(tree);
        setDocs(list);
        setActiveDoc(list[0] || null);
      } catch {
        // ignore
      }
    })();
  }, [repo?.id]);

  if (!repo) {
    return <div className="text-sm text-slate-500">Select or connect a repository first.</div>;
  }

  const handleGenerate = async () => {
    setLoading(true);
    setError("");
    try {
      const created = await api.generateDocs(repo.id, {
        doc_type: docType,
        target_path: docType === "module" ? targetPath : "",
      });
      setDocs((prev) => [created, ...prev]);
      setActiveDoc(created);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Documentation generation failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <FileText className="w-5 h-5 text-indigo-400" />
          Documentation Agent
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
          Generate README sections, setup instructions, architecture docs, and module explanations.
        </p>
      </div>

      <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 flex flex-wrap items-end gap-3">
        <div>
          <label className="block text-[11px] font-medium text-slate-500 mb-1">Documentation Type</label>
          <select
            value={docType}
            onChange={(e) => setDocType(e.target.value as "readme" | "architecture" | "module" | "setup")}
            className="px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
          >
            <option value="readme">README Overview</option>
            <option value="architecture">Architecture Guide</option>
            <option value="setup">Setup &amp; Deployment</option>
            <option value="module">Module / File Docs</option>
          </select>
        </div>

        {docType === "module" && (
          <div className="flex-1 min-w-[220px]">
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

        <button
          type="button"
          onClick={() => void handleGenerate()}
          disabled={loading || (docType === "module" && !targetPath)}
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white cursor-pointer"
        >
          {loading ? "Drafting..." : "Generate Documentation"}
        </button>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}

      {activeDoc && (
        <div className="grid lg:grid-cols-12 gap-4">
          <div className="lg:col-span-3 p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-1.5 max-h-[540px] overflow-y-auto">
            {docs.map((d) => (
              <button
                key={d.id}
                type="button"
                onClick={() => setActiveDoc(d)}
                className={`w-full text-left p-2.5 rounded-lg text-xs cursor-pointer ${
                  activeDoc.id === d.id
                    ? "bg-indigo-600/15 text-indigo-400"
                    : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800"
                }`}
              >
                <div className="font-semibold truncate">{d.title}</div>
                <div className="text-[11px] text-slate-500 uppercase">{d.doc_type}</div>
              </button>
            ))}
          </div>
          <div className="lg:col-span-9 p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-3">
            <div className="flex items-center justify-between border-b border-slate-200 dark:border-slate-800 pb-3">
              <h2 className="text-sm font-semibold text-slate-900 dark:text-white">{activeDoc.title}</h2>
              <button
                type="button"
                onClick={async () => {
                  await navigator.clipboard.writeText(activeDoc.content_markdown);
                  setCopied(true);
                  setTimeout(() => setCopied(false), 1800);
                }}
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-slate-200 dark:border-slate-800 text-xs text-slate-600 dark:text-slate-300 cursor-pointer"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                {copied ? "Copied Markdown" : "Copy Markdown"}
              </button>
            </div>
            <div className="prose prose-sm dark:prose-invert max-w-none">
              <ReactMarkdown>{activeDoc.content_markdown}</ReactMarkdown>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
