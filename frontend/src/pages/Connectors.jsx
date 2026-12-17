import { useEffect, useState } from "react";
import {
  connectors as connApi,
  collections as colApi,
  vault as vaultApi,
} from "../api/client";

const SOURCE_META = {
  gdrive: { label: "Google Drive", icon: "add_to_drive", color: "text-primary" },
  postgres: { label: "PostgreSQL", icon: "database", color: "text-healthy" },
  gmail: { label: "Gmail", icon: "mail", color: "text-error" },
  email: { label: "Email", icon: "mail", color: "text-info" },
  sharepoint: { label: "SharePoint", icon: "folder_shared", color: "text-info" },
  web: { label: "Web Crawler", icon: "language", color: "text-on-surface-variant" },
  salesforce: { label: "Salesforce CRM", icon: "cloud", color: "text-info" },
  slack: { label: "Slack", icon: "tag", color: "text-primary" },
  jira: { label: "Jira", icon: "bug_report", color: "text-info" },
  notion: { label: "Notion", icon: "article", color: "text-on-surface" },
  s3: { label: "Amazon S3", icon: "cloud_upload", color: "text-warning" },
  session_upload: { label: "Session Uploads", icon: "attach_file", color: "text-primary" },
};

export default function Connectors() {
  const role = localStorage.getItem("nexus_role");
  const isAdmin = role === "admin";

  const [list, setList] = useState([]);
  const [adapters, setAdapters] = useState([]);
  const [secrets, setSecrets] = useState([]);
  const [cols, setCols] = useState([]);
  const [syncing, setSyncing] = useState(null);
  const [error, setError] = useState("");

  const [selectedAdapter, setSelectedAdapter] = useState(null);
  const [form, setForm] = useState({
    name: "",
    secret_id: "",
    collection_id: "",
    allowed_roles: ["admin", "analyst"],
    schedule: "",
    fields: {},
  });

  const [mcpModal, setMcpModal] = useState(null);
  const [savingMcp, setSavingMcp] = useState(false);

  const load = async () => {
    try {
      const reqs = [connApi.list(), connApi.adapters(), colApi.list()];
      if (isAdmin) reqs.push(vaultApi.list());
      const [cRes, aRes, colRes, vRes] = await Promise.all(reqs);
      setList(cRes.data);
      setAdapters(aRes.data);
      setCols(colRes.data);
      if (vRes) setSecrets(vRes.data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load connectors");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const openAdapterConfig = (adapter) => {
    setSelectedAdapter(adapter);
    setForm({
      name: `${adapter.name} Source`,
      secret_id: "",
      collection_id: cols[0]?.id ? String(cols[0].id) : "",
      allowed_roles: ["admin", "analyst"],
      schedule: "",
      fields: {},
    });
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    if (!selectedAdapter) return;
    setError("");
    const config = { ...form.fields };
    if (form.secret_id) config.secret_id = Number(form.secret_id);
    try {
      await connApi.create({
        name: form.name.trim(),
        source_type: selectedAdapter.type,
        config,
        allowed_roles: form.allowed_roles,
        schedule: form.schedule || null,
        collection_id: form.collection_id ? Number(form.collection_id) : null,
      });
      setSelectedAdapter(null);
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to create connector");
    }
  };

  const handleSync = async (id) => {
    setSyncing(id);
    try {
      await connApi.sync(id);
      await load();
    } finally {
      setSyncing(null);
    }
  };

  const openMcpSettings = async (connectorId) => {
    try {
      const { data } = await connApi.getMcp(connectorId);
      setMcpModal(data);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load Gmail MCP settings");
    }
  };

  const toggleMcpTool = (toolName) => {
    setMcpModal((prev) => {
      const enabled = new Set(prev.enabled_tools);
      if (enabled.has(toolName)) enabled.delete(toolName);
      else enabled.add(toolName);
      return { ...prev, enabled_tools: Array.from(enabled) };
    });
  };

  const handleSaveMcp = async () => {
    if (!mcpModal) return;
    setSavingMcp(true);
    try {
      await connApi.updateMcp(mcpModal.connector_id, {
        mcp_enabled: mcpModal.mcp_enabled,
        enabled_tools: mcpModal.enabled_tools,
      });
      setMcpModal(null);
      await load();
    } finally {
      setSavingMcp(false);
    }
  };

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-2xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Data Connectors</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Connect enterprise knowledge sources, vector ingestion pipelines, and MCP tool servers.
          </p>
        </div>
        {isAdmin && (
          <button
            type="button"
            onClick={() =>
              selectedAdapter ? setSelectedAdapter(null) : adapters[0] && openAdapterConfig(adapters[0])
            }
            className="inline-flex items-center gap-sm px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
          >
            <span className="material-symbols-outlined text-[18px]">
              {selectedAdapter ? "close" : "add"}
            </span>
            <span>{selectedAdapter ? "Cancel Setup" : "+ New Connector"}</span>
          </button>
        )}
      </header>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {/* Choose an Adapter Picker Grid (5 columns on desktop) */}
      {isAdmin && adapters.length > 0 && (
        <section className="flex flex-col gap-md">
          <h2 className="font-headline text-headline-md text-on-surface">Choose an Adapter</h2>
          <div className="grid grid-cols-2 md:grid-cols-5 gap-md">
            {adapters.map((a) => {
              const meta = SOURCE_META[a.type] || { label: a.name, icon: "extension", color: "text-primary" };
              const active = selectedAdapter?.type === a.type;
              return (
                <button
                  key={a.type}
                  type="button"
                  onClick={() => openAdapterConfig(a)}
                  title={a.description}
                  className={`text-left bg-surface-card border rounded-lg p-md flex flex-col gap-xs cursor-pointer transition-colors ${
                    active ? "border-primary ring-2 ring-primary/15" : "border-outline-variant hover:border-primary"
                  }`}
                >
                  <div className="flex items-center justify-between gap-xs">
                    <span className={`material-symbols-outlined text-[20px] ${meta.color}`}>
                      {meta.icon}
                    </span>
                    {a.has_mcp && (
                      <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-info-container text-on-info-container">
                        30 MCP Tools
                      </span>
                    )}
                  </div>
                  <span className="font-title text-title-md text-on-surface">{a.name}</span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* Selected Adapter Setup Form */}
      {selectedAdapter && (
        <section className="bg-surface-card border border-primary/40 rounded-xl p-xl">
          <form onSubmit={handleCreate} className="flex flex-col gap-md max-w-2xl">
            <div className="flex items-center justify-between">
              <h2 className="font-headline text-headline-md text-on-surface">
                Configure {selectedAdapter.name}
              </h2>
              <button
                type="button"
                onClick={() => setSelectedAdapter(null)}
                className="font-label text-label-sm text-primary hover:underline cursor-pointer"
              >
                Close
              </button>
            </div>
            <p className="font-body text-body-sm text-on-surface-variant">{selectedAdapter.description}</p>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">Connector Name</span>
                <input
                  required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                />
              </label>
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">Assign to Collection</span>
                <select
                  value={form.collection_id}
                  onChange={(e) => setForm({ ...form, collection_id: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                >
                  <option value="">None (unassigned)</option>
                  {cols.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </label>
            </div>

            {selectedAdapter.uses_secret && (
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">
                  Credential / Token (Secret Vault)
                </span>
                <select
                  value={form.secret_id}
                  onChange={(e) => setForm({ ...form, secret_id: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
                >
                  <option value="">Select stored secret...</option>
                  {secrets.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.name} ({s.masked_preview})
                    </option>
                  ))}
                </select>
              </label>
            )}

            {(selectedAdapter.fields || []).map((f) => (
              <label key={f.key} className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">{f.label}</span>
                <input
                  placeholder={f.placeholder}
                  value={form.fields[f.key] || ""}
                  onChange={(e) =>
                    setForm({ ...form, fields: { ...form.fields, [f.key]: e.target.value } })
                  }
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                />
              </label>
            ))}

            <div className="flex flex-wrap items-center gap-md text-body-sm text-on-surface">
              <span className="font-label text-label-lg">Allowed roles:</span>
              {["admin", "analyst", "viewer"].map((r) => {
                const active = form.allowed_roles.includes(r);
                return (
                  <label key={r} className="flex items-center gap-xs cursor-pointer capitalize">
                    <input
                      type="checkbox"
                      checked={active}
                      onChange={() =>
                        setForm({
                          ...form,
                          allowed_roles: active
                            ? form.allowed_roles.filter((x) => x !== r)
                            : [...form.allowed_roles, r],
                        })
                      }
                      className="rounded-sm text-primary focus:ring-primary"
                    />
                    <span>{r}</span>
                  </label>
                );
              })}
            </div>

            <button
              type="submit"
              className="self-start px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
            >
              Create &amp; Start Sync
            </button>
          </form>
        </section>
      )}

      {/* Configured Connectors */}
      <section className="flex flex-col gap-md">
        <h2 className="font-headline text-headline-md text-on-surface">Configured Connectors</h2>
        {list.length === 0 ? (
          <div className="bg-surface-card border border-outline-variant rounded-xl p-2xl text-center flex flex-col gap-sm">
            <p className="font-title text-title-md text-on-surface">No connectors configured yet</p>
            <p className="font-body text-body-sm text-on-surface-variant">
              Pick an adapter above to connect Google Drive, Gmail (30 MCP tools), Web Crawler, Slack, Jira, or Salesforce.
            </p>
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-lg items-stretch">
            {list.map((c) => {
              const sync = c.latest_sync;
              const meta = SOURCE_META[c.source_type] || {
                label: c.source_type,
                icon: "extension",
                color: "text-primary",
              };
              return (
                <article
                  key={c.id}
                  className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col justify-between gap-md h-full"
                >
                  <div className="flex items-start justify-between gap-md">
                    <div className="flex items-start gap-sm">
                      <span className={`material-symbols-outlined text-[22px] mt-0.5 ${meta.color}`}>
                        {meta.icon}
                      </span>
                      <div className="flex flex-col gap-xs">
                        <h3 className="font-title text-title-md text-on-surface">{c.name}</h3>
                        <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                          {c.source_type} · {c.chunk_count.toLocaleString()} chunks
                        </span>
                      </div>
                    </div>
                    <span className="font-label text-label-sm px-sm py-xs rounded-full bg-healthy-container text-on-healthy-container">
                      Active
                    </span>
                  </div>

                  <div className="flex flex-col gap-xs text-body-sm text-on-surface-variant">
                    <span>
                      Allowed roles:{" "}
                      <strong className="text-on-surface capitalize">
                        {c.allowed_roles?.join(", ")}
                      </strong>
                    </span>
                    {c.last_synced_at && (
                      <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                        Last sync: {new Date(c.last_synced_at).toLocaleString()}
                      </span>
                    )}
                    {sync && (
                      <span
                        className={`font-mono text-mono-sm tabular-nums ${
                          sync.status === "failed" ? "text-error" : "text-on-surface"
                        }`}
                      >
                        {sync.synced_count.toLocaleString()} synced · {sync.skipped_count.toLocaleString()} skipped ·{" "}
                        {sync.failed_count} failed
                        {sync.error_message ? ` (${sync.error_message})` : ""}
                      </span>
                    )}
                    {c.mcp && (
                      <span className="font-label text-label-sm text-primary">
                        MCP: {c.mcp.enabled ? "Enabled" : "Disabled"} ({c.mcp.enabled_count}/{c.mcp.total_count} tools)
                      </span>
                    )}
                  </div>

                  {isAdmin && (
                    <footer className="flex items-center justify-end gap-sm pt-md border-t border-outline-variant">
                      {c.source_type === "gmail" && (
                        <button
                          type="button"
                          onClick={() => openMcpSettings(c.id)}
                          className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:border-primary font-label text-label-lg cursor-pointer"
                        >
                          MCP Settings
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => handleSync(c.id)}
                        disabled={syncing === c.id}
                        className="px-md py-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover disabled:opacity-40 font-label text-label-lg cursor-pointer"
                      >
                        {syncing === c.id ? "Syncing..." : "Sync Now"}
                      </button>
                    </footer>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Gmail MCP Settings Modal */}
      {mcpModal && (
        <div role="dialog" aria-modal="true" className="fixed inset-0 z-50 bg-on-surface/40 flex items-center justify-center p-xl">
          <div
            className="bg-surface-card border border-outline-variant rounded-xl max-w-3xl w-full flex flex-col max-h-[90vh] overflow-hidden"
            style={{ boxShadow: "0 20px 35px -10px rgba(15, 23, 42, 0.2)" }}
          >
            <header className="px-xl py-lg border-b border-outline-variant flex items-center justify-between">
              <div className="flex items-center gap-sm">
                <span className="material-symbols-outlined text-[22px] text-error">mail</span>
                <h2 className="font-headline text-headline-md text-on-surface">
                  Gmail MCP Settings — {mcpModal.connector_name}
                </h2>
              </div>
              <button
                type="button"
                onClick={() => setMcpModal(null)}
                className="w-8 h-8 rounded-sm text-on-surface-muted hover:bg-surface-subtle flex items-center justify-center cursor-pointer"
              >
                <span className="material-symbols-outlined text-[20px]">close</span>
              </button>
            </header>

            <div className="p-xl overflow-y-auto flex flex-col gap-lg">
              <div className="flex flex-wrap items-center justify-between gap-md p-md rounded-lg bg-surface border border-outline-variant">
                <label className="flex items-center gap-md cursor-pointer">
                  <input
                    type="checkbox"
                    checked={mcpModal.mcp_enabled}
                    onChange={(e) => setMcpModal({ ...mcpModal, mcp_enabled: e.target.checked })}
                    className="rounded-sm text-primary focus:ring-primary w-5 h-5"
                  />
                  <span className="font-title text-title-md text-on-surface">Enable Gmail MCP Toolset</span>
                </label>
                <button
                  type="button"
                  onClick={() =>
                    setMcpModal({
                      ...mcpModal,
                      enabled_tools: mcpModal.available_tools.map((t) => t.name),
                    })
                  }
                  className="px-md py-xs rounded-sm border border-primary text-primary hover:bg-primary-container font-label text-label-lg cursor-pointer"
                >
                  Enable All ({mcpModal.available_tools.length})
                </button>
              </div>

              <div className="flex flex-wrap gap-sm">
                {mcpModal.available_tools.map((tool) => {
                  const active = mcpModal.enabled_tools.includes(tool.name);
                  const sensitive = tool.name.includes("sensitive");
                  return (
                    <button
                      key={tool.name}
                      type="button"
                      title={tool.description}
                      onClick={() => toggleMcpTool(tool.name)}
                      className={`px-sm py-xs rounded-full border font-mono text-mono-sm transition-colors cursor-pointer ${
                        !active
                          ? "bg-surface-subtle text-on-surface-muted border-outline-variant line-through"
                          : sensitive
                          ? "bg-warning-container text-on-warning-container border-warning-accent/30"
                          : "bg-primary-container text-on-primary-container border-primary/30"
                      }`}
                    >
                      {tool.name}
                    </button>
                  );
                })}
              </div>
            </div>

            <footer className="px-xl py-md border-t border-outline-variant bg-surface flex items-center justify-end gap-sm">
              <button
                type="button"
                onClick={() => setMcpModal(null)}
                className="px-lg py-sm rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:bg-surface-subtle font-label text-label-lg cursor-pointer"
              >
                Close
              </button>
              <button
                type="button"
                onClick={handleSaveMcp}
                disabled={savingMcp}
                className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
              >
                {savingMcp ? "Saving..." : "Save MCP Toolset"}
              </button>
            </footer>
          </div>
        </div>
      )}
    </div>
  );
}
