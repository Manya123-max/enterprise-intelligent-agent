import { useEffect, useState } from "react";
import { vault as vaultApi } from "../../api/client";

const PROVIDER_HINTS = ["openai", "anthropic", "gemini", "azure_openai", "huggingface", "tavily", "custom"];

const PROVIDER_PILL = {
  openai: "bg-info-container text-on-info-container",
  anthropic: "bg-primary-container text-on-primary-container",
  gemini: "bg-healthy-container text-on-healthy-container",
  bedrock: "bg-warning-container text-on-warning-container",
};

export default function SecretVault() {
  const [secrets, setSecrets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showAdd, setShowAdd] = useState(false);
  const [rotating, setRotating] = useState(null);
  const [rotateValue, setRotateValue] = useState("");

  const [form, setForm] = useState({
    name: "",
    value: "",
    provider_hint: "anthropic",
    description: "",
  });

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await vaultApi.list();
      setSecrets(data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load secrets");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  const handleCreate = async (e) => {
    e.preventDefault();
    setError("");
    try {
      await vaultApi.create(form);
      setForm({ name: "", value: "", provider_hint: "anthropic", description: "" });
      setShowAdd(false);
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to store secret");
    }
  };

  const handleRotate = async (e) => {
    e.preventDefault();
    if (!rotating || !rotateValue.trim()) return;
    setError("");
    try {
      await vaultApi.update(rotating.id, { value: rotateValue });
      setRotating(null);
      setRotateValue("");
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to rotate secret");
    }
  };

  const handleDelete = async (s) => {
    setError("");
    try {
      await vaultApi.remove(s.id);
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to delete secret");
    }
  };

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Secret Vault</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Envelope-encrypted API keys and service credentials linked to LLM endpoints and data connectors.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowAdd((v) => !v)}
          className="inline-flex items-center gap-sm px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
        >
          <span>{showAdd ? "Cancel" : "+ Add Secret"}</span>
        </button>
      </header>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {showAdd && (
        <form
          onSubmit={handleCreate}
          className="bg-surface-card border border-outline-variant rounded-xl p-xl flex flex-col gap-md max-w-2xl"
        >
          <h2 className="font-headline text-headline-md text-on-surface">Store New Secret</h2>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">Secret Name</span>
              <input
                required
                placeholder="e.g. OPENAI_PROD_KEY"
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
              />
            </label>
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">Provider Hint</span>
              <select
                value={form.provider_hint}
                onChange={(e) => setForm({ ...form, provider_hint: e.target.value })}
                className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
              >
                {PROVIDER_HINTS.map((p) => (
                  <option key={p} value={p}>{p}</option>
                ))}
              </select>
            </label>
          </div>
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Secret Value</span>
            <input
              required
              type="password"
              placeholder="sk-..."
              value={form.value}
              onChange={(e) => setForm({ ...form, value: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Description</span>
            <input
              placeholder="Primary production key"
              value={form.description}
              onChange={(e) => setForm({ ...form, description: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
            />
          </label>
          <button
            type="submit"
            className="self-start px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
          >
            Encrypt &amp; Save
          </button>
        </form>
      )}

      {rotating && (
        <form
          onSubmit={handleRotate}
          className="bg-surface-card border border-primary rounded-xl p-xl flex flex-col gap-md max-w-xl"
        >
          <div className="flex items-center justify-between">
            <h2 className="font-title text-title-md text-primary">Rotate Secret: {rotating.name}</h2>
            <button
              type="button"
              onClick={() => setRotating(null)}
              className="font-label text-label-sm text-on-surface-muted hover:text-on-surface cursor-pointer"
            >
              Cancel
            </button>
          </div>
          <input
            required
            type="password"
            placeholder="Enter new secret value"
            value={rotateValue}
            onChange={(e) => setRotateValue(e.target.value)}
            className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-sm text-on-surface focus:border-primary focus:outline-none"
          />
          <button
            type="submit"
            className="self-start px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-sm cursor-pointer"
          >
            Update Secret
          </button>
        </form>
      )}

      {loading ? (
        <p className="font-body text-body-sm text-on-surface-muted">Loading secrets...</p>
      ) : secrets.length === 0 ? (
        <div className="bg-surface-card border border-outline-variant rounded-xl p-2xl text-center font-body text-body-sm text-on-surface-muted">
          No secrets stored yet. Click <strong>+ Add Secret</strong> to store your first API key securely.
        </div>
      ) : (
        <section className="bg-surface-card border border-outline-variant rounded-lg overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-surface-subtle border-b border-outline-variant">
                <tr>
                  <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Secret Name</th>
                  <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Preview</th>
                  <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Provider</th>
                  <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Linked Endpoints</th>
                  <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-outline-variant">
                {secrets.map((s) => (
                  <tr key={s.id} className="hover:bg-surface">
                    <td className="px-lg py-md">
                      <div className="flex flex-col">
                        <span className="font-title text-title-md text-on-surface">{s.name}</span>
                        {s.description && (
                          <span className="font-body text-body-sm text-on-surface-muted">{s.description}</span>
                        )}
                      </div>
                    </td>
                    <td className="px-lg py-md font-mono text-mono-sm text-on-surface-variant">{s.masked_preview}</td>
                    <td className="px-lg py-md">
                      {s.provider_hint && (
                        <span
                          className={`font-label text-label-sm px-sm py-xs rounded-full ${
                            PROVIDER_PILL[s.provider_hint] || "bg-surface-subtle text-on-surface-variant"
                          }`}
                        >
                          {s.provider_hint}
                        </span>
                      )}
                    </td>
                    <td className="px-lg py-md font-mono text-mono-sm text-on-surface tabular-nums">
                      {s.endpoint_count} {s.endpoint_count === 1 ? "endpoint" : "endpoints"}
                    </td>
                    <td className="px-lg py-md text-right">
                      <div className="inline-flex items-center gap-md">
                        <button
                          type="button"
                          onClick={() => {
                            setRotating(s);
                            setRotateValue("");
                          }}
                          className="font-label text-label-lg text-primary hover:underline cursor-pointer"
                        >
                          Rotate
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDelete(s)}
                          className="font-label text-label-lg text-error hover:underline cursor-pointer"
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
