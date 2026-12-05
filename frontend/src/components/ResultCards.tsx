import { formatDate, formatDuration, formatKm, formatPace, SOURCE_LABEL } from "../format";
import type { BestEfforts, EffortSlot } from "../types";

function Card({ slot }: { slot: EffortSlot }) {
  const e = slot.effort;
  return (
    <article className="card result" aria-labelledby={`r-${slot.distance_m}`}>
      <h3 id={`r-${slot.distance_m}`}>{slot.label}</h3>
      {e === null ? (
        <p className="hint">Keine Bestzeit im Zeitraum: keine Aktivität mit ausreichender Strecke und Trackdaten.</p>
      ) : (
        <>
          <p className="time" aria-label={`Zeit ${formatDuration(e.duration_s)}`}>{formatDuration(e.duration_s)}</p>
          <dl>
            <dt>Pace</dt>
            <dd>{formatPace(e.pace_s_per_km)}</dd>
            <dt>Datum</dt>
            <dd><time dateTime={e.activity.start_time}>{formatDate(e.activity.start_time)}</time></dd>
          </dl>
          <details>
            <summary>Aktivitätsdetails</summary>
            <dl>
              <dt>Aktivität</dt>
              <dd>{formatKm(e.activity.distance_m)} in {formatDuration(e.activity.duration_s)}</dd>
              <dt>Abschnittsstart</dt>
              <dd>bei km {(e.start_offset_m / 1000).toLocaleString("de-DE", { maximumFractionDigits: 2 })}</dd>
              <dt>Quelle</dt>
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
  if (loading && !data) return <p aria-busy="true">Bestzeiten werden geladen …</p>;
  if (!data) return null;
  return (
    <div aria-busy={loading}>
      {data.results.every((r) => r.effort === null) && (
        <p className="empty">
          Keine Bestzeiten im gewählten Zeitraum. Verbinde Garmin und synchronisiere oder importiere
          FIT-Dateien.
        </p>
      )}
      <div className="results">
        {data.results.map((slot) => <Card key={slot.distance_m} slot={slot} />)}
      </div>
      <p className="hint">{data.time_definition}</p>
    </div>
  );
}
