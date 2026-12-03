import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import PlanCheckPanel from "./PlanCheckPanel";
import {
  addDays, clock12, describeFailure, describeWhen, groupChecks, singaporeToday, validatePlan,
  type Check, type PlanReport,
} from "./helpers";

// 8:00 pm in Singapore on 2 December 2026.
const NOW = new Date("2026-12-02T12:00:00Z");

const check = (id: string, status: Check["status"], summary = `${id} summary`): Check => ({
  id, title: id === "weather" ? "Weather forecast" : `${id} title`, status, scope: id === "weather" ? "forecast" : "current",
  summary, details: [], source: id === "weather" ? "NEA 24-hour forecast" : null, as_of: null,
});

const report = (over: Partial<PlanReport> = {}): PlanReport => ({
  outcome: "checked",
  generated_at: "2026-12-02T20:00:00+08:00",
  plan: { area: "Tampines", date: "2026-12-03", start: "13:00", end: "15:00", forecast_regions: ["East"] },
  overall: { level: "watch", headline: "1 thing to watch: weather forecast" },
  checks: [
    check("weather", "watch", "The forecast for the East region is thundery showers (Midday to 6 pm 03 Dec), which overlaps your event."),
    check("flood", "context", "PUB lists no flood alerts right now."),
    check("air", "unavailable", "The newest air quality reading is too old to use."),
    check("trains", "context", "LTA reports no train disruption right now."),
  ],
  not_checked: [
    { item: "Air quality right now", reason: "The newest air quality reading is too old to use." },
    { item: "Road works and closures near your venue", reason: "No locations in the road works list." },
  ],
  notes: ['No result means "nothing flagged", never "safe".'],
  ...over,
});

describe("input checks", () => {
  it("reads today's date in Singapore, not UTC", () => {
    expect(singaporeToday(new Date("2026-12-01T17:00:00Z"))).toBe("2026-12-02");
    expect(addDays("2026-12-31", 1)).toBe("2027-01-01");
  });

  it.each([
    [{ area: "", date: "2026-12-03", start: "10:00", end: "12:00" }, "Choose an area."],
    [{ area: "Tampines", date: "", start: "10:00", end: "12:00" }, "Choose a date."],
    [{ area: "Tampines", date: "2026-12-03", start: "", end: "12:00" }, "Add a start and an end time."],
    [{ area: "Tampines", date: "2026-12-03", start: "12:00", end: "10:00" }, "The end time must be after the start time. Overnight events are not supported yet."],
    [{ area: "Tampines", date: "2026-12-01", start: "10:00", end: "12:00" }, "That date has passed."],
    [{ area: "Tampines", date: "2026-12-02", start: "18:00", end: "19:30" }, "That event has already finished. Choose a later time."],
  ])("refuses a plan that cannot be sent: %#", (form, why) => {
    expect(validatePlan(form, NOW)).toBe(why);
  });

  it("accepts a good plan, including one later today", () => {
    expect(validatePlan({ area: "Tampines", date: "2026-12-03", start: "10:00", end: "12:00" }, NOW)).toBeNull();
    expect(validatePlan({ area: "Tampines", date: "2026-12-02", start: "21:00", end: "22:00" }, NOW)).toBeNull();
  });

  it("words failures plainly and never shows raw server text", () => {
    expect(describeFailure(null, null)).toContain("could not be reached");
    expect(describeFailure(422, { detail: "That event has already finished." })).toBe("That event has already finished.");
    expect(describeFailure(422, { detail: [{ msg: "Value error, Unknown area. Use one of the planning areas the check supports." }] }))
      .toBe("Unknown area. Use one of the planning areas the check supports.");
    expect(describeFailure(500, { detail: "Traceback (most recent call last)" })).toBe("The check could not run. Try again in a moment.");
  });

  it("groups checks and formats the time", () => {
    const groups = groupChecks(report().checks);
    expect(groups.watch.map((c) => c.id)).toEqual(["weather"]);
    expect(groups.context).toHaveLength(2);
    expect(groups.unavailable.map((c) => c.id)).toEqual(["air"]);
    expect([clock12("13:05"), clock12("12:00"), clock12("00:30"), clock12("09:00")]).toEqual(["1:05 pm", "12 pm", "12:30 am", "9 am"]);
    expect(describeWhen(report().plan)).toBe("Tampines, Thu 3 Dec, 1 pm to 3 pm");
  });
});

