import { FormEvent, useState } from "react";
import { api, ApiError } from "../api";
import { formatDateTime } from "../format";
import type { Connection } from "../types";

interface Props {
  connection: Connection | null;
  onChange: () => void;
  onSyncStarted: () => void;
  syncing: boolean;
}

export default function GarminPanel({ connection, onChange, onSyncStarted, syncing }: Props) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unerwarteter Fehler.");
    } finally {
      // Das Passwort wird nach dem Versuch in jedem Fall aus dem Formularzustand entfernt.
      setPassword("");
      setCode("");
      setBusy(false);
      onChange();
    }
  }

  const connect = (e: FormEvent) => { e.preventDefault(); void run(() => api.garminConnect(email, password)); };
  const sendCode = (e: FormEvent) => { e.preventDefault(); void run(() => api.garminMfa(code)); };
  const sync = () => void run(async () => { await api.garminSync(); onSyncStarted(); });
  const disconnect = () => {
    if (window.confirm("Garmin-Verbindung trennen? Gespeicherte Tokens werden gelöscht.")) {
      void run(() => api.garminDisconnect());
    }
  };

  const status = connection?.status ?? "disconnected";
  return (
    <section className="card" aria-labelledby="garmin-title">
      <h2 id="garmin-title">Garmin Connect</h2>
      <p className="notice" role="note">
        Die Anbindung an Garmin Connect ist <strong>inoffiziell</strong> und kann ausfallen,
        sich ändern oder von Garmin abgelehnt werden. Alternativ funktioniert der FIT-Import.
      </p>
      <p aria-live="polite" className="status">
        Status:{" "}
        <strong>
          {status === "connected" && "verbunden"}
          {status === "disconnected" && "nicht verbunden"}
          {status === "mfa_pending" && "Bestätigungscode erforderlich"}
          {status === "error" && "Verbindung gestört"}
        </strong>
        {connection?.last_synced_at && <> · zuletzt synchronisiert {formatDateTime(connection.last_synced_at)}</>}
      </p>
      {status === "error" && connection?.message && <p role="alert" className="error">{connection.message}</p>}
      {error && <p role="alert" className="error">{error}</p>}

      {(status === "disconnected" || status === "error") && (
        <form onSubmit={connect}>
          <label>
            Garmin-E-Mail
            <input type="email" required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            Garmin-Passwort
            <input type="password" required autoComplete="off" value={password}
              aria-describedby="garmin-pw-hint" onChange={(e) => setPassword(e.target.value)} />
          </label>
          <p id="garmin-pw-hint" className="hint">
            Das Passwort wird nur für die Anmeldung an Garmin übertragen und nicht gespeichert.
          </p>
          <button type="submit" disabled={busy}>{busy ? "Verbinde …" : "Mit Garmin verbinden"}</button>
        </form>
      )}

      {status === "mfa_pending" && (
        <form onSubmit={sendCode}>
          <label>
            Bestätigungscode (MFA)
            <input inputMode="numeric" autoComplete="one-time-code" required minLength={4} maxLength={12}
              pattern="[A-Za-z0-9]+" value={code} onChange={(e) => setCode(e.target.value.trim())} />
          </label>
          <div className="row">
            <button type="submit" disabled={busy}>Code bestätigen</button>
            <button type="button" className="secondary" disabled={busy} onClick={disconnect}>Abbrechen</button>
          </div>
        </form>
      )}

      {status === "connected" && (
        <div className="row">
          <button type="button" onClick={sync} disabled={busy || syncing}>
            {syncing ? "Synchronisiert …" : "Aktivitäten synchronisieren"}
          </button>
          <button type="button" className="secondary" onClick={disconnect} disabled={busy}>
            Verbindung trennen
          </button>
        </div>
      )}
    </section>
  );
}
