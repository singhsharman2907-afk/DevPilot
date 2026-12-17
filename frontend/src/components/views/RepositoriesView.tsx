import React, { useEffect, useState } from "react";
import { ExternalLink, FolderGit2, KeyRound, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import type { GitHubRepoSummary, GitHubStatus, Repository } from "../../types";

interface RepositoriesViewProps {
  repos: Repository[];
  onReloadRepos: () => Promise<void>;
  onSelectRepo: (id: string) => void;
  onOpenRepo: (id: string) => void;
}

export const RepositoriesView: React.FC<RepositoriesViewProps> = ({
  repos,
  onReloadRepos,
  onSelectRepo,
  onOpenRepo,
}) => {
  const [ghStatus, setGhStatus] = useState<GitHubStatus | null>(null);
  const [ghRepos, setGhRepos] = useState<GitHubRepoSummary[]>([]);
  const [patInput, setPatInput] = useState("");
  const [ownerInput, setOwnerInput] = useState("singhsharman2907-afk");
  const [nameInput, setNameInput] = useState("");
  const [includePrivate, setIncludePrivate] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const loadGh = async () => {
    try {
      const status = await api.githubStatus();
      setGhStatus(status);
      if (status.connected) {
        const list = await api.githubRepos();
        setGhRepos(list);
      } else {
        setGhRepos([]);
      }
    } catch {
      // keep UI clean
    }
  };

  useEffect(() => {
    void loadGh();
  }, []);

  const handleOAuthStart = async () => {
    setError("");
    try {
      const res = await api.githubOAuthStart(includePrivate);
      window.location.href = res.authorize_url;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start GitHub OAuth");
    }
  };

  const handleConnectPat = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.githubConnectPat(patInput);
      setPatInput("");
      setNotice("GitHub account connected via scoped token.");
      await loadGh();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify GitHub token");
    } finally {
      setBusy(false);
    }
  };

  const handleConnectRepo = async (owner: string, name: string) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const connected = await api.connectRepo(owner, name, true);
      setNameInput("");
      setNotice(`Connected ${connected.full_name} and queued indexing.`);
      await onReloadRepos();
      onSelectRepo(connected.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect repository");
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteRepo = async (id: string) => {
    await api.deleteRepo(id);
    await onReloadRepos();
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-slate-900 dark:text-white">Repositories &amp; GitHub</h1>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
          Connect via minimum-scope GitHub OAuth or a read-only token, or attach any public GitHub repository.
        </p>
      </div>

      {error && (
        <div className="p-3 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300">
          {notice}
        </div>
      )}

      <div className="grid lg:grid-cols-2 gap-5">
        {/* GitHub Account Connection */}
        <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-2">
              <KeyRound className="w-4 h-4 text-indigo-400" />
              GitHub Account Connection
            </h2>
            {ghStatus?.connected && (
              <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                Connected as @{ghStatus.github_login}
              </span>
            )}
          </div>

          {ghStatus?.connected ? (
            <div className="flex items-center justify-between p-3 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800">
              <div className="text-xs space-y-0.5">
                <div className="font-semibold text-slate-800 dark:text-slate-200">
                  @{ghStatus.github_login} ({ghStatus.connection_method?.toUpperCase()})
                </div>
                <div className="text-slate-500">Scopes: {ghStatus.scopes || "read:user"}</div>
              </div>
              <button
                type="button"
                onClick={async () => {
                  await api.githubDisconnect();
                  await loadGh();
                }}
                className="px-3 py-1.5 rounded-lg text-xs text-rose-400 border border-rose-500/30 hover:bg-rose-500/10 cursor-pointer"
              >
                Disconnect
              </button>
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <label className="inline-flex items-center gap-2 text-xs text-slate-600 dark:text-slate-300">
                  <input
                    type="checkbox"
                    checked={includePrivate}
                    onChange={(e) => setIncludePrivate(e.target.checked)}
                    className="rounded border-slate-700"
                  />
                  Request private repo access (otherwise read-only public_repo)
                </label>
                <button
                  type="button"
                  onClick={handleOAuthStart}
                  disabled={!ghStatus?.oauth_configured}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 dark:bg-white text-white dark:text-slate-900 text-xs font-medium disabled:opacity-40 cursor-pointer"
                >
                  OAuth Sign In
                </button>
              </div>
              <form onSubmit={handleConnectPat} className="flex gap-2">
                <input
                  type="password"
                  value={patInput}
                  onChange={(e) => setPatInput(e.target.value)}
                  placeholder="Or paste read-only GitHub PAT (ghp_... / github_pat_...)"
                  className="flex-1 px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
                />
                <button
                  type="submit"
                  disabled={busy || !patInput.trim()}
                  className="px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-xs font-medium text-white cursor-pointer"
                >
                  Verify &amp; Save
                </button>
              </form>
            </div>
          )}
        </div>

        {/* Connect by Owner / Repo */}
        <div className="p-5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 space-y-4">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-white flex items-center gap-2">
            <Plus className="w-4 h-4 text-cyan-400" />
            Connect Repository by Owner &amp; Name
          </h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleConnectRepo(ownerInput, nameInput);
            }}
            className="grid sm:grid-cols-3 gap-2.5"
          >
            <input
              type="text"
              required
              value={ownerInput}
              onChange={(e) => setOwnerInput(e.target.value)}
              placeholder="owner (e.g. tiangolo)"
              className="px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
            />
            <input
              type="text"
              required
              value={nameInput}
              onChange={(e) => setNameInput(e.target.value)}
              placeholder="repo name (e.g. fastapi)"
              className="px-3 py-2 rounded-lg bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-xs text-slate-900 dark:text-white"
            />
            <button
              type="submit"
              disabled={busy}
              className="px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-xs font-medium text-white cursor-pointer"
            >
              {busy ? "Connecting..." : "Connect & Index"}
            </button>
          </form>
          <p className="text-[11px] text-slate-500">
            Tokens are encrypted at rest with Fernet AES-128-CBC + HMAC-SHA256 and never logged or exposed.
          </p>
        </div>
      </div>

      {/* Connected Workspace Repositories */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
            Connected Workspace Repositories ({repos.length})
          </h2>
          <button
            type="button"
            onClick={() => void onReloadRepos()}
            className="inline-flex items-center gap-1 text-xs text-indigo-400 hover:underline cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh Status
          </button>
        </div>

        <div className="grid md:grid-cols-2 gap-4">
          {repos.map((r) => (
            <div
              key={r.id}
              className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 flex flex-col justify-between gap-3"
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2">
                    <FolderGit2 className="w-4 h-4 text-indigo-400" />
                    <span className="text-sm font-semibold text-slate-900 dark:text-white">
                      {r.full_name}
                    </span>
                  </div>
                  <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 line-clamp-2">
                    {r.description || "No description"}
                  </p>
                </div>
                <span
                  className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                    r.index_status === "completed"
                      ? "bg-emerald-500/10 text-emerald-400"
                      : r.index_status === "failed"
                        ? "bg-rose-500/10 text-rose-400"
                        : "bg-amber-500/10 text-amber-400"
                  }`}
                >
                  {r.index_status} ({r.index_progress}%)
                </span>
              </div>

              {r.index_error && (
                <div className="text-[11px] text-rose-400 bg-rose-500/10 p-2 rounded">
                  {r.index_error}
                </div>
              )}

              <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800 text-xs">
                <span className="text-slate-500">
                  {r.language} · {r.indexed_files_count} files · {r.indexed_chunks_count} chunks
                </span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => onOpenRepo(r.id)}
                    className="px-2.5 py-1 rounded bg-indigo-600/15 text-indigo-400 hover:bg-indigo-600/25 font-medium cursor-pointer"
                  >
                    Open
                  </button>
                  <button
                    type="button"
                    onClick={() => void api.indexRepo(r.id).then(onReloadRepos)}
                    className="px-2 py-1 rounded text-slate-400 hover:text-slate-200 cursor-pointer"
                    title="Re-index"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDeleteRepo(r.id)}
                    className="px-2 py-1 rounded text-rose-400 hover:bg-rose-500/10 cursor-pointer"
                    title="Remove"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Browse Authenticated GitHub Repos */}
      {ghRepos.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-white">
            Your GitHub Repositories ({ghRepos.length})
          </h2>
          <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-3">
            {ghRepos.map((gr) => (
              <div
                key={gr.github_repo_id}
                className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/50 flex flex-col justify-between gap-2"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-slate-900 dark:text-white truncate">
                      {gr.full_name}
                    </span>
                    <a
                      href={gr.html_url}
                      target="_blank"
                      rel="noreferrer"
                      className="text-slate-400 hover:text-indigo-400"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                    </a>
                  </div>
                  <p className="text-[11px] text-slate-500 mt-1 line-clamp-2">{gr.description}</p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleConnectRepo(gr.owner, gr.name)}
                  className="w-full py-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 hover:bg-indigo-600 hover:text-white text-xs font-medium text-slate-700 dark:text-slate-200 transition cursor-pointer"
                >
                  Connect &amp; Index
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
