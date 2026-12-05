export interface User {
  id: string;
  email: string;
}
export interface SessionInfo {
  user: User;
  csrf_token: string;
}
export type ConnectionStatus = "disconnected" | "connected" | "mfa_pending" | "error";
export interface Connection {
  status: ConnectionStatus;
  connected_at: string | null;
  last_synced_at: string | null;
  error_code: string | null;
  message: string | null;
}
export interface Job {
  id: string;
  kind: "garmin_sync" | "fit_import";
  status: "queued" | "running" | "succeeded" | "failed";
  error_code: string | null;
  message: string | null;
  activities_found: number;
  activities_imported: number;
  activities_skipped: number;
  created_at: string;
  finished_at: string | null;
}
export interface ActivityRef {
  id: string;
  source: "garmin" | "fit_import";
  activity_type: string;
  start_time: string;
  duration_s: number;
  distance_m: number;
}
export interface Effort {
  distance_m: number;
  label: string;
  duration_s: number;
  pace_s_per_km: number;
  start_offset_m: number;
  activity: ActivityRef;
}
export interface EffortSlot {
  distance_m: number;
  label: string;
  effort: Effort | null;
}
export type PeriodKey = "last_365_days" | "last_calendar_year";
export interface BestEfforts {
  period: { key: PeriodKey; label: string; start: string; end: string };
  time_definition: string;
  results: EffortSlot[];
}
