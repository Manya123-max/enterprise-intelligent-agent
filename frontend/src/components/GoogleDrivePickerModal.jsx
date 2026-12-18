import { useEffect, useState } from "react";
import { connectors as connApi } from "../api/client";

function formatBytes(bytes) {
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/**
 * Reusable Google Drive folder & sub-document browser modal.
 * mode="upload"    -> select individual files to import into Chat session
 * mode="connector" -> select either a whole folder OR specific sub-documents for a connector
 */
export default function GoogleDrivePickerModal({
  open,
  mode = "upload",
  initialFolderId = "root",
  initialSelectedIds = [],
  onClose,
  onConfirm,
}) {
  const [parentId, setParentId] = useState(initialFolderId || "root");
  const [search, setSearch] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [data, setData] = useState({
    current_folder: { id: "root", name: "My Drive" },
    breadcrumbs: [{ id: "root", name: "My Drive" }],
    items: [],
  });
  const [selectedMap, setSelectedMap] = useState({});

  useEffect(() => {
    if (!open) return;
    setParentId(initialFolderId || "root");
    setSearch("");
    setActiveSearch("");
    const initMap = {};
    for (const id of initialSelectedIds || []) {
      initMap[id] = { id, name: id };
    }
    setSelectedMap(initMap);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    connApi
      .browseGdrive({
        parent_id: parentId,
        search: activeSearch || undefined,
      })
      .then((res) => {
        if (!cancelled) setData(res.data);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err.response?.data?.detail || "Could not load Google Drive files.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, parentId, activeSearch]);

  if (!open) return null;

  const filesInView = (data.items || []).filter((it) => !it.is_folder);
  const selectedList = Object.values(selectedMap);
  const selectedIds = selectedList.map((x) => x.id);

  const toggleFile = (item) => {
    setSelectedMap((prev) => {
      const next = { ...prev };
      if (next[item.id]) delete next[item.id];
      else next[item.id] = item;
      return next;
    });
  };

  const allFilesSelected =
    filesInView.length > 0 && filesInView.every((f) => Boolean(selectedMap[f.id]));

  const toggleAllInView = () => {
    setSelectedMap((prev) => {
      const next = { ...prev };
      if (allFilesSelected) {
        filesInView.forEach((f) => delete next[f.id]);
      } else {
        filesInView.forEach((f) => {
          next[f.id] = f;
        });
      }
      return next;
    });
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      onClick={(e) => e.stopPropagation()}
      className="fixed inset-0 z-50 bg-on-surface/40 flex items-center justify-center p-xl"
    >
      <div
        className="w-full max-w-3xl bg-surface-card border border-outline-variant rounded-xl flex flex-col max-h-[88vh] overflow-hidden"
        style={{ boxShadow: "0 20px 35px -10px rgba(15, 23, 42, 0.2)" }}
      >
        <header className="px-xl py-lg border-b border-outline-variant flex items-center justify-between gap-md">
          <div className="flex items-center gap-sm">
            <span className="material-symbols-outlined text-[22px] text-primary">add_to_drive</span>
            <div>
              <h2 className="font-headline text-headline-md text-on-surface">
                Browse Google Drive
              </h2>
              <p className="font-body text-body-sm text-on-surface-variant">
                {mode === "upload"
                  ? "Navigate folders and check sub-documents to import into this chat."
                  : "Open any folder or check specific sub-documents to scope this connector."}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-sm text-on-surface-muted hover:bg-surface-subtle hover:text-on-surface flex items-center justify-center cursor-pointer"
          >
            <span className="material-symbols-outlined text-[20px]">close</span>
          </button>
        </header>

        {/* Breadcrumbs + Search */}
        <div className="px-xl py-md border-b border-outline-variant bg-surface flex flex-wrap items-center justify-between gap-sm">
          <nav aria-label="Drive breadcrumbs" className="flex flex-wrap items-center gap-xs">
            {(data.breadcrumbs || []).map((bc, idx) => (
              <span key={bc.id} className="inline-flex items-center gap-xs">
                {idx > 0 && <span className="text-on-surface-muted">/</span>}
                <button
                  type="button"
                  onClick={() => {
                    setActiveSearch("");
                    setSearch("");
                    setParentId(bc.id);
                  }}
                  className={`font-label text-label-sm px-xs py-0.5 rounded-sm cursor-pointer ${
                    idx === data.breadcrumbs.length - 1 && !activeSearch
                      ? "bg-primary-container text-on-primary-container"
                      : "text-on-surface-variant hover:text-primary"
                  }`}
                >
                  {bc.name}
                </button>
              </span>
            ))}
          </nav>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              setActiveSearch(search.trim());
            }}
            className="flex items-center gap-xs"
          >
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search Drive..."
              className="px-md py-xs rounded-sm border border-outline bg-surface-card text-body-sm text-on-surface focus:border-primary focus:outline-none"
            />
            <button
              type="submit"
              className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card hover:border-primary font-label text-label-sm text-on-surface cursor-pointer"
            >
              Find
            </button>
          </form>
        </div>

        {/* Item List */}
        <div className="flex-1 overflow-y-auto p-lg flex flex-col gap-xs">
          {error && (
            <div className="p-md rounded-sm bg-error-container border border-error-accent/30 text-on-error-container font-body text-body-sm">
              {error}
            </div>
          )}

          {loading ? (
            <p className="py-xl text-center font-body text-body-sm text-on-surface-muted">
              Loading Google Drive items...
            </p>
          ) : data.items?.length === 0 ? (
            <p className="py-xl text-center font-body text-body-sm text-on-surface-muted">
              This folder has no visible items.
            </p>
          ) : (
            <>
              {filesInView.length > 0 && (
                <div className="flex items-center justify-between px-md py-xs text-label-sm text-on-surface-muted border-b border-outline-variant">
                  <label className="inline-flex items-center gap-sm cursor-pointer">
                    <input
                      type="checkbox"
                      checked={allFilesSelected}
                      onChange={toggleAllInView}
                      className="rounded-sm text-primary focus:ring-primary"
                    />
                    <span>Select all files in this folder ({filesInView.length})</span>
                  </label>
                  {selectedIds.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setSelectedMap({})}
                      className="text-primary hover:underline cursor-pointer"
                    >
                      Clear ({selectedIds.length})
                    </button>
                  )}
                </div>
              )}

              {data.items.map((item) => {
                if (item.is_folder) {
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => {
                        setActiveSearch("");
                        setSearch("");
                        setParentId(item.id);
                      }}
                      className="w-full text-left px-md py-sm rounded-lg border border-outline-variant bg-surface-card hover:border-primary flex items-center justify-between gap-md transition-colors cursor-pointer"
                    >
                      <div className="flex items-center gap-sm min-w-0">
                        <span className="material-symbols-outlined text-[20px] text-warning shrink-0">
                          folder
                        </span>
                        <span className="font-label text-label-lg text-on-surface truncate">
                          {item.name}
                        </span>
                      </div>
                      <div className="flex items-center gap-xs shrink-0 text-on-surface-muted">
                        <span className="font-label text-label-sm">Open</span>
                        <span className="material-symbols-outlined text-[16px]">chevron_right</span>
                      </div>
                    </button>
                  );
                }

                const checked = Boolean(selectedMap[item.id]);
                return (
                  <label
                    key={item.id}
                    className={`px-md py-sm rounded-lg border flex items-center justify-between gap-md cursor-pointer transition-colors ${
                      checked
                        ? "border-primary bg-primary-container/35"
                        : "border-outline-variant bg-surface-card hover:border-primary"
                    }`}
                  >
                    <div className="flex items-center gap-sm min-w-0">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => toggleFile(item)}
                        className="rounded-sm text-primary focus:ring-primary shrink-0"
                      />
                      <span className="material-symbols-outlined text-[20px] text-primary shrink-0">
                        {item.kind === "PDF" ? "picture_as_pdf" : "description"}
                      </span>
                      <span className="font-body text-body-sm text-on-surface truncate">
                        {item.name}
                      </span>
                    </div>
                    <div className="flex items-center gap-sm shrink-0">
                      {item.size && (
                        <span className="font-mono text-mono-sm text-on-surface-muted tabular-nums">
                          {formatBytes(item.size)}
                        </span>
                      )}
                      <span className="font-label text-label-sm px-sm py-0.5 rounded-full bg-surface-subtle text-on-surface-variant">
                        {item.kind}
                      </span>
                    </div>
                  </label>
                );
              })}
            </>
          )}
        </div>

        <footer className="px-xl py-md border-t border-outline-variant bg-surface flex flex-wrap items-center justify-between gap-sm">
          <span className="font-mono text-mono-sm text-on-surface-muted">
            {selectedIds.length} sub-document(s) checked
          </span>
          <div className="flex flex-wrap items-center gap-sm">
            <button
              type="button"
              onClick={onClose}
              className="px-md py-xs rounded-sm border border-outline-variant bg-surface-card text-on-surface hover:bg-surface-subtle font-label text-label-lg cursor-pointer"
            >
              Cancel
            </button>
            {mode === "connector" ? (
              <>
                <button
                  type="button"
                  onClick={() =>
                    onConfirm({
                      folder: data.current_folder,
                      fileIds: [],
                      fileNames: [],
                    })
                  }
                  className="px-md py-xs rounded-sm border border-primary text-primary hover:bg-primary-container font-label text-label-lg cursor-pointer"
                >
                  Use Entire Folder ({data.current_folder?.name || "Current"})
                </button>
                <button
                  type="button"
                  disabled={selectedIds.length === 0}
                  onClick={() =>
                    onConfirm({
                      folder: data.current_folder,
                      fileIds: selectedIds,
                      fileNames: selectedList.map((f) => f.name),
                    })
                  }
                  className="px-lg py-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer disabled:opacity-40"
                >
                  Use {selectedIds.length} Selected File(s)
                </button>
              </>
            ) : (
              <button
                type="button"
                disabled={selectedIds.length === 0}
                onClick={() =>
                  onConfirm({
                    folder: data.current_folder,
                    fileIds: selectedIds,
                    fileNames: selectedList.map((f) => f.name),
                  })
                }
                className="px-lg py-xs rounded-sm bg-primary text-on-primary hover:bg-primary-hover font-label text-label-lg cursor-pointer disabled:opacity-40"
              >
                Import {selectedIds.length > 0 ? `${selectedIds.length} ` : ""}to Chat
              </button>
            )}
          </div>
        </footer>
      </div>
    </div>
  );
}