describe("Plan Check panel", () => {
  const calls: { url: string; init?: RequestInit }[] = [];
  let reply: () => Promise<Response>;

  const json = (body: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status }));

  beforeEach(() => {
    calls.length = 0;
    reply = () => json(report());
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
      calls.push({ url, init });
      if (url.endsWith("/areas")) return json({ areas: ["Bedok", "Geylang", "Tampines"] });
      return reply();
    }));
  });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  const open = () => render(<PlanCheckPanel open onClose={() => {}} now={() => NOW} />);

  const fill = async () => {
    await waitFor(() => expect((screen.getByLabelText("Area") as HTMLSelectElement).disabled).toBe(false));
    fireEvent.change(screen.getByLabelText("Area"), { target: { value: "Tampines" } });
    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2026-12-03" } });
    fireEvent.change(screen.getByLabelText("Start time"), { target: { value: "13:00" } });
    fireEvent.change(screen.getByLabelText("End time"), { target: { value: "15:00" } });
  };

  it("stays out of sight until opened, and does not load anything while closed", () => {
    render(<PlanCheckPanel open={false} onClose={() => {}} now={() => NOW} />);
    expect(screen.getByTestId("plancheck-panel").hasAttribute("hidden")).toBe(true);
    expect(calls).toHaveLength(0);
  });

  it("loads the areas, offers today's date and keeps the date range to today and tomorrow", async () => {
    open();
    await waitFor(() => expect(screen.getByRole("option", { name: "Tampines" })).toBeTruthy());
    const date = screen.getByLabelText("Date") as HTMLInputElement;
    expect([date.value, date.min, date.max]).toEqual(["2026-12-02", "2026-12-02", "2026-12-03"]);
  });

  it("sends only the four fields, and shows the weather result, other findings and what was not checked", async () => {
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    await waitFor(() => expect(screen.getByTestId("plancheck-results")).toBeTruthy());

    const post = calls.find((c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ area: "Tampines", date: "2026-12-03", start: "13:00", end: "15:00" });
    expect(screen.getByText("1 thing to watch: weather forecast")).toBeTruthy();
    expect(screen.getByText(/thundery showers/)).toBeTruthy();
    expect(screen.getByText("PUB lists no flood alerts right now.")).toBeTruthy();
    expect(screen.getByText(/Air quality right now, Road works and closures near your venue\./)).toBeTruthy();
    expect(screen.getByText("Why not?")).toBeTruthy();
    expect(screen.getByText(/never "safe"/)).toBeTruthy();
  });

  it("shows a Getting there section with its stations, and traffic incidents with their details", async () => {
    const transit: Check = {
      ...check("transit", "context", "MRT and LRT stations in or beside Tampines: Tampines (EW2, DT32). 277 bus stops are in the area."),
      title: "Getting there", scope: "forecast",
      details: ["Tampines (EW2, DT32): low crowding expected during your event"], source: "Station positions: OpenStreetMap.",
    };
    const traffic: Check = { ...check("traffic", "context", "LTA lists 1 traffic incident inside Tampines right now."), details: ["Road Works on PIE at TPE Exit."] };
    reply = () => json(report({ checks: [check("weather", "watch", "Thundery showers."), transit, traffic, check("flood", "context", "No flood alerts.")] }));
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    await waitFor(() => expect(screen.getByRole("heading", { name: "Getting there" })).toBeTruthy());
    expect(screen.getByText(/277 bus stops are in the area/)).toBeTruthy();
    expect(screen.getByText("Tampines (EW2, DT32): low crowding expected during your event")).toBeTruthy();
    expect(screen.getByText("Road Works on PIE at TPE Exit.")).toBeTruthy();
    // Getting there has its own section, so it is not repeated under "Right now".
    expect(screen.getAllByText(/277 bus stops are in the area/)).toHaveLength(1);
  });

  it("raises Getting there as something to watch when the backend says so", async () => {
    const busy: Check = { ...check("transit", "watch", "High crowding is expected at Tampines during your event."), title: "Getting there" };
    reply = () => json(report({ checks: [check("weather", "ok", "No rain."), busy], overall: { level: "watch", headline: "1 thing to watch: getting there" } }));
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    const heading = await screen.findByRole("heading", { name: "Getting there" });
    expect(heading.className).toContain("amber");
    expect(screen.getByText("1 thing to watch: getting there")).toBeTruthy();
  });

  it("never offers a reassuring headline when the weather could not be checked", async () => {
    reply = () => json(report({ overall: { level: "incomplete", headline: "The weather could not be checked" }, checks: [check("weather", "unavailable", "No weather result is given.")] }));
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    await waitFor(() => expect(screen.getByText("The weather could not be checked")).toBeTruthy());
    expect(screen.queryByText(/No concern flagged/)).toBeNull();
  });

  it("says so for a plan that is too far ahead", async () => {
    reply = () => json({ outcome: "too_far", message: "This version checks events that end within 24 hours from now.", generated_at: "x", plan: report().plan, checks: [], not_checked: [] });
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    await waitFor(() => expect(screen.getByText("Too far ahead to check")).toBeTruthy());
    expect(screen.getByText(/within 24 hours from now/)).toBeTruthy();
  });

  it("refuses an invalid plan without calling the server", async () => {
    open();
    await fill();
    fireEvent.change(screen.getByLabelText("End time"), { target: { value: "12:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    expect((await screen.findByRole("alert")).textContent).toContain("end time must be after");
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);
  });

  it("shows a server refusal in plain words and keeps what was typed", async () => {
    reply = () => json({ detail: "That event has already finished." }, 422);
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    expect((await screen.findByRole("alert")).textContent).toBe("That event has already finished.");
    expect((screen.getByLabelText("Start time") as HTMLInputElement).value).toBe("13:00");
  });

  it("explains when the backend cannot be reached", async () => {
    reply = () => Promise.reject(new TypeError("Failed to fetch"));
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    expect((await screen.findByRole("alert")).textContent).toContain("could not be reached");
  });

  it("explains when the areas cannot be loaded and lets the user retry", async () => {
    let fail = true;
    vi.stubGlobal("fetch", vi.fn(() => (fail ? Promise.reject(new TypeError("down")) : json({ areas: ["Tampines"] }))));
    open();
    expect((await screen.findByRole("alert")).textContent).toContain("list of areas could not be loaded");
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(screen.getByRole("option", { name: "Tampines" })).toBeTruthy());
  });

  it("goes back to the form with the plan kept, or starts again", async () => {
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    await waitFor(() => expect(screen.getByTestId("plancheck-results")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "Edit plan" }));
    expect((screen.getByLabelText("Start time") as HTMLInputElement).value).toBe("13:00");
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    await waitFor(() => expect(screen.getByTestId("plancheck-results")).toBeTruthy());
    fireEvent.click(screen.getByRole("button", { name: "New check" }));
    expect((screen.getByLabelText("Start time") as HTMLInputElement).value).toBe("");
  });

  it("fills the form from typed words without running the check", async () => {
    reply = () => json({ ok: true, fields: { area: "Bedok", date: "2026-12-03", start: "16:00", end: null, notes: ["No end time was understood."] } });
    open();
    await fill();
    fireEvent.change(screen.getByLabelText("Describe your event"), { target: { value: "run in Bedok at 4 pm" } });
    fireEvent.click(screen.getByRole("button", { name: "Fill the form with AI" }));
    await waitFor(() => expect(screen.getByText("No end time was understood.")).toBeTruthy());
    expect((screen.getByLabelText("Area") as HTMLSelectElement).value).toBe("Bedok");
    expect((screen.getByLabelText("End time") as HTMLInputElement).value).toBe("");
    expect(calls.some((c) => c.url.endsWith("/check"))).toBe(false);
  });

  it("says so when the AI summary is unavailable", async () => {
    reply = () => json(report({ report_id: "abc" }));
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.endsWith("/areas")) return json({ areas: ["Tampines"] });
      if (url.endsWith("/summary/abc")) return json({ source: "unavailable", text: "" });
      return reply();
    }));
    open();
    await fill();
    fireEvent.click(screen.getByRole("button", { name: "Check my plan" }));
    expect(await screen.findByText("AI summary unavailable. The results below are complete.")).toBeTruthy();
  });

  it("closes with Escape and with the close button", () => {
    const onClose = vi.fn();
    render(<PlanCheckPanel open onClose={onClose} now={() => NOW} />);
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Close Plan Check" }));
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
