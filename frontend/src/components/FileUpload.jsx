import { useState, useRef } from "react";
import { upload as uploadApi } from "../api/client";
import GoogleDrivePickerModal from "./GoogleDrivePickerModal";

const SUPPORTED = [".pdf", ".txt", ".md", ".docx", ".csv"];

export default function FileUpload({ onUploaded }) {
  const [files, setFiles] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [driveOpen, setDriveOpen] = useState(false);
  const inputRef = useRef();

  const handleDrop = (e) => {
    e.preventDefault();
    const dropped = Array.from(e.dataTransfer.files);
    handleFiles(dropped);
  };

  const handleFiles = async (selected) => {
    const valid = selected.filter((f) =>
      SUPPORTED.some((ext) => f.name.toLowerCase().endsWith(ext))
    );
    if (!valid.length) return;

    setUploading(true);
    for (const file of valid) {
      try {
        const { data } = await uploadApi.file(file);
        const entry = {
          name: file.name,
          sessionTag: data.session_tag,
          chunks: data.chunks_stored,
          status: "ready",
        };
        setFiles((prev) => [...prev, entry]);
        onUploaded?.(entry);
      } catch (err) {
        setFiles((prev) => [
          ...prev,
          { name: file.name, status: "error", error: err.response?.data?.detail },
        ]);
      }
    }
    setUploading(false);
  };

  const handleDriveImport = async ({ fileIds }) => {
    setDriveOpen(false);
    if (!fileIds?.length) return;
    setUploading(true);
    try {
      const { data } = await uploadApi.fromGdrive(fileIds);
      for (const item of data.imported || []) {
        const entry = {
          name: item.filename,
          sessionTag: item.session_tag,
          chunks: item.chunks_stored,
          status: "ready",
          source: "gdrive",
        };
        setFiles((prev) => [...prev, entry]);
        onUploaded?.(entry);
      }
    } catch (err) {
      setFiles((prev) => [
        ...prev,
        {
          name: "Google Drive import",
          status: "error",
          error: err.response?.data?.detail || "Import failed",
        },
      ]);
    } finally {
      setUploading(false);
    }
  };

  const removeFile = async (idx) => {
    const f = files[idx];
    if (f.sessionTag) {
      await uploadApi.clearSession(f.sessionTag).catch(() => {});
    }
    setFiles((prev) => prev.filter((_, i) => i !== idx));
  };

  return (
    <div className="flex flex-col gap-sm">
      <div
        onDrop={handleDrop}
        onDragOver={(e) => e.preventDefault()}
        onClick={() => inputRef.current?.click()}
        className="border border-dashed border-outline hover:border-primary rounded-lg bg-surface px-md py-sm flex flex-wrap items-center justify-between gap-sm cursor-pointer transition-colors"
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept={SUPPORTED.join(",")}
          className="hidden"
          onChange={(e) => handleFiles(Array.from(e.target.files))}
        />
        <div className="flex items-center gap-sm">
          <span className="material-symbols-outlined text-[18px] text-on-surface-muted" aria-hidden="true">
            upload_file
          </span>
          {uploading ? (
            <span className="font-body text-body-sm text-primary animate-pulse">
              Uploading &amp; embedding...
            </span>
          ) : (
            <span className="font-body text-body-sm text-on-surface-variant">
              Drop files here or <span className="text-primary font-medium">browse</span> ({SUPPORTED.join(", ")})
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setDriveOpen(true);
          }}
          className="inline-flex items-center gap-xs px-md py-xs rounded-sm border border-outline-variant bg-surface-card hover:border-primary text-primary font-label text-label-sm cursor-pointer"
        >
          <span className="material-symbols-outlined text-[16px]">add_to_drive</span>
          <span>From Google Drive</span>
        </button>
      </div>

      {files.length > 0 && (
        <div className="flex flex-wrap gap-xs">
          {files.map((f, i) => (
            <span
              key={i}
              className={`inline-flex items-center gap-xs px-sm py-xs rounded-full font-mono text-mono-sm ${
                f.status === "error"
                  ? "bg-error-container text-on-error-container border border-error-accent/30"
                  : "bg-primary-container text-on-primary-container"
              }`}
            >
              <span>
                {f.name}
                {f.chunks ? ` · ${f.chunks} chunks` : ""}
                {f.error ? ` · ${f.error}` : ""}
              </span>
              <button
                type="button"
                aria-label="Remove file"
                onClick={() => removeFile(i)}
                className="hover:text-error cursor-pointer ml-xs"
              >
                ×
              </button>
            </span>
          ))}
        </div>
      )}

      <GoogleDrivePickerModal
        open={driveOpen}
        mode="upload"
        onClose={() => setDriveOpen(false)}
        onConfirm={handleDriveImport}
      />
    </div>
  );
}
