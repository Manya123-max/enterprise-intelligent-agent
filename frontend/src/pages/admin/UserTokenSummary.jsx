import { useEffect, useState } from "react";
import { audit as auditApi } from "../../api/client";

function formatTokens(n) {
  if (!n) return "0";
  return Number(n).toLocaleString();
}

function initials(name) {
  return (name || "U")
    .split(/\s+/)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");
}

const AVATAR_TONES = [
  "bg-primary text-on-primary",
  "bg-info text-on-info",
  "bg-healthy text-on-healthy",
  "bg-warning text-on-warning",
];

export default function UserTokenSummary() {
  const [report, setReport] = useState(null);
  const [days, setDays] = useState(7);
  const [department, setDepartment] = useState("All");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const { data } = await auditApi.usageUsers({
        days,
        department: department === "All" ? undefined : department,
        search: search || undefined,
      });
      setReport(data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load user token summary");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [days, department, search]);

  const handleExportCsv = async () => {
    const res = await auditApi.exportUsageCsv({
      days,
      department: department === "All" ? undefined : department,
      search: search || undefined,
    });
    const url = window.URL.createObjectURL(new Blob([res.data], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.setAttribute("download", "enterprise_intelligent_agent_user_token_summary.csv");
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  };

  const totals = report?.totals || { total_tokens: 0, total_cost: 0, total_calls: 0 };
  const totalPrompt = (report?.users || []).reduce((acc, u) => acc + (u.prompt_tokens || 0), 0);
  const totalCompletion = (report?.users || []).reduce((acc, u) => acc + (u.completion_tokens || 0), 0);
  const avgPerCall = totals.total_calls ? Math.round(totals.total_tokens / totals.total_calls) : 0;

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">User Token Summary</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Departmental token consumption and estimated model spend across active workspace users.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <select
            aria-label="Date range"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
            className="px-md py-sm rounded-sm border border-outline bg-surface-card font-label text-label-lg text-on-surface focus:border-primary focus:outline-none"
          >
            <option value={7}>Last 7 days</option>
            <option value={30}>Last 30 days</option>
            <option value={0}>All time</option>
          </select>
          <button
            type="button"
            onClick={handleExportCsv}
            className="px-lg py-sm rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
          >
            ⬇ Export CSV
          </button>
        </div>
      </header>

      {/* Privacy Banner */}
      <div className="p-md rounded-lg bg-info-container border border-info-accent/30 flex items-center gap-sm text-on-info-container">
        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">shield_lock</span>
        <span className="font-body text-body-sm">
          This report shows token volume and estimated cost only — not query content or response text.
        </span>
      </div>

      {/* 3 Summary Metric Cards */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-lg items-stretch">
        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Total Tokens</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            {totals.total_tokens.toLocaleString()}
          </span>
          <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
            {totalPrompt.toLocaleString()} prompt · {totalCompletion.toLocaleString()} completion
          </span>
        </article>
        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Estimated Cost ($)</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            ${totals.total_cost.toFixed(4)}
          </span>
          <span className="font-mono text-mono-sm text-healthy tabular-nums">Tracked across all providers</span>
        </article>
        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Total Calls</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            {totals.total_calls.toLocaleString()}
          </span>
          <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
            Avg {avgPerCall.toLocaleString()} tokens / call
          </span>
        </article>
      </section>

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-md">
        <div className="flex items-center gap-sm flex-1 min-w-[280px]">
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by name or email..."
            className="w-full max-w-sm px-md py-sm rounded-sm border border-outline bg-surface-card text-body-md text-on-surface placeholder:text-on-surface-muted focus:border-primary focus:outline-none"
          />
          <select
            aria-label="Department filter"
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
            className="px-md py-sm rounded-sm border border-outline bg-surface-card font-label text-label-lg text-on-surface focus:border-primary focus:outline-none"
          >
            <option value="All">All Departments</option>
            {(report?.departments || []).map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </div>
        <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
          {report?.filtered_users ?? 0} of {report?.total_users ?? 0} users
        </span>
      </div>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {/* User Data Table */}
      <section className="bg-surface-card border border-outline-variant rounded-lg overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse min-w-[820px]">
            <thead className="bg-surface-subtle border-b border-outline-variant">
              <tr>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase">User</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase">Department</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Total Tokens</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Prompt</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Completion</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Est. Cost</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase text-right">Calls</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase">Primary Route</th>
                <th scope="col" className="px-md py-md font-label text-label-sm text-on-surface-variant uppercase">Last Active</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-outline-variant font-body text-body-sm tabular-nums">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-md py-xl text-center text-on-surface-muted">
                    Loading usage summary...
                  </td>
                </tr>
              ) : (report?.users || []).length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-md py-xl text-center text-on-surface-muted">
                    No matching users found.
                  </td>
                </tr>
              ) : (
                report.users.map((u, idx) => (
                  <tr key={u.user_id} className="hover:bg-surface">
                    <td className="px-md py-sm">
                      <div className="flex items-center gap-sm">
                        <span
                          className={`w-7 h-7 rounded-full flex items-center justify-center font-label text-label-sm shrink-0 ${
                            AVATAR_TONES[idx % AVATAR_TONES.length]
                          }`}
                        >
                          {initials(u.full_name)}
                        </span>
                        <div>
                          <p className="font-title text-title-md text-on-surface">{u.full_name}</p>
                          <p className="font-mono text-mono-sm text-on-surface-muted">{u.email}</p>
                        </div>
                      </div>
                    </td>
                    <td className="px-md py-sm">{u.department}</td>
                    <td className="px-md py-sm text-right font-mono text-mono-sm">{formatTokens(u.total_tokens)}</td>
                    <td className="px-md py-sm text-right font-mono text-mono-sm text-on-surface-muted">
                      {formatTokens(u.prompt_tokens)}
                    </td>
                    <td className="px-md py-sm text-right font-mono text-mono-sm text-on-surface-muted">
                      {formatTokens(u.completion_tokens)}
                    </td>
                    <td className="px-md py-sm text-right font-mono text-mono-sm">${u.estimated_cost.toFixed(4)}</td>
                    <td className="px-md py-sm text-right font-mono text-mono-sm">{u.calls}</td>
                    <td className="px-md py-sm">
                      <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-primary-container text-on-primary-container">
                        {u.primary_module}
                      </span>
                    </td>
                    <td className="px-md py-sm font-mono text-mono-sm text-on-surface-muted">
                      {u.last_active ? new Date(u.last_active).toLocaleDateString() : "—"}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
