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
    if (!window.confirm("Permanently delete all imported activities and best times?")) return;
    setError(null);
    try {
      await api.deleteData();
      setInfo("Imported data has been deleted.");
      onDataDeleted();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unexpected error.");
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
      setError(err instanceof ApiError ? err.message : "Unexpected error.");
    } finally {
      setPassword("");
    }
  }

  return (
    <section className="card" aria-labelledby="account-title">
      <h2 id="account-title">Account &amp; data</h2>
      <p className="hint">Signed in as {email}</p>
      <div className="row">
        <button type="button" className="secondary" onClick={deleteData}>Delete imported data</button>
        <button type="button" className="danger" onClick={() => setConfirming(true)}>Delete account</button>
      </div>
      {confirming && (
        <form onSubmit={deleteAccount}>
          <label>
            Password to confirm
            <input type="password" required autoComplete="current-password" value={password}
              onChange={(e) => setPassword(e.target.value)} />
          </label>
          <div className="row">
            <button type="submit" className="danger">Permanently delete account</button>
            <button type="button" className="secondary" onClick={() => setConfirming(false)}>Cancel</button>
          </div>
        </form>
      )}
      {info && <p aria-live="polite">{info}</p>}
      {error && <p role="alert" className="error">{error}</p>}
    </section>
  );
}
