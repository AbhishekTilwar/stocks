const API_BASE_URL = (
  import.meta.env.VITE_API_BASE_URL || "https://stocks-ukii.onrender.com"
).replace(/\/$/, "");

async function get(path) {
  const response = await fetch(`${API_BASE_URL}${path}`);
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error?.message || `Request failed (${response.status})`);
  }
  return response.json();
}

async function post(path, payload) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error?.message || `Request failed (${response.status})`);
  }
  return response.json();
}

async function del(path) {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.error?.message || `Request failed (${response.status})`);
  }
  return response.json();
}

export const dashboardApi = {
  summary: () => get("/api/dashboard/summary"),
  accuracy: () => get("/api/dashboard/accuracy"),
  stockPerformance: () => get("/api/dashboard/stock-performance"),
  horizonPerformance: () => get("/api/dashboard/horizon-performance"),
  recentPredictions: () => get("/api/dashboard/recent-predictions"),
  evaluations: (params = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== "" && value !== null && value !== undefined) {
        query.set(key, value);
      }
    });
    return get(`/api/evaluations${query.size ? `?${query}` : ""}`);
  },
  evaluation: (predictionId) =>
    get(`/api/evaluations/${encodeURIComponent(predictionId)}`),
  setStockMonitoring: (stockId, enabled) =>
    post(`/api/stocks/${encodeURIComponent(stockId)}/monitoring`, { enabled }),
  deletePrediction: (predictionId) =>
    del(`/api/predictions/${encodeURIComponent(predictionId)}`),
  refreshPrices: () => post("/api/dashboard/refresh-prices", {}),
};
