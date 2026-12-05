import { formatDate, formatDuration, formatKm, formatPace, SOURCE_LABEL } from "../format";
import type { BestEfforts, EffortSlot } from "../types";

function Card({ slot }: { slot: EffortSlot }) {
  const e = slot.effort;
  return (
    <article className="card result" aria-labelledby={`r-${slot.distance_m}`}>
      <h3 id={`r-${slot.distance_m}`}>{slot.label}</h3>
      {e === null ? (
        <p className="hint">No best time in this period: no activity with sufficient distance and track data.</p>
      ) : (
        <>
          <p className="time" aria-label={`Time ${formatDuration(e.duration_s)}`}>{formatDuration(e.duration_s)}</p>
          <dl>
            <dt>Pace</dt>
            <dd>{formatPace(e.pace_s_per_km)}</dd>
            <dt>Date</dt>
            <dd><time dateTime={e.activity.start_time}>{formatDate(e.activity.start_time)}</time></dd>
          </dl>
          <details>
            <summary>Activity details</summary>
            <dl>
              <dt>Activity</dt>
              <dd>{formatKm(e.activity.distance_m)} in {formatDuration(e.activity.duration_s)}</dd>
              <dt>Section start</dt>
              <dd>at km {(e.start_offset_m / 1000).toLocaleString("en-GB", { maximumFractionDigits: 2 })}</dd>
              <dt>Source</dt>
              <dd>{SOURCE_LABEL[e.activity.source] ?? e.activity.source}</dd>
            </dl>
          </details>
        </>
      )}
    </article>
  );
}

interface Props {
  data: BestEfforts | null;
  loading: boolean;
  error: string | null;
}

export default function ResultCards({ data, loading, error }: Props) {
  if (error) return <p role="alert" className="error">{error}</p>;
  if (loading && !data) return <p aria-busy="true">Best times are loading …</p>;
  if (!data) return null;
  return (
    <div aria-busy={loading}>
      {data.results.every((r) => r.effort === null) && (
        <p className="empty">
          No best times in the selected period. Connect Garmin and sync, or import
          FIT files.
        </p>
      )}
      <div className="results">
        {data.results.map((slot) => <Card key={slot.distance_m} slot={slot} />)}
      </div>
      <p className="hint">{data.time_definition}</p>
    </div>
  );
}
