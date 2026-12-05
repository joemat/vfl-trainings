import type {
  BestEfforts,
  Connection,
  Job,
  PeriodKey,
  SessionInfo,
} from "./types";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
  }
}

// Das CSRF-Token liegt nur im Arbeitsspeicher (nicht in localStorage/Cookies lesbar für Skripte).
let csrfToken: string | null = null;
export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

const BASE = "/api/v1";

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (csrfToken && method !== "GET") headers["X-CSRF-Token"] = csrfToken;

  let res: Response;
  try {
    res = await fetch(BASE + path, { method, headers, body: payload, credentials: "same-origin" });
  } catch {
    throw new ApiError("Der Server ist nicht erreichbar. Bitte Verbindung prüfen.", 0, "network");
  }
  if (res.status === 204) return undefined as T;
  let data: { detail?: unknown; code?: string } | null = null;
  try {
    data = await res.json();
  } catch {
    data = null;
  }
  if (!res.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : "Unerwarteter Fehler.";
    throw new ApiError(detail, res.status, data?.code);
  }
  return data as T;
}

export const api = {
  session: () => request<SessionInfo>("GET", "/auth/session"),
  register: (email: string, password: string) =>
    request<SessionInfo>("POST", "/auth/register", { email, password }),
  login: (email: string, password: string) =>
    request<SessionInfo>("POST", "/auth/login", { email, password }),
  logout: () => request<void>("POST", "/auth/logout"),
  garminStatus: () => request<Connection>("GET", "/garmin/status"),
  garminConnect: (email: string, password: string) =>
    request<Connection>("POST", "/garmin/connect", { email, password }),
  garminMfa: (code: string) => request<Connection>("POST", "/garmin/mfa", { code }),
  garminSync: () => request<Job>("POST", "/garmin/sync"),
  garminDisconnect: () => request<void>("DELETE", "/garmin"),
  importFit: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Job>("POST", "/imports/fit", form);
  },
  jobs: () => request<Job[]>("GET", "/jobs"),
  bestEfforts: (period: PeriodKey) => request<BestEfforts>("GET", `/best-efforts?period=${period}`),
  deleteData: () => request<void>("DELETE", "/account/data"),
  deleteAccount: (password: string) => request<void>("DELETE", "/account", { password }),
};
