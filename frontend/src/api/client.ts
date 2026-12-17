import type {
  AuthResponse,
  BranchInfo,
  ChatMessage,
  CodeReview,
  CommitInfo,
  ConversationSummary,
  DocumentationOutput,
  GeneratedTest,
  GitHubRepoSummary,
  GitHubStatus,
  HistoryItem,
  RepoAnalysis,
  RepoFileContent,
  RepoFileNode,
  Repository,
  User,
  UserSettings,
} from "../types";

const TOKEN_KEY = "devpilot_token";
const API_BASE = import.meta.env.VITE_API_URL || "";

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null): void {
  if (token) {
    localStorage.setItem(TOKEN_KEY, token);
  } else {
    localStorage.removeItem(TOKEN_KEY);
  }
}

async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${API_BASE}${path}`, { ...options, headers });
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) {
        message = typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
      }
    } catch {
      // keep fallback message
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export const api = {
  // Auth
  register: (payload: { email: string; username: string; password: string; full_name: string }) =>
    apiFetch<AuthResponse>("/api/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload: { username_or_email: string; password: string }) =>
    apiFetch<AuthResponse>("/api/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => apiFetch<{ status: string }>("/api/auth/logout", { method: "POST" }),
  me: () => apiFetch<User>("/api/auth/me"),

  // Settings
  getSettings: () => apiFetch<UserSettings>("/api/settings"),
  updateSettings: (payload: {
    full_name?: string;
    preferred_provider?: "gemini" | "openai";
    gemini_api_key?: string;
    openai_api_key?: string;
  }) => apiFetch<UserSettings>("/api/settings", { method: "PUT", body: JSON.stringify(payload) }),

  // GitHub
  githubStatus: () => apiFetch<GitHubStatus>("/api/github/status"),
  githubOAuthStart: (includePrivate = false) =>
    apiFetch<{ authorize_url: string; state: string }>(
      `/api/github/oauth/start?include_private=${includePrivate}`
    ),
  githubConnectPat: (access_token: string) =>
    apiFetch<GitHubStatus>("/api/github/pat", {
      method: "POST",
      body: JSON.stringify({ access_token }),
    }),
  githubDisconnect: () => apiFetch<{ status: string }>("/api/github/disconnect", { method: "DELETE" }),
  githubRepos: () => apiFetch<GitHubRepoSummary[]>("/api/github/repos"),

  // Repositories
  listRepos: () => apiFetch<Repository[]>("/api/repos"),
  getRepo: (id: string) => apiFetch<Repository>(`/api/repos/${id}`),
  connectRepo: (owner: string, name: string, auto_index = true) =>
    apiFetch<Repository>("/api/repos/connect", {
      method: "POST",
      body: JSON.stringify({ owner, name, auto_index }),
    }),
  deleteRepo: (id: string) => apiFetch<{ status: string }>(`/api/repos/${id}`, { method: "DELETE" }),
  refreshRepo: (id: string, force = true) =>
    apiFetch<Repository>(`/api/repos/${id}/refresh?force=${force}`, { method: "POST" }),
  indexRepo: (id: string) => apiFetch<Repository>(`/api/repos/${id}/index`, { method: "POST" }),
  getTree: (id: string) => apiFetch<RepoFileNode[]>(`/api/repos/${id}/tree`),
  getFile: (id: string, path: string) =>
    apiFetch<RepoFileContent>(`/api/repos/${id}/file?path=${encodeURIComponent(path)}`),
  getBranches: (id: string) => apiFetch<BranchInfo[]>(`/api/repos/${id}/branches`),
  getCommits: (id: string, branch = "") =>
    apiFetch<CommitInfo[]>(`/api/repos/${id}/commits?branch=${encodeURIComponent(branch)}`),
  getGraph: (id: string) =>
    apiFetch<{ nodes: Array<Record<string, unknown>>; edges: Array<{ source: string; target: string }> }>(
      `/api/repos/${id}/graph`
    ),

  // Agents & Intelligence
  analyzeRepo: (id: string) => apiFetch<RepoAnalysis>(`/api/repos/${id}/analyze`, { method: "POST" }),
  sendChat: (id: string, message: string, conversation_id?: string) =>
    apiFetch<{ conversation_id: string; message: ChatMessage }>(`/api/repos/${id}/chat`, {
      method: "POST",
      body: JSON.stringify({ message, conversation_id }),
    }),
  listConversations: (id: string) => apiFetch<ConversationSummary[]>(`/api/repos/${id}/conversations`),
  getMessages: (cid: string) => apiFetch<ChatMessage[]>(`/api/conversations/${cid}/messages`),

  runReview: (id: string, payload: { scope: string; target_path: string; target_symbol: string }) =>
    apiFetch<CodeReview>(`/api/repos/${id}/reviews`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  runBugs: (id: string, payload: { scope: string; target_path: string; target_symbol: string }) =>
    apiFetch<CodeReview>(`/api/repos/${id}/bugs`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listReviews: (id: string) => apiFetch<CodeReview[]>(`/api/repos/${id}/reviews`),

  generateDocs: (id: string, payload: { doc_type: string; target_path: string }) =>
    apiFetch<DocumentationOutput>(`/api/repos/${id}/docs`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listDocs: (id: string) => apiFetch<DocumentationOutput[]>(`/api/repos/${id}/docs`),

  generateTests: (id: string, payload: { file_path: string; function_name: string }) =>
    apiFetch<GeneratedTest>(`/api/repos/${id}/tests`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  listTests: (id: string) => apiFetch<GeneratedTest[]>(`/api/repos/${id}/tests`),

  getHistory: () => apiFetch<HistoryItem[]>("/api/history"),
};
