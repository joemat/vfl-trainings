import { formatDateTime } from "../format";
import type { Job } from "../types";

const STATUS: Record<Job["status"], string> = {
  queued: "Waiting …",
  running: "Running …",
  succeeded: "Done",
  failed: "Failed",
};

export default function JobsPanel({ jobs }: { jobs: Job[] | null }) {
  return (
    <section className="card" aria-labelledby="jobs-title">
      <h2 id="jobs-title">Sync &amp; import</h2>
      <div aria-live="polite">
        {jobs === null && <p>Loading …</p>}
        {jobs !== null && jobs.length === 0 && <p className="hint">No jobs yet.</p>}
        {jobs !== null && jobs.length > 0 && (
          <ul className="jobs">
            {jobs.slice(0, 8).map((j) => (
              <li key={j.id} className={`job ${j.status}`}>
                <span className="job-title">{j.kind === "garmin_sync" ? "Garmin sync" : "FIT import"}</span>
                <span className="badge">{STATUS[j.status]}</span>
                <span className="hint">{formatDateTime(j.created_at)}</span>
                {j.status === "succeeded" && (
                  <span>
                    {j.activities_imported} new, {j.activities_skipped} skipped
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
