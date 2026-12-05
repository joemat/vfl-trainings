import { api, setCsrfToken } from "./api";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue(new Response(body === null ? null : JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => { vi.unstubAllGlobals(); setCsrfToken(null); localStorage.clear(); });

describe("api client", () => {
  it("sends the CSRF header on unsafe requests and never touches localStorage", async () => {
    const setItem = vi.spyOn(Storage.prototype, "setItem");
    setCsrfToken("csrf-123");
    const fetchMock = mockFetch(202, { id: "j1" });
    await api.garminSync();
    const [, init] = fetchMock.mock.calls[0];
    expect(init.headers["X-CSRF-Token"]).toBe("csrf-123");
    expect(init.credentials).toBe("same-origin");
    expect(setItem).not.toHaveBeenCalled();
  });

  it("does not send a CSRF header on GET", async () => {
    setCsrfToken("csrf-123");
    const fetchMock = mockFetch(200, []);
    await api.jobs();
    expect(fetchMock.mock.calls[0][1].headers["X-CSRF-Token"]).toBeUndefined();
  });

  it("translates API errors and network failures", async () => {
    mockFetch(400, { detail: "Anmeldung bei Garmin fehlgeschlagen.", code: "auth_failed" });
    await expect(api.garminConnect("a@b.c", "x")).rejects.toMatchObject({
      message: "Anmeldung bei Garmin fehlgeschlagen.", status: 400, code: "auth_failed",
    });
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("fail")));
    await expect(api.jobs()).rejects.toMatchObject({ code: "network" });
  });
});
