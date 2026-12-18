import { useState, useRef, useEffect } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import {
  query as queryApi,
  collections as colApi,
  agents as agentsApi,
  chats as chatsApi,
} from "../api/client";
import SourceCard from "../components/SourceCard";
import ReasoningTrace from "../components/ReasoningTrace";
import FileUpload from "../components/FileUpload";

const ROUTE_LABELS = {
  internal:    { label: "Internal Docs",            color: "bg-primary-container text-on-primary-container" },
  web:         { label: "Web Search",               color: "bg-healthy-container text-on-healthy-container" },
  salesforce:  { label: "Salesforce CRM",           color: "bg-info-container text-on-info-container" },
  sf_internal: { label: "Salesforce + Internal",    color: "bg-info-container text-on-info-container" },
  sf_web:      { label: "Salesforce + Web",         color: "bg-healthy-container text-on-healthy-container" },
  both:        { label: "Internal + Web",           color: "bg-primary-container text-on-primary-container" },
  all:         { label: "All Sources",              color: "bg-primary-container text-on-primary-container" },
  email_draft: { label: "Email Confirmation Gate",  color: "bg-warning-container text-on-warning-container" },
  gmail_mcp:   { label: "Gmail MCP",                color: "bg-healthy-container text-on-healthy-container" },
  smtp:        { label: "SMTP Email",               color: "bg-healthy-container text-on-healthy-container" },
  blocked:     { label: "Guardrail Blocked",        color: "bg-error-container text-on-error-container" },
};

const WEB_MODES = [
  { id: "off", label: "Search Off" },
  { id: "web", label: "Web Search" },
  { id: "deep_research", label: "Deep Research" },
];

const QUALITY_LEVELS = [
  { id: "low", label: "Low" },
  { id: "medium", label: "Medium" },
  { id: "high", label: "High" },
];

function RouteBadge({ route }) {
  const r = ROUTE_LABELS[route] || { label: route, color: "bg-surface-subtle text-on-surface-variant" };
  return (
    <span className={`font-label text-label-sm px-sm py-xs rounded-full ${r.color}`}>
      {r.label}
    </span>
  );
}

const MARKDOWN_COMPONENTS = {
  table: ({ children }) => (
    <div className="my-md overflow-x-auto border border-outline-variant rounded-lg bg-surface-card">
      <table className="w-full text-left border-collapse min-w-[540px]">{children}</table>
    </div>
  ),
  thead: ({ children }) => (
    <thead className="bg-surface-subtle border-b border-outline-variant">{children}</thead>
  ),
  th: ({ children }) => (
    <th className="px-md py-sm font-label text-label-sm text-on-surface-variant uppercase whitespace-nowrap">
      {children}
    </th>
  ),
  td: ({ children }) => (
    <td className="px-md py-sm border-t border-outline-variant font-body text-body-sm text-on-surface align-top">
      {children}
    </td>
  ),
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noreferrer" className="text-primary underline hover:text-primary-hover">
      {children}
    </a>
  ),
  code: ({ inline, children }) =>
    inline ? (
      <code className="font-mono text-mono-sm bg-surface-subtle text-on-surface px-xs py-0.5 rounded-sm">
        {children}
      </code>
    ) : (
      <pre className="bg-surface-subtle border border-outline-variant rounded-lg p-md overflow-x-auto font-mono text-mono-sm text-on-surface my-sm">
        <code>{children}</code>
      </pre>
    ),
};

