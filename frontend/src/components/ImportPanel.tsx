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
        failures.push(`${file.name}: ${err instanceof ApiError ? err.message : "Fehler"}`);
      }
    }
    if (failures.length) setError(failures.join(" "));
    setBusy(false);
    if (input.current) input.current.value = "";
    onStarted();
  }

  return (
    <section className="card" aria-labelledby="import-title">
      <h2 id="import-title">FIT-Import</h2>
      <p className="hint">
        Lade FIT-Dateien deiner Läufe hoch (max. 10 MB je Datei). Die Verarbeitung läuft im Hintergrund.
      </p>
      <label>
        FIT-Dateien auswählen
        <input ref={input} type="file" accept=".fit" multiple disabled={busy} onChange={onChange} />
      </label>
      {busy && <p aria-live="polite">Lade hoch …</p>}
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  );
}
