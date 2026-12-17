import { describe, expect, it } from "vitest";
import { formatPercent, outcomeLabel, outcomeTone } from "./utils";

describe("dashboard formatting", () => {
  it("formats percentages", () => {
    expect(formatPercent(12.345)).toBe("12.35%");
  });

  it("maps outcome labels and tones", () => {
    expect(outcomeLabel("TARGET_HIT")).toBe("TARGET HIT");
    expect(outcomeTone("TARGET_HIT")).toBe("success");
    expect(outcomeTone("AMBIGUOUS")).toBe("warning");
  });
});
