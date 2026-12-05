import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "./api";
import App from "./App";
import type { BestEfforts, Job } from "./types";

const job = (status: Job["status"]): Job => ({
  id: "j1", kind: "fit_import", status, error_code: null, message: null,
  activities_found: 1, activities_imported: 1, activities_skipped: 0,
  created_at: "2026-01-01T00:00:00Z", finished_at: null,
});
const efforts: BestEfforts = {
  period: { key: "last_365_days", label: "Test period", start: "", end: "" },
  time_definition: "", results: [],
};

beforeEach(() => {
  vi.spyOn(api, "session").mockResolvedValue({
    user: { id: "u", email: "me@example.com" }, csrf_token: "t",
  });
  vi.spyOn(api, "garminStatus").mockResolvedValue({
    status: "disconnected", connected_at: null, last_synced_at: null, error_code: null, message: null,
  });
  vi.spyOn(api, "bestEfforts").mockResolvedValue(efforts);
});
afterEach(() => vi.restoreAllMocks());

describe("Dashboard refresh", () => {
  it("reloads results when a job is already finished at the first poll after an import", async () => {
    vi.spyOn(api, "jobs").mockResolvedValueOnce([]).mockResolvedValue([job("succeeded")]);
    vi.spyOn(api, "importFit").mockResolvedValue(job("queued"));
    render(<App />);
    await screen.findByText("Test period");
    expect(api.bestEfforts).toHaveBeenCalledTimes(1);
    await userEvent.setup().upload(
      screen.getByLabelText("Choose FIT files"), new File(["x"], "a.fit"),
    );
    await waitFor(() => expect(api.bestEfforts).toHaveBeenCalledTimes(2));
    expect(api.garminStatus).toHaveBeenCalledTimes(2);
  });

  it("reloads results once when a watched job turns terminal while polling", async () => {
    vi.spyOn(api, "jobs").mockResolvedValueOnce([job("running")]).mockResolvedValue([job("succeeded")]);
    render(<App />);
    await screen.findByText("Test period");
    await waitFor(() => expect(api.bestEfforts).toHaveBeenCalledTimes(2), { timeout: 5000 });
    await new Promise((r) => setTimeout(r, 100));
    expect(api.bestEfforts).toHaveBeenCalledTimes(2);
  });
});
