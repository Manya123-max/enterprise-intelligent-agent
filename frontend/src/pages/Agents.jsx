import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  agents as agentsApi,
  collections as colApi,
  connectors as connApi,
} from "../api/client";

const TABS = [
  { id: "all", label: "All Agents" },
  { id: "pinned", label: "Pinned" },
  { id: "recent", label: "Recent" },
  { id: "popular", label: "Popular" },
];

const WIZARD_STEPS = [
  { id: 1, label: "Identity" },
  { id: 2, label: "Agent Type" },
  { id: 3, label: "Agent Pattern" },
  { id: 4, label: "Tool Bindings" },
  { id: 5, label: "System Prompt" },
  { id: 6, label: "Guardrails + RBAC" },
  { id: 7, label: "Sample Questions" },
  { id: 8, label: "Review & Save" },
];

const AGENT_TYPES = [
  {
    id: "conversational",
    name: "Conversational",
    subtitle: "Interactive Q&A and policy self-service with cited answers.",
    icon: "forum",
  },
  {
    id: "analytical",
    name: "Analytical",
    subtitle: "Cross-source executive synthesis, KPI comparisons, and Markdown tables.",
    icon: "analytics",
  },
  {
    id: "workflow",
    name: "Workflow & Action",
    subtitle: "Executes bounded actions across Gmail MCP, CRM, and recurring digests.",
    icon: "account_tree",
  },
  {
    id: "triage",
    name: "Incident Triage",
    subtitle: "Correlates Jira issues, ADRs, and operational logs for root cause analysis.",
    icon: "bug_report",
  },
];

const AGENT_PATTERNS = [
  {
    id: "orchestrator",
    name: "Unified LangGraph Orchestrator",
    subtitle: "Routes dynamically across internal RAG, CRM, and web search based on query intent.",
    badge: "RECOMMENDED",
  },
  {
    id: "rag_only",
    name: "Strict Internal RAG-Only",
    subtitle: "Locks execution strictly to internal vector collections with web search disabled.",
    badge: "ISOLATED",
  },
  {
    id: "react_tools",
    name: "ReAct Tool Calling",
    subtitle: "Multi-step reasoning loop prioritizing external MCP tools and CRM queries.",
    badge: "ACTION",
  },
  {
    id: "parallel_synthesis",
    name: "Parallel Multi-Source Synthesis",
    subtitle: "Fires CRM + Internal RAG concurrently and merges evidence tables.",
    badge: "FAST",
  },
];

const TOOL_OPTIONS = [
  { id: "internal", label: "Internal Docs RAG", desc: "Vector search across scoped pgvector collections", icon: "library_books", sourceType: null },
  { id: "web", label: "Web Search & Crawler", desc: "Public research via Tavily and indexed web pages", icon: "language", sourceType: "web" },
  { id: "salesforce", label: "Salesforce CRM", desc: "Live SOQL queries + CRM opportunity indexing", icon: "cloud", sourceType: "salesforce" },
  { id: "gmail_mcp", label: "Gmail MCP Tools (30 Actions)", desc: "Read threads + send, draft, reply & label emails", icon: "mail", sourceType: "gmail" },
];

const CONNECTOR_ICONS = {
  gdrive: "add_to_drive",
  gmail: "mail",
  salesforce: "cloud",
  web: "language",
  slack: "tag",
  jira: "bug_report",
  sharepoint: "folder_shared",
  notion: "article",
  s3: "cloud_upload",
  postgres: "database",
};

const CAT_BADGES = {
  Support: "bg-primary-container text-on-primary-container",
  Client: "bg-info-container text-on-info-container",
  Custom: "bg-healthy-container text-on-healthy-container",
  HR: "bg-warning-container text-on-warning-container",
  Engineering: "bg-primary-container text-on-primary-container",
  Finance: "bg-healthy-container text-on-healthy-container",
};

const EMPTY_FORM = {
  name: "",
  description: "",
  category: "Custom",
  agent_type: "conversational",
  agent_pattern: "orchestrator",
  system_prompt: "",
  llm_endpoint_id: "",
  collection_ids: [],
  enabled_tools: ["internal"],
  guardrail_profile_ids: [],
  allowed_roles: ["admin", "analyst", "viewer"],
  allowed_departments: [],
  scheduling_enabled: false,
  sample_questions: [""],
  is_pinned: false,
};

