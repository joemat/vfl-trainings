import { FormEvent, useState } from "react";
import { api, ApiError, setCsrfToken } from "../api";

interface Props {
  email: string;
  onLoggedOut: () => void;
  onDataDeleted: () => void;
}

export default function AccountPanel({ email, onLoggedOut, onDataDeleted }: Props) {
  const [confirming, setConfirming] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  async function deleteData() {
    if (!window.confirm("Alle importierten Aktivitäten und Bestzeiten unwiderruflich löschen?")) return;
    setError(null);
    try {
      await api.deleteData();
      setInfo("Importierte Daten wurden gelöscht.");
      onDataDeleted();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unerwarteter Fehler.");
    }
  }

  async function deleteAccount(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.deleteAccount(password);
      setCsrfToken(null);
      onLoggedOut();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unerwarteter Fehler.");
    } finally {
      setPassword("");
    }
  }

  return (
    <section className="card" aria-labelledby="account-title">
      <h2 id="account-title">Konto &amp; Daten</h2>
      <p className="hint">Angemeldet als {email}</p>
      <div className="row">
        <button type="button" className="secondary" onClick={deleteData}>Importierte Daten löschen</button>
        <button type="button" className="danger" onClick={() => setConfirming(true)}>Konto löschen</button>
      </div>
      {confirming && (
        <form onSubmit={deleteAccount}>
          <label>
            Passwort zur Bestätigung
            <input type="password" required autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </label>
          <div className="row">
            <button type="submit" className="danger">Konto endgültig löschen</button>
            <button type="button" className="secondary" onClick={() => setConfirming(false)}>Abbrechen</button>
          </div>
        </form>
      )}
      {info && <p aria-live="polite">{info}</p>}
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  );
}
