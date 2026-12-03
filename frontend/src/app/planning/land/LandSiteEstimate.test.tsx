import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import LandSiteEstimate from "./LandSiteEstimate";

const fetchEstimate = vi.fn();
vi.mock("@/services/api", () => ({
  fetchLandSiteEstimate: (...args: unknown[]) => fetchEstimate(...args),
}));
// The real map needs WebGL; a button stands in for a click on it.
vi.mock("next/dynamic", () => ({
  default: () =>
    function Picker({ onPick }: { onPick: (spot: { lat: number; lon: number }) => void }) {
      return <button onClick={() => onPick({ lat: 1.3, lon: 103.8 })}>pick</button>;
    },
}));

const RESULT = {
  price_per_gfa: 4800,
  total_price: 240000,
  market_year: 2025,
  market_median_per_gfa: 4000,
  training_sites: 200,
  accuracy: { median_error_pct: 15.6, mean_error_pct: 20, sites_tested: 128, first_year: 2010, last_year: 2025 },
  comparables: [{ location: "Peck Hay Road", award_year: 2025, distance_km: 0.4, price_per_gfa: 4700, vs_market_pct: 18 }],
  warnings: [],
};

describe("LandSiteEstimate", () => {
  // Braces matter: a returned function would be run by vitest as a cleanup.
  beforeEach(() => {
    fetchEstimate.mockReset();
  });
  afterEach(cleanup);

  it("needs a picked site, then shows the estimate with its accuracy", async () => {
    fetchEstimate.mockResolvedValue(RESULT);
    render(<LandSiteEstimate />);
    const button = screen.getByRole("button", { name: "Estimate price" });
    expect((button as HTMLButtonElement).disabled).toBe(true);

    fireEvent.click(screen.getByText("pick"));
    const [area, plotRatio] = screen.getAllByRole("spinbutton");
    fireEvent.change(area, { target: { value: "50" } });
    fireEvent.change(plotRatio, { target: { value: "2.8" } });
    fireEvent.click(button);

    expect(await screen.findByText(/About \$240,000/)).toBeTruthy();
    expect(screen.getByText(/half were off by more than 16%/)).toBeTruthy();
    expect(screen.getByText("Peck Hay Road")).toBeTruthy();
    expect(fetchEstimate).toHaveBeenCalledWith(1.3, 103.8, 50, 2.8, true);

    fireEvent.change(area, { target: { value: "60" } });
    expect(screen.queryByTestId("site-estimate-result")).toBeNull();
  });

  it("says so when the estimate cannot be loaded", async () => {
    fetchEstimate.mockRejectedValue(new Error("Service Unavailable"));
    render(<LandSiteEstimate />);
    fireEvent.click(screen.getByText("pick"));
    screen.getAllByRole("spinbutton").forEach((input) => fireEvent.change(input, { target: { value: "3" } }));
    fireEvent.click(screen.getByRole("button", { name: "Estimate price" }));
    expect((await screen.findByRole("alert")).textContent).toContain("could not be loaded");
  });
});