export default function Agents() {
  const navigate = useNavigate();
  const [list, setList] = useState([]);
  const [categories, setCategories] = useState(["Custom", "Support", "HR", "Client", "Finance", "Engineering"]);
  const [endpoints, setEndpoints] = useState([]);
  const [collections, setCollections] = useState([]);
  const [connectors, setConnectors] = useState([]);
  const [adapters, setAdapters] = useState([]);
  const [options, setOptions] = useState({
    guardrail_profiles: [],
    roles: ["admin", "analyst", "viewer"],
    departments: ["Engineering", "Finance", "HR", "Sales", "Operations"],
  });

  const [tab, setTab] = useState("all");
  const [category, setCategory] = useState("All");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  // Wizard state: null = gallery view, { mode: "create" | "edit", agent: obj | null }
  const [wizard, setWizard] = useState(null);
  const [step, setStep] = useState(1);
  const [form, setForm] = useState(EMPTY_FORM);
  const [newDept, setNewDept] = useState("");

  const loadAgents = async () => {
    setLoading(true);
    try {
      const { data } = await agentsApi.list({
        tab,
        category: category === "All" ? undefined : category,
        search: search || undefined,
      });
      setList(data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load agents");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    Promise.all([
      agentsApi.categories(),
      agentsApi.endpoints(),
      colApi.list(),
      agentsApi.options(),
      connApi.list(),
      connApi.adapters(),
    ])
      .then(([catRes, epRes, colRes, optRes, connRes, adapRes]) => {
        setCategories(catRes.data);
        setEndpoints(epRes.data);
        setCollections(colRes.data);
        if (optRes?.data) setOptions(optRes.data);
        if (connRes?.data) setConnectors(connRes.data);
        if (adapRes?.data) setAdapters(adapRes.data);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadAgents();
  }, [tab, category, search]);

  const togglePin = async (e, agent) => {
    e.stopPropagation();
    await agentsApi.update(agent.id, { is_pinned: !agent.is_pinned });
    await loadAgents();
  };

  const openCreateWizard = () => {
    setError("");
    setForm(EMPTY_FORM);
    setStep(1);
    setWizard({ mode: "create", agent: null });
  };

  const openEditWizard = (e, agent, startStep = 1) => {
    e.stopPropagation();
    setError("");
    setForm({
      name: agent.name || "",
      description: agent.description || "",
      category: agent.category || "Custom",
      agent_type: agent.agent_type || "conversational",
      agent_pattern: agent.agent_pattern || "orchestrator",
      system_prompt: agent.system_prompt || "",
      llm_endpoint_id: agent.llm_endpoint_id ? String(agent.llm_endpoint_id) : "",
      collection_ids: agent.collection_ids || [],
      enabled_tools: agent.enabled_tools?.length ? agent.enabled_tools : ["internal"],
      guardrail_profile_ids: agent.guardrail_profile_ids || [],
      allowed_roles: agent.allowed_roles?.length ? agent.allowed_roles : ["admin", "analyst", "viewer"],
      allowed_departments: agent.allowed_departments || [],
      scheduling_enabled: Boolean(agent.scheduling_enabled),
      sample_questions: agent.sample_questions?.length ? agent.sample_questions : [""],
      is_pinned: Boolean(agent.is_pinned),
    });
    setStep(startStep);
    setWizard({ mode: "edit", agent });
  };

  const toggleArrayItem = (field, value) => {
    const cur = form[field] || [];
    const next = cur.includes(value) ? cur.filter((x) => x !== value) : [...cur, value];
    setForm({ ...form, [field]: next });
  };

  const handleSaveWizard = async (e) => {
    e.preventDefault();
    if (!form.name.trim() || !form.system_prompt.trim()) {
      setError("Agent Name and System Prompt are required.");
      setStep(!form.name.trim() ? 1 : 5);
      return;
    }
    setSaving(true);
    setError("");
    const payload = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      category: form.category,
      agent_type: form.agent_type,
      agent_pattern: form.agent_pattern,
      system_prompt: form.system_prompt.trim(),
      llm_endpoint_id: form.llm_endpoint_id ? Number(form.llm_endpoint_id) : (wizard.mode === "edit" ? 0 : null),
      collection_ids: form.collection_ids,
      enabled_tools: form.enabled_tools,
      guardrail_profile_ids: form.guardrail_profile_ids,
      allowed_roles: form.allowed_roles,
      allowed_departments: form.allowed_departments,
      scheduling_enabled: form.scheduling_enabled,
      sample_questions: form.sample_questions.map((q) => q.trim()).filter(Boolean),
      is_pinned: form.is_pinned,
    };

    try {
      if (wizard.mode === "edit" && wizard.agent) {
        await agentsApi.update(wizard.agent.id, payload);
      } else {
        await agentsApi.create(payload);
      }
      setWizard(null);
      await loadAgents();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to save agent");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteAgent = async () => {
    if (!wizard?.agent) return;
    if (!window.confirm(`Delete agent "${wizard.agent.name}"? Existing chats will remain in history.`)) return;
    try {
      await agentsApi.remove(wizard.agent.id);
      setWizard(null);
      await loadAgents();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to delete agent");
    }
  };

  const addDepartment = () => {
    const val = newDept.trim();
    if (!val) return;
    if (!options.departments.includes(val)) {
      setOptions((prev) => ({ ...prev, departments: [...prev.departments, val] }));
    }
    if (!form.allowed_departments.includes(val)) {
      setForm((prev) => ({ ...prev, allowed_departments: [...prev.allowed_departments, val] }));
    }
    setNewDept("");
  };

  // ── Full 8-Step Create / Edit Agent Wizard ─────────────────────────────────
  if (wizard) {
    const isEdit = wizard.mode === "edit";
    const currentVer = wizard.agent?.version || 1;
    const selectedProfiles = options.guardrail_profiles.filter((p) =>
      form.guardrail_profile_ids.includes(p.id)
    );
    const allDepartments = Array.from(new Set([...options.departments, ...(form.allowed_departments || [])]));

    return (
      <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
        {/* Top Header */}
        <header className="flex flex-wrap items-start justify-between gap-md shrink-0">
          <div>
            <div className="flex items-center gap-sm">
              <span className="w-1 h-6 rounded-full bg-primary" aria-hidden="true" />
              <h1 className="font-headline text-headline-lg text-on-surface">
                {isEdit ? "Edit Agent" : "Create New Agent"}
              </h1>
              {isEdit && (
                <span className="font-mono text-mono-sm px-sm py-0.5 rounded-full bg-primary-container text-on-primary-container tabular-nums">
                  v{currentVer} → v{currentVer + 1}
                </span>
              )}
            </div>
            <p className="font-body text-body-md text-on-surface-variant mt-xs">
              {isEdit
                ? `Editing "${wizard.agent.name}" · Changes will be saved as a new version.`
                : "Configure identity, pattern, tool bindings, guardrails, and RBAC access before publishing."}
            </p>
          </div>
          <button
            type="button"
            onClick={() => setWizard(null)}
            className="inline-flex items-center gap-xs px-md py-sm rounded-sm border border-outline-variant bg-surface-card text-on-surface-variant hover:text-on-surface hover:border-outline font-label text-label-lg cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">close</span>
            <span>Cancel</span>
          </button>
        </header>

        {/* 8-Step Horizontal Stepper */}
        <nav aria-label="Agent configuration steps" className="bg-surface-card border border-outline-variant rounded-xl px-md py-sm shrink-0">
          <ol className="flex flex-wrap items-center justify-between gap-xs">
            {WIZARD_STEPS.map((s, idx) => {
              const done = s.id < step;
              const active = s.id === step;
              return (
                <li key={s.id} className="flex items-center gap-xs">
                  <button
                    type="button"
                    onClick={() => setStep(s.id)}
                    className={`flex items-center gap-xs px-sm py-xs rounded-full font-label text-label-sm whitespace-nowrap transition-colors cursor-pointer ${
                      active
                        ? "bg-primary-container text-on-primary-container ring-1 ring-primary/40"
                        : done
                        ? "text-on-surface hover:bg-surface-subtle"
                        : "text-on-surface-muted hover:text-on-surface"
                    }`}
                  >
                    <span
                      className={`w-5 h-5 rounded-full flex items-center justify-center text-[11px] font-mono tabular-nums shrink-0 ${
                        active || done
                          ? "bg-primary text-on-primary"
                          : "bg-surface-subtle text-on-surface-muted border border-outline-variant"
                      }`}
                    >
                      {done ? (
                        <span className="material-symbols-outlined text-[13px]">check</span>
                      ) : (
                        s.id
                      )}
                    </span>
                    <span>{s.label}</span>
                  </button>
                  {idx < WIZARD_STEPS.length - 1 && (
                    <span className="w-3 hidden xl:block h-px bg-outline-variant shrink-0" aria-hidden="true" />
                  )}
                </li>
              );
            })}
          </ol>
        </nav>

        {error && (
          <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
            {error}
          </div>
        )}

        {/* Step Body */}
        <form
          onSubmit={handleSaveWizard}
          className="bg-surface-card border border-outline-variant rounded-xl p-2xl flex flex-col gap-xl flex-1 justify-between"
        >
          {/* Step 1: Identity */}
          {step === 1 && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-xl">
              <div className="lg:col-span-2 flex flex-col gap-lg">
                <h2 className="font-headline text-headline-md text-on-surface">1. Agent Identity</h2>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Agent Name *</span>
                    <input
                      required
                      placeholder="e.g. Contract-to-Payout Reconciliation Agent"
                      value={form.name}
                      onChange={(e) => setForm({ ...form, name: e.target.value })}
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
                    />
                  </label>
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Category</span>
                    <select
                      value={form.category}
                      onChange={(e) => setForm({ ...form, category: e.target.value })}
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                    >
                      {categories.map((c) => (
                        <option key={c} value={c}>{c}</option>
                      ))}
                    </select>
                  </label>
                </div>

                <label className="flex flex-col gap-xs">
                  <span className="font-label text-label-lg text-on-surface">Description</span>
                  <textarea
                    rows={3}
                    placeholder="What business workflows does this agent handle?"
                    value={form.description}
                    onChange={(e) => setForm({ ...form, description: e.target.value })}
                    className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                  />
                </label>

                <label className="flex items-center gap-sm text-body-md text-on-surface cursor-pointer pt-xs">
                  <input
                    type="checkbox"
                    checked={form.is_pinned}
                    onChange={(e) => setForm({ ...form, is_pinned: e.target.checked })}
                    className="rounded-sm text-primary focus:ring-primary"
                  />
                  <span>Pin this agent to the Workspace Home &amp; Gallery</span>
                </label>
              </div>

              <aside className="bg-surface border border-outline-variant rounded-lg p-xl flex flex-col gap-sm h-fit">
                <span className="font-label text-label-sm uppercase text-on-surface-muted">IDENTITY &amp; VERSIONING</span>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Clear naming and department categorization help employees pick the right assistant from the Agent Gallery without trial and error.
                </p>
                {isEdit && (
                  <p className="font-mono text-mono-sm text-primary pt-xs">
                    Current published version: v{currentVer}
                  </p>
                )}
              </aside>
            </div>
          )}

          {/* Step 2: Agent Type */}
          {step === 2 && (
            <div className="flex flex-col gap-lg">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">2. Select Agent Type</h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Defines the primary interaction style and output structure expected from this agent.
                </p>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
                {AGENT_TYPES.map((t) => {
                  const selected = form.agent_type === t.id;
                  return (
                    <button
                      key={t.id}
                      type="button"
                      onClick={() => setForm({ ...form, agent_type: t.id })}
                      className={`text-left p-xl rounded-lg border transition-colors cursor-pointer flex items-start gap-md ${
                        selected
                          ? "border-primary bg-primary-container/40 ring-1 ring-primary"
                          : "border-outline-variant bg-surface hover:border-primary"
                      }`}
                    >
                      <span className={`material-symbols-outlined text-[24px] mt-0.5 ${selected ? "text-primary" : "text-on-surface-variant"}`}>
                        {t.icon}
                      </span>
                      <div className="flex flex-col gap-xs">
                        <span className="font-title text-title-md text-on-surface">{t.name}</span>
                        <span className="font-body text-body-sm text-on-surface-variant">{t.subtitle}</span>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {/* Step 3: Agent Pattern & Model */}
          {step === 3 && (
            <div className="flex flex-col gap-lg">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">3. Execution Pattern &amp; Model</h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Choose the orchestration strategy and optionally pin this agent to a specific LLM endpoint.
                </p>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
                {AGENT_PATTERNS.map((p) => {
                  const selected = form.agent_pattern === p.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => setForm({ ...form, agent_pattern: p.id })}
                      className={`text-left p-xl rounded-lg border transition-colors cursor-pointer flex flex-col gap-xs ${
                        selected
                          ? "border-primary bg-primary-container/40 ring-1 ring-primary"
                          : "border-outline-variant bg-surface hover:border-primary"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-sm">
                        <span className="font-title text-title-md text-on-surface">{p.name}</span>
                        <span className="font-mono text-mono-sm px-sm py-0.5 rounded-sm bg-surface-card border border-outline-variant text-on-surface-muted">
                          {p.badge}
                        </span>
                      </div>
                      <span className="font-body text-body-sm text-on-surface-variant">{p.subtitle}</span>
                    </button>
                  );
                })}
              </div>

              <label className="flex flex-col gap-xs max-w-lg pt-sm">
                <span className="font-label text-label-lg text-on-surface">Pinned LLM Endpoint</span>
                <select
                  value={form.llm_endpoint_id}
                  onChange={(e) => setForm({ ...form, llm_endpoint_id: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
                >
                  <option value="">Platform Default Endpoint</option>
                  {endpoints.map((ep) => (
                    <option key={ep.id} value={ep.id}>
                      {ep.name} ({ep.model_id})
                    </option>
                  ))}
                </select>
              </label>
            </div>
          )}

          {/* Step 4: Tool Bindings & Scoped Collections */}
          {step === 4 && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-xl">
              <div className="flex flex-col gap-md">
                <div className="flex flex-wrap items-center justify-between gap-sm">
                  <div>
                    <h2 className="font-headline text-headline-md text-on-surface">4. Tools &amp; Connector Bindings</h2>
                    <p className="font-body text-body-sm text-on-surface-variant">
                      Bind core agent capabilities and enterprise data connectors.
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate("/connectors")}
                    className="inline-flex items-center gap-xs px-md py-xs rounded-sm border border-primary/30 bg-primary-container text-on-primary-container hover:bg-primary/15 font-label text-label-sm cursor-pointer shrink-0"
                  >
                    <span>Tools &amp; Connectors</span>
                    <span className="material-symbols-outlined text-[15px]">open_in_new</span>
                  </button>
                </div>

                {/* Core Intelligence & MCP Tools */}
                <div className="flex flex-col gap-xs">
                  <span className="font-label text-label-sm uppercase text-on-surface-muted">
                    Core Capabilities &amp; MCP
                  </span>
                  {TOOL_OPTIONS.map((t) => {
                    const active = form.enabled_tools.includes(t.id);
                    const matchedConns = t.sourceType
                      ? connectors.filter((c) => c.source_type === t.sourceType)
                      : [];
                    return (
                      <div
                        key={t.id}
                        role="button"
                        tabIndex={0}
                        onClick={() => toggleArrayItem("enabled_tools", t.id)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            toggleArrayItem("enabled_tools", t.id);
                          }
                        }}
                        className={`text-left p-md rounded-lg border transition-colors cursor-pointer flex items-center justify-between gap-md ${
                          active
                            ? "border-primary bg-primary-container/40"
                            : "border-outline-variant bg-surface hover:border-primary"
                        }`}
                      >
                        <div className="flex items-start gap-sm min-w-0">
                          <span className="material-symbols-outlined text-[20px] text-primary mt-0.5 shrink-0">
                            {t.icon}
                          </span>
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-xs">
                              <span className="font-label text-label-lg text-on-surface">{t.label}</span>
                              {t.sourceType && (
                                <span
                                  className={`font-label text-label-sm px-sm py-0.5 rounded-full ${
                                    matchedConns.length > 0
                                      ? "bg-healthy-container text-on-healthy-container"
                                      : "bg-surface-subtle text-on-surface-muted"
                                  }`}
                                >
                                  {matchedConns.length > 0 ? `Connected (${matchedConns.length})` : "Not configured"}
                                </span>
                              )}
                            </div>
                            <div className="font-body text-body-sm text-on-surface-variant">{t.desc}</div>
                          </div>
                        </div>
                        <div className="flex items-center gap-sm shrink-0">
                          {t.sourceType && matchedConns.length === 0 && (
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                navigate(`/connectors?adapter=${t.sourceType}`);
                              }}
                              className="px-sm py-xs rounded-sm border border-outline-variant bg-surface-card hover:border-primary font-label text-label-sm text-primary cursor-pointer"
                            >
                              Setup →
                            </button>
                          )}
                          <span className={`material-symbols-outlined text-[20px] ${active ? "text-primary" : "text-on-surface-muted"}`}>
                            {active ? "check_box" : "check_box_outline_blank"}
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>

                {/* Additional Enterprise Connectors from Tools & Connectors */}
                <div className="flex flex-col gap-xs pt-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-label text-label-sm uppercase text-on-surface-muted">
                      Enterprise Connectors
                    </span>
                    <button
                      type="button"
                      onClick={() => navigate("/connectors")}
                      className="font-label text-label-sm text-primary hover:underline cursor-pointer"
                    >
                      Configure all connectors →
                    </button>
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-sm max-h-60 overflow-y-auto pr-xs">
                    {adapters
                      .filter((a) => !["web", "salesforce", "gmail"].includes(a.type))
                      .map((a) => {
                        const active = form.enabled_tools.includes(a.type);
                        const matched = connectors.filter((c) => c.source_type === a.type);
                        return (
                          <div
                            key={a.type}
                            role="button"
                            tabIndex={0}
                            onClick={() => toggleArrayItem("enabled_tools", a.type)}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" || e.key === " ") {
                                e.preventDefault();
                                toggleArrayItem("enabled_tools", a.type);
                              }
                            }}
                            className={`p-md rounded-lg border transition-colors cursor-pointer flex flex-col justify-between gap-sm ${
                              active
                                ? "border-primary bg-primary-container/40"
                                : "border-outline-variant bg-surface hover:border-primary"
                            }`}
                          >
                            <div className="flex items-start justify-between gap-xs">
                              <div className="flex items-center gap-xs min-w-0">
                                <span className="material-symbols-outlined text-[18px] text-primary shrink-0">
                                  {CONNECTOR_ICONS[a.type] || "extension"}
                                </span>
                                <span className="font-label text-label-lg text-on-surface truncate">
                                  {a.name}
                                </span>
                              </div>
                              <span className={`material-symbols-outlined text-[18px] shrink-0 ${active ? "text-primary" : "text-on-surface-muted"}`}>
                                {active ? "check_box" : "check_box_outline_blank"}
                              </span>
                            </div>
                            <div className="flex items-center justify-between gap-xs">
                              <span
                                className={`font-label text-label-sm px-sm py-0.5 rounded-full ${
                                  matched.length > 0
                                    ? "bg-healthy-container text-on-healthy-container"
                                    : "bg-surface-subtle text-on-surface-muted"
                                }`}
                              >
                                {matched.length > 0 ? `${matched.length} active` : "Not configured"}
                              </span>
                              <button
                                type="button"
                                onClick={(e) => {
                                  e.stopPropagation();
                                  navigate(`/connectors?adapter=${a.type}`);
                                }}
                                className="font-label text-label-sm text-primary hover:underline cursor-pointer"
                              >
                                {matched.length > 0 ? "Manage →" : "Setup →"}
                              </button>
                            </div>
                          </div>
                        );
                      })}
                  </div>
                </div>
              </div>

              <div className="flex flex-col gap-md">
                <h2 className="font-headline text-headline-md text-on-surface">Scoped Knowledge Collections</h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Bind vector collections accessible to this agent (subject to user RBAC at query time).
                </p>
                <div className="flex flex-col gap-sm p-md rounded-lg border border-outline-variant bg-surface max-h-80 overflow-y-auto">
                  {collections.length === 0 ? (
                    <span className="font-body text-body-sm text-on-surface-muted">No collections configured yet.</span>
                  ) : (
                    collections.map((c) => {
                      const checked = form.collection_ids.includes(c.id);
                      return (
                        <label key={c.id} className="flex items-start gap-sm p-sm rounded-sm bg-surface-card border border-outline-variant cursor-pointer hover:border-primary">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleArrayItem("collection_ids", c.id)}
                            className="mt-1 rounded-sm text-primary focus:ring-primary"
                          />
                          <div className="flex flex-col">
                            <span className="font-label text-label-lg text-on-surface">{c.name}</span>
                            {c.description && (
                              <span className="font-body text-body-sm text-on-surface-variant">{c.description}</span>
                            )}
                          </div>
                        </label>
                      );
                    })
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Step 5: System Prompt */}
          {step === 5 && (
            <div className="flex flex-col gap-md">
              <div className="flex flex-wrap items-center justify-between gap-sm">
                <div>
                  <h2 className="font-headline text-headline-md text-on-surface">5. System Prompt &amp; Instructions</h2>
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Define persona, citation requirements, formatting rules, and escalation boundaries.
                  </p>
                </div>
                <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                  {form.system_prompt.length} chars
                </span>
              </div>

              <textarea
                required
                rows={10}
                placeholder="You are an enterprise specialist. Cite all internal documents inline using [1], [2] and format multi-item comparisons as Markdown tables..."
                value={form.system_prompt}
                onChange={(e) => setForm({ ...form, system_prompt: e.target.value })}
                className="w-full px-lg py-md rounded-lg border border-outline bg-surface font-mono text-mono-sm text-on-surface focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
              />
            </div>
          )}

          {/* Step 6: Guardrails + RBAC (matching 3-column layout from OneSpaceMesh screenshot) */}
          {step === 6 && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-xl items-start">
              {/* Left Column: Guardrail profiles */}
              <div className="flex flex-col gap-md">
                <div>
                  <h2 className="font-title text-title-md text-on-surface">Guardrail profiles</h2>
                  <p className="font-body text-body-sm text-on-surface-variant mt-xs">
                    Select one or more guardrail profiles to apply to this agent.
                  </p>
                </div>

                <div className="flex flex-wrap gap-xs">
                  {options.guardrail_profiles.map((p) => {
                    const selected = form.guardrail_profile_ids.includes(p.id);
                    return (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => toggleArrayItem("guardrail_profile_ids", p.id)}
                        className={`inline-flex items-center gap-xs px-md py-xs rounded-full font-label text-label-sm border transition-colors cursor-pointer ${
                          selected
                            ? "bg-primary-container border-primary/40 text-on-primary-container"
                            : "bg-surface border-outline-variant text-on-surface-variant hover:border-outline"
                        }`}
                      >
                        <span>{p.name}</span>
                        {selected && (
                          <span className="material-symbols-outlined text-[14px]">close</span>
                        )}
                      </button>
                    );
                  })}
                </div>

                <div className="flex flex-col gap-xs pt-xs">
                  {selectedProfiles.length === 0 ? (
                    <div className="p-md rounded-lg border border-outline-variant bg-surface font-body text-body-sm text-on-surface-muted">
                      No agent-specific profile selected — collection &amp; platform defaults apply.
                    </div>
                  ) : (
                    selectedProfiles.map((p) => (
                      <div key={p.id} className="p-md rounded-lg border border-outline-variant bg-surface flex items-center justify-between gap-sm">
                        <div className="flex items-center gap-sm min-w-0">
                          <span className="material-symbols-outlined text-[18px] text-primary">shield</span>
                          <span className="font-label text-label-lg text-on-surface truncate">{p.name}</span>
                        </div>
                        <span className="font-mono text-mono-sm text-on-surface-muted shrink-0">
                          {p.rule_count} rules · {p.action}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              </div>

              {/* Middle Column: Allowed roles, Allowed departments, Scheduling */}
              <div className="flex flex-col gap-lg">
                <div className="flex flex-col gap-sm">
                  <span className="font-title text-title-md text-on-surface">Allowed roles</span>
                  <div className="flex flex-wrap gap-xs">
                    {options.roles.map((r) => {
                      const active = form.allowed_roles.includes(r);
                      return (
                        <button
                          key={r}
                          type="button"
                          onClick={() => toggleArrayItem("allowed_roles", r)}
                          className={`inline-flex items-center gap-xs px-md py-xs rounded-full font-label text-label-sm border transition-colors cursor-pointer capitalize ${
                            active
                              ? "bg-primary-container border-primary/40 text-on-primary-container"
                              : "bg-surface border-outline-variant text-on-surface-variant hover:border-outline"
                          }`}
                        >
                          <span>{r}</span>
                          {active && <span className="material-symbols-outlined text-[14px]">close</span>}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex flex-col gap-sm">
                  <span className="font-title text-title-md text-on-surface">Allowed departments</span>
                  <div className="flex flex-wrap gap-xs">
                    {allDepartments.map((d) => {
                      const active = form.allowed_departments.includes(d);
                      return (
                        <button
                          key={d}
                          type="button"
                          onClick={() => toggleArrayItem("allowed_departments", d)}
                          className={`inline-flex items-center gap-xs px-md py-xs rounded-full font-label text-label-sm border transition-colors cursor-pointer ${
                            active
                              ? "bg-primary-container border-primary/40 text-on-primary-container"
                              : "bg-surface border-outline-variant text-on-surface-variant hover:border-outline"
                          }`}
                        >
                          <span>{d}</span>
                          {active && <span className="material-symbols-outlined text-[14px]">close</span>}
                        </button>
                      );
                    })}
                  </div>
                  <div className="flex gap-xs pt-xs">
                    <input
                      type="text"
                      value={newDept}
                      onChange={(e) => setNewDept(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          e.preventDefault();
                          addDepartment();
                        }
                      }}
                      placeholder="Add department..."
                      className="flex-1 px-md py-xs rounded-sm border border-outline bg-surface-card text-body-sm text-on-surface focus:border-primary focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={addDepartment}
                      className="px-md py-xs rounded-sm border border-outline-variant bg-surface hover:border-primary font-label text-label-sm text-on-surface cursor-pointer"
                    >
                      Add
                    </button>
                  </div>
                  <span className="font-body text-body-sm text-on-surface-muted">
                    Leave empty to allow all departments.
                  </span>
                </div>

                <div className="flex flex-col gap-sm pt-xs">
                  <span className="font-title text-title-md text-on-surface">Scheduling</span>
                  <label className="flex items-start gap-md cursor-pointer">
                    <button
                      type="button"
                      role="switch"
                      aria-checked={form.scheduling_enabled}
                      onClick={() => setForm({ ...form, scheduling_enabled: !form.scheduling_enabled })}
                      className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors cursor-pointer ${
                        form.scheduling_enabled ? "bg-primary" : "bg-outline"
                      }`}
                    >
                      <span
                        className={`inline-block h-4 w-4 transform rounded-full bg-on-primary transition-transform ${
                          form.scheduling_enabled ? "translate-x-6" : "translate-x-1"
                        }`}
                      />
                    </button>
                    <div className="flex flex-col">
                      <span className="font-label text-label-lg text-on-surface">Enable scheduling</span>
                      <span className="font-body text-body-sm text-on-surface-muted">
                        Allow this agent to be scheduled for recurring reports.
                      </span>
                    </div>
                  </label>
                </div>

                <div className="p-md rounded-lg bg-info-container border border-info-accent/30 flex items-start gap-sm text-on-info-container">
                  <span className="material-symbols-outlined text-[18px] text-info shrink-0 mt-0.5">info</span>
                  <span className="font-body text-body-sm">
                    Fine-grained RBAC overrides — collection-level read/cite rules and connector scoping — are enforced automatically on every query.
                  </span>
                </div>
              </div>

              {/* Right Column: Explanatory Card */}
              <aside className="bg-surface border border-outline-variant rounded-xl p-xl flex flex-col gap-md">
                <span className="font-label text-label-sm uppercase text-on-surface-muted">
                  WHY GUARDRAILS + RBAC ARE SPLIT
                </span>
                <p className="font-body text-body-sm text-on-surface-variant">
                  <strong className="text-on-surface">Guardrails</strong> govern what the agent can say and do (scope, PII masking, regex block/warn triggers).
                </p>
                <p className="font-body text-body-sm text-on-surface-variant">
                  <strong className="text-on-surface">RBAC</strong> governs <em>who</em> can invoke the agent at all based on role and department.
                </p>
                <p className="font-body text-body-sm text-on-surface-muted pt-xs border-t border-outline-variant">
                  Denied invocations and triggered guardrails are logged immediately to the Compliance Audit Log.
                </p>
              </aside>
            </div>
          )}

          {/* Step 7: Sample Questions */}
          {step === 7 && (
            <div className="flex flex-col gap-md max-w-2xl">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">7. Sample Starter Questions</h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  Shown as one-click quick prompts when a user selects this agent in an empty chat workspace.
                </p>
              </div>
              <div className="flex flex-col gap-sm">
                {form.sample_questions.map((q, idx) => (
                  <div key={idx} className="flex items-center gap-sm">
                    <input
                      value={q}
                      onChange={(e) => {
                        const next = [...form.sample_questions];
                        next[idx] = e.target.value;
                        setForm({ ...form, sample_questions: next });
                      }}
                      placeholder={`Starter prompt #${idx + 1}...`}
                      className="flex-1 px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() =>
                        setForm({
                          ...form,
                          sample_questions:
                            form.sample_questions.length > 1
                              ? form.sample_questions.filter((_, i) => i !== idx)
                              : [""],
                        })
                      }
                      className="p-sm rounded-sm border border-outline-variant text-on-surface-muted hover:text-error hover:border-error-accent/40 cursor-pointer"
                      title="Remove prompt"
                    >
                      <span className="material-symbols-outlined text-[18px]">delete</span>
                    </button>
                  </div>
                ))}
              </div>
              <button
                type="button"
                onClick={() => setForm({ ...form, sample_questions: [...form.sample_questions, ""] })}
                className="self-start inline-flex items-center gap-xs px-md py-xs rounded-sm border border-outline-variant bg-surface hover:border-primary font-label text-label-sm text-on-surface cursor-pointer"
              >
                <span className="material-symbols-outlined text-[16px]">add</span>
                <span>Add Sample Question</span>
              </button>
            </div>
          )}

          {/* Step 8: Review & Save */}
          {step === 8 && (
            <div className="flex flex-col gap-lg">
              <div>
                <h2 className="font-headline text-headline-md text-on-surface">8. Review &amp; Confirm</h2>
                <p className="font-body text-body-sm text-on-surface-variant">
                  {isEdit
                    ? `Verify updated settings before saving as version v${currentVer + 1}.`
                    : "Verify configuration before publishing to the Agent Gallery."}
                </p>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-md">
                <div className="p-lg rounded-lg bg-surface border border-outline-variant flex flex-col gap-xs">
                  <span className="font-label text-label-sm text-on-surface-muted uppercase">Identity</span>
                  <span className="font-title text-title-md text-on-surface">{form.name || "Untitled"}</span>
                  <span className="font-body text-body-sm text-on-surface-variant">{form.category} · Pinned: {form.is_pinned ? "Yes" : "No"}</span>
                </div>
                <div className="p-lg rounded-lg bg-surface border border-outline-variant flex flex-col gap-xs">
                  <span className="font-label text-label-sm text-on-surface-muted uppercase">Type &amp; Pattern</span>
                  <span className="font-mono text-mono-sm text-on-surface">{form.agent_type} / {form.agent_pattern}</span>
                  <span className="font-body text-body-sm text-on-surface-variant">
                    LLM: {endpoints.find((e) => String(e.id) === String(form.llm_endpoint_id))?.name || "Platform Default"}
                  </span>
                </div>
                <div className="p-lg rounded-lg bg-surface border border-outline-variant flex flex-col gap-xs">
                  <span className="font-label text-label-sm text-on-surface-muted uppercase">Tools &amp; Collections</span>
                  <span className="font-mono text-mono-sm text-on-surface">{form.enabled_tools.join(", ") || "None"}</span>
                  <span className="font-body text-body-sm text-on-surface-variant">{form.collection_ids.length} scoped collection(s)</span>
                </div>
                <div className="p-lg rounded-lg bg-surface border border-outline-variant flex flex-col gap-xs">
                  <span className="font-label text-label-sm text-on-surface-muted uppercase">Guardrails</span>
                  <span className="font-body text-body-sm text-on-surface">
                    {selectedProfiles.map((p) => p.name).join(", ") || "Collection / Platform Defaults"}
                  </span>
                </div>
                <div className="p-lg rounded-lg bg-surface border border-outline-variant flex flex-col gap-xs">
                  <span className="font-label text-label-sm text-on-surface-muted uppercase">RBAC &amp; Scheduling</span>
                  <span className="font-body text-body-sm text-on-surface">
                    Roles: {form.allowed_roles.join(", ") || "All"}
                  </span>
                  <span className="font-body text-body-sm text-on-surface-variant">
                    Depts: {form.allowed_departments.length ? form.allowed_departments.join(", ") : "All"} · Scheduling: {form.scheduling_enabled ? "On" : "Off"}
                  </span>
                </div>
                <div className="p-lg rounded-lg bg-surface border border-outline-variant flex flex-col gap-xs">
                  <span className="font-label text-label-sm text-on-surface-muted uppercase">Sample Prompts</span>
                  <span className="font-mono text-mono-sm text-on-surface tabular-nums">
                    {form.sample_questions.filter((q) => q.trim()).length} configured
                  </span>
                </div>
              </div>
            </div>
          )}

          {/* Wizard Footer Controls */}
          <footer className="pt-lg border-t border-outline-variant flex flex-wrap items-center justify-between gap-md">
            <div className="flex items-center gap-sm">
              {step > 1 && (
                <button
                  type="button"
                  onClick={() => setStep(step - 1)}
                  className="px-lg py-sm rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:bg-surface-subtle font-label text-label-lg cursor-pointer"
                >
                  ← Back
                </button>
              )}
              {isEdit && (
                <button
                  type="button"
                  onClick={handleDeleteAgent}
                  className="px-md py-sm rounded-sm border border-error-accent/30 text-error hover:bg-error-container font-label text-label-lg cursor-pointer"
                >
                  Delete Agent
                </button>
              )}
            </div>

            <div className="flex items-center gap-sm">
              {step < 8 ? (
                <button
                  type="button"
                  onClick={() => setStep(step + 1)}
                  className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
                >
                  Next: {WIZARD_STEPS[step].label} →
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={saving}
                  className="px-xl py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer disabled:opacity-50"
                >
                  {saving
                    ? "Saving..."
                    : isEdit
                    ? `Save New Version (v${currentVer + 1})`
                    : "Publish Agent"}
                </button>
              )}
            </div>
          </footer>
        </form>
      </div>
    );
  }

  // ── Gallery View ───────────────────────────────────────────────────────────
  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Agents</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Purpose-built intelligence assistants scoped to verified collections and MCP toolsets.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreateWizard}
          className="inline-flex items-center gap-sm px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg transition-colors cursor-pointer"
        >
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">add</span>
          <span>Create new Agent</span>
        </button>
      </header>

      {/* Search + Category + Filter Pills */}
      <div className="flex flex-wrap items-center justify-between gap-md">
        <div className="flex items-center gap-sm flex-1 min-w-[280px]">
          <div className="relative flex-1 max-w-md">
            <span className="material-symbols-outlined text-[18px] text-on-surface-muted absolute left-md top-1/2 -translate-y-1/2 pointer-events-none">
              search
            </span>
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search Agents..."
              className="w-full pl-2xl pr-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface placeholder:text-on-surface-muted focus:border-primary focus:ring-2 focus:ring-primary/20 focus:outline-none"
            />
          </div>
          <select
            aria-label="Category filter"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="px-md py-sm rounded-sm border border-outline bg-surface-card font-label text-label-lg text-on-surface focus:border-primary focus:outline-none"
          >
            <option value="All">All Categories</option>
            {categories.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </div>

        <div className="flex items-center gap-xs" role="tablist">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              className={`px-md py-xs rounded-full font-label text-label-sm transition-colors cursor-pointer ${
                tab === t.id
                  ? "bg-primary text-on-primary"
                  : "bg-surface-card border border-outline-variant text-on-surface-variant hover:text-on-surface"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {/* Agent Cards Grid */}
      {loading ? (
        <p className="font-body text-body-sm text-on-surface-muted">Loading agents...</p>
      ) : list.length === 0 ? (
        <div className="bg-surface-card border border-outline-variant rounded-lg p-2xl text-center font-body text-body-sm text-on-surface-muted">
          No agents match your current filter.
        </div>
      ) : (
        <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-lg items-stretch">
          {list.map((agent) => (
            <article
              key={agent.id}
              onClick={() => navigate(`/chat?agentId=${agent.id}`)}
              className="bg-surface-card border border-outline-variant hover:border-primary rounded-lg p-xl flex flex-col justify-between gap-md cursor-pointer transition-colors group"
            >
              <div className="flex flex-col gap-sm">
                <div className="flex items-start justify-between gap-sm">
                  <div className="flex items-center gap-xs min-w-0">
                    <h2 className="font-title text-title-md text-on-surface group-hover:text-primary transition-colors truncate">
                      {agent.name}
                    </h2>
                    <span className="font-mono text-mono-sm text-on-surface-muted shrink-0">
                      v{agent.version || 1}
                    </span>
                  </div>
                  <div className="flex items-center gap-xs shrink-0">
                    <button
                      type="button"
                      title="Edit Agent"
                      onClick={(e) => openEditWizard(e, agent)}
                      className="inline-flex items-center gap-xs px-sm py-0.5 rounded-sm border border-outline-variant bg-surface text-on-surface-variant hover:border-primary hover:text-primary font-label text-label-sm cursor-pointer"
                    >
                      <span className="material-symbols-outlined text-[14px]">edit</span>
                      <span>Edit</span>
                    </button>
                    <button
                      type="button"
                      title={agent.is_pinned ? "Unpin" : "Pin"}
                      onClick={(e) => togglePin(e, agent)}
                      className={`p-1 cursor-pointer ${
                        agent.is_pinned ? "text-primary" : "text-on-surface-muted hover:text-primary"
                      }`}
                    >
                      <span className="material-symbols-outlined text-[18px]">push_pin</span>
                    </button>
                  </div>
                </div>
                <p className="font-body text-body-sm text-on-surface-variant line-clamp-3">
                  {agent.description || "No description yet."}
                </p>
              </div>

              <div className="flex items-center justify-between pt-md border-t border-outline-variant">
                <div className="flex items-center gap-xs">
                  <span
                    className={`font-label text-label-sm px-sm py-xs rounded-full ${
                      CAT_BADGES[agent.category] || "bg-surface-subtle text-on-surface-variant"
                    }`}
                  >
                    {agent.category}
                  </span>
                  {agent.guardrail_profile_ids?.length > 0 && (
                    <span
                      title={`${agent.guardrail_profile_ids.length} guardrail profile(s)`}
                      className="material-symbols-outlined text-[16px] text-healthy"
                    >
                      verified_user
                    </span>
                  )}
                  {agent.scheduling_enabled && (
                    <span title="Scheduling enabled" className="material-symbols-outlined text-[16px] text-primary">
                      schedule
                    </span>
                  )}
                </div>
                <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                  {agent.chat_count} {agent.chat_count === 1 ? "chat" : "chats"}
                </span>
              </div>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}
