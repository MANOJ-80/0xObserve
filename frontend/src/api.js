const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const API_KEY = import.meta.env.VITE_API_KEY || "";

function buildUrl(path, query) {
  const url = new URL(`${API_BASE_URL}${path}`);
  if (query) {
    Object.entries(query).forEach(([key, value]) => {
      if (value === undefined || value === null || value === "") {
        return;
      }
      url.searchParams.set(key, String(value));
    });
  }
  return url.toString();
}

async function requestJson(path, { method = "GET", body, query } = {}) {
  const response = await fetch(buildUrl(path, query), {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(API_KEY ? { "X-API-Key": API_KEY } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  });

  if (!response.ok) {
    const payload = await response.text();
    throw new Error(payload || `Request failed: ${response.status}`);
  }

  if (response.status === 204) {
    return null;
  }

  return response.json();
}

export function getApiBaseUrl() {
  return API_BASE_URL;
}

export function fetchHealth() {
  return requestJson("/health");
}

export function fetchOverview() {
  return requestJson("/stats/overview");
}

export function fetchCostStats() {
  return requestJson("/stats/cost");
}

export function fetchLatencyStats() {
  return requestJson("/stats/latency");
}

export function fetchTraces(query) {
  return requestJson("/traces", { query });
}

export function fetchTraceDetail(traceId) {
  return requestJson(`/traces/${traceId}`);
}

export function fetchEvals() {
  return requestJson("/evals");
}

export function createEval(payload) {
  return requestJson("/evals", { method: "POST", body: payload });
}

export function createPlaygroundChat(payload) {
  return requestJson("/playground/chat", { method: "POST", body: payload });
}
