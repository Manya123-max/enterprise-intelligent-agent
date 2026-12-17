import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { guardrails as grApi } from "../../api/client";

export default function GuardrailProfiles() {
  const [profiles, setProfiles] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  const [form, setForm] = useState({
    name: "",
    description: "",
    action: "block",
    pii_enabled: true,
    is_default: false,
  });

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await grApi.listProfiles();
      setProfiles(data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load guardrail profiles");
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
      await grApi.createProfile(form);
      setForm({ name: "", description: "", action: "block", pii_enabled: true, is_default: false });
      setShowAdd(false);
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to create guardrail profile");
    }
  };

  const toggleField = async (p, field) => {
    await grApi.updateProfile(p.id, { [field]: !p[field] });
    await load();
  };

  const handleDelete = async (id) => {
    await grApi.deleteProfile(id);
    await load();
  };

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-2xl bg-surface text-on-surface">
      <section className="flex flex-col gap-lg">
        <header className="flex flex-wrap items-center justify-between gap-md">
          <div>
            <h1 className="font-headline text-headline-lg text-on-surface">Guardrail Profiles</h1>
            <p className="font-body text-body-md text-on-surface-variant">
              Enforcement policies inspecting prompts and model completions for PII, secrets, and policy violations.
            </p>
          </div>
          <div className="flex items-center gap-sm">
            <Link
              to="/admin/rules"
              className="px-lg py-sm rounded-sm border border-outline-variant bg-surface-card hover:border-primary text-on-surface font-label text-label-lg"
            >
              Pattern Rule Studio →
            </Link>
            <button
              type="button"
              onClick={() => setShowAdd((v) => !v)}
              className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
            >
              {showAdd ? "Cancel" : "+ New Profile"}
            </button>
          </div>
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
            <h2 className="font-headline text-headline-md text-on-surface">Create Guardrail Profile</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-md">
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">Profile Name</span>
                <input
                  required
                  placeholder="e.g. Enterprise PII & Secret Shield"
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                />
              </label>
              <label className="flex flex-col gap-xs">
                <span className="font-label text-label-lg text-on-surface">Action on Trigger</span>
                <select
                  value={form.action}
                  onChange={(e) => setForm({ ...form, action: e.target.value })}
                  className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
                >
                  <option value="block">Block query immediately</option>
                  <option value="warn">Warn &amp; log in audit</option>
                </select>
              </label>
            </div>
            <label className="flex flex-col gap-xs">
              <span className="font-label text-label-lg text-on-surface">Description</span>
              <input
                placeholder="Policy scope and compliance notes"
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
                className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
              />
            </label>
            <div className="flex flex-wrap gap-lg text-body-sm text-on-surface">
              <label className="flex items-center gap-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.pii_enabled}
                  onChange={(e) => setForm({ ...form, pii_enabled: e.target.checked })}
                  className="rounded-sm text-primary focus:ring-primary"
                />
                <span>Enable PII Masking</span>
              </label>
              <label className="flex items-center gap-sm cursor-pointer">
                <input
                  type="checkbox"
                  checked={form.is_default}
                  onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
                  className="rounded-sm text-primary focus:ring-primary"
                />
                <span>Apply as Global Default</span>
              </label>
            </div>
            <button
              type="submit"
              className="self-start px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
            >
              Create Profile
            </button>
          </form>
        )}

        {loading ? (
          <p className="font-body text-body-sm text-on-surface-muted">Loading profiles...</p>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-lg items-stretch">
            {profiles.map((p) => (
              <article
                key={p.id}
                className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col justify-between gap-md h-full"
              >
                <div className="flex flex-col gap-sm">
                  <div className="flex items-center justify-between gap-sm flex-wrap">
                    <div className="flex items-center gap-sm flex-wrap">
                      <h2 className="font-title text-title-md text-on-surface">{p.name}</h2>
                      {p.is_default && (
                        <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-primary-container text-on-primary-container">
                          Global Default
                        </span>
                      )}
                    </div>
                    <span
                      className={`font-label text-label-sm px-sm py-0.5 rounded-full ${
                        p.action === "block"
                          ? "bg-error-container text-on-error-container"
                          : "bg-warning-container text-on-warning-container"
                      }`}
                    >
                      Action: {p.action}
                    </span>
                  </div>

                  {p.description && (
                    <p className="font-body text-body-sm text-on-surface-variant">{p.description}</p>
                  )}

                  <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                    {p.rule_count} active regex rules
                  </span>

                  {p.rules?.length > 0 && (
                    <div className="flex flex-wrap gap-xs pt-xs">
                      {p.rules.map((r) => (
                        <span
                          key={r.id}
                          title={r.regex_pattern}
                          className={`font-mono text-mono-sm px-sm py-0.5 rounded-sm ${
                            r.is_active
                              ? "bg-surface-subtle text-on-surface-variant"
                              : "bg-surface-subtle text-on-surface-muted line-through opacity-60"
                          }`}
                        >
                          {r.name}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <footer className="flex items-center justify-between pt-md border-t border-outline-variant">
                  <div className="flex items-center gap-md">
                    <label className="inline-flex items-center gap-sm cursor-pointer">
                      <input
                        type="checkbox"
                        checked={p.is_active}
                        onChange={() => toggleField(p, "is_active")}
                        className="rounded-sm text-primary focus:ring-primary"
                      />
                      <span className="font-label text-label-lg text-on-surface">Enabled</span>
                    </label>
                    <button
                      type="button"
                      onClick={() => toggleField(p, "is_default")}
                      className="font-label text-label-sm text-primary hover:underline cursor-pointer"
                    >
                      {p.is_default ? "Unset Default" : "Set Default"}
                    </button>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDelete(p.id)}
                    className="font-label text-label-lg text-error hover:underline cursor-pointer"
                  >
                    Delete
                  </button>
                </footer>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
