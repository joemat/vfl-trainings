import { render, screen, within } from "@testing-library/react";
import type { BestEfforts } from "../types";
import ResultCards from "./ResultCards";

const base = {
  period: { key: "last_365_days" as const, label: "Letzte 365 Tage", start: "", end: "" },
  time_definition: "Zeit = verstrichene Zeit",
};
const effort = {
  distance_m: 5000, label: "5 km", duration_s: 1250, pace_s_per_km: 250, start_offset_m: 1200,
  activity: { id: "a1", source: "fit_import" as const, activity_type: "running",
    start_time: "2026-03-01T08:00:00Z", duration_s: 1800, distance_m: 6000 },
};
const data: BestEfforts = {
  ...base,
  results: [
    { distance_m: 1000, label: "1 km", effort: null },
    { distance_m: 5000, label: "5 km", effort },
    { distance_m: 10000, label: "10 km", effort: null },
    { distance_m: 20000, label: "20 km", effort: null },
  ],
};

describe("ResultCards", () => {
  it("shows four cards with time, pace, date and details", () => {
    render(<ResultCards data={data} loading={false} error={null} />);
    expect(screen.getAllByRole("article")).toHaveLength(4);
    const card = within(screen.getByRole("article", { name: "5 km" }));
    expect(card.getByText("20:50")).toBeInTheDocument();
    expect(card.getByText("4:10 min/km")).toBeInTheDocument();
    expect(card.getByText(/01\.03\.2026|1\. März 2026|01\.03\.26/)).toBeInTheDocument();
    expect(card.getByText("Aktivitätsdetails")).toBeInTheDocument();
    expect(screen.getAllByText(/Keine Bestzeit im Zeitraum/)).toHaveLength(3);
    expect(screen.getByText(/verstrichene Zeit/)).toBeInTheDocument();
  });

  it("shows empty, loading and error states", () => {
    const empty = { ...data, results: data.results.map((r) => ({ ...r, effort: null })) };
    const { rerender } = render(<ResultCards data={empty} loading={false} error={null} />);
    expect(screen.getByText(/Keine Bestzeiten im gewählten Zeitraum/)).toBeInTheDocument();
    rerender(<ResultCards data={null} loading={true} error={null} />);
    expect(screen.getByText(/werden geladen/)).toBeInTheDocument();
    rerender(<ResultCards data={null} loading={false} error="Server nicht erreichbar" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Server nicht erreichbar");
  });
});
