import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "../api";
import type { Connection } from "../types";
import GarminPanel from "./GarminPanel";

const conn = (status: Connection["status"], extra: Partial<Connection> = {}): Connection => ({
  status, connected_at: null, last_synced_at: null, error_code: null, message: null, ...extra,
});

afterEach(() => vi.restoreAllMocks());

describe("GarminPanel", () => {
  it("shows the unofficial-integration notice and clears the password after a failed attempt", async () => {
    vi.spyOn(api, "garminConnect").mockRejectedValue(
      Object.assign(new Error("Garmin login failed."), { status: 400 }),
    );
    render(<GarminPanel connection={conn("disconnected")} onChange={() => {}} onSyncStarted={() => {}} syncing={false} />);
    expect(screen.getByText(/unofficial/)).toBeInTheDocument();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Garmin email"), "me@example.com");
    await user.type(screen.getByLabelText("Garmin password"), "secret");
    await user.click(screen.getByRole("button", { name: "Connect to Garmin" }));
    await waitFor(() => expect(screen.getByLabelText("Garmin password")).toHaveValue(""));
    expect(api.garminConnect).toHaveBeenCalledWith("me@example.com", "secret");
    expect(localStorage.length).toBe(0);
  });

  it("offers the MFA step when required", async () => {
    const mfa = vi.spyOn(api, "garminMfa").mockResolvedValue(conn("connected"));
    render(<GarminPanel connection={conn("mfa_pending")} onChange={() => {}} onSyncStarted={() => {}} syncing={false} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Verification code/), "123456");
    await user.click(screen.getByRole("button", { name: "Confirm code" }));
    expect(mfa).toHaveBeenCalledWith("123456");
  });

  it("starts a sync when connected and disables the button while syncing", async () => {
    const sync = vi.spyOn(api, "garminSync").mockResolvedValue({} as never);
    const onSyncStarted = vi.fn();
    const { rerender } = render(
      <GarminPanel connection={conn("connected")} onChange={() => {}} onSyncStarted={onSyncStarted} syncing={false} />,
    );
    await userEvent.setup().click(screen.getByRole("button", { name: "Sync activities" }));
    expect(sync).toHaveBeenCalled();
    await waitFor(() => expect(onSyncStarted).toHaveBeenCalled());
    rerender(<GarminPanel connection={conn("connected")} onChange={() => {}} onSyncStarted={onSyncStarted} syncing={true} />);
    expect(screen.getByRole("button", { name: "Syncing …" })).toBeDisabled();
  });

  it("shows a clear error state with the FIT alternative hint", () => {
    render(<GarminPanel connection={conn("error", { message: "Garmin is currently unreachable." })}
      onChange={() => {}} onSyncStarted={() => {}} syncing={false} />);
    expect(screen.getByRole("alert")).toHaveTextContent("unreachable");
    expect(screen.getByText(/FIT import/)).toBeInTheDocument();
  });
});
