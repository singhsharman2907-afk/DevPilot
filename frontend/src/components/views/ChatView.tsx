import React, { useEffect, useState } from "react";
import ReactMarkdown from "react-markdown";
import { FileCode, MessageSquare, Plus, Send } from "lucide-react";
import { api } from "../../api/client";
import type { ChatMessage, ConversationSummary, Repository } from "../../types";

interface ChatViewProps {
  repo: Repository | null;
  onOpenFileInExplorer: (filePath: string) => void;
}

const SUGGESTIONS = [
  "How does authentication work in this project?",
  "Where is the database connection configured?",
  "Explain the request lifecycle and main entry points.",
  "Which modules interact with external services or APIs?",
];

export const ChatView: React.FC<ChatViewProps> = ({ repo, onOpenFileInExplorer }) => {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | undefined>(undefined);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!repo) return;
    setActiveConvId(undefined);
    setMessages([]);
    void api.listConversations(repo.id).then(setConversations).catch(() => {});
  }, [repo?.id]);

  const loadConversation = async (cid: string) => {
    setActiveConvId(cid);
    const msgs = await api.getMessages(cid);
    setMessages(msgs);
  };

  const sendMessage = async (text: string) => {
    if (!repo || !text.trim()) return;
    setSending(true);
    setError("");
    const optimisticUser: ChatMessage = {
      id: `tmp-${Date.now()}`,
      role: "user",
      content: text.trim(),
      citations: [],
      agent_name: "user",
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticUser]);
    setInput("");

    try {
      const res = await api.sendChat(repo.id, text.trim(), activeConvId);
      setActiveConvId(res.conversation_id);
      setMessages((prev) => [...prev, res.message]);
      const convs = await api.listConversations(repo.id);
      setConversations(convs);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to get AI response");
    } finally {
      setSending(false);
    }
  };

  if (!repo) {
    return <div className="text-sm text-slate-500">Select or connect a repository first.</div>;
  }

  return (
    <div className="grid lg:grid-cols-12 gap-4 h-[calc(100vh-8rem)]">
      <div className="lg:col-span-3 p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 flex flex-col gap-2">
        <button
          type="button"
          onClick={() => {
            setActiveConvId(undefined);
            setMessages([]);
          }}
          className="w-full py-2 px-3 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium inline-flex items-center justify-center gap-1.5 cursor-pointer"
        >
          <Plus className="w-3.5 h-3.5" />
          New Chat Thread
        </button>
        <div className="flex-1 overflow-y-auto space-y-1 pt-1">
          {conversations.map((c) => (
            <button
              key={c.id}
              type="button"
              onClick={() => void loadConversation(c.id)}
              className={`w-full text-left px-2.5 py-2 rounded-lg text-xs flex items-center gap-2 transition cursor-pointer ${
                activeConvId === c.id
                  ? "bg-indigo-600/15 text-indigo-400"
                  : "text-slate-600 dark:text-slate-300 hover:bg-slate-100 dark:hover:bg-slate-800/60"
              }`}
            >
              <MessageSquare className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">{c.title}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="lg:col-span-9 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900/60 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {messages.length === 0 && (
            <div className="space-y-4 max-w-2xl mx-auto pt-6">
              <div className="text-center space-y-1">
                <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                  Repository-Aware RAG Chat
                </h2>
                <p className="text-xs text-slate-500">
                  Answers are grounded in hybrid dense + BM25 code retrieval with verified file citations.
                </p>
              </div>
              <div className="grid sm:grid-cols-2 gap-2.5">
                {SUGGESTIONS.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => void sendMessage(s)}
                    className="p-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-950 hover:border-indigo-500/50 text-left text-xs text-slate-700 dark:text-slate-300 transition cursor-pointer"
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((m) => (
            <div
              key={m.id}
              className={`flex flex-col gap-2 ${m.role === "user" ? "items-end" : "items-start"}`}
            >
              <div
                className={`max-w-3xl rounded-2xl px-4 py-3 text-sm ${
                  m.role === "user"
                    ? "bg-indigo-600 text-white"
                    : "bg-slate-100 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-slate-800 dark:text-slate-200"
                }`}
              >
                <div className="prose prose-sm dark:prose-invert max-w-none">
                  <ReactMarkdown>{m.content}</ReactMarkdown>
                </div>
              </div>

              {m.citations && m.citations.length > 0 && (
                <div className="max-w-3xl w-full space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Verified Source References
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {m.citations.map((cit, idx) => (
                      <button
                        key={`${cit.file_path}-${cit.start_line}-${idx}`}
                        type="button"
                        onClick={() => onOpenFileInExplorer(cit.file_path)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 hover:border-indigo-500 text-[11px] font-mono text-indigo-500 dark:text-indigo-400 cursor-pointer"
                      >
                        <FileCode className="w-3 h-3" />
                        {cit.file_path}:{cit.start_line}-{cit.end_line}
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>

        {error && (
          <div className="mx-4 mb-2 p-2.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-xs text-rose-300">
            {error}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendMessage(input);
          }}
          className="p-3 border-t border-slate-200 dark:border-slate-800 flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={`Ask anything about ${repo.name}...`}
            className="flex-1 px-3.5 py-2.5 rounded-xl bg-slate-50 dark:bg-slate-950 border border-slate-200 dark:border-slate-800 text-sm text-slate-900 dark:text-white focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white text-sm font-medium inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Send className="w-4 h-4" />
            {sending ? "Thinking..." : "Ask"}
          </button>
        </form>
      </div>
    </div>
  );
};
