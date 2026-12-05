import { formatDateTime } from "../format";
import type { Job } from "../types";

const STATUS: Record<Job["status"], string> = {
  queued: "Wartet …",
  running: "Läuft …",
  succeeded: "Fertig",
  failed: "Fehlgeschlagen",
};

export default function JobsPanel({ jobs }: { jobs: Job[] | null }) {
  return (
    <section className="card" aria-labelledby="jobs-title">
      <h2 id="jobs-title">Synchronisierung &amp; Import</h2>
      <div aria-live="polite">
        {jobs === null && <p>Lade …</p>}
        {jobs !== null && jobs.length === 0 && <p className="hint">Noch keine Vorgänge.</p>}
        {jobs !== null && jobs.length > 0 && (
          <ul className="jobs">
            {jobs.slice(0, 8).map((j) => (
              <li key={j.id} className={`job ${j.status}`}>
                <span className="job-title">{j.kind === "garmin_sync" ? "Garmin-Sync" : "FIT-Import"}</span>
                <span className="badge">{STATUS[j.status]}</span>
                <span className="hint">{formatDateTime(j.created_at)}</span>
                {j.status === "succeeded" && (
                  <span>
                    {j.activities_imported} neu, {j.activities_skipped} übersprungen
                  </span>
                )}
                {j.message && (
                  <span role={j.status === "failed" ? "alert" : undefined} className={j.status === "failed" ? "error" : "hint"}>
                    {j.message}
                  </span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}
