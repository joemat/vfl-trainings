import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api, ApiError } from "../api";
import AuthForm from "./AuthForm";

afterEach(() => vi.restoreAllMocks());

describe("AuthForm", () => {
  it("logs in and passes the session on without persisting anything", async () => {
    const session = { user: { id: "1", email: "a@b.c" }, csrf_token: "t" };
    vi.spyOn(api, "login").mockResolvedValue(session);
    const onAuth = vi.fn();
    render(<AuthForm onAuthenticated={onAuth} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("E-Mail"), "a@b.c");
    await user.type(screen.getByLabelText("Passwort"), "pw");
    await user.click(screen.getByRole("button", { name: "Anmelden" }));
    await waitFor(() => expect(onAuth).toHaveBeenCalledWith(session));
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it("shows the error message and can switch to registration", async () => {
    vi.spyOn(api, "login").mockRejectedValue(new ApiError("E-Mail oder Passwort ist falsch.", 401));
    render(<AuthForm onAuthenticated={() => {}} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("E-Mail"), "a@b.c");
    await user.type(screen.getByLabelText("Passwort"), "pw");
    await user.click(screen.getByRole("button", { name: "Anmelden" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("falsch");
    await user.click(screen.getByRole("button", { name: /Registrieren/ }));
    expect(screen.getByRole("heading", { name: "Registrieren" })).toBeInTheDocument();
    expect(screen.getByText(/Mindestens 12 Zeichen/)).toBeInTheDocument();
  });
});
