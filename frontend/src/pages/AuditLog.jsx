import { useEffect, useState } from "react";
import { audit } from "../api/client";

const STATUS_COLORS = {
  completed: "bg-healthy-container text-on-healthy-container",
  blocked: "bg-error-container text-on-error-container",
  pending_approval: "bg-warning-container text-on-warning-container",
};

export default function AuditLog() {
  const [logs, setLogs] = useState([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    audit.logs(page).then(({ data }) => {
      setLogs(data.logs);
      setTotal(data.total);
      setLoading(false);
    });
  }, [page]);

  return (
    <div className="p-2xl h-full overflow-y-auto flex flex-col gap-xl bg-surface text-on-surface">
      <header className="flex flex-wrap items-center justify-between gap-md">
        <div className="flex items-center gap-md flex-wrap">
          <div>
            <h1 className="font-headline text-headline-lg text-on-surface">Audit Log</h1>
            <p className="font-body text-body-md text-on-surface-variant">
              Immutable query ledger with guardrail triggers, RBAC intercepts, and token telemetry.
            </p>
          </div>
          <span className="font-mono text-mono-sm px-sm py-xs rounded-full bg-surface-card border border-outline-variant text-on-surface-variant tabular-nums">
            {total.toLocaleString()} queries
          </span>
        </div>

        <div className="flex items-center gap-xs">
          <button
            type="button"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page === 1}
            className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:border-primary disabled:bg-surface-subtle disabled:text-on-surface-muted disabled:cursor-not-allowed font-label text-label-sm cursor-pointer"
          >
            Prev
          </button>
          <span className="px-md py-xs font-mono text-mono-sm text-on-surface tabular-nums">
            Page {page}
          </span>
          <button
            type="button"
            onClick={() => setPage((p) => p + 1)}
            disabled={logs.length < 50}
            className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:border-primary disabled:bg-surface-subtle disabled:text-on-surface-muted disabled:cursor-not-allowed font-label text-label-sm cursor-pointer"
          >
            Next
          </button>
        </div>
      </header>

      {loading ? (
        <p className="font-body text-body-sm text-on-surface-muted">Loading...</p>
      ) : logs.length === 0 ? (
        <div className="bg-surface-card border border-outline-variant rounded-xl p-2xl text-center font-body text-body-sm text-on-surface-muted">
          No audit log entries recorded yet.
        </div>
      ) : (
        <section className="flex flex-col gap-md">
          {logs.map((log) => (
            <article
              key={log.id}
              className={`bg-surface-card border rounded-lg p-xl flex items-start justify-between gap-lg ${
                log.status === "blocked" ? "border-error-accent/30" : "border-outline-variant"
              }`}
            >
              <div className="flex flex-col gap-xs min-w-0">
                <p className="font-title text-title-md text-on-surface truncate">{log.query}</p>
                <div className="flex flex-wrap items-center gap-sm font-mono text-mono-sm text-on-surface-muted tabular-nums">
                  <span>{log.user_email}</span>
                  <span>·</span>
                  <span>{new Date(log.created_at).toLocaleString()}</span>
                  {log.agent_used && (
                    <>
                      <span>·</span>
                      <span>Agent: {log.agent_used}</span>
                    </>
                  )}
                  <span>·</span>
                  <span>{(log.tokens_used || 0).toLocaleString()} tokens</span>
                </div>
                {(log.guardrail_triggered || log.pii_flagged) && (
                  <div className="flex flex-wrap items-center gap-xs pt-xs">
                    {log.guardrail_triggered && (
                      <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-warning-container text-on-warning-container">
                        Guardrail: {log.guardrail_triggered}
                      </span>
                    )}
                    {log.pii_flagged && (
                      <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-info-container text-on-info-container">
                        PII: {log.pii_flagged}
                      </span>
                    )}
                  </div>
                )}
              </div>
              <span
                className={`font-label text-label-sm px-md py-xs rounded-full shrink-0 ${
                  STATUS_COLORS[log.status] || "bg-surface-subtle text-on-surface-variant"
                }`}
              >
                {log.status}
              </span>
            </article>
          ))}
        </section>
      )}
    </div>
  );
}
