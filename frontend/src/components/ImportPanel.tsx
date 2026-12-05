import { ChangeEvent, useRef, useState } from "react";
import { api, ApiError } from "../api";

export default function ImportPanel({ onStarted }: { onStarted: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onChange(e: ChangeEvent<HTMLInputElement>) {
    const files = Array.from(e.target.files ?? []);
    if (files.length === 0) return;
    setBusy(true);
    setError(null);
    const failures: string[] = [];
    for (const file of files) {
      try {
        await api.importFit(file);
      } catch (err) {
        failures.push(`${file.name}: ${err instanceof ApiError ? err.message : "Error"}`);
      }
    }
    if (failures.length) setError(failures.join(" "));
    setBusy(false);
    if (input.current) input.current.value = "";
    onStarted();
  }

  return (
    <section className="card" aria-labelledby="import-title">
      <h2 id="import-title">FIT import</h2>
      <p className="hint">
        Upload FIT files of your runs (max. 10 MB per file). Processing runs in the background.
      </p>
      <label>
        Choose FIT files
        <input ref={input} type="file" accept=".fit" multiple disabled={busy} onChange={onChange} />
      </label>
      {busy && <p aria-live="polite">Uploading …</p>}
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  );
}
