import { useEffect, useState } from "react";
import { guardrails as grApi } from "../../api/client";

const SEVERITY_BADGE = {
  high: "bg-error-container text-on-error-container",
  medium: "bg-warning-container text-on-warning-container",
  low: "bg-info-container text-on-info-container",
};

export default function PatternRuleStudio() {
  const [profiles, setProfiles] = useState([]);
  const [selectedProfileId, setSelectedProfileId] = useState("");
  const [error, setError] = useState("");

  const [ruleForm, setRuleForm] = useState({
    name: "",
    category: "secrets",
    regex_pattern: "",
    severity: "high",
  });

  const [sampleText, setSampleText] = useState("Deploy with key AKIAIOSFODNN7EXAMPLE in us-east-1");
  const [testResult, setTestResult] = useState(null);

  const load = async () => {
    try {
      const { data } = await grApi.listProfiles();
      setProfiles(data);
      if (!selectedProfileId && data.length > 0) {
        setSelectedProfileId(String(data[0].id));
      }
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load guardrail rules");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const currentProfile = profiles.find((p) => String(p.id) === String(selectedProfileId));

  const handleTest = async () => {
    if (!ruleForm.regex_pattern) return;
    try {
      const { data } = await grApi.testPattern({
        regex_pattern: ruleForm.regex_pattern,
        sample_text: sampleText,
      });
      setTestResult(data);
    } catch (err) {
      setTestResult({ valid: false, error: err.response?.data?.detail || "Test failed" });
    }
  };

  const handleAddRule = async (e) => {
    e.preventDefault();
    if (!selectedProfileId) return;
    setError("");
    try {
      await grApi.createRule(selectedProfileId, ruleForm);
      setRuleForm({ name: "", category: "secrets", regex_pattern: "", severity: "high" });
      setTestResult(null);
      await load();
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to add rule");
    }
  };

  const toggleRule = async (rule) => {
    await grApi.updateRule(rule.id, { is_active: !rule.is_active });
    await load();
  };

  const deleteRule = async (ruleId) => {
    await grApi.deleteRule(ruleId);
    await load();
  };

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Pattern Rule Studio</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Author, test, and attach deterministic regex rules to guardrail profiles.
          </p>
        </div>
        <select
          aria-label="Profile selector"
          value={selectedProfileId}
          onChange={(e) => setSelectedProfileId(e.target.value)}
          className="px-md py-sm rounded-sm border border-outline bg-surface-card font-label text-label-lg text-on-surface focus:border-primary focus:outline-none"
        >
          {profiles.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.rule_count})
            </option>
          ))}
        </select>
      </header>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {/* Inline New Pattern Rule & Live Regex Test Card */}
      <form
        onSubmit={handleAddRule}
        className="bg-surface-card border border-outline-variant rounded-xl p-xl flex flex-col gap-lg"
      >
        <h2 className="font-title text-title-md text-on-surface">New Pattern Rule &amp; Live Regex Test</h2>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-md">
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Rule name</span>
            <input
              required
              placeholder="e.g. AWS_ACCESS_KEY_ID"
              value={ruleForm.name}
              onChange={(e) => setRuleForm({ ...ruleForm, name: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Category</span>
            <input
              required
              placeholder="secrets, pii, financial"
              value={ruleForm.category}
              onChange={(e) => setRuleForm({ ...ruleForm, category: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
            />
          </label>
          <label className="flex flex-col gap-xs">
            <span className="font-label text-label-lg text-on-surface">Severity</span>
            <select
              value={ruleForm.severity}
              onChange={(e) => setRuleForm({ ...ruleForm, severity: e.target.value })}
              className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
            >
              <option value="high">High (Block)</option>
              <option value="medium">Medium (Warn)</option>
              <option value="low">Low (Audit)</option>
            </select>
          </label>
        </div>

        <label className="flex flex-col gap-xs">
          <span className="font-label text-label-lg text-on-surface">Regex pattern</span>
          <input
            required
            placeholder="(AKIA|ASIA)[0-9A-Z]{16}"
            value={ruleForm.regex_pattern}
            onChange={(e) => setRuleForm({ ...ruleForm, regex_pattern: e.target.value })}
            className="px-md py-sm rounded-sm border border-outline bg-surface-card font-mono text-mono-md text-on-surface focus:border-primary focus:outline-none"
          />
        </label>

        <label className="flex flex-col gap-xs">
          <span className="font-label text-label-lg text-on-surface">Sample prompt</span>
          <input
            placeholder="Sample test prompt..."
            value={sampleText}
            onChange={(e) => setSampleText(e.target.value)}
            className="px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface focus:border-primary focus:outline-none"
          />
        </label>

        {testResult && (
          <div
            className={`p-md rounded-lg border flex items-center justify-between gap-md ${
              !testResult.valid
                ? "bg-error-container border-error-accent/30 text-on-error-container"
                : testResult.matched
                ? "bg-warning-container border-warning-accent/30 text-on-warning-container"
                : "bg-healthy-container border-healthy-accent/30 text-on-healthy-container"
            }`}
          >
            <div className="flex items-center gap-sm font-mono text-mono-sm">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">policy</span>
              <span>
                {!testResult.valid
                  ? `Invalid regex: ${testResult.error}`
                  : testResult.matched
                  ? `Match detected: ${testResult.matches.map((m) => `"${m}"`).join(", ")}`
                  : "Valid regex — no match found in sample prompt."}
              </span>
            </div>
            {testResult.valid && (
              <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-surface-card text-on-surface">
                {testResult.matches.length} {testResult.matches.length === 1 ? "match" : "matches"}
              </span>
            )}
          </div>
        )}

        <div className="flex items-center justify-end gap-sm">
          <button
            type="button"
            onClick={handleTest}
            className="px-lg py-sm rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:border-primary font-label text-label-lg cursor-pointer"
          >
            Test Pattern
          </button>
          <button
            type="submit"
            disabled={!selectedProfileId}
            className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg disabled:opacity-40 cursor-pointer"
          >
            + Add Rule
          </button>
        </div>
      </form>

      {/* Rules Table */}
      <section className="bg-surface-card border border-outline-variant rounded-lg overflow-hidden">
        <table className="w-full text-left border-collapse">
          <thead className="bg-surface-subtle border-b border-outline-variant">
            <tr>
              <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Rule</th>
              <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Category</th>
              <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Regex</th>
              <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase">Severity</th>
              <th scope="col" className="px-lg py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-outline-variant font-body text-body-sm">
            {(currentProfile?.rules || []).map((r) => (
              <tr key={r.id} className="hover:bg-surface">
                <td className="px-lg py-md font-title text-title-md text-on-surface">{r.name}</td>
                <td className="px-lg py-md text-on-surface-variant">{r.category}</td>
                <td className="px-lg py-md font-mono text-mono-sm text-on-surface">{r.regex_pattern}</td>
                <td className="px-lg py-md">
                  <span
                    className={`font-label text-label-sm px-sm py-0.5 rounded-full capitalize ${
                      SEVERITY_BADGE[r.severity] || "bg-surface-subtle text-on-surface-variant"
                    }`}
                  >
                    {r.severity}
                  </span>
                </td>
                <td className="px-lg py-md text-right space-x-md">
                  <button
                    type="button"
                    onClick={() => toggleRule(r)}
                    className={`font-label text-label-sm cursor-pointer ${
                      r.is_active ? "text-healthy hover:underline" : "text-on-surface-muted hover:underline"
                    }`}
                  >
                    {r.is_active ? "Enabled" : "Disabled"}
                  </button>
                  <button
                    type="button"
                    onClick={() => deleteRule(r.id)}
                    className="font-label text-label-sm text-error hover:underline cursor-pointer"
                  >
                    Delete
                  </button>
                </td>
              </tr>
            ))}
            {(!currentProfile || currentProfile.rules?.length === 0) && (
              <tr>
                <td colSpan={5} className="px-lg py-xl text-center text-on-surface-muted">
                  No rules in this profile yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </div>
  );
}
