const ICONS = {
  gdrive: { icon: "description", color: "text-primary" },
  email: { icon: "mail", color: "text-info" },
  gmail: { icon: "mail", color: "text-info" },
  postgres: { icon: "database", color: "text-healthy" },
  web: { icon: "language", color: "text-info" },
  sharepoint: { icon: "folder", color: "text-primary" },
  salesforce: { icon: "cloud", color: "text-info" },
  salesforce_live: { icon: "bolt", color: "text-warning-accent" },
  jira: { icon: "task_alt", color: "text-info" },
  notion: { icon: "article", color: "text-on-surface" },
  session_upload: { icon: "attach_file", color: "text-primary" },
};

export default function SourceCard({ source, index }) {
  const meta = ICONS[source.source_type] || { icon: "attach_file", color: "text-primary" };
  const similarity =
    source.similarity && source.similarity < 1
      ? (source.similarity * 100).toFixed(1)
      : null;

  return (
    <div className="bg-surface-card border border-outline-variant rounded-sm p-sm flex items-center justify-between gap-sm">
      <div className="flex items-center gap-sm min-w-0">
        <span className={`material-symbols-outlined text-[16px] shrink-0 ${meta.color}`} aria-hidden="true">
          {meta.icon}
        </span>
        <div className="min-w-0">
          <p className="font-mono text-mono-sm text-on-surface truncate">
            {index != null ? `[${index}] ` : ""}
            {source.source_name}
          </p>
          <div className="flex flex-wrap items-center gap-xs font-mono text-mono-sm text-on-surface-muted tabular-nums">
            {similarity && <span>{similarity}% match</span>}
            {source.page_number && <span>· p. {source.page_number}</span>}
            {source.row_count != null && <span>· {source.row_count} rows</span>}
            <span className="capitalize">· {source.source_type?.replace("_", " ")}</span>
          </div>
        </div>
      </div>
      {source.source_url && (
        <a
          href={source.source_url}
          target="_blank"
          rel="noreferrer"
          title="Open source"
          className="text-on-surface-muted hover:text-primary shrink-0 transition-colors"
        >
          <span className="material-symbols-outlined text-[16px]">open_in_new</span>
        </a>
      )}
    </div>
  );
}
