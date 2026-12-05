import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError, setCsrfToken } from "./api";
import AccountPanel from "./components/AccountPanel";
import AuthForm from "./components/AuthForm";
import GarminPanel from "./components/GarminPanel";
import ImportPanel from "./components/ImportPanel";
import JobsPanel from "./components/JobsPanel";
import ResultCards from "./components/ResultCards";
import type { BestEfforts, Connection, Job, PeriodKey, SessionInfo } from "./types";

const POLL_MS = 2000;

export default function App() {
  const [session, setSession] = useState<SessionInfo | null>(null);
  const [booting, setBooting] = useState(true);

  useEffect(() => {
    api
      .session()
      .then((s) => { setCsrfToken(s.csrf_token); setSession(s); })
      .catch(() => setSession(null))
      .finally(() => setBooting(false));
  }, []);

  async function logout() {
    try { await api.logout(); } catch { /* Session is already invalid anyway */ }
    setCsrfToken(null);
    setSession(null);
  }

  return (
    <>
      <a href="#main" className="skip">Skip to content</a>
      <header className="top">
        <h1>Running Best Times</h1>
        {session && <button type="button" className="secondary" onClick={logout}>Log out</button>}
      </header>
      <main id="main">
        {booting ? (
          <p aria-busy="true">Loading …</p>
        ) : session ? (
          <Dashboard session={session} onLoggedOut={() => { setCsrfToken(null); setSession(null); }} />
        ) : (
          <AuthForm onAuthenticated={setSession} />
        )}
      </main>
      <footer>
        Unofficial Garmin integration, provided without warranty. This project is not affiliated with Garmin.
      </footer>
    </>
  );
}

function Dashboard({ session, onLoggedOut }: { session: SessionInfo; onLoggedOut: () => void }) {
  const [period, setPeriod] = useState<PeriodKey>("last_365_days");
  const [efforts, setEfforts] = useState<BestEfforts | null>(null);
  const [effortsError, setEffortsError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [connection, setConnection] = useState<Connection | null>(null);
  const watched = useRef(new Set<string>());

  const handleAuth = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) onLoggedOut();
  }, [onLoggedOut]);

  const loadEfforts = useCallback(async (p: PeriodKey) => {
    setLoading(true);
    try {
      setEfforts(await api.bestEfforts(p));
      setEffortsError(null);
    } catch (err) {
      handleAuth(err);
      setEffortsError(err instanceof ApiError ? err.message : "Best times could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [handleAuth]);

  const loadJobs = useCallback(async () => {
    try { setJobs(await api.jobs()); } catch (err) { handleAuth(err); }
  }, [handleAuth]);

  const loadConnection = useCallback(async () => {
    try { setConnection(await api.garminStatus()); } catch (err) { handleAuth(err); }
  }, [handleAuth]);

  useEffect(() => { void loadEfforts(period); }, [period, loadEfforts]);
  useEffect(() => { void loadJobs(); void loadConnection(); }, [loadJobs, loadConnection]);

  const refreshResults = useCallback(() => {
    void loadEfforts(period);
    void loadConnection();
  }, [loadEfforts, loadConnection, period]);

  // A job that finished is detected from observed state changes: ids of non-terminal jobs are
  // remembered and results are reloaded once any of them turns terminal.
  useEffect(() => {
    if (!jobs) return;
    let finished = false;
    for (const j of jobs) {
      if (j.status === "queued" || j.status === "running") watched.current.add(j.id);
      else if (watched.current.delete(j.id)) finished = true;
    }
    if (finished) refreshResults();
  }, [jobs, refreshResults]);

  const active = jobs?.some((j) => j.status === "queued" || j.status === "running") ?? false;
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => void loadJobs(), POLL_MS);
    return () => window.clearInterval(id);
  }, [active, loadJobs]);

  // A job may already be finished when the first poll happens, so refresh right away as well.
  const onJobStarted = useCallback(() => {
    void loadJobs();
    refreshResults();
  }, [loadJobs, refreshResults]);

  const syncing = jobs?.some((j) => j.kind === "garmin_sync" && (j.status === "queued" || j.status === "running")) ?? false;

  return (
    <>
      <section aria-labelledby="results-title" className="results-section">
        <div className="results-head">
          <h2 id="results-title">Best times</h2>
          <label className="inline">
            Period
            <select value={period} onChange={(e) => setPeriod(e.target.value as PeriodKey)}>
              <option value="last_365_days">Last 365 days</option>
              <option value="last_calendar_year">Last calendar year</option>
            </select>
          </label>
        </div>
        {efforts && <p className="period" aria-live="polite">Period: <strong>{efforts.period.label}</strong></p>}
        <ResultCards data={efforts} loading={loading} error={effortsError} />
      </section>
      <div className="grid">
        <GarminPanel connection={connection} syncing={syncing}
          onChange={() => { void loadConnection(); void loadJobs(); }}
          onSyncStarted={onJobStarted} />
        <ImportPanel onStarted={onJobStarted} />
        <JobsPanel jobs={jobs} />
        <AccountPanel email={session.user.email} onLoggedOut={onLoggedOut}
          onDataDeleted={() => { void loadEfforts(period); void loadJobs(); }} />
      </div>
    </>
  );
}
