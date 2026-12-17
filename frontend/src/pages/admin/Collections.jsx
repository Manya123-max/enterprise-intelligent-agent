import { useEffect, useState } from "react";
import {
  collections as colApi,
  connectors as connApi,
  guardrails as grApi,
} from "../../api/client";

const TABS = ["Basic Info", "Connector Assignment", "Tag & Cache", "RBAC", "Guardrails"];

export default function Collections() {
  const [list, setList] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [allConnectors, setAllConnectors] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [tab, setTab] = useState("RBAC");
  const [error, setError] = useState("");
  const [savedMsg, setSavedMsg] = useState("");
  const [showCreate, setShowCreate] = useState(false);

  const [newCol, setNewCol] = useState({ name: "", description: "" });
  const [draftBasic, setDraftBasic] = useState({ name: "", description: "", is_active: true });
  const [draftTags, setDraftTags] = useState("");
  const [draftCacheTtl, setDraftCacheTtl] = useState(300);
  const [draftConnectorIds, setDraftConnectorIds] = useState([]);
  const [draftRbac, setDraftRbac] = useState([]);
  const [draftProfileId, setDraftProfileId] = useState("");

  const syncDrafts = (col) => {
    setSelectedId(col.id);
    setDraftBasic({
      name: col.name,
      description: col.description || "",
      is_active: col.is_active,
    });
    setDraftTags((col.tags || []).join(", "));
    setDraftCacheTtl(col.cache_ttl_seconds ?? 300);
    setDraftConnectorIds(col.connector_ids || []);
    setDraftRbac(col.rbac || []);
    setDraftProfileId(col.guardrail_profile_id ? String(col.guardrail_profile_id) : "");
  };

  const loadAll = async (keepId = selectedId) => {
    try {
      const [colRes, connRes, grRes] = await Promise.all([
        colApi.list(),
        connApi.list(),
        grApi.listProfiles(),
      ]);
      setList(colRes.data);
      setAllConnectors(connRes.data);
      setProfiles(grRes.data);

      const target = colRes.data.find((c) => c.id === keepId) || colRes.data[0] || null;
      if (target) syncDrafts(target);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load collections");
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const flashSaved = (msg) => {
    setSavedMsg(msg);
    setTimeout(() => setSavedMsg(""), 2500);
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    try {
      const { data } = await colApi.create(newCol);
      setNewCol({ name: "", description: "" });
      setShowCreate(false);
      await loadAll(data.id);
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to create collection");
    }
  };

  const handleSaveBasicOrMeta = async () => {
    if (!selectedId) return;
    await colApi.update(selectedId, {
      name: draftBasic.name,
      description: draftBasic.description,
      is_active: draftBasic.is_active,
      tags: draftTags.split(",").map((t) => t.trim()).filter(Boolean),
      cache_ttl_seconds: Number(draftCacheTtl),
      guardrail_profile_id: draftProfileId ? Number(draftProfileId) : 0,
    });
    await loadAll(selectedId);
    flashSaved("Collection settings saved.");
  };

  const handleSaveConnectors = async () => {
    if (!selectedId) return;
    await colApi.assignConnectors(selectedId, draftConnectorIds);
    await loadAll(selectedId);
    flashSaved("Connector assignments saved.");
  };

  const handleSaveRbac = async () => {
    if (!selectedId) return;
    await colApi.updateRbac(
      selectedId,
      draftRbac.map((r) => ({
        role: r.role,
        can_read: !!r.can_read,
        can_cite_sources: !!r.can_cite_sources,
      }))
    );
    await loadAll(selectedId);
    flashSaved("RBAC permissions saved.");
  };

  const current = list.find((c) => c.id === selectedId);

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Collections &amp; RBAC</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Manage vector knowledge collections, connector bindings, and role-based access permissions.
          </p>
        </div>
      </header>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}
      {savedMsg && (
        <div className="p-md rounded-sm bg-healthy-container border border-healthy-accent/30 text-on-healthy-container font-label text-label-lg">
          ✓ {savedMsg}
        </div>
      )}

      {showCreate && (
        <form
          onSubmit={handleCreate}
          className="bg-surface-card border border-outline-variant rounded-xl p-xl flex flex-wrap gap-md items-end"
        >
          <label className="flex-1 min-w-[200px] flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Collection Name</span>
            <input
              required
              placeholder="e.g. M01 Marketing Automation Evidence"
              value={newCol.name}
              onChange={(e) => setNewCol({ ...newCol, name: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
            />
          </label>
          <label className="flex-1 min-w-[240px] flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Description</span>
            <input
              placeholder="Scope and intended audience"
              value={newCol.description}
              onChange={(e) => setNewCol({ ...newCol, description: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
            />
          </label>
          <button
            type="submit"
            className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
          >
            Create
          </button>
        </form>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-xl items-start">
        {/* Left Column: Collections List */}
        <section className="bg-surface-card border border-outline-variant rounded-lg p-lg flex flex-col gap-md">
          <button
            type="button"
            onClick={() => setShowCreate((v) => !v)}
            className="w-full inline-flex items-center justify-center gap-xs px-md py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
          >
            <span>{showCreate ? "Cancel" : "+ New Collection"}</span>
          </button>

          <div className="flex flex-col gap-sm">
            {list.map((col) => (
              <button
                key={col.id}
                type="button"
                onClick={() => syncDrafts(col)}
                className={`w-full text-left p-md rounded-lg border flex flex-col gap-xs cursor-pointer transition-colors ${
                  col.id === selectedId
                    ? "border-primary bg-primary-container/40"
                    : "border-outline-variant bg-surface-card hover:border-outline"
                }`}
              >
                <div className="flex items-center justify-between gap-sm">
                  <span className="font-title text-title-md text-on-surface truncate">{col.name}</span>
                  <span
                    className={`font-label text-label-sm px-sm py-0.5 rounded-full shrink-0 ${
                      col.is_active
                        ? "bg-healthy-container text-on-healthy-container"
                        : "bg-surface-subtle text-on-surface-muted"
                    }`}
                  >
                    {col.is_active ? "Active" : "Paused"}
                  </span>
                </div>
                <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                  {col.connector_count} connectors · {col.chunk_count.toLocaleString()} chunks
                </span>
              </button>
            ))}
          </div>
        </section>

        {/* Right Panel: Collection Editor */}
        <section className="lg:col-span-2 bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xl">
          {!current ? (
            <p className="font-body text-body-sm text-on-surface-muted text-center py-xl">
              Select or create a collection to configure RBAC and connectors.
            </p>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-sm border-b border-outline-variant pb-md">
                <div>
                  <h2 className="font-headline text-headline-md text-on-surface">{current.name}</h2>
                  <span className="font-mono text-mono-sm text-on-surface-muted">
                    {current.slug} · RBAC Enforced
                  </span>
                </div>
                <div className="flex items-center gap-sm">
                  {current.guardrail_profile_name && (
                    <span className="font-label text-label-sm px-sm py-xs rounded-full bg-warning-container text-on-warning-container">
                      🛡️ {current.guardrail_profile_name}
                    </span>
                  )}
                  <span className="font-label text-label-sm px-sm py-xs rounded-full bg-healthy-container text-on-healthy-container">
                    {current.is_active ? "Active" : "Paused"}
                  </span>
                </div>
              </div>

              {/* 5 Underline Tabs */}
              <div role="tablist" aria-label="Collection editor tabs" className="flex flex-wrap items-center gap-xl border-b border-outline-variant">
                {TABS.map((t) => {
                  const active = tab === t;
                  return (
                    <button
                      key={t}
                      role="tab"
                      aria-selected={active}
                      type="button"
                      onClick={() => setTab(t)}
                      className={`pb-md border-b-2 font-label text-label-lg cursor-pointer transition-colors ${
                        active
                          ? "border-primary text-primary"
                          : "border-transparent text-on-surface-variant hover:text-on-surface"
                      }`}
                    >
                      {t}
                    </button>
                  );
                })}
              </div>

              {tab === "Basic Info" && (
                <div className="flex flex-col gap-md max-w-xl">
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Name</span>
                    <input
                      value={draftBasic.name}
                      onChange={(e) => setDraftBasic({ ...draftBasic, name: e.target.value })}
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                    />
                  </label>
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Description</span>
                    <textarea
                      rows={3}
                      value={draftBasic.description}
                      onChange={(e) => setDraftBasic({ ...draftBasic, description: e.target.value })}
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                    />
                  </label>
                  <label className="flex items-center gap-sm text-body-sm text-on-surface cursor-pointer">
                    <input
                      type="checkbox"
                      checked={draftBasic.is_active}
                      onChange={(e) => setDraftBasic({ ...draftBasic, is_active: e.target.checked })}
                      className="rounded-sm text-primary focus:ring-primary"
                    />
                    <span>Collection Active</span>
                  </label>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveBasicOrMeta}
                      className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
                    >
                      Save Changes
                    </button>
                  </div>
                </div>
              )}

              {tab === "Connector Assignment" && (
                <div className="flex flex-col gap-md">
                  <p className="font-body text-body-sm text-on-surface-variant">
                    Select which ingested connectors belong to this collection:
                  </p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-sm">
                    {allConnectors.map((c) => {
                      const checked = draftConnectorIds.includes(c.id);
                      return (
                        <label
                          key={c.id}
                          className={`flex items-center justify-between p-md rounded-lg border cursor-pointer transition-colors ${
                            checked ? "bg-primary-container/40 border-primary" : "bg-surface border-outline-variant"
                          }`}
                        >
                          <div>
                            <p className="font-title text-title-md text-on-surface">{c.name}</p>
                            <p className="font-mono text-mono-sm text-on-surface-muted">
                              {c.source_type} · {c.chunk_count} chunks
                            </p>
                          </div>
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() =>
                              setDraftConnectorIds((prev) =>
                                checked ? prev.filter((id) => id !== c.id) : [...prev, c.id]
                              )
                            }
                            className="rounded-sm text-primary focus:ring-primary"
                          />
                        </label>
                      );
                    })}
                  </div>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveConnectors}
                      className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
                    >
                      Save Connector Assignment
                    </button>
                  </div>
                </div>
              )}

              {tab === "Tag & Cache" && (
                <div className="flex flex-col gap-md max-w-xl">
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Tags (comma-separated)</span>
                    <input
                      value={draftTags}
                      onChange={(e) => setDraftTags(e.target.value)}
                      placeholder="finance, q4, policy"
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                    />
                  </label>
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Semantic Cache TTL (seconds)</span>
                    <input
                      type="number"
                      min="0"
                      value={draftCacheTtl}
                      onChange={(e) => setDraftCacheTtl(e.target.value)}
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
                    />
                  </label>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveBasicOrMeta}
                      className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
                    >
                      Save Changes
                    </button>
                  </div>
                </div>
              )}

              {tab === "RBAC" && (
                <div className="flex flex-col gap-lg">
                  <div className="overflow-x-auto border border-outline-variant rounded-lg">
                    <table className="w-full text-left border-collapse">
                      <thead className="bg-surface-subtle border-b border-outline-variant">
                        <tr>
                          <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Role</th>
                          <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Members</th>
                          <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase text-center">Read</th>
                          <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase text-center">Source Citation</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-outline-variant font-body text-body-md">
                        {draftRbac.map((row, idx) => (
                          <tr key={row.role}>
                            <td className="px-lg py-md font-title text-title-md capitalize text-on-surface">
                              {row.role}
                            </td>
                            <td className="px-lg py-md font-mono text-mono-sm text-on-surface-variant tabular-nums">
                              {row.members} members
                            </td>
                            <td className="px-lg py-md text-center">
                              <input
                                type="checkbox"
                                checked={row.can_read}
                                onChange={(e) =>
                                  setDraftRbac((prev) =>
                                    prev.map((r, i) => (i === idx ? { ...r, can_read: e.target.checked } : r))
                                  )
                                }
                                className="rounded-sm text-primary focus:ring-primary"
                              />
                            </td>
                            <td className="px-lg py-md text-center">
                              <input
                                type="checkbox"
                                checked={row.can_cite_sources}
                                onChange={(e) =>
                                  setDraftRbac((prev) =>
                                    prev.map((r, i) =>
                                      i === idx ? { ...r, can_cite_sources: e.target.checked } : r
                                    )
                                  )
                                }
                                className="rounded-sm text-primary focus:ring-primary"
                              />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveRbac}
                      className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
                    >
                      Save RBAC Changes
                    </button>
                  </div>
                </div>
              )}

              {tab === "Guardrails" && (
                <div className="flex flex-col gap-md max-w-xl">
                  <label className="flex flex-col gap-xs">
                    <span className="font-label text-label-lg text-on-surface">Assigned Guardrail Profile</span>
                    <select
                      value={draftProfileId}
                      onChange={(e) => setDraftProfileId(e.target.value)}
                      className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                    >
                      <option value="">Use Global Default Profile</option>
                      {profiles.map((p) => (
                        <option key={p.id} value={p.id}>
                          {p.name} ({p.action}, {p.rule_count} rules)
                        </option>
                      ))}
                    </select>
                  </label>
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={handleSaveBasicOrMeta}
                      className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
                    >
                      Save Guardrail Assignment
                    </button>
                  </div>
                </div>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
