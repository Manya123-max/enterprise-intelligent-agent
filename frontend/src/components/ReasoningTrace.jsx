import { useState } from "react";

export default function ReasoningTrace({ trace }) {
  const [open, setOpen] = useState(false);

  return (
    <div className="border border-outline-variant rounded-lg bg-surface">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="w-full px-md py-sm flex items-center justify-between cursor-pointer font-label text-label-lg text-on-surface select-none"
      >
        <span>Reasoning Trace ({trace.length} steps)</span>
        <span className="material-symbols-outlined text-[18px] text-on-surface-muted" aria-hidden="true">
          {open ? "expand_less" : "expand_more"}
        </span>
      </button>
      {open && (
        <ol className="px-md pb-md pt-xs border-t border-outline-variant flex flex-col gap-xs font-mono text-mono-sm text-on-surface-variant">
          {trace.map((step, i) => (
            <li key={i}>
              {i + 1}. {step}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
