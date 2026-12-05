import { FormEvent, useState } from "react";
import { api, ApiError, setCsrfToken } from "../api";
import type { SessionInfo } from "../types";

export default function AuthForm({ onAuthenticated }: { onAuthenticated: (s: SessionInfo) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const session =
        mode === "login" ? await api.login(email, password) : await api.register(email, password);
      setCsrfToken(session.csrf_token);
      setPassword("");
      onAuthenticated(session);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Unerwarteter Fehler.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card auth" aria-labelledby="auth-title">
      <h2 id="auth-title">{mode === "login" ? "Anmelden" : "Registrieren"}</h2>
      <form onSubmit={submit}>
        <label>
          E-Mail
          <input type="email" autoComplete="email" required value={email}
            onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Passwort
          <input type="password" required minLength={mode === "register" ? 12 : 1}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            aria-describedby={mode === "register" ? "pw-hint" : undefined}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {mode === "register" && <p id="pw-hint" className="hint">Mindestens 12 Zeichen.</p>}
        {error && <p role="alert" className="error">{error}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "Bitte warten …" : mode === "login" ? "Anmelden" : "Konto erstellen"}
        </button>
      </form>
      <button type="button" className="link"
        onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(null); }}>
        {mode === "login" ? "Noch kein Konto? Registrieren" : "Schon registriert? Anmelden"}
      </button>
    </section>
  );
}
