import React, { useState } from "react";
import Editor from "@monaco-editor/react";
import { Check, Copy, FileCode } from "lucide-react";

interface MonacoCodeViewerProps {
  code: string;
  language: string;
  fileName?: string;
  height?: string;
  darkMode?: boolean;
}

function mapLanguage(lang: string): string {
  const normalized = lang.toLowerCase();
  if (normalized === "tsx" || normalized === "ts") return "typescript";
  if (normalized === "jsx" || normalized === "js") return "javascript";
  if (normalized === "bash") return "shell";
  if (normalized === "text" || normalized === "unknown") return "plaintext";
  return normalized;
}

export const MonacoCodeViewer: React.FC<MonacoCodeViewerProps> = ({
  code,
  language,
  fileName,
  height = "520px",
  darkMode = true,
}) => {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  };

  return (
    <div className="rounded-xl border border-slate-200 dark:border-slate-800 overflow-hidden bg-white dark:bg-slate-950">
      <div className="flex items-center justify-between px-3.5 py-2 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/80">
        <div className="flex items-center gap-2 text-xs font-mono text-slate-700 dark:text-slate-300 truncate">
          <FileCode className="w-3.5 h-3.5 text-indigo-500 shrink-0" />
          <span className="truncate">{fileName || "source"}</span>
          <span className="px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-800 text-[10px] uppercase text-slate-600 dark:text-slate-400">
            {language}
          </span>
        </div>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-medium text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800 transition cursor-pointer"
        >
          {copied ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <Editor
        height={height}
        language={mapLanguage(language)}
        value={code}
        theme={darkMode ? "vs-dark" : "light"}
        options={{
          readOnly: true,
          minimap: { enabled: false },
          fontSize: 13,
          fontFamily: "'JetBrains Mono', monospace",
          scrollBeyondLastLine: false,
          wordWrap: "on",
          lineNumbers: "on",
          padding: { top: 10 },
        }}
      />
    </div>
  );
};
