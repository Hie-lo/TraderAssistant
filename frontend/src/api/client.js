/**
 * Zero-Trust API client communicating with FastAPI backend.
 * Stores short-lived JWTs strictly in module RAM (never localStorage/sessionStorage).
 */

import { t } from "../locales";

let accessToken = null;
let tokenExpiresAt = 0;
let tokenRequestPromise = null;
let forbiddenHandler = null;

export const getInitData = () => {
  if (typeof window !== "undefined" && window.Telegram?.WebApp) {
    try {
      window.Telegram.WebApp.ready?.();
    } catch (e) {
      // Ignore WebApp ready errors on older hosts
    }
    const raw = window.Telegram.WebApp.initData;
    if (typeof raw === "string" && raw.trim().length > 0) {
      return raw.trim();
    }
  }
  return typeof import.meta !== "undefined" && import.meta.env?.DEV ? "DEV_MOCK_USER" : "";
};

const clearSessionToken = () => {
  accessToken = null;
  tokenExpiresAt = 0;
};

const ensureAccessToken = async (forceRefresh = false) => {
  if (!forceRefresh && accessToken && Date.now() < tokenExpiresAt) {
    return accessToken;
  }
  if (tokenRequestPromise && !forceRefresh) {
    return tokenRequestPromise;
  }

  tokenRequestPromise = (async () => {
    const initData = getInitData();
    const res = await fetch("/api/v1/auth/telegram", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Telegram-Init-Data": initData,
      },
      body: JSON.stringify({ initData }),
    });
    if (!res.ok) {
      let detail = t("errors.authError", { status: res.status });
      try {
        const errJson = await res.json();
        detail = errJson.detail || errJson.message || detail;
      } catch (e) {
        // Non-JSON response
      }
      const err = new Error(detail);
      err.status = res.status;
      throw err;
    }
    const authData = await res.json();
    accessToken = authData.accessToken;
    const ttlMs = Math.max(30, Number(authData.expiresIn || 900) - 30) * 1000;
    tokenExpiresAt = Date.now() + ttlMs;
    return accessToken;
  })();

  try {
    return await tokenRequestPromise;
  } finally {
    tokenRequestPromise = null;
  }
};

const extractErrorDetail = async (response) => {
  let errorDetail = t("errors.serverError", { status: response.status });
  try {
    const errJson = await response.json();
    errorDetail = errJson.detail || errJson.message || errorDetail;
  } catch (e) {
    // Non-JSON response
  }
  return errorDetail;
};

const request = async (endpoint, options = {}, hasRetriedAuth = false) => {
  const token = await ensureAccessToken(false);
  const headers = {
    Authorization: `Bearer ${token}`,
    ...options.headers,
  };

  // If payload is not FormData, default to application/json
  if (!(options.body instanceof FormData) && !headers["Content-Type"]) {
    headers["Content-Type"] = "application/json";
  }

  const response = await fetch(endpoint, {
    ...options,
    headers,
  });

  if (response.status === 401 && !hasRetriedAuth) {
    clearSessionToken();
    try {
      await ensureAccessToken(true);
      return request(endpoint, options, true);
    } catch (authErr) {
      throw authErr;
    }
  }

  if (!response.ok) {
    const errorDetail = await extractErrorDetail(response);
    if (response.status === 403 && typeof forbiddenHandler === "function") {
      forbiddenHandler(endpoint, errorDetail);
    }
    const err = new Error(errorDetail);
    err.status = response.status;
    throw err;
  }

  return response.json();
};

