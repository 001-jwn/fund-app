// Same file in frontend/src and mobile. Keep the two copies identical.
// Pure helpers for @handle accounts, friends, the opt-in feed, messages,
// and shareable stock cards. No network, no storage, and no image fetches.

export const SESSION_STORAGE_KEY = "fund_session_token";

export const HANDLE_PATTERN = /^[a-z0-9_]{3,24}$/;

export const SHARE_CODE_SIZE = 21;

export const SOCIAL_UNAVAILABLE = "Social isn't available right now. Your interests and matches are still here.";

export const HANDLE_REQUIRED = "Enter a handle.";

export const HANDLE_INVALID = "Use 3-24 letters, numbers, or underscores.";

export const PASSWORD_INVALID = "Use at least 6 characters.";

export const SOCIAL_COPY = {
  screenTitle: "Social",
  accountTitle: "Account & Social",
  claimMode: "Claim @handle",
  signInMode: "Sign in",
  claimButton: "Claim @handle",
  signInButton: "Sign in",
  signOut: "Sign out",
  shareLikes: "Share my likes with friends",
  shareLikesHelp: "Off unless you turn this on. Friends only see stocks you like.",
  shareHandle: "Share @handle",
  signedOutBody: "A @handle keeps the interests and matches already on this device. Friends and messages stay off until you opt in.",
  signedOutAction: "Claim @handle / Sign in",
  feedEmpty: "No friend likes yet. When a friend shares their likes, stocks show up here.",
  friendsEmpty: "Search for someone by @handle.",
  searchEmpty: "No one found with that handle.",
  messagesEmpty: "No messages yet. Open a friend and say hello.",
  feed: "Feed",
  friends: "Friends",
  messages: "Messages",
  incoming: "Incoming requests",
  outgoing: "Outgoing requests",
  friendsHeading: "Friends",
  searchPlaceholder: "Search by @handle",
  searchButton: "Search",
  addFriend: "Add friend",
  accept: "Accept",
  decline: "Decline",
  requested: "Requested",
  message: "Message",
  remove: "Remove",
  displayName: "Display name",
  handle: "Handle",
  password: "Password",
  save: "Save",
  close: "Close",
  tryAgain: "Try again",
  checkingAccount: "Checking your account...",
  shareSheetTitle: "Share stock card",
  sendToFriend: "Send to a friend",
  notePlaceholder: "Add a short note",
  tickerPlaceholder: "Ticker (optional)",
  messagePlaceholder: "Write a message",
  shareLink: "Share link",
  shareCodeLabel: "Share code",
  showCode: "Show this code in person.",
  sent: "Sent.",
  copied: "Link copied.",
  shared: "Shared.",
  noFriends: "When you have friends, you can send this card in a message.",
  signInToSend: "Sign in to send this card to a friend.",
  back: "Back",
  send: "Send",
  loading: "Loading...",
};

const FRIEND_STATUSES = new Set(["none", "pending_outgoing", "pending_incoming", "friends"]);

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const TICKER_PATTERN = /^[A-Za-z][A-Za-z0-9]{0,4}(?:[.-][A-Za-z0-9]{1,2})?$/;

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

export function normalizeHandle(value) {
  if (typeof value !== "string") return "";
  let text = value.trim().toLowerCase();
  while (text.startsWith("@")) text = text.slice(1);
  return text;
}

export function validateHandle(value) {
  const handle = normalizeHandle(value);
  if (!handle) return { ok: false, handle: "", message: HANDLE_REQUIRED };
  if (!HANDLE_PATTERN.test(handle)) return { ok: false, handle, message: HANDLE_INVALID };
  return { ok: true, handle, message: "" };
}

export function validatePassword(value) {
  const password = typeof value === "string" ? value : "";
  if (password.length < 6) return { ok: false, message: PASSWORD_INVALID };
  return { ok: true, message: "" };
}

export function displayHandle(value) {
  const handle = normalizeHandle(value);
  return handle ? `@${handle}` : "";
}

export function normalizeTicker(value) {
  if (typeof value !== "string") return "";
  const text = value.trim().toUpperCase();
  if (!text || !TICKER_PATTERN.test(text)) return "";
  return text;
}

