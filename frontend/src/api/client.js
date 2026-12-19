/**
 * Zero-Trust API client communicating with FastAPI backend.
 * Stores short-lived JWTs strictly in module RAM (never localStorage/sessionStorage).
 */

import { t } from "../locales";

let accessToken = null;
let tokenExpiresAt = 0;
let tokenRequestPromise = null;
let forbiddenHandler = null;
let unauthorizedHandler = null;
let restrictedHandler = null;
let isSessionExpired = false;
let isAccountRestricted = false;
let hasHandledSessionExpired = false;
let marketSymbolsCache = null;
let marketSymbolsPromise = null;

const INIT_DATA_CACHE_KEY = "tg_init_data_cache_v1";

const urlSafeDecode = (val) => {
  try {
    return decodeURIComponent(String(val).replace(/\+/g, "%20"));
  } catch (e) {
    return String(val);
  }
};

const parseTelegramParams = (rawQuery) => {
  const params = {};
  const cleaned = String(rawQuery || "").replace(/^[?#]/, "");
  if (!cleaned) return params;
  for (const part of cleaned.split("&")) {
    if (!part) continue;
    const eqIdx = part.indexOf("=");
    const key = urlSafeDecode(eqIdx === -1 ? part : part.slice(0, eqIdx));
    const value = eqIdx === -1 ? "" : urlSafeDecode(part.slice(eqIdx + 1));
    params[key] = value;
  }
  return params;
};

const extractTgWebAppDataFromUrl = () => {
  if (typeof window === "undefined") return "";
  const hashData = parseTelegramParams(window.location.hash).tgWebAppData;
  if (typeof hashData === "string" && hashData.trim().length > 0) {
    return hashData.trim();
  }
  const searchData = parseTelegramParams(window.location.search).tgWebAppData;
  if (typeof searchData === "string" && searchData.trim().length > 0) {
    return searchData.trim();
  }
  return "";
};

export const getInitData = () => {
  if (typeof window !== "undefined") {
    if (window.Telegram?.WebApp) {
      try {
        window.Telegram.WebApp.ready?.();
      } catch (e) {
        // Ignore WebApp ready errors on older hosts
      }
      const sdkData = window.Telegram.WebApp.initData;
      if (typeof sdkData === "string" && sdkData.trim().length > 0) {
        const cleanSdk = sdkData.trim();
        try {
          window.sessionStorage?.setItem(INIT_DATA_CACHE_KEY, cleanSdk);
        } catch (e) {
          // Ignore storage quota/privacy mode errors
        }
        return cleanSdk;
      }
    }

    // Fallback when telegram-web-app.js CDN is blocked/slow (e.g. restricted networks): read #tgWebAppData directly
    const urlData = extractTgWebAppDataFromUrl();
    if (urlData) {
      try {
        window.sessionStorage?.setItem(INIT_DATA_CACHE_KEY, urlData);
      } catch (e) {
        // Ignore storage errors
      }
      return urlData;
    }

    // Fallback across WebView reloads when hash fragment is dropped
    try {
      const tgSessionRaw = window.sessionStorage?.getItem("__telegram__initParams");
      if (tgSessionRaw) {
        const parsedTgSession = JSON.parse(tgSessionRaw);
        if (typeof parsedTgSession?.tgWebAppData === "string" && parsedTgSession.tgWebAppData.trim().length > 0) {
          return parsedTgSession.tgWebAppData.trim();
        }
      }
      const cachedData = window.sessionStorage?.getItem(INIT_DATA_CACHE_KEY);
      if (typeof cachedData === "string" && cachedData.trim().length > 0) {
        return cachedData.trim();
      }
    } catch (e) {
      // Ignore storage access/JSON errors
    }
  }
  return typeof import.meta !== "undefined" && import.meta.env?.DEV ? "DEV_MOCK_USER" : "";
};

export const getTelegramUserProfile = () => {
  try {
    const sdkUser = typeof window !== "undefined" ? window.Telegram?.WebApp?.initDataUnsafe?.user : null;
    if (sdkUser) return sdkUser;
    const rawInit = getInitData();
    if (!rawInit || rawInit === "DEV_MOCK_USER") return null;
    const rawUserJson = parseTelegramParams(rawInit).user;
    return rawUserJson ? JSON.parse(rawUserJson) : null;
  } catch (e) {
    return null;
  }
};

const clearSessionToken = () => {
  accessToken = null;
  tokenExpiresAt = 0;
};

const createSessionExpiredError = (detail) => {
  const err = new Error(detail || t("errors.sessionExpired"));
  err.status = 401;
  err.isSessionExpired = true;
  return err;
};

const clearCachedSessionState = () => {
  clearSessionToken();
  marketSymbolsCache = null;
  marketSymbolsPromise = null;
  if (typeof window !== "undefined") {
    try {
      window.sessionStorage?.removeItem(INIT_DATA_CACHE_KEY);
      window.sessionStorage?.removeItem("__telegram__initParams");
    } catch (e) {
      // Ignore storage access errors
    }
  }
};

const handleSessionExpired = (detail = t("errors.sessionExpired")) => {
  isSessionExpired = true;
  clearCachedSessionState();

  const message = t("errors.sessionExpired");
  if (!hasHandledSessionExpired) {
    hasHandledSessionExpired = true;
    if (typeof unauthorizedHandler === "function") {
      try {
        unauthorizedHandler(message);
      } catch (e) {
        // Ignore UI callback errors
      }
    }

    const tgWebApp = typeof window !== "undefined" ? window.Telegram?.WebApp : null;
    if (tgWebApp) {
      const closeWebApp = () => {
        if (typeof tgWebApp.close === "function") {
          try {
            tgWebApp.close();
          } catch (e) {
            // Ignore close failures outside Telegram WebView
          }
        }
      };

      if (typeof tgWebApp.showAlert === "function") {
        try {
          tgWebApp.showAlert(message, closeWebApp);
        } catch (e) {
          closeWebApp();
        }
      } else {
        closeWebApp();
      }
    }
  }

  return createSessionExpiredError(detail || message);
};

const createAccountRestrictedError = (detail) => {
  const err = new Error(detail || t("errors.accountRestrictedMessage"));
  err.status = 403;
  err.code = "ACCOUNT_RESTRICTED";
  return err;
};

const handleAccountRestricted = (detail) => {
  isAccountRestricted = true;
  clearSessionToken();
  const message = detail || t("errors.accountRestrictedMessage");
  if (typeof restrictedHandler === "function") {
    try {
      restrictedHandler(message);
    } catch (e) {
      // Ignore UI callback errors
    }
  }
  return createAccountRestrictedError(message);
};

const ensureAccessToken = async (forceRefresh = false) => {
  if (isAccountRestricted) {
    throw createAccountRestrictedError();
  }
  // Circuit breaker: halt all further backend auth calls once initData fails with 401
  if (isSessionExpired) {
    throw createSessionExpiredError();
  }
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
      let errCode = null;
      try {
        const errJson = await res.json();
        detail = errJson.detail || errJson.message || detail;
        errCode = errJson.code || errJson.details?.code || null;
      } catch (e) {
        // Non-JSON response
      }
      if (res.status === 401) {
        throw handleSessionExpired(detail);
      }
      if (errCode === "ACCOUNT_RESTRICTED") {
        throw handleAccountRestricted(detail);
      }
      const err = new Error(detail);
      err.status = res.status;
      if (errCode) err.code = errCode;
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

const compressImageForUpload = async (file, maxDimension = 1600, maxDirectBytes = 750 * 1024) => {
  if (!file || typeof window === "undefined" || typeof document === "undefined") return file;
  if (!String(file.type || "").startsWith("image/") || file.size <= maxDirectBytes) {
    return file;
  }

  try {
    const objectUrl = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error("Image decode failed"));
        el.src = objectUrl;
      });
      const srcW = img.naturalWidth || img.width;
      const srcH = img.naturalHeight || img.height;
      if (!srcW || !srcH) return file;

      const scale = Math.min(1, maxDimension / Math.max(srcW, srcH));
      const dstW = Math.max(1, Math.round(srcW * scale));
      const dstH = Math.max(1, Math.round(srcH * scale));
      const canvas = document.createElement("canvas");
      canvas.width = dstW;
      canvas.height = dstH;
      const ctx = canvas.getContext("2d");
      if (!ctx) return file;
      ctx.drawImage(img, 0, 0, dstW, dstH);

      const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
      if (!blob || blob.size >= file.size) return file;
      const cleanName = (file.name || "receipt").replace(/\.[^.]+$/, "") + ".jpg";
      return new File([blob], cleanName, { type: "image/jpeg" });
    } finally {
      URL.revokeObjectURL(objectUrl);
    }
  } catch (e) {
    return file;
  }
};

