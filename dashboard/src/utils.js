export function formatIST(value) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

export function formatShortDate(value) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    day: "numeric",
    month: "short",
  }).format(new Date(value));
}

export function formatPrice(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "-";
  }
  return `INR ${Number(value).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatPercent(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "-";
  }
  return `${Number(value).toFixed(2)}%`;
}

export function outcomeLabel(outcome) {
  return outcome ? outcome.replaceAll("_", " ") : "OPEN";
}

export function outcomeTone(outcome) {
  if (outcome === "TARGET_HIT" || outcome === "DIRECTION_CORRECT") {
    return "success";
  }
  if (outcome === "STOP_LOSS_HIT" || outcome === "DIRECTION_WRONG") {
    return "danger";
  }
  if (outcome === "AMBIGUOUS" || outcome === "INVALIDATED") {
    return "warning";
  }
  return "neutral";
}

export function directionArrow(direction) {
  if (direction === "UP") return "↑";
  if (direction === "DOWN") return "↓";
  if (direction === "SIDEWAYS") return "↔";
  return "•";
}

export function decisionTone(decision) {
  if (decision === "BUY") return "success";
  if (decision === "SELL") return "danger";
  if (decision === "WAIT") return "warning";
  return "neutral";
}

export function describeTargetGap(current, target, direction, distancePct) {
  if (
    current === null ||
    current === undefined ||
    target === null ||
    target === undefined
  ) {
    return { text: "No target set", tone: "neutral" };
  }
  const diff = direction === "DOWN" ? current - target : target - current;
  const absDiff = formatPrice(Math.abs(diff));
  const pct =
    distancePct !== null && distancePct !== undefined
      ? `${Math.abs(Number(distancePct)).toFixed(2)}%`
      : null;

  if (diff <= 0) {
    return {
      text: pct
        ? `Target reached (+${absDiff} / ${pct} past)`
        : `Target reached`,
      tone: "success",
    };
  }
  return {
    text: pct ? `${absDiff} to go (${pct})` : `${absDiff} to go`,
    tone: "primary",
  };
}

export function describeStopGap(current, stop, direction, distancePct) {
  if (
    current === null ||
    current === undefined ||
    stop === null ||
    stop === undefined
  ) {
    return { text: "No stop-loss set", tone: "neutral" };
  }
  const buffer = direction === "DOWN" ? stop - current : current - stop;
  const absDiff = formatPrice(Math.abs(buffer));
  const pct =
    distancePct !== null && distancePct !== undefined
      ? `${Math.abs(Number(distancePct)).toFixed(2)}%`
      : null;

  if (buffer <= 0) {
    return {
      text: pct
        ? `Breached by ${absDiff} (${pct})`
        : `Breached by ${absDiff}`,
      tone: "danger",
    };
  }
  return {
    text: pct ? `${absDiff} buffer (${pct})` : `${absDiff} buffer`,
    tone: "success",
  };
}

export function priceProgress(current, stop, target, direction) {
  if (
    current === null ||
    current === undefined ||
    stop === null ||
    stop === undefined ||
    target === null ||
    target === undefined
  ) {
    return null;
  }
  const span = direction === "DOWN" ? stop - target : target - stop;
  if (span <= 0) return null;
  const progress = direction === "DOWN" ? stop - current : current - stop;
  return Math.max(0, Math.min(100, (progress / span) * 100));
}