function safeOrigin(origin) {
  if (typeof origin !== "string") return "";
  const text = origin.trim().replace(/\/+$/, "");
  if (!/^https?:\/\//i.test(text)) return "";
  if (/[\s\u0000-\u001f]/.test(text)) return "";
  return text;
}

function safeSharePath(value) {
  if (typeof value !== "string") return "";
  const text = value.trim();
  if (!text.startsWith("/") || text.startsWith("//")) return "";
  if (/[\s\u0000-\u001f]/.test(text)) return "";
  return text;
}

export function buildStockShareUrl(origin, ticker, sharePath) {
  const symbol = normalizeTicker(ticker);
  const path = safeSharePath(sharePath) || (symbol ? `/share/stock/${encodeURIComponent(symbol)}` : "");
  if (!path) return "";
  const base = safeOrigin(origin);
  return base ? `${base}${path}` : path;
}

export function buildProfileShareText(handle, origin) {
  const check = validateHandle(handle);
  if (!check.ok) return "";
  const mention = `@${check.handle}`;
  const base = safeOrigin(origin);
  if (!base) return `Find me on fun(d) as ${mention}`;
  return `Find me on fun(d) as ${mention} ${base}/?profile=${encodeURIComponent(check.handle)}`;
}

export function readShareTicker(input) {
  let pathname = "";
  let search = "";
  if (typeof input === "string") {
    const text = input.trim();
    if (!text) return "";
    try {
      const url = new URL(text, "http://fund.local");
      pathname = url.pathname;
      search = url.search;
    } catch (_err) {
      return "";
    }
  } else if (input && typeof input === "object") {
    if (!input.pathname && !input.search && typeof input.href === "string") {
      return readShareTicker(input.href);
    }
    pathname = typeof input.pathname === "string" ? input.pathname : "";
    search = typeof input.search === "string" ? input.search : "";
  } else {
    return "";
  }
  const params = new URLSearchParams(search.startsWith("?") ? search.slice(1) : search);
  const fromQuery = normalizeTicker(params.get("share_stock") || "");
  if (fromQuery) return fromQuery;
  const match = /\/share\/stock\/([^/?#]+)\/?$/.exec(pathname);
  if (!match) return "";
  let decoded = match[1];
  try {
    decoded = decodeURIComponent(decoded);
  } catch (_err) {
    return "";
  }
  return normalizeTicker(decoded);
}

function timeMs(value) {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (value instanceof Date) {
    const ms = value.getTime();
    return Number.isFinite(ms) ? ms : null;
  }
  if (typeof value === "string" && value.trim()) {
    const ms = Date.parse(value);
    return Number.isFinite(ms) ? ms : null;
  }
  return null;
}

export function formatRelativeTime(value, now) {
  const then = timeMs(value);
  if (then === null) return "";
  const clock = timeMs(now);
  const current = clock === null ? Date.now() : clock;
  const delta = Math.max(0, current - then);
  const minute = 60 * 1000;
  const hour = 60 * minute;
  const day = 24 * hour;
  if (delta < minute) return "Just now";
  if (delta < hour) return `${Math.floor(delta / minute)}m ago`;
  if (delta < day) return `${Math.floor(delta / hour)}h ago`;
  if (delta < 7 * day) return `${Math.floor(delta / day)}d ago`;
  const date = new Date(then);
  return `${MONTHS[date.getUTCMonth()]} ${date.getUTCDate()}`;
}

export function socialFailure(err) {
  const record = err && typeof err === "object" ? err : null;
  const unavailable = Boolean(record && (record.network || record.status === 404));
  if (unavailable) return { unavailable: true, message: SOCIAL_UNAVAILABLE };
  const message = record && typeof record.message === "string" && record.message.trim()
    ? record.message.trim()
    : "Something went wrong. Try again.";
  return { unavailable: false, message };
}

export function profileFromSession(payload) {
  if (!payload || typeof payload !== "object") return null;
  const source = payload.profile && typeof payload.profile === "object" ? payload.profile : payload;
  const check = validateHandle(source.handle);
  if (!check.ok) return null;
  return {
    user_id: typeof source.user_id === "string" ? source.user_id : "",
    handle: check.handle,
    display_name: textOf(source.display_name),
    share_activity: source.share_activity === true,
    created_at: typeof source.created_at === "string" ? source.created_at : "",
  };
}

export function sessionTokenFrom(payload) {
  if (!payload || typeof payload !== "object") return "";
  return typeof payload.session_token === "string" ? payload.session_token.trim() : "";
}

export function accountForm(input) {
  const source = input && typeof input === "object" ? input : {};
  const handleCheck = validateHandle(source.handle);
  const passwordCheck = validatePassword(source.password);
  const password = typeof source.password === "string" ? source.password : "";
  if (!handleCheck.ok || !passwordCheck.ok) {
    return {
      ok: false,
      handle: handleCheck.handle,
      handleMessage: handleCheck.message,
      passwordMessage: passwordCheck.message,
      body: null,
    };
  }
  if (source.mode === "login") {
    return {
      ok: true,
      handle: handleCheck.handle,
      handleMessage: "",
      passwordMessage: "",
      body: { handle: handleCheck.handle, password },
    };
  }
  const body = { handle: handleCheck.handle, password };
  const name = textOf(source.displayName !== undefined ? source.displayName : source.display_name);
  if (name) body.display_name = name;
  const userId = textOf(source.userId !== undefined ? source.userId : source.user_id);
  if (userId) body.user_id = userId;
  return {
    ok: true,
    handle: handleCheck.handle,
    handleMessage: "",
    passwordMessage: "",
    body,
  };
}

export function profilePatch(input) {
  const source = input && typeof input === "object" ? input : {};
  const body = {};
  if (typeof source.display_name === "string") body.display_name = source.display_name.trim();
  if (typeof source.share_activity === "boolean") body.share_activity = source.share_activity;
  return body;
}

function friendStatus(value) {
  return FRIEND_STATUSES.has(value) ? value : "none";
}

function friendRow(row) {
  if (!row || typeof row !== "object") return null;
  const check = validateHandle(row.handle);
  if (!check.ok) return null;
  return {
    request_id: textOf(row.request_id),
    user_id: textOf(row.user_id),
    handle: check.handle,
    display_name: textOf(row.display_name),
    share_activity: row.share_activity === true,
    since: textOf(row.since),
    friendship_status: friendStatus(row.friendship_status),
  };
}

export function userSearchResults(payload) {
  const users = payload && Array.isArray(payload.users) ? payload.users : [];
  return users.map(friendRow).filter(Boolean);
}

export function searchQuery(value) {
  if (typeof value !== "string") return "";
  const trimmed = value.trim();
  if (!trimmed) return "";
  if (/^@?[a-z0-9_]+$/i.test(trimmed)) return normalizeHandle(trimmed);
  return trimmed;
}

export function friendLists(payload) {
  const source = payload && typeof payload === "object" ? payload : {};
  const clean = (list) => (Array.isArray(list) ? list.map(friendRow).filter(Boolean) : []);
  return {
    friends: clean(source.friends),
    incoming: clean(source.incoming_requests),
    outgoing: clean(source.outgoing_requests),
  };
}

export function friendRequestBody(input) {
  const source = input && typeof input === "object" ? input : { handle: input };
  const handleCheck = validateHandle(source.handle);
  if (handleCheck.ok) return { ok: true, body: { handle: handleCheck.handle }, message: "" };
  const target = textOf(source.target_user_id || source.user_id);
  if (target) return { ok: true, body: { target_user_id: target }, message: "" };
  return { ok: false, body: null, message: handleCheck.message || HANDLE_REQUIRED };
}

export function friendReplyBody(input) {
  const source = input && typeof input === "object" ? input : {};
  const requestId = textOf(source.request_id);
  if (requestId) return { ok: true, body: { request_id: requestId }, message: "" };
  const handleCheck = validateHandle(source.handle);
  if (handleCheck.ok) return { ok: true, body: { handle: handleCheck.handle }, message: "" };
  return { ok: false, body: null, message: "Choose a request to update." };
}

export function stockPreviewFrom(...parts) {
  const merged = {};
  const keys = [
    "ticker",
    "company_name",
    "short_name",
    "logo_url",
    "current_price",
    "price_change_percent",
    "price_available",
    "brand_name",
    "parent_name",
    "short_description",
    "share_url_path",
  ];
  for (const part of parts) {
    if (!part || typeof part !== "object") continue;
    for (const key of keys) {
      const value = part[key];
      if (value == null || value === "") continue;
      if (merged[key] == null || merged[key] === "") merged[key] = value;
    }
  }
  const ticker = normalizeTicker(merged.ticker);
  if (!ticker) return null;
  const company = textOf(merged.company_name) || textOf(merged.brand_name) || textOf(merged.parent_name) || ticker;
  return {
    ticker,
    company_name: company,
    short_name: textOf(merged.short_name) || company,
    logo_url: textOf(merged.logo_url),
    short_description: textOf(merged.short_description),
    current_price: merged.current_price == null ? null : merged.current_price,
    price_change_percent: merged.price_change_percent == null ? null : merged.price_change_percent,
    price_available: merged.price_available !== false,
    share_url_path: safeSharePath(merged.share_url_path),
  };
}

export function feedItems(payload) {
  const items = payload && Array.isArray(payload.items) ? payload.items : [];
  const rows = [];
  for (const row of items) {
    if (!row || typeof row !== "object") continue;
    const stock = stockPreviewFrom(row);
    if (!stock) continue;
    rows.push({
      id: row.id == null ? "" : String(row.id),
      actor_user_id: textOf(row.actor_user_id),
      actor_handle: normalizeHandle(row.actor_handle),
      actor_display_name: textOf(row.actor_display_name),
      kind: "liked_stock",
      created_at: textOf(row.created_at),
      ...stock,
    });
  }
  return rows;
}

export function shareLinkText(stock, origin) {
  const preview = stockPreviewFrom(stock);
  if (!preview) return "";
  const url = buildStockShareUrl(origin, preview.ticker, preview.share_url_path);
  const title = preview.company_name && preview.company_name !== preview.ticker
    ? `${preview.company_name} (${preview.ticker})`
    : preview.ticker;
  return url ? `${title} ${url}` : title;
}

export function threadPreview(thread) {
  if (!thread || typeof thread !== "object") return "";
  const last = thread.last_message;
  if (typeof last === "string") return last.trim();
  if (!last || typeof last !== "object") return "";
  const body = textOf(last.body);
  if (body) return body;
  return normalizeTicker(last.ticker) || normalizeTicker(last.stock_preview && last.stock_preview.ticker);
}

export function unreadLabel(count) {
  const number = typeof count === "number" ? count : Number(count);
  if (!Number.isFinite(number) || number <= 0) return "";
  const whole = Math.floor(number);
  return whole > 99 ? "99+" : String(whole);
}

export function messageThreads(payload) {
  const threads = payload && Array.isArray(payload.threads) ? payload.threads : [];
  const rows = [];
  for (const row of threads) {
    if (!row || typeof row !== "object") continue;
    const handle = normalizeHandle(row.peer_handle);
    const userId = textOf(row.peer_user_id);
    if (!handle && !userId) continue;
    const unread = typeof row.unread_count === "number" ? row.unread_count : Number(row.unread_count);
    rows.push({
      peer_user_id: userId,
      peer_handle: handle,
      peer_display_name: textOf(row.peer_display_name),
      last_message: threadPreview(row),
      unread_count: Number.isFinite(unread) && unread > 0 ? Math.floor(unread) : 0,
    });
  }
  return rows;
}

export function messageRows(payload) {
  const messages = payload && Array.isArray(payload.messages) ? payload.messages : [];
  const rows = [];
  for (const row of messages) {
    if (!row || typeof row !== "object") continue;
    rows.push({
      id: row.id == null ? "" : String(row.id),
      sender_user_id: textOf(row.sender_user_id),
      sender_handle: normalizeHandle(row.sender_handle),
      recipient_user_id: textOf(row.recipient_user_id),
      recipient_handle: normalizeHandle(row.recipient_handle),
      body: typeof row.body === "string" ? row.body : "",
      ticker: normalizeTicker(row.ticker),
      stock_preview: stockPreviewFrom(row.stock_preview),
      created_at: textOf(row.created_at),
      read_at: textOf(row.read_at),
    });
  }
  return rows;
}

export function messagePayload(input) {
  const source = input && typeof input === "object" ? input : {};
  const userId = textOf(source.recipientUserId !== undefined ? source.recipientUserId : source.recipient_user_id);
  const handleCheck = validateHandle(source.recipientHandle !== undefined ? source.recipientHandle : source.recipient_handle);
  const bodyText = typeof source.body === "string" ? source.body.trim() : "";
  const ticker = normalizeTicker(source.ticker);
  if (!userId && !handleCheck.ok) return { ok: false, payload: null, message: "Choose a friend." };
  if (textOf(source.ticker) && !ticker) return { ok: false, payload: null, message: "That ticker doesn't look right." };
  if (!bodyText && !ticker) return { ok: false, payload: null, message: "Write a note or attach a stock." };
  const payload = {};
  if (userId) payload.recipient_user_id = userId;
  if (handleCheck.ok) payload.recipient_handle = handleCheck.handle;
  if (bodyText) payload.body = bodyText;
  if (ticker) payload.ticker = ticker;
  return { ok: true, payload, message: "" };
}

export function personLabel(person) {
  if (!person || typeof person !== "object") return "";
  const name = textOf(person.display_name) || textOf(person.peer_display_name) || textOf(person.actor_display_name);
  const handle = displayHandle(person.handle || person.peer_handle || person.actor_handle);
  if (name && handle) return `${name} (${handle})`;
  return name || handle;
}

function hashBytes(text) {
  const source = typeof text === "string" ? text : "";
  let hash = 2166136261;
  for (let index = 0; index < source.length; index += 1) {
    hash ^= source.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  const bytes = [];
  let state = hash >>> 0;
  const length = source.length || 1;
  for (let index = 0; index < 96; index += 1) {
    const code = source.length ? source.charCodeAt(index % length) : 0;
    state = Math.imul(state ^ code ^ (index + 1), 2246822519) >>> 0;
    bytes.push(state & 255);
  }
  return bytes;
}

function paintFinder(modules, size, x, y) {
  for (let row = 0; row < 7; row += 1) {
    for (let col = 0; col < 7; col += 1) {
      const edge = row === 0 || col === 0 || row === 6 || col === 6;
      const core = row >= 2 && row <= 4 && col >= 2 && col <= 4;
      modules[(y + row) * size + (x + col)] = edge || core ? 1 : 0;
    }
  }
}

function shareCodeReserved(size, row, col) {
  if (row < 8 && col < 8) return true;
  if (row < 8 && col >= size - 8) return true;
  if (row >= size - 8 && col < 8) return true;
  if (row === 6 || col === 6) return true;
  return false;
}

// A deterministic visual share code. Finder squares make it readable in person.
// It does not call out to an image service and it is not a camera decoder.
export function shareCodeGrid(text) {
  const size = SHARE_CODE_SIZE;
  const modules = new Array(size * size).fill(0);
  paintFinder(modules, size, 0, 0);
  paintFinder(modules, size, size - 7, 0);
  paintFinder(modules, size, 0, size - 7);
  for (let index = 8; index < size - 8; index += 1) {
    const on = index % 2 === 0 ? 1 : 0;
    modules[6 * size + index] = on;
    modules[index * size + 6] = on;
  }
  const bytes = hashBytes(text);
  let bit = 0;
  for (let row = 0; row < size; row += 1) {
    for (let col = 0; col < size; col += 1) {
      if (shareCodeReserved(size, row, col)) continue;
      const byte = bytes[Math.floor(bit / 8) % bytes.length];
      modules[row * size + col] = (byte >> (bit % 8)) & 1;
      bit += 1;
    }
  }
  return { size, modules };
}

export function shareCodeRows(text) {
  const grid = shareCodeGrid(text);
  const rows = [];
  for (let row = 0; row < grid.size; row += 1) {
    rows.push(grid.modules.slice(row * grid.size, (row + 1) * grid.size));
  }
  return rows;
}