const extractErrorPayload = async (response) => {
  if (response.status === 413) {
    return { detail: t("errors.payloadTooLarge"), code: null };
  }
  let errorDetail = t("errors.serverError", { status: response.status });
  let errorCode = null;
  try {
    const errJson = await response.json();
    errorDetail = errJson.detail || errJson.message || errorDetail;
    errorCode = errJson.code || errJson.details?.code || null;
  } catch (e) {
    // Non-JSON response
  }
  return { detail: errorDetail, code: errorCode };
};

const interceptResponse = async (response, endpoint, hasRetriedAuth, retryFn) => {
  if (response.status === 401) {
    if (!hasRetriedAuth && !isSessionExpired) {
      clearSessionToken();
      await ensureAccessToken(true);
      return { retried: true, value: await retryFn() };
    }
    const { detail: errorDetail } = await extractErrorPayload(response);
    throw handleSessionExpired(errorDetail);
  }

  if (!response.ok) {
    const { detail: errorDetail, code: errorCode } = await extractErrorPayload(response);
    if (errorCode === "ACCOUNT_RESTRICTED") {
      throw handleAccountRestricted(errorDetail);
    }
    if (response.status === 403 && typeof forbiddenHandler === "function") {
      forbiddenHandler(endpoint, errorDetail);
    }
    const err = new Error(errorDetail);
    err.status = response.status;
    if (errorCode) err.code = errorCode;
    throw err;
  }

  return { retried: false, response };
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

  const result = await interceptResponse(response, endpoint, hasRetriedAuth, () =>
    request(endpoint, options, true)
  );
  return result.retried ? result.value : response.json();
};

