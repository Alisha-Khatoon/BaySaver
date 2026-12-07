// Every call the dashboard makes to the backend (see docs/API.md).
async function call(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail ? JSON.stringify(data.detail) : `HTTP ${res.status}`);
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
