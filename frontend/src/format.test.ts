import { formatDuration, formatKm, formatPace } from "./format";

describe("format", () => {
  it("formats durations with rounding to whole seconds", () => {
    expect(formatDuration(250)).toBe("4:10");
    expect(formatDuration(1249.6)).toBe("20:50");
    expect(formatDuration(3725)).toBe("1:02:05");
    expect(formatDuration(59.5)).toBe("1:00");
  });
  it("formats pace per km", () => {
    expect(formatPace(250)).toBe("4:10 min/km");
    expect(formatPace(299.7)).toBe("5:00 min/km");
  });
  it("formats distance", () => {
    expect(formatKm(5000)).toBe("5 km");
    expect(formatKm(10450)).toBe("10,45 km");
  });
});
