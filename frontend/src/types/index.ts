export type NavTab =
  | "overview"
  | "repositories"
  | "explorer"
  | "chat"
  | "review"
  | "bugs"
  | "docs"
  | "tests"
  | "history"
  | "settings";

export interface User {
  id: string;
  email: string;
  username: string;
  full_name: string;
  preferred_provider: string;
  has_gemini_key: boolean;
  has_openai_key: boolean;
  created_at: string;
}

export interface AuthResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
}

export interface UserSettings {
  preferred_provider: "gemini" | "openai";
  gemini_key_masked: string;
  openai_key_masked: string;
  server_gemini_configured: boolean;
  server_openai_configured: boolean;
  github_oauth_configured: boolean;
}

export interface GitHubStatus {
  connected: boolean;
  github_login?: string;
  avatar_url?: string;
  scopes?: string;
  connection_method?: string;
  oauth_configured: boolean;
  connected_at?: string;
}

export interface GitHubRepoSummary {
  github_repo_id: number;
  owner: string;
  name: string;
  full_name: string;
  description: string;
  default_branch: string;
  is_private: boolean;
  language: string;
  stars_count: number;
  forks_count: number;
  html_url: string;
  updated_at?: string;
}

export interface Repository {
  id: string;
  owner: string;
  name: string;
  full_name: string;
  description: string;
  default_branch: string;
  is_private: boolean;
  language: string;
  stars_count: number;
  forks_count: number;
  html_url: string;
  last_commit_sha: string;
  index_status: string;
  index_progress: number;
  index_error: string;
  indexed_files_count: number;
  indexed_chunks_count: number;
  last_indexed_at?: string;
  architecture_summary?: RepoAnalysis | null;
  created_at: string;
}

export interface RepoFileNode {
  path: string;
  language: string;
  size_bytes: number;
  line_count: number;
  is_indexed: boolean;
  symbols_count: number;
}

export interface ParsedSymbol {
  name: string;
  kind: string;
  start_line: number;
  end_line: number;
  signature: string;
  docstring: string;
  complexity: number;
}

export interface RepoFileContent {
  path: string;
  language: string;
  size_bytes: number;
  line_count: number;
  content: string;
  symbols: ParsedSymbol[];
  imports: string[];
}

export interface BranchInfo {
  name: string;
  sha: string;
  protected: boolean;
}

export interface CommitInfo {
  sha: string;
  message: string;
  author: string;
  date: string;
  html_url: string;
}

export interface CitationItem {
  file_path: string;
  start_line: number;
  end_line: number;
  symbol_name: string;
  snippet: string;
  score: number;
  verified: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  citations: CitationItem[];
  agent_name: string;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  repository_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export type Severity = "Critical" | "High" | "Medium" | "Low" | "Informational";

export interface ReviewFinding {
  id: string;
  severity: Severity;
  source: "static_analysis" | "ai_agent";
  category: string;
  title: string;
  description: string;
  file_path: string;
  start_line: number;
  end_line: number;
  evidence: string;
  suggested_fix: string;
}

export interface CodeReview {
  id: string;
  repository_id: string;
  scope: string;
  mode: string;
  target_path: string;
  target_symbol: string;
  summary: string;
  quality_score: number;
  status: string;
  findings: ReviewFinding[];
  created_at: string;
}

export interface DocumentationOutput {
  id: string;
  repository_id: string;
  doc_type: string;
  target_path: string;
  title: string;
  content_markdown: string;
  created_at: string;
}

export interface GeneratedTest {
  id: string;
  repository_id: string;
  file_path: string;
  function_name: string;
  language: string;
  framework: string;
  test_code: string;
  edge_cases: string[];
  execution_notice: string;
  created_at: string;
}

export interface RepoAnalysis {
  repository_id: string;
  overview: string;
  architecture_diagram_mermaid: string;
  modules: Array<{
    name: string;
    path_prefix: string;
    responsibility: string;
    key_files: string[];
  }>;
  dependency_edges: Array<{ source: string; target: string; import?: string }>;
  tech_stack: string[];
  entry_points: string[];
  generated_by: string;
}

export interface HistoryItem {
  id: string;
  type: string;
  title: string;
  repository_id?: string;
  status: string;
  created_at: string;
  metadata: Record<string, unknown>;
}
