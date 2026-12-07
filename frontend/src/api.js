// Every call the dashboard makes to the backend (see docs/API.md).

// A random id per browser tab, so each visitor gets a private demo day on the server.
const VISITOR = (() => {
  const fresh = Math.random().toString(36).slice(2, 12) + Date.now().toString(36);
  try {
    const old = sessionStorage.getItem("baysaver-visitor");
    if (old) return old;
    sessionStorage.setItem("baysaver-visitor", fresh);
  } catch { /* storage blocked: an id for this page load is fine */ }
  return fresh;
})();

async function call(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: { "X-Visitor": VISITOR, ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : data.detail ? JSON.stringify(data.detail) : `HTTP ${res.status}`);
  return data;
}

export const api = {
  state: () => call("GET", "/api/state"),
  reset: () => call("POST", "/api/reset"),
  bookings: () => call("GET", "/api/bookings"),
  models: () => call("GET", "/api/models"),
  options: (ro) => call("GET", `/api/options/${ro}`),
  startRun: (mode) => call("POST", "/api/agent/run", { mode }),
  runStatus: (id, since) => call("GET", `/api/agent/run/${id}?since=${since}`),
  reply: (ro, choice) => call("POST", `/api/customer/${ro}/reply`, { choice }),
  approveAll: () => call("POST", "/api/advisor/approve-all"),
  results: () => call("GET", "/api/results"),
  audit: () => call("GET", "/api/audit"),
  decide: (ro, approve) => call("POST", `/api/advisor/${ro}/decide`, { approve }),
};
