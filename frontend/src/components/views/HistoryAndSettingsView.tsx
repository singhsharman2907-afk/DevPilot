import React, { useEffect, useState } from "react";
import { History, Key, Shield, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import type { HistoryItem, UserSettings } from "../../types";

export const HistoryView: React.FC = () => {
  const [items, setItems] = useState<HistoryItem[]>([]);

  useEffect(() => {
    void api.getHistory().then(setItems).catch(() => {});
  }, []);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <History className="w-5 h-5 text-indigo-400" />
          Execution &amp; Audit History
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
          Chronological record of AI agent runs, code reviews, generated tests, documentation, and security events.
        </p>
      </div>

      <div className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 divide-y divide-slate-100 dark:divide-slate-800">
        {items.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">No execution history recorded yet.</div>
        ) : (
          items.map((item) => (
            <div key={`${item.type}-${item.id}`} className="p-4 flex items-center justify-between gap-4">
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-[10px] font-mono uppercase text-indigo-400">
                    {item.type}
                  </span>
                  <span className="text-xs font-medium text-slate-900 dark:text-white truncate">
                    {item.title}
                  </span>
                </div>
                <div className="text-[11px] text-slate-500 mt-1">
                  {new Date(item.created_at).toLocaleString()}
                </div>
              </div>
              <span className="px-2 py-0.5 rounded-full text-[11px] bg-emerald-500/10 text-emerald-400 shrink-0">
                {item.status}
              </span>
            </div>
          ))
        )}
      </div>
    </div>
  );
};

export const SettingsView: React.FC = () => {
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [provider, setProvider] = useState<"gemini" | "openai">("gemini");
  const [geminiKey, setGeminiKey] = useState("");
  const [openaiKey, setOpenaiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");

  useEffect(() => {
    void api.getSettings().then((s) => {
      setSettings(s);
      setProvider(s.preferred_provider);
    });
  }, []);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setMessage("");
    try {
      const payload: {
        preferred_provider: "gemini" | "openai";
        gemini_api_key?: string;
        openai_api_key?: string;
      } = { preferred_provider: provider };
      if (geminiKey.trim()) payload.gemini_api_key = geminiKey.trim();
      if (openaiKey.trim()) payload.openai_api_key = openaiKey.trim();
      const updated = await api.updateSettings(payload);
      setSettings(updated);
      setGeminiKey("");
      setOpenaiKey("");
      setMessage("Settings encrypted and saved.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white flex items-center gap-2">
          <Key className="w-5 h-5 text-indigo-400" />
          Workspace &amp; AI Provider Settings
        </h1>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
          API keys are encrypted with Fernet before persistence and never returned in plaintext.
        </p>
      </div>

      <form
        onSubmit={(e) => void handleSave(e)}
        className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-4"
      >
        <div>
          <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
            Preferred AI Provider
          </label>
          <select
            value={provider}
            onChange={(e) => setProvider(e.target.value as "gemini" | "openai")}
            className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
          >
            <option value="gemini">Google Gemini (gemini-2.5-flash + text-embedding-004)</option>
            <option value="openai">OpenAI (gpt-4o-mini + text-embedding-3-small)</option>
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
            Gemini API Key{" "}
            <span className="text-slate-500 font-mono">
              ({settings?.gemini_key_masked || (settings?.server_gemini_configured ? "server default active" : "not set")})
            </span>
          </label>
          <input
            type="password"
            value={geminiKey}
            onChange={(e) => setGeminiKey(e.target.value)}
            placeholder="Enter new Gemini API key to override..."
            className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
          />
        </div>

        <div>
          <label className="block text-xs font-medium text-slate-700 dark:text-slate-300 mb-1.5">
            OpenAI API Key{" "}
            <span className="text-slate-500 font-mono">
              ({settings?.openai_key_masked || (settings?.server_openai_configured ? "server default active" : "not set")})
            </span>
          </label>
          <input
            type="password"
            value={openaiKey}
            onChange={(e) => setOpenaiKey(e.target.value)}
            placeholder="Enter new OpenAI API key to override..."
            className="w-full px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
          />
        </div>

        {message && (
          <div className="p-2.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20 text-xs text-emerald-400">
            {message}
          </div>
        )}

        <button
          type="submit"
          disabled={saving}
          className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-xs font-medium text-white inline-flex items-center gap-1.5 cursor-pointer"
        >
          <Sparkles className="w-3.5 h-3.5" />
          {saving ? "Encrypting & Saving..." : "Save Settings"}
        </button>
      </form>

      <div className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-2 text-xs text-slate-600 dark:text-slate-400">
        <div className="font-semibold text-slate-900 dark:text-white flex items-center gap-1.5">
          <Shield className="w-4 h-4 text-emerald-400" />
          Active Security Boundaries
        </div>
        <ul className="list-disc pl-4 space-y-1">
          <li>Repository files are wrapped in untrusted data delimiters to mitigate prompt injection.</li>
          <li>Sensitive files (.env, *.pem, *.key, credentials.json) are excluded during ingestion.</li>
          <li>Untrusted repository code and generated unit tests are never executed on the server.</li>
          <li>GitHub OAuth defaults to minimum read-only scopes unless private access is requested.</li>
        </ul>
      </div>
    </div>
  );
};
