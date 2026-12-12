import { normalizeApiBase, preferencesPutBody } from "./alertsView.js";
import { SESSION_STORAGE_KEY, sessionTokenFrom } from "./socialView.js";

export const NETWORK_ERROR = "Can't reach the server right now. Check your connection and try again.";

export const GENERIC_ERROR = "Something went wrong. Try again.";

const CODE_FALLBACKS = {
  not_found: "We couldn't find that. Please try again.",
  bad_request: "That didn't work. Please try again.",
  rate_limited: "Lots of requests right now. Wait a moment and try again.",
  data_unavailable: "This information isn't available yet. Check back a little later.",
  server_error: GENERIC_ERROR,
};

// Today's errors are {"detail": string}. Newer errors add "code".
// A 5xx with no string code is the Vite proxy (or a dead server), not a real error body.
export function messageForHttpError(status, body) {
  const statusCode = Number(status);
  const is5xx = statusCode >= 500 && statusCode <= 599;
  const record = body && typeof body === "object" && !Array.isArray(body) ? body : null;
  const detail = record && typeof record.detail === "string" ? record.detail.trim() : "";
  const code = record && typeof record.code === "string" ? record.code.trim() : "";
  if (is5xx && !code) {
    return { message: NETWORK_ERROR, network: true, specific: false };
  }
  if (detail) {
    return { message: detail, network: false, specific: true };
  }
  if (is5xx && code) {
    return { message: GENERIC_ERROR, network: false, specific: true };
  }
  if (code && Object.prototype.hasOwnProperty.call(CODE_FALLBACKS, code)) {
    return { message: CODE_FALLBACKS[code], network: false, specific: true };
  }
  return { message: GENERIC_ERROR, network: false, specific: false };
}

function errorFromResponse(status, body) {
  const resolved = messageForHttpError(status, body);
  const error = new Error(resolved.message);
  error.status = status;
  error.network = resolved.network;
  error.specific = resolved.specific;
  const code = body && typeof body === "object" && !Array.isArray(body) && typeof body.code === "string"
    ? body.code.trim()
    : "";
  if (code) error.code = code;
  return error;
}

let memorySession = "";

function readStoredSession() {
  try {
    if (typeof localStorage === "undefined" || !localStorage) return "";
    const value = localStorage.getItem(SESSION_STORAGE_KEY);
    return typeof value === "string" ? value.trim() : "";
  } catch (_err) {
    return "";
  }
}

function localStorageAvailable() {
  try {
    return typeof localStorage !== "undefined"
      && Boolean(localStorage)
      && typeof localStorage.getItem === "function"
      && typeof localStorage.setItem === "function";
  } catch (_err) {
    return false;
  }
}

// The token lives in localStorage. A private visit that blocks storage keeps
// the token in memory until the page closes.
export function getSessionToken() {
  if (localStorageAvailable()) {
    memorySession = readStoredSession();
    return memorySession;
  }
  return memorySession;
}

export function setSessionToken(token) {
  memorySession = typeof token === "string" ? token.trim() : "";
  try {
    if (!localStorageAvailable()) return memorySession;
    if (memorySession) localStorage.setItem(SESSION_STORAGE_KEY, memorySession);
    else localStorage.removeItem(SESSION_STORAGE_KEY);
  } catch (_err) {
    // The session still applies for this visit.
  }
  return memorySession;
}

export function clearSessionToken() {
  return setSessionToken("");
}

function authHeaders() {
  const token = getSessionToken();
  if (!token) return {};
  return { Authorization: `Bearer ${token}` };
}

function readViteApiUrl() {
  try {
    const value = import.meta.env && import.meta.env.VITE_API_URL;
    return typeof value === "string" ? value : "";
  } catch (_err) {
    return "";
  }
}

// A hosted origin when VITE_API_URL is set. Blank falls back to the Vite /api proxy.
export function webApiBase(configured = readViteApiUrl()) {
  return normalizeApiBase(configured) || "/api";
}

