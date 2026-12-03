import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import AssistantAnswer from "./AssistantAnswer";

describe("AssistantAnswer with its own lines", () => {
  it("keeps each list item on its own row", () => {
    const text = ["Recent sales:", "- 2021 Marina View", "- 2019 Middle Road"].join(String.fromCharCode(10));
    const { container } = render(<AssistantAnswer text={text} />);
    expect(container.querySelectorAll("p")).toHaveLength(3);
    expect(screen.getByText("2019 Middle Road")).toBeTruthy();
  });
});
