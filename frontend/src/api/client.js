
const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:5000/api/v1";

const TOKEN_KEY = "smartroster_access_token";

export function getAccessToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setAccessToken(token) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearAccessToken() {
  localStorage.removeItem(TOKEN_KEY);
}

export function withQuery(path, params = {}) {
  const query = new URLSearchParams();
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") {
      query.set(key, String(value));
    }
  });
  const text = query.toString();
  return text ? `${path}?${text}` : path;
}

export async function apiRequest(path, options = {}) {
  const { headers: customHeaders = {}, ...requestOptions } = options;
  const token = getAccessToken();

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...requestOptions,
      headers: {
        Accept: "application/json",
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...customHeaders,
      },
    });
  } catch (error) {
    throw new Error(
      error?.message === "Failed to fetch"
        ? "Cannot reach the SmartRoster API. Start the backend on port 5000."
        : error?.message || "Network request failed."
    );
  }

  const payload = await response.json().catch(() => ({}));

  if (!response.ok) {
    const message = payload.error || `Request failed (${response.status})`;
    const error = new Error(message);
    error.status = response.status;
    error.type = payload.type || null;
    throw error;
  }

  return payload;
}

function send(path, method, body) {
  return apiRequest(path, {
    method,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
}

export const auth = {
  register: (body) => send("/auth/register", "POST", body),
  login: (body) => send("/auth/login", "POST", body),
  me: () => apiRequest("/auth/me"),
  logout: () => send("/auth/logout", "POST", {}),
  users: () => apiRequest("/auth/users"),
  updateUserRole: (id, role) =>
    send(`/auth/users/${id}/role`, "PATCH", { role }),
  updateUserStatus: (id, is_active) =>
    send(`/auth/users/${id}/status`, "PATCH", { is_active }),
};

export function fetchHealth() {
  return apiRequest("/health");
}

export function fetchDashboardSummary() {
  return apiRequest("/dashboard/summary");
}

export const api = {
  health: fetchHealth,
  dashboard: fetchDashboardSummary,

  pods: {
    list: () => apiRequest("/pods"),
    create: (body) => send("/pods", "POST", body),
    update: (id, body) => send(`/pods/${id}`, "PATCH", body),
  },

  employees: {
    list: () => apiRequest("/employees"),
    create: (body) => send("/employees", "POST", body),
    update: (id, body) => send(`/employees/${id}`, "PATCH", body),
  },

  brands: {
    list: () => apiRequest("/brands"),
    create: (body) => send("/brands", "POST", body),
    update: (id, body) => send(`/brands/${id}`, "PATCH", body),
    processes: (brandId) => apiRequest(`/brands/${brandId}/processes`),
    createProcess: (brandId, body) =>
      send(`/brands/${brandId}/processes`, "POST", body),
    updateProcess: (processId, body) =>
      send(`/brands/processes/${processId}`, "PATCH", body),
    assignments: (params) =>
      apiRequest(withQuery("/brands/assignments", params)),
    createAssignment: (body) =>
      send("/brands/assignments", "POST", body),
    updateAssignment: (id, body) =>
      send(`/brands/assignments/${id}`, "PATCH", body),
    deleteAssignment: (id) =>
      apiRequest(`/brands/assignments/${id}`, { method: "DELETE" }),
  },

  calendar: {
    holidays: (params) =>
      apiRequest(withQuery("/calendar/holidays", params)),
    createHoliday: (body) =>
      send("/calendar/holidays", "POST", body),
    updateHoliday: (id, body) =>
      send(`/calendar/holidays/${id}`, "PATCH", body),
    deleteHoliday: (id) =>
      apiRequest(`/calendar/holidays/${id}`, { method: "DELETE" }),
    timeOff: (params) =>
      apiRequest(withQuery("/calendar/time-off", params)),
    createTimeOff: (body) =>
      send("/calendar/time-off", "POST", body),
    updateTimeOff: (id, body) =>
      send(`/calendar/time-off/${id}`, "PATCH", body),
    deleteTimeOff: (id) =>
      apiRequest(`/calendar/time-off/${id}`, { method: "DELETE" }),
  },

  rosters: {
    list: () => apiRequest("/rosters"),
    generate: (body) => send("/rosters/generate", "POST", body),
    detail: (id) => apiRequest(`/rosters/${id}`),
    validate: (id) => send(`/rosters/${id}/validate`, "POST", {}),
    publish: (id) => send(`/rosters/${id}/publish`, "POST", {}),
    revise: (id, body) =>
      send(`/rosters/${id}/revise`, "POST", body || {}),
    conflicts: (id, params) =>
      apiRequest(withQuery(`/rosters/${id}/conflicts`, params)),
    resolve: (rosterId, conflictId, body) =>
      send(
        `/rosters/${rosterId}/conflicts/${conflictId}/resolve`,
        "POST",
        body || {}
      ),
    view: (id, params) =>
      apiRequest(withQuery(`/rosters/${id}/view`, params)),
    manualEdit: (id, body) =>
      send(`/rosters/${id}/manual-edit`, "POST", body),
    unavailability: (id, body) =>
      send(`/rosters/${id}/unavailability`, "POST", body),
  },
};
