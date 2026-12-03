import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import AlertAssist from "./AlertAssist";

const alert = {
  domain: "flood", severity: "High", title: "Flash Flood", description: "Flood at Bedok",
  timestamp: "2026-12-03T15:15:00+08:00", affected_zones: [],
};

function reply(body: unknown) {
  vi.stubGlobal("fetch", vi.fn(async () => ({ ok: true, json: async () => body })));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("AlertAssist", () => {
  it("says so when no reason can be told", async () => {
    reply({ source: "ai", reasons: [], checked: ["Flood alerts: 0 listed right now."] });
    render(<AlertAssist alert={alert} />);
    fireEvent.click(screen.getByText("Why?"));
    expect(await screen.findByText(/No reason can be told/)).toBeTruthy();
  });

  it("shows an editable draft and says nothing is sent", async () => {
    reply({ source: "ai", text: "Avoid Bedok." });
    render(<AlertAssist alert={alert} />);
    fireEvent.click(screen.getByText("Draft notice"));
    expect(((await screen.findByLabelText("Notice draft")) as HTMLTextAreaElement).value).toBe("Avoid Bedok.");
    expect(screen.getByText(/Nothing is sent/)).toBeTruthy();
  });

  it("offers nothing for alert kinds it cannot check", () => {
    render(<AlertAssist alert={{ ...alert, domain: "crime" }} />);
    expect(screen.queryByText("Why?")).toBeNull();
  });
});
