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
    await user.type(screen.getByLabelText("Email"), "a@b.c");
    await user.type(screen.getByLabelText("Password"), "pw");
    await user.click(screen.getByRole("button", { name: "Log in" }));
    await waitFor(() => expect(onAuth).toHaveBeenCalledWith(session));
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it("shows the error message and can switch to registration", async () => {
    vi.spyOn(api, "login").mockRejectedValue(new ApiError("Incorrect email or password.", 401));
    render(<AuthForm onAuthenticated={() => {}} />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Email"), "a@b.c");
    await user.type(screen.getByLabelText("Password"), "pw");
    await user.click(screen.getByRole("button", { name: "Log in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Incorrect");
    await user.click(screen.getByRole("button", { name: /Register/ }));
    expect(screen.getByRole("heading", { name: "Register" })).toBeInTheDocument();
    expect(screen.getByText(/At least 12 characters/)).toBeInTheDocument();
  });
});
