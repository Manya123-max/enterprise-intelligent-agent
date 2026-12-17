import { useEffect, useState } from "react";
import { overview as overviewApi } from "../../api/client";

export default function Overview() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(true);

  const load = async () => {
    try {
      const res = await overviewApi.get();
      setData(res.data);
      setError("");
    } catch (err) {
      setError(err.response?.data?.detail || "Failed to load pipeline overview");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    if (!autoRefresh) return;
    const timer = setInterval(load, 30000);
    return () => clearInterval(timer);
  }, [autoRefresh]);

  if (loading && !data) {
    return (
      <div className="p-2xl font-body text-body-sm text-on-surface-muted">
        Loading live pipeline telemetry...
      </div>
    );
  }

  const kpis = data?.kpis || {};

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div>
          <h1 className="font-headline text-headline-lg text-on-surface">Pipeline Overview</h1>
          <p className="font-body text-body-md text-on-surface-variant">
            Real-time ingestion telemetry, vector store health, and RBAC enforcement counters.
          </p>
        </div>
        <div className="flex items-center gap-sm">
          <label className="inline-flex items-center gap-sm px-md py-xs rounded-sm bg-surface-card border border-outline-variant cursor-pointer">
            <input
              type="checkbox"
              checked={autoRefresh}
              onChange={(e) => setAutoRefresh(e.target.checked)}
              className="rounded-sm text-primary focus:ring-primary"
            />
            <span className="font-mono text-mono-sm text-on-surface">Live · 30s refresh</span>
          </label>
          <button
            type="button"
            onClick={load}
            className="inline-flex items-center gap-xs px-md py-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer"
          >
            <span>↻ Refresh</span>
          </button>
        </div>
      </header>

      {error && (
        <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
          {error}
        </div>
      )}

      {/* Top Row of 4 KPI Cards */}
      <section className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-lg items-stretch">
        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Total Chunks</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            {(kpis.total_chunks || 0).toLocaleString()}
          </span>
          <span className="font-body text-body-sm text-on-surface-muted">
            Across {kpis.total_collections || 0} collections &amp; {kpis.total_sources || 0} sources
          </span>
        </article>

        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Active Collections</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            {kpis.active_collections || 0} of {kpis.total_collections || 0}
          </span>
          <span className="font-body text-body-sm text-info tabular-nums">RBAC enforced</span>
        </article>

        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Active Connectors</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            {kpis.active_connectors || 0} of {kpis.total_connectors || 0}
          </span>
          <span className="font-body text-body-sm text-warning tabular-nums">
            {kpis.running_jobs || 0} sync job(s) running
          </span>
        </article>

        <article className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-xs h-full">
          <span className="font-label text-label-sm text-on-surface-variant uppercase">Semantic Cache Hit Rate</span>
          <span className="font-headline text-headline-lg text-on-surface tabular-nums">
            {kpis.cache_hit_rate_pct ?? 0}%
          </span>
          <span className="font-body text-body-sm text-on-surface-muted tabular-nums">
            {kpis.cache_entries || 0} cache entries
          </span>
        </article>
      </section>

      {/* Bottom 2-Column Split (2/3 + 1/3) */}
      <section className="grid grid-cols-1 lg:grid-cols-3 gap-xl items-start">
        <div className="lg:col-span-2 bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-lg">
          <div className="flex flex-wrap items-center justify-between gap-sm">
            <h2 className="font-headline text-headline-md text-on-surface">System Architecture</h2>
            <div className="flex items-center gap-sm font-mono text-mono-sm tabular-nums">
              <span className="px-sm py-xs rounded-full bg-warning-container text-on-warning-container">
                Guardrails (24h): {kpis.guardrail_triggers_24h || 0}
              </span>
              <span className="px-sm py-xs rounded-full bg-info-container text-on-info-container">
                RBAC intercepts: {kpis.rbac_intercepts || 0}
              </span>
            </div>
          </div>

          <div className="flex flex-col gap-md">
            {(data?.architecture_layers || []).map((layer) => (
              <div
                key={layer.layer}
                className="border border-outline-variant rounded-lg p-lg bg-surface flex flex-col gap-sm"
              >
                <div className="flex items-center justify-between gap-sm">
                  <span className="font-title text-title-md text-on-surface">
                    {layer.layer} {layer.name}
                  </span>
                  <span
                    className={`inline-flex items-center gap-xs font-mono text-mono-sm px-sm py-xs rounded-full ${
                      layer.status === "HEALTHY"
                        ? "bg-healthy-container text-on-healthy-container"
                        : "bg-warning-container text-on-warning-container"
                    }`}
                  >
                    ● {layer.status}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-xs font-mono text-mono-sm">
                  {layer.tags.map((t) => (
                    <span
                      key={t}
                      className="px-sm py-xs rounded-sm bg-surface-card border border-outline-variant text-on-surface-variant"
                    >
                      {t}
                    </span>
                  ))}
                  <span className="ml-auto text-on-surface-muted">{layer.metric}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="flex flex-col gap-lg">
          <h2 className="font-headline text-headline-md text-on-surface">Infrastructure Health</h2>
          {(data?.infrastructure || []).map((svc) => (
            <article
              key={svc.name}
              className="bg-surface-card border border-outline-variant rounded-lg p-xl flex flex-col gap-md"
            >
              <div className="flex items-center justify-between gap-sm">
                <h3 className="font-title text-title-md text-on-surface">{svc.name}</h3>
                <span className="font-mono text-mono-sm px-sm py-xs rounded-full bg-healthy-container text-on-healthy-container tabular-nums">
                  {svc.latency_ms} ms
                </span>
              </div>
              <div className="grid grid-cols-3 gap-sm pt-sm border-t border-outline-variant font-mono text-mono-sm tabular-nums">
                {Object.entries(svc.metrics || {}).map(([k, v]) => (
                  <div key={k} className="flex flex-col">
                    <span className="text-on-surface-muted">{k}</span>
                    <span className="text-on-surface">{String(v)}</span>
                  </div>
                ))}
              </div>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
