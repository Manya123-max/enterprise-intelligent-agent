import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { llmEndpoints as epApi, vault as vaultApi } from "../../api/client";

const STEPS = ["Provider", "Connection", "Configuration", "Review"];

const DEPLOYMENT_BADGES = {
  CLOUD: "bg-info-container text-on-info-container",
  "SELF-HOSTED": "bg-healthy-container text-on-healthy-container",
  LOCAL: "bg-warning-container text-on-warning-container",
  ANY: "bg-surface-subtle text-on-surface-variant",
};

export default function LlmEndpoints() {
  const [endpoints, setEndpoints] = useState([]);
  const [providers, setProviders] = useState([]);
  const [secrets, setSecrets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [testResults, setTestResults] = useState({});

  const [step, setStep] = useState(0);
  const [draftTest, setDraftTest] = useState(null);
  const [testingDraft, setTestingDraft] = useState(false);

  const [form, setForm] = useState({
    provider: "openai",
    name: "",
    secret_id: "",
    base_url: "",
    model_id: "gpt-4o",
    temperature: 0.1,
    max_tokens: "",
    region: "us-east-1",
    api_version: "2024-06-01",
    is_default: true,
  });

  const load = async () => {
    setLoading(true);
    try {
      const [epRes, provRes, secRes] = await Promise.all([
        epApi.list(),
        epApi.providers(),
        vaultApi.list(),
      ]);
      setEndpoints(epRes.data);
      setProviders(provRes.data);
      setSecrets(secRes.data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load LLM endpoints");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const selectedProvider = providers.find((p) => p.id === form.provider) || {};

  const selectProvider = (p) => {
    setForm((prev) => ({
      ...prev,
      provider: p.id,
      base_url: p.default_base_url || "",
      model_id: p.suggested_models?.[0] || "",
      name: prev.name || `${p.name} Enterprise`,
    }));
    setDraftTest(null);
  };

  const buildPayload = () => {
    const config = { temperature: Number(form.temperature) };
    if (form.max_tokens) config.max_tokens = Number(form.max_tokens);
    if (form.provider === "bedrock") config.region = form.region;
    if (form.provider === "azure_openai") config.api_version = form.api_version;
    return {
      name: form.name.trim() || `${selectedProvider.name || form.provider} Endpoint`,
      provider: form.provider,
      model_id: form.model_id.trim(),
      base_url: form.base_url.trim() || null,
      secret_id: form.secret_id ? Number(form.secret_id) : null,
      config,
      is_default: form.is_default,
    };
  };

  const handleTestDraft = async () => {
    setTestingDraft(true);
    setDraftTest(null);
    try {
      const { data } = await epApi.testDraft(buildPayload());
      setDraftTest(data);
    } catch (err) {
      setDraftTest({ ok: false, error: err.response?.data?.detail || "Test request failed" });
    } finally {
      setTestingDraft(false);
    }
  };

  const handleSave = async () => {
    setError("");
    try {
      await epApi.create(buildPayload());
      setStep(0);
      setDraftTest(null);
      setForm((prev) => ({ ...prev, name: "" }));
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to register endpoint");
    }
  };

  const handleTestSaved = async (id) => {
    setTestResults((prev) => ({ ...prev, [id]: { loading: true } }));
    try {
      const { data } = await epApi.testSaved(id);
      setTestResults((prev) => ({ ...prev, [id]: data }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [id]: { ok: false, error: err.response?.data?.detail || "Test failed" },
      }));
    }
  };

  const handleSetDefault = async (id) => {
    await epApi.update(id, { is_default: true });
    await load();
  };

  const handleDelete = async (id) => {
    await epApi.remove(id);
    await load();
  };

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-2xl bg-surface text-on-surface">
      <header>
        <h1 className="font-headline text-headline-lg text-on-surface">LLM Endpoints</h1>
        <p className="font-body text-body-md text-on-surface-variant">
          Configure enterprise model providers, vault secret bindings, and default orchestrator routing.
        </p>
      </header>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {/* Registered Endpoint Cards */}
      {loading ? (
        <p className="font-body text-body-sm text-on-surface-muted">Loading endpoints...</p>
      ) : endpoints.length === 0 ? (
        <div className="bg-surface-card border border-outline-variant rounded-xl p-xl text-center font-body text-body-sm text-on-surface-muted">
          No DB endpoints registered yet — Enterprise Intelligent Agent is currently falling back to{" "}
          <code className="font-mono text-mono-sm bg-surface-subtle px-xs py-0.5 rounded-sm">.env</code> settings.
        </div>
      ) : (
        <section className="grid grid-cols-1 md:grid-cols-2 gap-lg items-stretch">
          {endpoints.map((ep) => {
            const tr = testResults[ep.id];
            return (
              <article
                key={ep.id}
                className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col justify-between gap-md h-full"
              >
                <div className="flex flex-col gap-xs">
                  <div className="flex items-center gap-sm flex-wrap">
                    <span className="font-title text-title-md text-on-surface">{ep.name}</span>
                    {ep.is_default && (
                      <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-primary-container text-on-primary-container">
                        Default
                      </span>
                    )}
                    <span
                      className={`font-label text-label-sm px-sm py-0.5 rounded-full ${
                        ep.is_active
                          ? "bg-healthy-container text-on-healthy-container"
                          : "bg-surface-subtle text-on-surface-muted"
                      }`}
                    >
                      {ep.is_active ? "Active" : "Paused"}
                    </span>
                  </div>
                  <span className="font-mono text-mono-md text-on-surface">{ep.model_id}</span>
                  <span className="font-mono text-mono-sm text-on-surface-muted">
                    Secret: {ep.secret_name ? `${ep.secret_name} (${ep.secret_preview})` : "Environment / Local"}
                  </span>
                  {tr && !tr.loading && !tr.ok && (
                    <span className="font-mono text-mono-sm text-error">✗ {tr.error}</span>
                  )}
                </div>

                <footer className="flex items-center justify-end gap-sm pt-md border-t border-outline-variant">
                  <button
                    type="button"
                    onClick={() => handleTestSaved(ep.id)}
                    disabled={tr?.loading}
                    className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:border-primary font-mono text-mono-sm cursor-pointer tabular-nums"
                  >
                    {tr?.loading
                      ? "Testing..."
                      : tr?.ok
                      ? `Test (${tr.latency_ms} ms)`
                      : "Test"}
                  </button>
                  <button
                    type="button"
                    onClick={() => handleSetDefault(ep.id)}
                    disabled={ep.is_default}
                    className={`px-md py-xs rounded-sm border font-label text-label-sm ${
                      ep.is_default
                        ? "border-outline-variant bg-surface-subtle text-on-surface-muted cursor-not-allowed"
                        : "border-outline-variant bg-surface-card text-on-surface hover:border-primary cursor-pointer"
                    }`}
                  >
                    Set Default
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDelete(ep.id)}
                    className="px-md py-xs rounded-sm border border-error-accent/30 text-error hover:bg-error-container font-label text-label-sm cursor-pointer"
                  >
                    Delete
                  </button>
                </footer>
              </article>
            );
          })}
        </section>
      )}

      {/* Prominent 4-Step Register Endpoint Wizard */}
      <section className="bg-surface-card border border-outline-variant rounded-xl p-xl flex flex-col gap-xl">
        <div className="flex flex-wrap items-center justify-between gap-md border-b border-outline-variant pb-md">
          <h2 className="font-headline text-headline-md text-on-surface">Register Endpoint</h2>
          <span className="font-mono text-mono-sm text-on-surface-muted">
            Step {step + 1} of {STEPS.length}
          </span>
        </div>

        {/* Stepper Bar */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-sm">
          {STEPS.map((label, idx) => (
            <button
              key={label}
              type="button"
              onClick={() => setStep(idx)}
              className={`flex items-center gap-sm p-sm rounded-sm font-label text-label-lg text-left cursor-pointer transition-colors ${
                step === idx
                  ? "bg-primary-container text-on-primary-container"
                  : idx < step
                  ? "bg-surface-subtle text-on-surface"
                  : "bg-surface text-on-surface-muted"
              }`}
            >
              <span>
                {idx + 1}. {label}
              </span>
            </button>
          ))}
        </div>

        {/* Step 1: 3x3 Provider Card Grid */}
        {step === 0 && (
          <div className="grid grid-cols-1 md:grid-cols-3 gap-md">
            {providers.map((p) => {
              const active = form.provider === p.id;
              return (
                <button
                  key={p.id}
                  type="button"
                  onClick={() => selectProvider(p)}
                  className={`p-lg rounded-lg flex items-center justify-between cursor-pointer transition-colors text-left ${
                    active
                      ? "border-2 border-primary bg-primary-container/20"
                      : "border border-outline-variant bg-surface-card hover:border-primary"
                  }`}
                >
                  <span className="font-title text-title-md text-on-surface">{p.name}</span>
                  <span
                    className={`font-mono text-mono-sm px-sm py-0.5 rounded-full ${
                      DEPLOYMENT_BADGES[p.deployment] || "bg-surface-subtle text-on-surface-variant"
                    }`}
                  >
                    {p.deployment}
                  </span>
                </button>
              );
            })}
          </div>
        )}

        {/* Step 2: Connection */}
        {step === 1 && (
          <div className="flex flex-col gap-md max-w-xl">
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">Endpoint Name</span>
              <input
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="e.g. OpenAI Enterprise"
                className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
              />
            </label>
            <div className="flex flex-col gap-xs">
              <div className="flex items-center justify-between">
                <span className="font-label text-label-lg text-on-surface">Secret from Vault</span>
                <Link to="/admin/vault" className="font-label text-label-sm text-primary hover:underline">
                  Manage Secret Vault →
                </Link>
              </div>
              <select
                value={form.secret_id}
                onChange={(e) => setForm({ ...form, secret_id: e.target.value })}
                className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
              >
                <option value="">None (use environment / local)</option>
                {secrets.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name} ({s.masked_preview})
                  </option>
                ))}
              </select>
            </div>
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">
                Base URL {selectedProvider.requires_base_url ? "(Required)" : "(Optional override)"}
              </span>
              <input
                value={form.base_url}
                onChange={(e) => setForm({ ...form, base_url: e.target.value })}
                placeholder={selectedProvider.default_base_url || "https://..."}
                className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
              />
            </label>
          </div>
        )}

        {/* Step 3: Configuration */}
        {step === 2 && (
          <div className="flex flex-col gap-md max-w-xl">
            <div className="flex flex-col gap-xs">
              <label className="font-label text-label-lg text-on-surface">Model ID</label>
              <input
                value={form.model_id}
                onChange={(e) => setForm({ ...form, model_id: e.target.value })}
                className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
              />
              {selectedProvider.suggested_models?.length > 0 && (
                <div className="flex flex-wrap gap-xs mt-xs">
                  {selectedProvider.suggested_models.map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setForm({ ...form, model_id: m })}
                      className="font-mono text-mono-sm px-sm py-xs rounded-sm bg-surface-subtle hover:bg-surface-hover text-on-surface border border-outline-variant cursor-pointer"
                    >
                      {m}
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="grid grid-cols-2 gap-md">
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">Temperature</span>
                <input
                  type="number"
                  step="0.1"
                  min="0"
                  max="2"
                  value={form.temperature}
                  onChange={(e) => setForm({ ...form, temperature: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface"
                />
              </label>
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">Max Tokens (optional)</span>
                <input
                  type="number"
                  placeholder="4096"
                  value={form.max_tokens}
                  onChange={(e) => setForm({ ...form, max_tokens: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface"
                />
              </label>
            </div>
            <label className="flex items-center gap-sm text-body-sm text-on-surface cursor-pointer">
              <input
                type="checkbox"
                checked={form.is_default}
                onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
                className="rounded-sm text-primary focus:ring-primary"
              />
              <span>Set as default platform LLM endpoint</span>
            </label>
          </div>
        )}

        {/* Step 4: Review & Test */}
        {step === 3 && (
          <div className="flex flex-col gap-md max-w-xl">
            <div className="bg-surface border border-outline-variant rounded-lg p-lg flex flex-col gap-xs font-body text-body-sm">
              <p><span className="text-on-surface-muted">Name:</span> {form.name || "(auto-generated)"}</p>
              <p><span className="text-on-surface-muted">Provider:</span> {form.provider}</p>
              <p><span className="text-on-surface-muted">Model ID:</span> <span className="font-mono text-mono-sm">{form.model_id}</span></p>
              <p><span className="text-on-surface-muted">Base URL:</span> {form.base_url || "Provider default"}</p>
              <p>
                <span className="text-on-surface-muted">Secret:</span>{" "}
                {secrets.find((s) => String(s.id) === String(form.secret_id))?.name || "None"}
              </p>
            </div>
            <div className="flex items-center gap-md">
              <button
                type="button"
                onClick={handleTestDraft}
                disabled={testingDraft || !form.model_id}
                className="px-md py-sm rounded-sm border border-outline-variant bg-surface hover:bg-surface-subtle text-on-surface font-label text-label-sm disabled:opacity-40 cursor-pointer"
              >
                {testingDraft ? "Testing..." : "Test Connection"}
              </button>
              {draftTest && (
                <span className={`font-mono text-mono-sm ${draftTest.ok ? "text-healthy" : "text-error"}`}>
                  {draftTest.ok ? `✓ Connected (${draftTest.latency_ms} ms)` : `✗ ${draftTest.error}`}
                </span>
              )}
            </div>
          </div>
        )}

        {/* Footer Controls */}
        <div className="flex items-center justify-between pt-md border-t border-outline-variant">
          <button
            type="button"
            onClick={() => setStep((s) => Math.max(0, s - 1))}
            disabled={step === 0}
            className="px-lg py-sm rounded-sm border border-outline-variant bg-surface-card text-on-surface-variant font-label text-label-lg disabled:opacity-40 cursor-pointer"
          >
            Back
          </button>
          {step < STEPS.length - 1 ? (
            <button
              type="button"
              onClick={() => setStep((s) => s + 1)}
              className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
            >
              Continue to {STEPS[step + 1]}
            </button>
          ) : (
            <button
              type="button"
              onClick={handleSave}
              disabled={!form.model_id.trim()}
              className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg disabled:opacity-40 cursor-pointer"
            >
              Register Endpoint
            </button>
          )}
        </div>
      </section>
    </div>
  );
}
