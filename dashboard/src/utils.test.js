import { describe, expect, it } from "vitest";
import {
  describeStopGap,
  describeTargetGap,
  formatPercent,
  outcomeLabel,
  outcomeTone,
  priceProgress,
} from "./utils";

describe("dashboard formatting", () => {
  it("formats percentages", () => {
    expect(formatPercent(12.345)).toBe("12.35%");
  });

  it("maps outcome labels and tones", () => {
    expect(outcomeLabel("TARGET_HIT")).toBe("TARGET HIT");
    expect(outcomeTone("TARGET_HIT")).toBe("success");
    expect(outcomeTone("AMBIGUOUS")).toBe("warning");
  });

  it("describes target and stop gaps in plain language", () => {
    const targetGap = describeTargetGap(2495, 2635, "UP", 5.61);
    expect(targetGap.text).toContain("140.00");
    expect(targetGap.text).toContain("to go");

    const stopGap = describeStopGap(2495, 2515, "DOWN", 0.8);
    expect(stopGap.text).toContain("20.00");
    expect(stopGap.text).toContain("buffer");
  });

  it("computes clamped progress between stop-loss and target", () => {
    expect(priceProgress(150, 100, 200, "UP")).toBe(50);
    expect(priceProgress(150, 200, 100, "DOWN")).toBe(50);
    expect(priceProgress(250, 100, 200, "UP")).toBe(100);
  });
});
