const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000";

export async function api(path, options = {}) {
  const { timeout = 10000, signal, ...fetchOptions } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeout);
  const token = typeof window !== "undefined" ? window.localStorage.getItem("supply_agent_token") : null;
  const response = await fetch(`${API_URL}${path}`, {
    ...fetchOptions,
    signal: signal || controller.signal,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(fetchOptions.headers || {}) },
    cache: "no-store",
  });

  let payload = null;
  try {
    payload = await response.json();
  } catch {
    payload = null;
  }
  if (!response.ok) {
    if (response.status === 401 && typeof window !== "undefined" && !path.startsWith("/api/auth/")) window.location.href = "/login";
    throw new Error(payload?.detail || payload?.error || "The request could not be completed.");
  }
  window.clearTimeout(timer);
  return payload;
}

export const registerUser = data => api("/api/auth/register", { method: "POST", body: JSON.stringify(data), timeout: 30000 });
export const loginUser = data => api("/api/auth/login", { method: "POST", body: JSON.stringify(data), timeout: 30000 });
export const getCurrentUser = () => api("/api/auth/me");

export const getSuppliers = () => api("/api/suppliers");
export const getProducts = () => api("/api/products");
export const getOrders = () => api("/api/orders");
export const getSetupCountries = () => api("/api/setup/countries");
export const getSetupPorts = country => api(`/api/setup/ports?country=${encodeURIComponent(country)}`);
export const getCurrencyPreview = (quoteCurrency, baseCurrency) => api(`/api/setup/currency-preview?quote_currency=${encodeURIComponent(quoteCurrency)}&base_currency=${encodeURIComponent(baseCurrency)}`);
export const getImporterProfile = () => api("/api/importer-profile");
export const saveImporterProfile = data => api("/api/importer-profile", { method: "PUT", body: JSON.stringify(data) });
export const saveSupplier = (data, id) => api(id ? `/api/suppliers/${id}` : "/api/suppliers", { method: id ? "PUT" : "POST", body: JSON.stringify(data) });
export const saveProduct = (data, id) => api(id ? `/api/products/${id}` : "/api/products", { method: id ? "PUT" : "POST", body: JSON.stringify(data) });
export const saveOrder = (data, id) => api(id ? `/api/orders/${id}` : "/api/orders", { method: id ? "PUT" : "POST", body: JSON.stringify(data) });
export const removeSupplier = id => api(`/api/suppliers/${id}`, { method: "DELETE" });
export const removeProduct = id => api(`/api/products/${id}`, { method: "DELETE" });
export const removeOrder = id => api(`/api/orders/${id}`, { method: "DELETE" });
export const getOverview = () => api("/api/overview");
export const askAgent = data => api("/api/agent/chat", { method: "POST", body: JSON.stringify(data), timeout: 30000 });
export const prepareRecovery = orderId => api(`/api/agent/orders/${orderId}/prepare-recovery`, { method: "POST", timeout: 30000 });
export const decideRecovery = (orderId, planId, decision) => api(`/api/agent/orders/${orderId}/decision`, { method: "POST", body: JSON.stringify({ plan_id: planId, decision }), timeout: 30000 });
export const getApprovalPreview = planId => api(`/api/plans/${planId}/approval-preview`);
export const getOrderTimeline = orderId => api(`/api/agent/orders/${orderId}/timeline`);
export const decideRisk = (id, decision) => api(`/api/risks/${id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
export const getSettings = () => api("/api/settings");
export const updateSettings = data => api("/api/settings", { method: "PUT", body: JSON.stringify(data) });
export const suggestHsCode = description => api("/api/products/suggest-hs-code", { method: "POST", body: JSON.stringify({ product_description: description }) });
export const confirmHsCode = (id, hsCode) => api(`/api/products/${id}/confirm-hs-code`, { method: "POST", body: JSON.stringify({ hs_code: hsCode }) });
export const solvePlan = data => api("/api/plans/solve", { method: "POST", body: JSON.stringify(data) });
export const explainPlan = id => api(`/api/plans/${id}/explain`, { method: "POST" });
export const getPlanApprovalPreview = id => api(`/api/plans/${id}/approval-preview`);
export const decidePlan = (id, decision) => api(`/api/plans/${id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
export const analyzeSourcing = data => api("/api/sourcing/analyze", { method: "POST", body: JSON.stringify(data) });
export const getArrivalPrompts = () => api("/api/arrival-prompts");
export const getActions = () => api("/api/actions");
export const recordArrival = (id, status, note) => api(`/api/orders/${id}/arrival`, { method: "POST", body: JSON.stringify({ status, note }) });
export const whatIf = data => api("/api/what-if", { method: "POST", body: JSON.stringify(data) });
