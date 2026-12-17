import React, { useCallback, useEffect, useState } from "react";
import { api, getToken, setToken } from "./api/client";
import { AuthScreen } from "./components/AuthScreen";
import { Sidebar } from "./components/Sidebar";
import { ChatView } from "./components/views/ChatView";
import { DocsView } from "./components/views/DocsView";
import { ExplorerView } from "./components/views/ExplorerView";
import { HistoryView, SettingsView } from "./components/views/HistoryAndSettingsView";
import { OverviewView } from "./components/views/OverviewView";
import { RepositoriesView } from "./components/views/RepositoriesView";
import { ReviewAndBugsView } from "./components/views/ReviewAndBugsView";
import { TestsView } from "./components/views/TestsView";
import type { NavTab, Repository, User } from "./types";

export const App: React.FC = () => {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);
  const [activeTab, setActiveTab] = useState<NavTab>("overview");
  const [repos, setRepos] = useState<Repository[]>([]);
  const [selectedRepoId, setSelectedRepoId] = useState("");
  const [explorerFilePath, setExplorerFilePath] = useState<string | undefined>(undefined);
  const [darkMode, setDarkMode] = useState(true);

  useEffect(() => {
    const root = document.documentElement;
    if (darkMode) {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
  }, [darkMode]);

  const loadRepos = useCallback(async () => {
    try {
      const list = await api.listRepos();
      setRepos(list);
      setSelectedRepoId((prev) => {
        if (prev && list.some((r) => r.id === prev)) return prev;
        return list[0]?.id || "";
      });
    } catch {
      // ignore on initial load
    }
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) {
      setBooting(false);
      return;
    }
    void (async () => {
      try {
        const me = await api.me();
        setUser(me);
        await loadRepos();
      } catch {
        setToken(null);
      } finally {
        setBooting(false);
      }
    })();
  }, [loadRepos]);

  // Poll indexing progress while any selected repo is queued/indexing
  useEffect(() => {
    const active = repos.find((r) => r.id === selectedRepoId);
    if (!active || !["queued", "indexing"].includes(active.index_status)) return;
    const timer = setInterval(() => {
      void loadRepos();
    }, 2500);
    return () => clearInterval(timer);
  }, [repos, selectedRepoId, loadRepos]);

  const handleAuthenticated = async (authedUser: User) => {
    setUser(authedUser);
    await loadRepos();
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // proceed with client signout
    }
    setToken(null);
    setUser(null);
    setRepos([]);
    setSelectedRepoId("");
  };

  const handleOpenFileInExplorer = (path: string) => {
    setExplorerFilePath(path);
    setActiveTab("explorer");
  };

  if (booting) {
    return (
      <div className="min-h-screen bg-slate-950 text-slate-300 flex items-center justify-center text-sm">
        Initializing DevPilot workspace...
      </div>
    );
  }

  if (!user) {
    return <AuthScreen onAuthenticated={(u) => void handleAuthenticated(u)} />;
  }

  const selectedRepo = repos.find((r) => r.id === selectedRepoId) || null;

  return (
    <div className="min-h-screen bg-slate-100 dark:bg-slate-950 text-slate-900 dark:text-slate-100 flex">
      <Sidebar
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        repos={repos}
        selectedRepoId={selectedRepoId}
        onSelectRepo={setSelectedRepoId}
        darkMode={darkMode}
        onToggleTheme={() => setDarkMode((d) => !d)}
        user={user}
        onLogout={() => void handleLogout()}
      />
      <main className="flex-1 min-w-0 p-6 overflow-y-auto">
        <div className="max-w-7xl mx-auto">
          {activeTab === "overview" && (
            <OverviewView
              repo={selectedRepo}
              onNavigate={setActiveTab}
              onRefreshRepo={() => {
                if (selectedRepo) {
                  void api.refreshRepo(selectedRepo.id, true).then(loadRepos);
                }
              }}
            />
          )}
          {activeTab === "repositories" && (
            <RepositoriesView
              repos={repos}
              onReloadRepos={loadRepos}
              onSelectRepo={setSelectedRepoId}
              onOpenRepo={(id) => {
                setSelectedRepoId(id);
                setActiveTab("overview");
              }}
            />
          )}
          {activeTab === "explorer" && (
            <ExplorerView
              repo={selectedRepo}
              darkMode={darkMode}
              initialFilePath={explorerFilePath}
            />
          )}
          {activeTab === "chat" && (
            <ChatView repo={selectedRepo} onOpenFileInExplorer={handleOpenFileInExplorer} />
          )}
          {activeTab === "review" && (
            <ReviewAndBugsView
              mode="review"
              repo={selectedRepo}
              onOpenFileInExplorer={handleOpenFileInExplorer}
            />
          )}
          {activeTab === "bugs" && (
            <ReviewAndBugsView
              mode="bugs"
              repo={selectedRepo}
              onOpenFileInExplorer={handleOpenFileInExplorer}
            />
          )}
          {activeTab === "docs" && <DocsView repo={selectedRepo} />}
          {activeTab === "tests" && <TestsView repo={selectedRepo} darkMode={darkMode} />}
          {activeTab === "history" && <HistoryView />}
          {activeTab === "settings" && <SettingsView />}
        </div>
      </main>
    </div>
  );
};

export default App;
