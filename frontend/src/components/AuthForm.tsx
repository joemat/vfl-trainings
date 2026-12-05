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
      setError(err instanceof ApiError ? err.message : "Unexpected error.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card auth" aria-labelledby="auth-title">
      <h2 id="auth-title">{mode === "login" ? "Log in" : "Register"}</h2>
      <form onSubmit={submit}>
        <label>
          Email
          <input type="email" autoComplete="email" required value={email}
            onChange={(e) => setEmail(e.target.value)} />
        </label>
        <label>
          Password
          <input type="password" required minLength={mode === "register" ? 12 : 1}
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            aria-describedby={mode === "register" ? "pw-hint" : undefined}
            value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {mode === "register" && <p id="pw-hint" className="hint">At least 12 characters.</p>}
        {error && <p role="alert" className="error">{error}</p>}
        <button type="submit" disabled={busy}>
          {busy ? "Please wait …" : mode === "login" ? "Log in" : "Create account"}
        </button>
      </form>
      <button type="button" className="link"
        onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(null); }}>
        {mode === "login" ? "No account yet? Register" : "Already registered? Log in"}
      </button>
    </section>
  );
}