export const api = {
  setOnForbidden: (handler) => {
    forbiddenHandler = typeof handler === "function" ? handler : null;
  },

  setOnUnauthorized: (handler) => {
    unauthorizedHandler = typeof handler === "function" ? handler : null;
  },

  setOnRestricted: (handler) => {
    restrictedHandler = typeof handler === "function" ? handler : null;
  },

  isSessionExpired: () => isSessionExpired,

  getAccessToken: (forceRefresh = false) => ensureAccessToken(forceRefresh),

  clearSessionToken,

  fetchAuthorizedBlobUrl: async (endpoint, hasRetriedAuth = false) => {
    const token = await ensureAccessToken(false);
    const response = await fetch(endpoint, {
      headers: { Authorization: `Bearer ${token}` },
    });
    const result = await interceptResponse(response, endpoint, hasRetriedAuth, () =>
      api.fetchAuthorizedBlobUrl(endpoint, true)
    );
    if (result.retried) {
      return result.value;
    }
    const blob = await response.blob();
    return URL.createObjectURL(blob);
  },

  getBootstrap: () => request("/api/v1/bootstrap"),

  getMe: () => request("/api/v1/auth/me"),

  acceptTos: () => request("/api/v1/users/accept-tos", { method: "POST" }),

  getPairs: (signal = null) => request("/api/v1/pairs", signal ? { signal } : {}),

  getMarketSymbols: async (forceRefresh = false) => {
    if (!forceRefresh && Array.isArray(marketSymbolsCache)) {
      return marketSymbolsCache;
    }
    if (!forceRefresh && marketSymbolsPromise) {
      return marketSymbolsPromise;
    }
    marketSymbolsPromise = request("/api/v1/market/symbols")
      .then((res) => {
        const list = Array.isArray(res?.symbols) ? res.symbols : [];
        marketSymbolsCache = list;
        return list;
      })
      .finally(() => {
        marketSymbolsPromise = null;
      });
    return marketSymbolsPromise;
  },

  getResilienceScanner: () => request("/api/v1/market/resilience"),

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

  analyzeResilience: (timeframe = "1w") =>
    request(`/api/v1/ai/analyze-resilience?timeframe=${encodeURIComponent(timeframe)}`, {
      method: "POST",
    }),

  getMarketStreamUrl: (symbol, timeframe = "15m") => {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const params = new URLSearchParams({
      symbol,
      timeframe,
    });
    return `${proto}//${window.location.host}/api/v1/market/stream?${params.toString()}`;
  },

  submitVipPayment: async (
    planDuration,
    file,
    paymentType = "VIP_SUBSCRIPTION",
    tokenPackId = null,
    quantity = null
  ) => {
    const uploadFile = await compressImageForUpload(file);
    const formData = new FormData();
    formData.append("payment_type", paymentType);
    if (planDuration !== null && planDuration !== undefined) {
      formData.append("plan_duration", String(planDuration));
    }
    if (tokenPackId !== null && tokenPackId !== undefined) {
      formData.append("token_pack_id", String(tokenPackId));
    }
    if (quantity !== null && quantity !== undefined) {
      formData.append("quantity", String(quantity));
    }
    formData.append("file", uploadFile);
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

  addAdminUserTokens: (userId, payloadOrAmount) => {
    const body =
      typeof payloadOrAmount === "object" && payloadOrAmount !== null
        ? payloadOrAmount
        : { amount: payloadOrAmount };
    return request(`/api/v1/admin/users/${userId}/tokens`, {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  sendAppBroadcast: (message) =>
    request("/api/v1/admin/broadcast/app", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),

  sendBotBroadcast: (message) =>
    request("/api/v1/admin/broadcast/bot", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),

  getAdminTokenPlans: () => request("/api/v1/admin/token-plans"),

  updateAdminTokenPlans: (plans) =>
    request("/api/v1/admin/token-plans", {
      method: "PUT",
      body: JSON.stringify({ plans }),
    }),

  deleteTrade: (tradeId) =>
    request(`/api/v1/trades/${tradeId}`, {
      method: "DELETE",
    }),

  uploadTradeChart: async (tradeId, file) => {
    const uploadFile = await compressImageForUpload(file);
    const formData = new FormData();
    formData.append("file", uploadFile);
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

  createPortfolio: (payload) =>
    request("/api/v1/portfolios/", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  updatePortfolio: (portfolioId, payload) =>
    request(`/api/v1/portfolios/${portfolioId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  activatePortfolioItem: (itemId, realizedEntryPrice) =>
    request(`/api/v1/portfolios/items/${itemId}/activate`, {
      method: "PATCH",
      body: JSON.stringify({ realizedEntryPrice }),
    }),

  getPortfolios: () => request("/api/v1/portfolios/"),

  getPortfolioDetail: (portfolioId) => request(`/api/v1/portfolios/${portfolioId}`),

  runBacktest: (payload) =>
    request("/api/v1/trade/backtest", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  buildStrategy: (payload) =>
    request("/api/v1/trade/strategy/build", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  sendStrategySupport: (payload) =>
    request("/api/v1/trade/strategy/support", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAlertPreferences: () => request("/api/v1/alerts/preferences"),

  patchAlertPreference: (key, value) =>
    request("/api/v1/alerts/preferences", {
      method: "PATCH",
      body: JSON.stringify({ key, value: Boolean(value) }),
    }),

  getAdminAlertsConfig: () => request("/api/v1/admin/alerts/config"),

  patchAdminAlertsConfig: (patch) =>
    request("/api/v1/admin/alerts/config", {
      method: "PATCH",
      body: JSON.stringify(patch),
    }),

  sendAdminTestAlert: (featureKey) =>
    request("/api/v1/admin/alerts/test", {
      method: "POST",
      body: JSON.stringify({ feature_key: featureKey }),
    }),
};