async function request(path, options = {}) {
  const base = webApiBase();
  let response;
  try {
    response = await fetch(`${base}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(),
        ...(options.headers || {}),
      },
    });
  } catch (_err) {
    const error = new Error(NETWORK_ERROR);
    error.network = true;
    error.specific = false;
    throw error;
  }

  if (!response.ok) {
    let body = null;
    try {
      body = await response.json();
    } catch (_err) {
      body = null;
    }
    throw errorFromResponse(response.status, body);
  }
  return response.json();
}

export function getHealth() {
  return request("/health");
}

export function onboard(interests) {
  return request("/onboarding", {
    method: "POST",
    body: JSON.stringify({ interests }),
  });
}

export function getInterestPills() {
  return request("/interests/pills");
}

export function getUserInterests(userId) {
  const id = encodeURIComponent(userId == null ? "" : String(userId));
  return request(`/users/${id}/interests`);
}

export function updateUserInterests(userId, interests) {
  const id = encodeURIComponent(userId == null ? "" : String(userId));
  return request(`/users/${id}/interests`, {
    method: "PUT",
    body: JSON.stringify({ interests: Array.isArray(interests) ? interests : [] }),
  });
}

export function getCards(userId, limit = 10) {
  const params = new URLSearchParams({ user_id: userId, limit: String(limit) });
  return request(`/cards?${params.toString()}`);
}

const DISCOVER_LIKE_FIELDS = [
  "company_name",
  "logo_url",
  "current_price",
  "price_change_percent",
  "short_description",
];

export function likeCompany(userId, ticker, source, hints) {
  const body = { user_id: userId, ticker };
  if (source) body.source = source;
  if (hints && typeof hints === "object") {
    for (const key of DISCOVER_LIKE_FIELDS) {
      if (!Object.prototype.hasOwnProperty.call(hints, key)) continue;
      const value = hints[key];
      if (value === null || typeof value === "undefined") continue;
      body[key] = value;
    }
  }
  return request("/like", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export function unlikeCompany(userId, ticker) {
  return request("/unlike", {
    method: "POST",
    body: JSON.stringify({ user_id: userId, ticker }),
  });
}

export function dislikeCompany(userId, ticker) {
  return request("/dislike", {
    method: "POST",
    body: JSON.stringify({ user_id: userId, ticker }),
  });
}

export function getMatches(userId) {
  const params = new URLSearchParams({ user_id: userId });
  return request(`/matches?${params.toString()}`);
}

export function getUpdates(userId) {
  const params = new URLSearchParams({ user_id: userId });
  return request(`/updates?${params.toString()}`);
}

function collectionsParams(userId, interest, pill) {
  let id = userId;
  let interestValue = interest;
  let pillValue = pill;
  if (userId && typeof userId === "object") {
    id = userId.userId != null ? userId.userId : userId.user_id;
    interestValue = userId.interest;
    pillValue = userId.pill;
  }
  const params = new URLSearchParams({ user_id: id == null ? "" : String(id) });
  if (typeof interestValue === "string" && interestValue) params.set("interest", interestValue);
  if (typeof pillValue === "string" && pillValue) params.set("pill", pillValue);
  return params;
}

export function getCollections(userId, interest, pill) {
  return request(`/collections?${collectionsParams(userId, interest, pill).toString()}`);
}

export function markAlertsSeen(userId) {
  return request("/alerts/seen", {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });
}

export function discoverSearch(query, userId, limit = 8) {
  const params = new URLSearchParams();
  params.set("q", query == null ? "" : String(query));
  params.set("limit", String(limit));
  if (typeof userId === "string" && userId.trim()) params.set("user_id", userId.trim());
  return request(`/discover/search?${params.toString()}`);
}

export function discoverBarcode(code, userId) {
  const params = new URLSearchParams();
  if (typeof userId === "string" && userId.trim()) params.set("user_id", userId.trim());
  const path = `/discover/barcode/${encodeURIComponent(code == null ? "" : String(code))}`;
  const query = params.toString();
  return request(query ? `${path}?${query}` : path);
}

export function getNotificationPreferences(userId) {
  const params = new URLSearchParams({ user_id: userId == null ? "" : String(userId) });
  return request(`/notifications/preferences?${params.toString()}`);
}

export function putNotificationPreferences(userId, patch) {
  return request("/notifications/preferences", {
    method: "PUT",
    body: JSON.stringify(preferencesPutBody(userId, patch)),
  });
}

// Resolves without a request when no token is available. Never asks for permission.
export function registerPushToken(userId, expoPushToken) {
  const user = typeof userId === "string" ? userId.trim() : "";
  const token = typeof expoPushToken === "string" ? expoPushToken.trim() : "";
  if (!user || !token) {
    return Promise.resolve({ ok: true, user_id: user, registered: false });
  }
  return request("/notifications/register", {
    method: "POST",
    body: JSON.stringify({ user_id: user, expo_push_token: token }),
  });
}

async function storeSession(data) {
  const token = sessionTokenFrom(data);
  if (token) setSessionToken(token);
  return data;
}

export function socialRegister(body) {
  return request("/social/register", {
    method: "POST",
    body: JSON.stringify(body || {}),
  }).then(storeSession);
}

export function socialLogin(body) {
  return request("/social/login", {
    method: "POST",
    body: JSON.stringify(body || {}),
  }).then(storeSession);
}

export async function socialLogout() {
  try {
    const data = await request("/social/logout", {
      method: "POST",
      body: JSON.stringify({}),
    });
    clearSessionToken();
    return data && typeof data === "object" ? data : { ok: true };
  } catch (err) {
    if (err && (err.status === 404 || err.status === 401)) {
      clearSessionToken();
      return { ok: true };
    }
    throw err;
  }
}

export function socialMe() {
  return request("/social/me");
}

export function socialUpdateMe(body) {
  return request("/social/me", {
    method: "PUT",
    body: JSON.stringify(body || {}),
  });
}

export function searchUsers(query) {
  const params = new URLSearchParams({ q: query == null ? "" : String(query) });
  return request(`/users/search?${params.toString()}`);
}

export function requestFriend(body) {
  return request("/friends/request", {
    method: "POST",
    body: JSON.stringify(body || {}),
  });
}

export function acceptFriend(body) {
  return request("/friends/accept", {
    method: "POST",
    body: JSON.stringify(body || {}),
  });
}

export function declineFriend(body) {
  return request("/friends/decline", {
    method: "POST",
    body: JSON.stringify(body || {}),
  });
}

export function getFriends() {
  return request("/friends");
}

export function getSocialFeed(limit = 30) {
  const params = new URLSearchParams({ limit: String(limit) });
  return request(`/social/feed?${params.toString()}`);
}

export function getShareStock(ticker) {
  const symbol = encodeURIComponent(ticker == null ? "" : String(ticker).trim());
  return request(`/social/share/stock/${symbol}`);
}

export function getMessages(withUserId, limit = 50) {
  const params = new URLSearchParams({ limit: String(limit) });
  if (withUserId) params.set("with_user_id", String(withUserId));
  return request(`/social/messages?${params.toString()}`);
}

export function sendMessage(body) {
  return request("/social/messages", {
    method: "POST",
    body: JSON.stringify(body || {}),
  });
}
