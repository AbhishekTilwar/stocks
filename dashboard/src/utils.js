export function formatIST(value) {
  if (!value) return "-";
  return new Intl.DateTimeFormat("en-IN", {
    timeZone: "Asia/Kolkata",
    dateStyle: "medium",
    timeStyle: "short",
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
