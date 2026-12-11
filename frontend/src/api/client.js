const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: {
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...options.headers,
      },
    });
  } catch {
    throw new Error(`Could not reach the BridgeOps API at ${API_BASE_URL}`);
  }

  if (response.status === 204) {
    if (!response.ok) throw new Error(`API request failed with HTTP ${response.status}`);
    return null;
  }

  const contentType = response.headers.get("content-type") || "";
  const payload = contentType.includes("application/json") ? await response.json() : null;
  if (!response.ok) {
    const detail = payload?.detail;
    const message = Array.isArray(detail)
      ? detail.map((item) => item.msg).join("; ")
      : detail || `API request failed with HTTP ${response.status}`;
    throw new Error(message);
  }
  return payload;
}

export const api = {
  health: () => request("/api/health"),
  config: () => request("/api/config"),
  targets: () => request("/api/targets"),
  deployments: () => request("/api/deployments"),
  deployment: (id) => request(`/api/deployments/${encodeURIComponent(id)}`),
  createDeployment: (data) =>
    request("/api/deployments", { method: "POST", body: JSON.stringify(data) }),
  triggerDeployment: (id) =>
    request(`/api/deployments/${encodeURIComponent(id)}/trigger`, { method: "POST" }),
  rules: () => request("/api/security/rules"),
  ruleEvents: () => request("/api/security/rules/events"),
  createRule: (data) => request("/api/security/rules", { method: "POST", body: JSON.stringify(data) }),
  updateRule: (id, data) =>
    request(`/api/security/rules/${encodeURIComponent(id)}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  deleteRule: (id) =>
    request(`/api/security/rules/${encodeURIComponent(id)}`, { method: "DELETE" }),
  applyRule: (id, confirmPublicAccess = false) =>
    request(`/api/security/rules/${encodeURIComponent(id)}/apply`, {
      method: "POST",
      body: JSON.stringify({ confirm_public_access: confirmPublicAccess }),
    }),
};

