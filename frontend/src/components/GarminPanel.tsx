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
      setError(err instanceof ApiError ? err.message : "Unexpected error.");
    } finally {
      // The password is always cleared from the form state after the attempt.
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
    if (window.confirm("Disconnect Garmin? Stored tokens will be deleted.")) {
      void run(() => api.garminDisconnect());
    }
  };

  const status = connection?.status ?? "disconnected";
  return (
    <section className="card" aria-labelledby="garmin-title">
      <h2 id="garmin-title">Garmin Connect</h2>
      <p className="notice" role="note">
        The Garmin Connect integration is <strong>unofficial</strong> and may stop working,
        change, or be rejected by Garmin. FIT import works as an alternative.
      </p>
      <p aria-live="polite" className="status">
        Status:{" "}
        <strong>
          {status === "connected" && "connected"}
          {status === "disconnected" && "not connected"}
          {status === "mfa_pending" && "verification code required"}
          {status === "error" && "connection error"}
        </strong>
        {connection?.last_synced_at && <> · last synced {formatDateTime(connection.last_synced_at)}</>}
      </p>
      {status === "error" && connection?.message && <p role="alert" className="error">{connection.message}</p>}
      {error && <p role="alert" className="error">{error}</p>}

      {(status === "disconnected" || status === "error") && (
        <form onSubmit={connect}>
          <label>
            Garmin email
            <input type="email" required autoComplete="off" value={email} onChange={(e) => setEmail(e.target.value)} />
          </label>
          <label>
            Garmin password
            <input type="password" required autoComplete="off" value={password}
              aria-describedby="garmin-pw-hint" onChange={(e) => setPassword(e.target.value)} />
          </label>
          <p id="garmin-pw-hint" className="hint">
            The password is only transmitted to sign in to Garmin and is not stored.
          </p>
          <button type="submit" disabled={busy}>{busy ? "Connecting …" : "Connect to Garmin"}</button>
        </form>
      )}

      {status === "mfa_pending" && (
        <form onSubmit={sendCode}>
          <label>
            Verification code (MFA)
            <input inputMode="numeric" autoComplete="one-time-code" required minLength={4} maxLength={12}
              pattern="[A-Za-z0-9]+" value={code} onChange={(e) => setCode(e.target.value.trim())} />
          </label>
          <div className="row">
            <button type="submit" disabled={busy}>Confirm code</button>
            <button type="button" className="secondary" disabled={busy} onClick={disconnect}>Cancel</button>
          </div>
        </form>
      )}

      {status === "connected" && (
        <div className="row">
          <button type="button" onClick={sync} disabled={busy || syncing}>
            {syncing ? "Syncing …" : "Sync activities"}
          </button>
          <button type="button" className="secondary" onClick={disconnect} disabled={busy}>
            Disconnect
          </button>
        </div>
      )}
    </section>
  );
}
