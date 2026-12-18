import axios from "axios";

const RAW_API_URL = (import.meta.env.VITE_API_URL || "http://localhost:8002/api/v1").replace(/\/+$/, "");
const BASE_URL = RAW_API_URL.endsWith("/api/v1") ? RAW_API_URL : `${RAW_API_URL}/api/v1`;

const api = axios.create({ baseURL: BASE_URL });

// Attach JWT on every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("nexus_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Auto-logout on 401 (skip login requests so error banner stays visible)
api.interceptors.response.use(
  (res) => res,
  (err) => {
    const isLoginRequest = err.config?.url?.includes("/auth/login");
    if (err.response?.status === 401 && !isLoginRequest) {
      localStorage.removeItem("nexus_token");
      if (window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
    }
    return Promise.reject(err);
  }
);

export const auth = {
  login: (email, password) =>
    api.post("/auth/login", new URLSearchParams({ username: email, password })),
  register: (data) => api.post("/auth/register", data),
};

export const query = {
  ask: (payload) => api.post("/query/", payload),
  confirmEmail: (payload) => api.post("/query/confirm-email", payload),
};

export const connectors = {
  adapters: () => api.get("/connectors/adapters"),
  list: () => api.get("/connectors/"),
  create: (data) => api.post("/connectors/", data),
  update: (id, data) => api.patch(`/connectors/${id}`, data),
  sync: (id) => api.post(`/connectors/${id}/sync`),
  remove: (id) => api.delete(`/connectors/${id}`),
  browseGdrive: (params = {}) => api.get("/connectors/gdrive/browse", { params }),
  getMcp: (id) => api.get(`/connectors/${id}/mcp`),
  updateMcp: (id, data) => api.put(`/connectors/${id}/mcp`, data),
};

export const upload = {
  file: (file) => {
    const form = new FormData();
    form.append("file", file);
    return api.post("/upload/", form, {
      headers: { "Content-Type": "multipart/form-data" },
    });
  },
  fromGdrive: (fileIds) => api.post("/upload/gdrive", { file_ids: fileIds }),
  clearSession: (sessionTag) => api.delete(`/upload/session/${sessionTag}`),
};

export const audit = {
  logs: (page = 1) => api.get(`/audit/logs?page=${page}`),
  schedule: (data) => api.post("/audit/schedule", data),
  deleteSchedule: (id) => api.delete(`/audit/schedule/${id}`),
  usageUsers: (params = {}) => api.get("/audit/usage-users", { params }),
  exportUsageCsv: (params = {}) =>
    api.get("/audit/usage-users/export", { params, responseType: "blob" }),
};

export const vault = {
  list: () => api.get("/vault/"),
  create: (data) => api.post("/vault/", data),
  update: (id, data) => api.patch(`/vault/${id}`, data),
  remove: (id) => api.delete(`/vault/${id}`),
};

export const llmEndpoints = {
  providers: () => api.get("/llm-endpoints/providers"),
  list: () => api.get("/llm-endpoints/"),
  create: (data) => api.post("/llm-endpoints/", data),
  update: (id, data) => api.patch(`/llm-endpoints/${id}`, data),
  remove: (id) => api.delete(`/llm-endpoints/${id}`),
  testSaved: (id) => api.post(`/llm-endpoints/${id}/test`),
  testDraft: (data) => api.post("/llm-endpoints/test-draft", data),
};

export const guardrails = {
  listProfiles: () => api.get("/guardrails/profiles"),
  createProfile: (data) => api.post("/guardrails/profiles", data),
  updateProfile: (id, data) => api.patch(`/guardrails/profiles/${id}`, data),
  deleteProfile: (id) => api.delete(`/guardrails/profiles/${id}`),
  createRule: (profileId, data) => api.post(`/guardrails/profiles/${profileId}/rules`, data),
  updateRule: (ruleId, data) => api.patch(`/guardrails/rules/${ruleId}`, data),
  deleteRule: (ruleId) => api.delete(`/guardrails/rules/${ruleId}`),
  testPattern: (data) => api.post("/guardrails/test-pattern", data),
};

export const collections = {
  list: () => api.get("/collections/"),
  get: (id) => api.get(`/collections/${id}`),
  create: (data) => api.post("/collections/", data),
  update: (id, data) => api.patch(`/collections/${id}`, data),
  assignConnectors: (id, connectorIds) =>
    api.put(`/collections/${id}/connectors`, { connector_ids: connectorIds }),
  updateRbac: (id, rules) => api.put(`/collections/${id}/rbac`, { rules }),
  remove: (id) => api.delete(`/collections/${id}`),
};

export const overview = {
  get: () => api.get("/overview/"),
  status: () => api.get("/overview/status"),
};

export const agents = {
  list: (params = {}) => api.get("/agents/", { params }),
  categories: () => api.get("/agents/categories"),
  endpoints: () => api.get("/agents/endpoints"),
  options: () => api.get("/agents/options"),
  create: (data) => api.post("/agents/", data),
  update: (id, data) => api.patch(`/agents/${id}`, data),
  remove: (id) => api.delete(`/agents/${id}`),
};

export const chats = {
  list: () => api.get("/chats/"),
  get: (id) => api.get(`/chats/${id}`),
  create: (data) => api.post("/chats/", data),
  update: (id, data) => api.patch(`/chats/${id}`, data),
  remove: (id) => api.delete(`/chats/${id}`),
};

export const demo = {
  status: () => api.get("/demo/status"),
  seed: () => api.post("/demo/seed"),
  reset: () => api.delete("/demo/reset"),
};

export default api;