export const api = {
  setOnForbidden: (handler) => {
    forbiddenHandler = typeof handler === "function" ? handler : null;
  },

  getAccessToken: (forceRefresh = false) => ensureAccessToken(forceRefresh),

  clearSessionToken,

  fetchAuthorizedBlobUrl: async (endpoint, hasRetriedAuth = false) => {
    const token = await ensureAccessToken(false);
    const response = await fetch(endpoint, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (response.status === 401 && !hasRetriedAuth) {
      clearSessionToken();
      await ensureAccessToken(true);
      return api.fetchAuthorizedBlobUrl(endpoint, true);
    }
    if (!response.ok) {
      const errorDetail = await extractErrorDetail(response);
      if (response.status === 403 && typeof forbiddenHandler === "function") {
        forbiddenHandler(endpoint, errorDetail);
      }
      const err = new Error(errorDetail);
      err.status = response.status;
      throw err;
    }
    const blob = await response.blob();
    return URL.createObjectURL(blob);
  },

  getBootstrap: () => request("/api/v1/bootstrap"),

  acceptTos: () => request("/api/v1/users/accept-tos", { method: "POST" }),

  getPairs: (signal = null) => request("/api/v1/pairs", signal ? { signal } : {}),

  createTrade: (tradeData) =>
    request("/api/v1/trades", {
      method: "POST",
      body: JSON.stringify(tradeData),
    }),

  updateTrade: (tradeId, patchData) =>
    request(`/api/v1/trades/${tradeId}`, {
      method: "PUT",
      body: JSON.stringify(patchData),
    }),

  publishTrade: (tradeId) =>
    request(`/api/v1/trades/${tradeId}/publish`, {
      method: "POST",
    }),

  getAdminTemplate: () => request("/api/v1/admin/template"),

  updateAdminTemplate: (template, channelId) =>
    request("/api/v1/admin/template", {
      method: "PUT",
      body: JSON.stringify({ template, channelId }),
    }),

  regenerateTradeChart: (tradeId, timeframe) =>
    request(`/api/v1/trades/${tradeId}/regenerate-chart`, {
      method: "POST",
      body: JSON.stringify({ timeframe }),
    }),

  getVipPlans: () => request("/api/v1/vip/plans"),

  getMarketKlines: (symbol, timeframe = "15m", limit = 200, beforeTimestamp = null, signal = null) => {
    const params = new URLSearchParams({
      symbol,
      timeframe,
      limit: String(limit),
    });
    if (beforeTimestamp) {
      params.set("before_timestamp", String(beforeTimestamp));
    }
    return request(`/api/v1/market/klines?${params.toString()}`, signal ? { signal } : {});
  },

  getAiBalance: () => request("/api/v1/ai/balance"),

  getAiHistory: (limit = 20, offset = 0, symbol = null) => {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    if (symbol) {
      params.set("symbol", String(symbol));
    }
    return request(`/api/v1/ai/history?${params.toString()}`);
  },

  analyzeChart: (payload) =>
    request("/api/v1/ai/analyze-chart", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getMarketStreamUrl: (symbol, timeframe = "15m") => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({
      symbol,
      timeframe,
    });
    return `${proto}//${window.location.host}/api/v1/market/stream?${params.toString()}`;
  },

  submitVipPayment: (planDuration, file, paymentType = "VIP_SUBSCRIPTION", tokenPackId = null) => {
    const formData = new FormData();
    formData.append("payment_type", paymentType);
    if (planDuration !== null && planDuration !== undefined) {
      formData.append("plan_duration", String(planDuration));
    }
    if (tokenPackId !== null && tokenPackId !== undefined) {
      formData.append("token_pack_id", String(tokenPackId));
    }
    formData.append("file", file);
    return request("/api/v1/payments", {
      method: "POST",
      body: formData,
      headers: {},
    });
  },

  getAdminPayments: (status = "PENDING") =>
    request(`/api/v1/admin/payments?status=${encodeURIComponent(status)}`),

  approveAdminPayment: (paymentId) =>
    request(`/api/v1/admin/payments/${paymentId}/approve`, { method: "POST" }),

  rejectAdminPayment: (paymentId) =>
    request(`/api/v1/admin/payments/${paymentId}/reject`, { method: "POST" }),

  getAdminUsers: () => request("/api/v1/admin/users"),

  updateAdminUserStatus: (userId, payload) =>
    request(`/api/v1/admin/users/${userId}/status`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  manualEditUserVip: (userId, payload) =>
    request(`/api/v1/admin/users/${userId}/vip`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updateVipSettings: (payload) =>
    request("/api/v1/admin/vip-settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  getAiSettings: () => request("/api/v1/admin/ai-settings"),

  updateAiSettings: (payload) =>
    request("/api/v1/admin/ai-settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  deleteTrade: (tradeId) =>
    request(`/api/v1/trades/${tradeId}`, {
      method: "DELETE",
    }),

  uploadTradeChart: (tradeId, file) => {
    const formData = new FormData();
    formData.append("file", file);
    return request(`/api/v1/trades/${tradeId}/chart-upload`, {
      method: "POST",
      body: formData,
      headers: {}, // Let browser set multipart boundary
    });
  },

  createStrategy: (name) =>
    request("/api/v1/strategies", {
      method: "POST",
      body: JSON.stringify({ name }),
    }),

  deleteStrategy: (name) =>
    request(`/api/v1/strategies/${encodeURIComponent(name)}`, {
      method: "DELETE",
    }),
};