export default function Chat() {
  const { sessionId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();

  const [messages, setMessages] = useState([]);
  const [sessionMeta, setSessionMeta] = useState(null);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [uploadedFiles, setUploadedFiles] = useState([]);

  const [collectionList, setCollectionList] = useState([]);
  const [selectedCollectionId, setSelectedCollectionId] = useState("");
  const [agentList, setAgentList] = useState([]);
  const [selectedAgentId, setSelectedAgentId] = useState(searchParams.get("agentId") || "");
  const [webSearchMode, setWebSearchMode] = useState("off");
  const [quality, setQuality] = useState("medium");
  const [expandedRefs, setExpandedRefs] = useState({});
  const [emailDrafts, setEmailDrafts] = useState({});
  const [sendingEmailIdx, setSendingEmailIdx] = useState(null);
  const [emailErrors, setEmailErrors] = useState({});

  const bottomRef = useRef(null);
  const userName = localStorage.getItem("nexus_name") || "User";

  useEffect(() => {
    Promise.all([colApi.list(), agentsApi.list({ tab: "all" })])
      .then(([cRes, aRes]) => {
        setCollectionList(cRes.data || []);
        setAgentList(aRes.data || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    const paramAgent = searchParams.get("agentId");
    if (paramAgent) setSelectedAgentId(paramAgent);
  }, [searchParams]);

  useEffect(() => {
    if (!sessionId) {
      setMessages([]);
      setSessionMeta(null);
      return;
    }
    chatsApi
      .get(sessionId)
      .then(({ data }) => {
        setSessionMeta(data);
        setMessages(
          (data.messages || []).map((m) => ({
            ...m,
            pendingAction: m.metrics?.pending_action || null,
          }))
        );
        if (data.agent_id) setSelectedAgentId(String(data.agent_id));
        if (data.collection_id) setSelectedCollectionId(String(data.collection_id));
      })
      .catch(() => {});
  }, [sessionId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function executeQuery(queryText, errorIndex = null) {
    setLoading(true);
    try {
      const { data } = await queryApi.ask({
        query: queryText,
        collection_id: selectedCollectionId ? Number(selectedCollectionId) : null,
        agent_id: selectedAgentId ? Number(selectedAgentId) : null,
        session_id: sessionId ? Number(sessionId) : null,
        web_search_mode: webSearchMode,
        quality,
      });

      const assistantMsg = {
        role: "assistant",
        content: data.answer,
        sources: data.sources,
        trace: data.reasoning_trace,
        route: data.route,
        pii: data.pii_detected,
        guardrail: data.guardrail_triggered,
        pendingAction: data.pending_action || null,
        metrics: {
          latency_ms: data.latency_ms,
          tokens_used: data.tokens_used,
          prompt_tokens: data.prompt_tokens,
          completion_tokens: data.completion_tokens,
          quality: data.quality,
          web_search_mode: data.web_search_mode,
        },
      };

      setMessages((prev) =>
        errorIndex !== null
          ? prev.map((m, idx) => (idx === errorIndex ? assistantMsg : m))
          : [...prev, assistantMsg]
      );

      if (!sessionId && data.session_id) {
        navigate(`/chat/${data.session_id}`, { replace: true });
      }
      window.dispatchEvent(new CustomEvent("nexus:chats-updated"));
    } catch (err) {
      const detail = err.response?.data?.detail;
      const fallback = err.response
        ? `Request failed (HTTP ${err.response.status})`
        : err.message || "Something went wrong.";
      const errorMsg = {
        role: "error",
        content: typeof detail === "string" ? detail : fallback,
        retryQuery: queryText,
      };
      setMessages((prev) =>
        errorIndex !== null
          ? prev.map((m, idx) => (idx === errorIndex ? errorMsg : m))
          : [...prev, errorMsg]
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleSend() {
    const queryText = input.trim();
    if (!queryText || loading) return;
    setMessages((prev) => [...prev, { role: "user", content: queryText }]);
    setInput("");
    await executeQuery(queryText);
  }

  async function handleRetry(errorIndex, queryText) {
    if (loading || !queryText) return;
    await executeQuery(queryText, errorIndex);
  }

  async function handleConfirmEmail(msgIndex, baseAction) {
    const draft = emailDrafts[msgIndex] || baseAction;
    setSendingEmailIdx(msgIndex);
    setEmailErrors((prev) => ({ ...prev, [msgIndex]: "" }));
    try {
      const { data } = await queryApi.confirmEmail({
        session_id: sessionId ? Number(sessionId) : null,
        agent_id: selectedAgentId ? Number(selectedAgentId) : null,
        connector_id: baseAction.connector_id || null,
        to: draft.to || "",
        subject: draft.subject || "",
        body: draft.body || "",
      });

      setMessages((prev) => [
        ...prev.map((m, idx) =>
          idx === msgIndex
            ? {
                ...m,
                pendingAction: {
                  ...(m.pendingAction || {}),
                  ...draft,
                  status: "sent",
                  channel: data.channel,
                },
              }
            : m
        ),
        {
          role: "assistant",
          content: `Email sent via **${data.channel === "gmail_mcp" ? "Gmail MCP" : "SMTP Fallback"}** to \`${data.to}\` (Subject: *${data.subject}*).`,
          route: data.channel,
          trace: [`[EmailNode] Approved by user and dispatched via ${data.channel}.`],
          metrics: {},
        },
      ]);
      window.dispatchEvent(new CustomEvent("nexus:chats-updated"));
    } catch (err) {
      setEmailErrors((prev) => ({
        ...prev,
        [msgIndex]: err.response?.data?.detail || "Failed to send email.",
      }));
    } finally {
      setSendingEmailIdx(null);
    }
  }

  function handleCancelEmail(msgIndex) {
    setMessages((prev) =>
      prev.map((m, idx) =>
        idx === msgIndex && m.pendingAction
          ? { ...m, pendingAction: { ...m.pendingAction, status: "cancelled" } }
          : m
      )
    );
  }

  const toggleSaveSession = async () => {
    if (!sessionMeta) return;
    const { data } = await chatsApi.update(sessionMeta.id, { is_saved: !sessionMeta.is_saved });
    setSessionMeta((prev) => ({ ...prev, is_saved: data.is_saved }));
    window.dispatchEvent(new CustomEvent("nexus:chats-updated"));
  };

  const activeAgent = agentList.find((a) => String(a.id) === String(selectedAgentId));

  return (
    <div className="flex flex-col h-full bg-surface text-on-surface">
      {/* Top Header Bar */}
      <header className="bg-surface-card border-b border-outline-variant px-xl py-md flex flex-wrap items-center justify-between gap-md shrink-0">
        <div className="flex items-center gap-md">
          <h1 className="font-headline text-headline-md text-on-surface">
            {activeAgent ? activeAgent.name : "Enterprise Intelligent Agent"}
          </h1>
          <span className="font-label text-label-sm px-sm py-xs rounded-full bg-primary-container text-on-primary-container">
            {activeAgent ? activeAgent.category : "AI Orchestrator"}
          </span>
          {sessionMeta && (
            <button
              type="button"
              onClick={toggleSaveSession}
              className={`inline-flex items-center gap-xs px-md py-xs rounded-sm border font-label text-label-sm transition-colors cursor-pointer ${
                sessionMeta.is_saved
                  ? "bg-warning-container border-warning-accent/40 text-on-warning-container"
                  : "bg-surface-card border-outline-variant text-on-surface-variant hover:text-on-surface hover:border-outline"
              }`}
            >
              <span
                className="material-symbols-outlined text-[15px]"
                style={sessionMeta.is_saved ? { fontVariationSettings: "'FILL' 1" } : undefined}
              >
                star
              </span>
              <span>{sessionMeta.is_saved ? "Saved" : "Save Chat"}</span>
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-sm">
          <select
            aria-label="Agent selector"
            value={selectedAgentId}
            onChange={(e) => setSelectedAgentId(e.target.value)}
            className="px-md py-xs rounded-sm border border-outline bg-surface-card font-label text-label-lg text-on-surface focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
          >
            <option value="">General Enterprise Orchestrator</option>
            {agentList.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>

          {collectionList.length > 0 && (
            <select
              aria-label="Collection scope"
              value={selectedCollectionId}
              onChange={(e) => setSelectedCollectionId(e.target.value)}
              className="px-md py-xs rounded-sm border border-outline bg-surface-card font-label text-label-lg text-on-surface focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
            >
              <option value="">All Accessible Collections</option>
              {collectionList.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.chunk_count} chunks)
                </option>
              ))}
            </select>
          )}
        </div>
      </header>

      {/* Messages / Empty State */}
      <div className="flex-1 overflow-y-auto px-2xl py-xl">
        {messages.length === 0 ? (
          <div className="max-w-4xl mx-auto h-full flex flex-col justify-center gap-xl py-xl">
            <div className="text-center flex flex-col gap-xs">
              <h2 className="font-headline text-headline-lg text-on-surface">
                Welcome back, {userName} — Ready to start the day?
              </h2>
              <p className="font-body text-body-md text-on-surface-variant">
                {activeAgent?.description ||
                  "Select a pinned agent below or ask a question across your RBAC-scoped enterprise collections."}
              </p>
            </div>

            {activeAgent?.sample_questions?.length > 0 && (
              <div className="flex flex-wrap items-center justify-center gap-sm">
                {activeAgent.sample_questions.map((q, idx) => (
                  <button
                    key={idx}
                    type="button"
                    onClick={() => handleSend(q)}
                    className="inline-flex items-center gap-xs px-md py-sm rounded-full border border-outline-variant bg-surface-card hover:border-primary hover:bg-primary-container/40 font-body text-body-sm text-on-surface transition-colors cursor-pointer"
                  >
                    <span className="material-symbols-outlined text-[15px] text-primary" aria-hidden="true">
                      bolt
                    </span>
                    <span>{q}</span>
                  </button>
                ))}
              </div>
            )}

            {agentList.length > 0 && (
              <div className="grid grid-cols-1 md:grid-cols-3 gap-lg items-stretch">
                {agentList.slice(0, 3).map((a) => {
                  const selected = String(selectedAgentId) === String(a.id);
                  return (
                    <button
                      key={a.id}
                      type="button"
                      onClick={() => setSelectedAgentId(String(a.id))}
                      className={`text-left bg-surface-card border rounded-lg p-xl flex flex-col justify-between gap-md transition-colors cursor-pointer h-full ${
                        selected
                          ? "border-primary ring-2 ring-primary/15"
                          : "border-outline-variant hover:border-primary"
                      }`}
                    >
                      <div className="flex flex-col gap-xs">
                        <div className="flex items-center justify-between gap-sm">
                          <h3 className="font-title text-title-md text-on-surface">{a.name}</h3>
                          <span className="material-symbols-outlined text-[16px] text-primary" aria-hidden="true">
                            push_pin
                          </span>
                        </div>
                        <p className="font-body text-body-sm text-on-surface-variant line-clamp-3">
                          {a.description}
                        </p>
                      </div>
                      <div className="flex items-center justify-between pt-sm border-t border-outline-variant w-full">
                        <span className="font-label text-label-sm px-sm py-xs rounded-full bg-primary-container text-on-primary-container">
                          {a.category}
                        </span>
                        <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                          {a.chat_count} chats
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>
        ) : (
          <div className="max-w-4xl mx-auto flex flex-col gap-xl">
            {messages.map((msg, i) => {
              const refOpen = !!expandedRefs[i];
              const metrics = msg.metrics || {};

              if (msg.role === "user") {
                return (
                  <div key={i} className="flex justify-end">
                    <div className="max-w-2xl bg-primary text-on-primary rounded-xl px-lg py-md">
                      <p className="font-body text-body-md whitespace-pre-wrap">{msg.content}</p>
                    </div>
                  </div>
                );
              }

              if (msg.role === "error") {
                return (
                  <div
                    key={i}
                    className="bg-error-container border border-error-accent/30 rounded-xl px-lg py-md flex items-center justify-between gap-md"
                  >
                    <div className="flex items-center gap-sm min-w-0">
                      <span className="material-symbols-outlined text-[18px] text-error shrink-0">
                        warning
                      </span>
                      <span className="font-body text-body-sm text-on-error-container break-words">
                        {msg.content}
                      </span>
                    </div>
                    {msg.retryQuery && (
                      <button
                        type="button"
                        onClick={() => handleRetry(i, msg.retryQuery)}
                        disabled={loading}
                        className="inline-flex items-center gap-xs px-md py-xs rounded-sm bg-surface-card border border-error-accent/40 text-error font-label text-label-sm hover:bg-surface transition-colors cursor-pointer shrink-0 disabled:opacity-40"
                      >
                        <span>↻ Retry</span>
                      </button>
                    )}
                  </div>
                );
              }

              return (
                <article
                  key={i}
                  className="bg-surface-card border border-outline-variant rounded-xl p-xl flex flex-col gap-lg"
                >
                  {msg.guardrail && (
                    <div className="flex items-center gap-sm px-md py-sm rounded-sm bg-warning-container border border-warning-accent/30 text-on-warning-container font-label text-label-sm">
                      <span className="material-symbols-outlined text-[16px]">shield</span>
                      <span>{msg.guardrail}</span>
                    </div>
                  )}
                  {msg.pii && (
                    <div className="flex items-center gap-sm px-md py-sm rounded-sm bg-info-container border border-info-accent/30 text-on-info-container font-label text-label-sm">
                      <span className="material-symbols-outlined text-[16px]">lock</span>
                      <span>{msg.pii}</span>
                    </div>
                  )}

                  <div className="font-body text-body-md text-on-surface space-y-sm leading-relaxed">
                    <ReactMarkdown remarkPlugins={[remarkGfm]} components={MARKDOWN_COMPONENTS}>
                      {msg.content}
                    </ReactMarkdown>
                  </div>

                  {/* Confirmation Gate for Outbound Email */}
                  {msg.pendingAction?.type === "send_email" && (() => {
                    const action = msg.pendingAction;
                    const draft = emailDrafts[i] || action;
                    const isSent = action.status === "sent";
                    const isCancelled = action.status === "cancelled";
                    const locked = isSent || isCancelled;
                    const channelLabel =
                      action.channel === "gmail_mcp"
                        ? "Gmail MCP · send_message"
                        : action.channel === "smtp"
                        ? "SMTP Fallback"
                        : "Credentials Required (Gmail MCP / SMTP)";

                    return (
                      <section className="rounded-lg border border-outline-variant bg-surface p-lg flex flex-col gap-md">
                        <div className="flex flex-wrap items-center justify-between gap-sm">
                          <div className="flex items-center gap-xs">
                            <span className="material-symbols-outlined text-[18px] text-primary">
                              mark_email_read
                            </span>
                            <span className="font-title text-title-md text-on-surface">
                              Email Confirmation Gate
                            </span>
                          </div>
                          <span
                            className={`font-label text-label-sm px-sm py-0.5 rounded-full ${
                              isSent
                                ? "bg-healthy-container text-on-healthy-container"
                                : isCancelled
                                ? "bg-surface-subtle text-on-surface-muted"
                                : action.channel === "unconfigured"
                                ? "bg-warning-container text-on-warning-container"
                                : "bg-info-container text-on-info-container"
                            }`}
                          >
                            {isSent
                              ? `Sent via ${action.channel === "gmail_mcp" ? "Gmail MCP" : "SMTP"}`
                              : isCancelled
                              ? "Cancelled"
                              : channelLabel}
                          </span>
                        </div>

                        {emailErrors[i] && (
                          <div className="p-sm rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
                            {emailErrors[i]}
                          </div>
                        )}

                        <div className="grid grid-cols-1 md:grid-cols-2 gap-sm">
                          <label className="flex flex-col gap-xs">
                            <span className="font-label text-label-sm text-on-surface-muted">To</span>
                            <input
                              type="email"
                              disabled={locked}
                              value={draft.to || ""}
                              placeholder="recipient@company.com"
                              onChange={(e) =>
                                setEmailDrafts((prev) => ({
                                  ...prev,
                                  [i]: { ...draft, to: e.target.value },
                                }))
                              }
                              className="px-md py-xs rounded-sm border border-outline bg-surface-card text-body-sm text-on-surface disabled:opacity-60 focus:border-primary focus:outline-none"
                            />
                          </label>
                          <label className="flex flex-col gap-xs">
                            <span className="font-label text-label-sm text-on-surface-muted">Subject</span>
                            <input
                              type="text"
                              disabled={locked}
                              value={draft.subject || ""}
                              placeholder="Email subject"
                              onChange={(e) =>
                                setEmailDrafts((prev) => ({
                                  ...prev,
                                  [i]: { ...draft, subject: e.target.value },
                                }))
                              }
                              className="px-md py-xs rounded-sm border border-outline bg-surface-card text-body-sm text-on-surface disabled:opacity-60 focus:border-primary focus:outline-none"
                            />
                          </label>
                        </div>

                        <label className="flex flex-col gap-xs">
                          <span className="font-label text-label-sm text-on-surface-muted">Body</span>
                          <textarea
                            rows={4}
                            disabled={locked}
                            value={draft.body || ""}
                            onChange={(e) =>
                              setEmailDrafts((prev) => ({
                                ...prev,
                                [i]: { ...draft, body: e.target.value },
                              }))
                            }
                            className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-sm text-on-surface disabled:opacity-60 focus:border-primary focus:outline-none"
                          />
                        </label>

                        {!locked && (
                          <div className="flex flex-wrap items-center justify-end gap-sm">
                            <button
                              type="button"
                              onClick={() => handleCancelEmail(i)}
                              disabled={sendingEmailIdx === i}
                              className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card text-on-surface-variant hover:text-on-surface font-label text-label-sm cursor-pointer"
                            >
                              Cancel
                            </button>
                            <button
                              type="button"
                              onClick={() => handleConfirmEmail(i, action)}
                              disabled={sendingEmailIdx === i}
                              className="inline-flex items-center gap-xs px-lg py-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-sm cursor-pointer disabled:opacity-50"
                            >
                              <span className="material-symbols-outlined text-[16px]">send</span>
                              <span>{sendingEmailIdx === i ? "Sending..." : "Approve & Send Email"}</span>
                            </button>
                          </div>
                        )}
                      </section>
                    );
                  })()}

                  {/* Route Badge & Run Metrics */}
                  <div className="flex flex-wrap items-center justify-between gap-sm pt-md border-t border-outline-variant">
                    <div className="flex flex-wrap items-center gap-sm">
                      {msg.route && <RouteBadge route={msg.route} />}
                      <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                        {metrics.latency_ms > 0 ? `⚡ Run metrics: ${metrics.latency_ms.toLocaleString()} ms` : ""}
                        {metrics.tokens_used > 0 ? ` · ${metrics.tokens_used.toLocaleString()} tokens` : ""}
                        {metrics.quality ? ` · Quality: ${metrics.quality}` : ""}
                      </span>
                    </div>
                  </div>

                  {/* Expandable References (N) */}
                  {msg.sources?.length > 0 && (
                    <div className="border border-outline-variant rounded-lg bg-surface">
                      <button
                        type="button"
                        onClick={() => setExpandedRefs((prev) => ({ ...prev, [i]: !refOpen }))}
                        className="w-full px-md py-sm flex items-center justify-between cursor-pointer font-label text-label-lg text-on-surface select-none"
                      >
                        <span>📎 References ({msg.sources.length})</span>
                        <span className="material-symbols-outlined text-[18px] text-on-surface-muted">
                          {refOpen ? "expand_less" : "expand_more"}
                        </span>
                      </button>
                      {refOpen && (
                        <div className="px-md pb-md pt-xs grid grid-cols-1 md:grid-cols-2 gap-sm border-t border-outline-variant">
                          {msg.sources.map((s, si) => (
                            <SourceCard key={si} source={s} index={si + 1} />
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {msg.trace?.length > 0 && <ReasoningTrace trace={msg.trace} />}
                </article>
              );
            })}

            {loading && (
              <div className="bg-surface-card border border-outline-variant rounded-xl px-xl py-lg flex items-center gap-sm text-on-surface-variant">
                <span className="material-symbols-outlined text-[18px] text-primary animate-spin">
                  progress_activity
                </span>
                <span className="font-body text-body-sm">
                  Enterprise Intelligent Agent is reasoning across your sources...
                </span>
              </div>
            )}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      {/* Bottom Composer Dock */}
      <div className="bg-surface-card border-t border-outline-variant px-2xl py-md shrink-0">
        <div className="max-w-4xl mx-auto flex flex-col gap-sm">
          {showUpload && (
            <FileUpload onUploaded={(f) => setUploadedFiles((prev) => [...prev, f])} />
          )}

          {uploadedFiles.length > 0 && !showUpload && (
            <div className="flex flex-wrap gap-xs">
              {uploadedFiles.map((f, i) => (
                <span
                  key={i}
                  className="inline-flex items-center gap-xs px-sm py-xs rounded-full bg-primary-container text-on-primary-container font-mono text-mono-sm"
                >
                  {f.name} · {f.chunks} chunks
                </span>
              ))}
            </div>
          )}

          <div className="flex items-center gap-sm">
            <button
              type="button"
              onClick={() => setShowUpload((v) => !v)}
              title="Upload a file for context"
              className={`w-10 h-10 rounded-lg border flex items-center justify-center transition-colors cursor-pointer shrink-0 ${
                showUpload
                  ? "bg-primary-container border-primary text-primary"
                  : "border-outline-variant bg-surface text-on-surface-variant hover:text-primary hover:border-primary"
              }`}
            >
              <span className="material-symbols-outlined text-[20px]">attach_file</span>
            </button>

            <input
              type="text"
              placeholder="Ask anything about your organization..."
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && handleSend()}
              className="flex-1 px-lg py-sm rounded-lg border border-outline bg-surface-card text-body-md text-on-surface placeholder:text-on-surface-muted focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
            />

            <button
              type="button"
              onClick={handleSend}
              disabled={loading || !input.trim()}
              className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-40 font-label text-label-lg inline-flex items-center gap-xs transition-colors cursor-pointer shrink-0"
            >
              <span>Send</span>
              <span className="material-symbols-outlined text-[18px]">send</span>
            </button>
          </div>

          {/* Search Mode & Quality Bar */}
          <div className="flex flex-wrap items-center justify-between gap-md pt-xs">
            <div className="flex items-center gap-sm">
              <span className="font-label text-label-sm text-on-surface-muted">Web Search Mode:</span>
              <div className="inline-flex rounded-sm border border-outline-variant bg-surface p-0.5">
                {WEB_MODES.map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => setWebSearchMode(m.id)}
                    className={`px-sm py-xs rounded-sm font-label text-label-sm transition-colors cursor-pointer ${
                      webSearchMode === m.id
                        ? "bg-surface-card text-on-surface shadow-sm"
                        : "text-on-surface-variant hover:text-on-surface"
                    }`}
                  >
                    {m.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="flex items-center gap-sm">
              <span className="font-label text-label-sm text-on-surface-muted">Response Quality:</span>
              <div className="inline-flex rounded-sm border border-outline-variant bg-surface p-0.5">
                {QUALITY_LEVELS.map((q) => (
                  <button
                    key={q.id}
                    type="button"
                    onClick={() => setQuality(q.id)}
                    className={`px-sm py-xs rounded-sm font-label text-label-sm transition-colors cursor-pointer ${
                      quality === q.id
                        ? "bg-primary text-on-primary"
                        : "text-on-surface-variant hover:text-on-surface"
                    }`}
                  >
                    {q.label}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
