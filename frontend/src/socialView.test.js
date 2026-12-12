import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import {
  clearSessionToken,
  getFriends,
  getMessages,
  getSessionToken,
  getShareStock,
  getSocialFeed,
  searchUsers,
  sendMessage,
  setSessionToken,
  socialLogin,
  socialLogout,
  socialMe,
  socialRegister,
  socialUpdateMe,
} from "./api.js";
import {
  HANDLE_INVALID,
  HANDLE_REQUIRED,
  PASSWORD_INVALID,
  SESSION_STORAGE_KEY,
  SHARE_CODE_SIZE,
  SOCIAL_COPY,
  SOCIAL_UNAVAILABLE,
  accountForm,
  buildProfileShareText,
  buildStockShareUrl,
  displayHandle,
  feedItems,
  formatRelativeTime,
  friendLists,
  friendReplyBody,
  friendRequestBody,
  messagePayload,
  messageRows,
  messageThreads,
  normalizeHandle,
  profileFromSession,
  readShareTicker,
  searchQuery,
  shareCodeGrid,
  shareCodeRows,
  shareLinkText,
  socialFailure,
  stockPreviewFrom,
  unreadLabel,
  userSearchResults,
  validateHandle,
  validatePassword,
} from "./socialView.js";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const NOW = Date.UTC(2026, 11, 12, 15, 0, 0);

function read(relative) {
  return fs.readFileSync(path.join(repoRoot, relative), "utf8");
}

test("handles drop a leading @ and stay within letters, numbers, and underscores", () => {
  assert.equal(normalizeHandle("  @Ada_1 "), "ada_1");
  assert.equal(normalizeHandle("@@Hello"), "hello");
  assert.equal(normalizeHandle("@"), "");
  assert.equal(normalizeHandle(null), "");
  assert.equal(displayHandle("Ada"), "@ada");
  assert.deepEqual(validateHandle("@ab"), { ok: false, handle: "ab", message: HANDLE_INVALID });
  assert.deepEqual(validateHandle("   "), { ok: false, handle: "", message: HANDLE_REQUIRED });
  assert.equal(validateHandle("abc").ok, true);
  assert.equal(validateHandle("a".repeat(24)).ok, true);
  assert.equal(validateHandle("a".repeat(25)).ok, false);
  assert.equal(validateHandle("no-dash").ok, false);
  assert.equal(validateHandle("has space").ok, false);
  assert.equal(validateHandle("@name_1").handle, "name_1");
});

test("passwords need 6 characters and are not trimmed", () => {
  assert.equal(validatePassword("12345").ok, false);
  assert.equal(validatePassword("12345").message, PASSWORD_INVALID);
  assert.equal(validatePassword("123456").ok, true);
  assert.equal(validatePassword("      ").ok, true);
  assert.equal(validatePassword(null).ok, false);
  const claim = accountForm({
    mode: "claim",
    handle: "@Ada",
    password: "secret",
    displayName: "  Ada  ",
    userId: " user-1 ",
  });
  assert.equal(claim.ok, true);
  assert.deepEqual(claim.body, {
    handle: "ada",
    password: "secret",
    display_name: "Ada",
    user_id: "user-1",
  });
  const login = accountForm({ mode: "login", handle: "Ada", password: "secret", userId: "user-1" });
  assert.deepEqual(login.body, { handle: "ada", password: "secret" });
  const missing = accountForm({ mode: "claim", handle: "ab", password: "no" });
  assert.equal(missing.ok, false);
  assert.equal(missing.handleMessage, HANDLE_INVALID);
  assert.equal(missing.passwordMessage, PASSWORD_INVALID);
  assert.equal(missing.body, null);
});

test("share links, profile text, and public urls stay on a safe origin", () => {
  assert.equal(buildStockShareUrl("https://fund.example/", " aapl "), "https://fund.example/share/stock/AAPL");
  assert.equal(buildStockShareUrl("https://fund.example", "brk.b"), "https://fund.example/share/stock/BRK.B");
  assert.equal(buildStockShareUrl("", "NVDA"), "/share/stock/NVDA");
  assert.equal(buildStockShareUrl("javascript:alert(1)", "AAPL"), "/share/stock/AAPL");
  assert.equal(
    buildStockShareUrl("https://fund.example", "AAPL", "/custom/AAPL"),
    "https://fund.example/custom/AAPL",
  );
  assert.equal(buildStockShareUrl("https://fund.example", "AAPL", "//evil.example"), "https://fund.example/share/stock/AAPL");
  assert.equal(buildStockShareUrl("https://fund.example", "not a ticker"), "");
  assert.equal(
    buildProfileShareText("@Ada", "https://fund.example/"),
    "Find me on fun(d) as @ada https://fund.example/?profile=ada",
  );
  assert.equal(buildProfileShareText("ab", "https://fund.example"), "");
  assert.equal(buildProfileShareText("ada", ""), "Find me on fun(d) as @ada");
  assert.equal(shareLinkText({ ticker: "nvda", company_name: "NVIDIA" }, "https://fund.example"), "NVIDIA (NVDA) https://fund.example/share/stock/NVDA");

  assert.equal(readShareTicker("https://fund.example/share/stock/brk.b"), "BRK.B");
  assert.equal(readShareTicker("https://fund.example/share/stock/aapl/"), "AAPL");
  assert.equal(readShareTicker("https://fund.example/?share_stock=msft"), "MSFT");
  assert.equal(readShareTicker("https://fund.example/share/stock/AAPL?share_stock=MSFT"), "MSFT");
  assert.equal(readShareTicker({ pathname: "/share/stock/amd", search: "" }), "AMD");
  assert.equal(readShareTicker({ href: "https://fund.example/?share_stock=%20nvda" }), "NVDA");
  assert.equal(readShareTicker("https://fund.example/?share_stock=nope!"), "");
  assert.equal(readShareTicker(""), "");
  assert.equal(readShareTicker(null), "");
});

test("relative times and share-code grids are stable", () => {
  assert.equal(formatRelativeTime(new Date(NOW - 30 * 1000).toISOString(), NOW), "Just now");
  assert.equal(formatRelativeTime(NOW - 59 * 1000, NOW), "Just now");
  assert.equal(formatRelativeTime(NOW - 60 * 1000, NOW), "1m ago");
  assert.equal(formatRelativeTime(NOW - 2 * 60 * 60 * 1000, NOW), "2h ago");
  assert.equal(formatRelativeTime(NOW - 3 * 24 * 60 * 60 * 1000, NOW), "3d ago");
  assert.equal(formatRelativeTime(NOW - 6 * 24 * 60 * 60 * 1000, NOW), "6d ago");
  assert.equal(formatRelativeTime(NOW - 8 * 24 * 60 * 60 * 1000, NOW), "Dec 4");
  assert.equal(formatRelativeTime("not-a-date", NOW), "");
  assert.equal(formatRelativeTime(null, NOW), "");
  assert.equal(formatRelativeTime(NOW + 5000, NOW), "Just now");

  const first = shareCodeGrid("https://fund.example/share/stock/AAPL");
  const again = shareCodeGrid("https://fund.example/share/stock/AAPL");
  const other = shareCodeGrid("https://fund.example/share/stock/MSFT");
  assert.equal(first.size, SHARE_CODE_SIZE);
  assert.equal(first.modules.length, SHARE_CODE_SIZE * SHARE_CODE_SIZE);
  assert.deepEqual(first.modules, again.modules);
  assert.notDeepEqual(first.modules, other.modules);
  assert.equal(first.modules.every((cell) => cell === 0 || cell === 1), true);
  assert.equal(first.modules[0], 1);
  assert.equal(first.modules[1 * SHARE_CODE_SIZE + 1], 0);
  assert.equal(first.modules[3 * SHARE_CODE_SIZE + 3], 1);
  assert.equal(first.modules[6 * SHARE_CODE_SIZE + 8], 1);
  assert.equal(first.modules[6 * SHARE_CODE_SIZE + 9], 0);
  assert.equal(other.modules[0], 1);
  assert.equal(other.modules[3 * SHARE_CODE_SIZE + 3], 1);
  const rows = shareCodeRows("https://fund.example/share/stock/AAPL");
  assert.equal(rows.length, SHARE_CODE_SIZE);
  assert.equal(rows[0].length, SHARE_CODE_SIZE);
  assert.deepEqual(rows.flat(), first.modules);
});

test("feed, friends, and messages normalize the wire payloads", () => {
  assert.deepEqual(stockPreviewFrom(
    { ticker: "aapl", company_name: "Apple" },
    { logo_url: "https://cdn.example/a.png", current_price: 10, price_change_percent: 1 },
  ), {
    ticker: "AAPL",
    company_name: "Apple",
    short_name: "Apple",
    logo_url: "https://cdn.example/a.png",
    short_description: "",
    current_price: 10,
    price_change_percent: 1,
    price_available: true,
    share_url_path: "",
  });
  assert.equal(stockPreviewFrom({ ticker: "nope ticker" }), null);
  assert.equal(stockPreviewFrom({ ticker: "AAPL", price_available: false }).price_available, false);

  const feed = feedItems({
    items: [
      { id: 7, actor_handle: "@Sam", ticker: "nvda", company_name: "NVIDIA", kind: "liked_stock", created_at: "2026-12-12T12:00:00Z" },
      { ticker: "bad ticker" },
      null,
    ],
  });
  assert.equal(feed.length, 1);
  assert.equal(feed[0].actor_handle, "sam");
  assert.equal(feed[0].ticker, "NVDA");
  assert.equal(feed[0].kind, "liked_stock");

  assert.equal(searchQuery(" @Ada "), "ada");
  assert.equal(searchQuery("  "), "");
  assert.deepEqual(userSearchResults({
    users: [
      { user_id: "u2", handle: "@Bea", display_name: "Bea", friendship_status: "friends" },
      { handle: "no" },
    ],
  }).map((user) => user.friendship_status), ["friends"]);

  const lists = friendLists({
    friends: [{ request_id: "r1", user_id: "u2", handle: "@Bea", display_name: "Bea" }],
    incoming_requests: [{ request_id: "r2", user_id: "u3", handle: "cyd" }],
    outgoing_requests: [],
  });
  assert.equal(lists.friends[0].handle, "bea");
  assert.equal(lists.incoming[0].handle, "cyd");
  assert.deepEqual(lists.outgoing, []);
  assert.deepEqual(friendRequestBody("@Bea").body, { handle: "bea" });
  assert.deepEqual(friendRequestBody({ target_user_id: "u9" }).body, { target_user_id: "u9" });
  assert.equal(friendRequestBody("no").ok, false);
  assert.deepEqual(friendReplyBody({ request_id: "r2" }).body, { request_id: "r2" });
  assert.deepEqual(friendReplyBody({ handle: "@Bea" }).body, { handle: "bea" });

  assert.equal(unreadLabel(0), "");
  assert.equal(unreadLabel(3), "3");
  assert.equal(unreadLabel(120), "99+");
  const threads = messageThreads({
    threads: [{
      peer_user_id: "u2",
      peer_handle: "@Bea",
      peer_display_name: "Bea",
      last_message: { body: "  Hello  ", ticker: "AAPL" },
      unread_count: 2,
    }],
  });
  assert.equal(threads[0].last_message, "Hello");
  assert.equal(threads[0].unread_count, 2);
  const messages = messageRows({
    messages: [{
      id: 4,
      sender_handle: "@Me",
      body: "Look",
      ticker: "aapl",
      stock_preview: { ticker: "AAPL", company_name: "Apple", current_price: 10, price_change_percent: -1 },
      created_at: "2026-12-12T12:00:00Z",
    }],
  });
  assert.equal(messages[0].stock_preview.ticker, "AAPL");
  assert.equal(messages[0].sender_handle, "me");
  const note = messagePayload({ recipientHandle: "@Bea", body: "  hi ", ticker: "nvda" });
  assert.deepEqual(note.payload, { recipient_handle: "bea", body: "hi", ticker: "NVDA" });
  assert.equal(messagePayload({ recipientHandle: "bea", ticker: "!!" }).ok, false);
  assert.equal(messagePayload({ recipient_user_id: "u2", ticker: "AAPL" }).ok, true);
  assert.equal(messagePayload({ body: "hi" }).message, "Choose a friend.");
});

test("social failures stay calm on a 404 or a network error", () => {
  assert.deepEqual(socialFailure({ network: true, message: "Can't reach the server right now. Check your connection and try again." }), {
    unavailable: true,
    message: SOCIAL_UNAVAILABLE,
  });
  assert.equal(socialFailure({ status: 404, message: "missing" }).unavailable, true);
  assert.equal(socialFailure({ status: 400, message: "That handle is taken." }).message, "That handle is taken.");
  assert.equal(socialFailure(null).unavailable, false);
  const profile = profileFromSession({
    session_token: "tok",
    profile: { user_id: "u1", handle: "@Ada", display_name: "Ada", share_activity: false },
  });
  assert.equal(profile.share_activity, false);
  assert.equal(profile.handle, "ada");
  assert.equal(profileFromSession({ handle: "@Ada" }).share_activity, false);
  assert.equal(profileFromSession({ handle: "@Ada", share_activity: true }).share_activity, true);
  assert.equal(profileFromSession({ handle: "no" }), null);
});

test("shared pure modules stay byte-identical, including the social view", () => {
  const pairs = [
    ["frontend/src/theme.js", "mobile/theme.js"],
    ["frontend/src/collectionsView.js", "mobile/collectionsView.js"],
    ["frontend/src/cardText.js", "mobile/cardText.js"],
    ["frontend/src/discoverView.js", "mobile/discoverView.js"],
    ["frontend/src/alertView.js", "mobile/alertView.js"],
    ["frontend/src/alertsView.js", "mobile/alertsView.js"],
    ["frontend/src/brokers.js", "mobile/brokers.js"],
    ["frontend/src/newsView.js", "mobile/newsView.js"],
    ["frontend/src/socialView.js", "mobile/socialView.js"],
    ["frontend/src/interestPills.js", "mobile/interestPills.js"],
  ];
  for (const [web, phone] of pairs) {
    assert.equal(read(web), read(phone), web);
  }
});

test("web and iPhone screens keep Social between Matches and Profile", () => {
  const web = read("frontend/src/App.jsx");
  const phone = read("mobile/App.js");
  const webDiscover = read("frontend/src/Discover.jsx");
  const phoneDiscover = read("mobile/Discover.js");
  const webSocial = read("frontend/src/Social.jsx");
  const phoneSocial = read("mobile/Social.js");
  const nav = web.slice(web.indexOf('aria-label="Main"'), web.indexOf("</nav>"));
  const labels = ["Swipe", "Discover", "Categories", "Matches", "SOCIAL_COPY.screenTitle", "Profile"];
  let last = -1;
  for (const label of labels) {
    const at = nav.indexOf(label);
    assert.ok(at > last, label);
    last = at;
  }
  const side = phone.slice(phone.indexOf('label="Swipe"'), phone.indexOf("<CalmAlerts"));
  const phoneLabels = ['label="Swipe"', 'label="Discover"', 'label="Categories"', 'label="Matches"', "SOCIAL_COPY.screenTitle", 'label="Profile"'];
  last = -1;
  for (const label of phoneLabels) {
    const at = side.indexOf(label);
    assert.ok(at > last, label);
    last = at;
  }
  for (const source of [web, phone]) {
    assert.match(source, /<AccountCard/);
    assert.match(source, /<SocialScreen/);
    assert.match(source, /<ShareSheet/);
    assert.match(source, /onShare=\{openShare\}/);
    const profile = source.slice(source.indexOf('screen === "profile"'));
    assert.match(profile, /<AccountCard[\s\S]{0,800}Interests/);
  }
  assert.match(web, /className="share-btn"/);
  assert.match(phone, /label="Share"/);
  assert.match(phoneSocial, /Share\.share/);
  assert.match(webSocial, /navigator\.share/);
  assert.match(webSocial, /clipboard/);
  assert.match(webDiscover, /isPublicDiscoverMatch\(item\) \? stockPreviewFrom/);
  assert.match(phoneDiscover, /isPublicDiscoverMatch\(item\) \? stockPreviewFrom/);
  assert.match(webSocial, /SOCIAL_COPY\.shareLikes/);
  assert.match(phoneSocial, /SOCIAL_COPY\.shareLikes/);
  assert.equal(SOCIAL_COPY.screenTitle, "Social");
  assert.equal(SOCIAL_COPY.accountTitle, "Account & Social");
  assert.equal(SOCIAL_COPY.shareLikes, "Share my likes with friends");
});

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

test("the website stores the session token and sends it as a bearer", async (t) => {
  const store = new Map();
  const originalStorage = globalThis.localStorage;
  const originalFetch = globalThis.fetch;
  globalThis.localStorage = {
    getItem(key) {
      return store.has(key) ? store.get(key) : null;
    },
    setItem(key, value) {
      store.set(key, String(value));
    },
    removeItem(key) {
      store.delete(key);
    },
  };
  clearSessionToken();
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    const target = String(url);
    if (target.endsWith("/social/register") || target.endsWith("/social/login")) {
      return jsonResponse(200, {
        session_token: "session-1",
        profile: { user_id: "user-9", handle: "ada", display_name: "Ada", share_activity: false },
      });
    }
    if (target.endsWith("/social/logout")) return jsonResponse(404, { detail: "missing" });
    if (target.includes("/social/me")) {
      return jsonResponse(200, { user_id: "user-9", handle: "ada", display_name: "Ada", share_activity: true });
    }
    if (target.includes("/users/search")) return jsonResponse(200, { users: [] });
    if (target.includes("/social/feed")) return jsonResponse(200, { items: [] });
    if (target.includes("/social/share/stock/")) return jsonResponse(200, { ticker: "AAPL" });
    if (target.includes("/social/messages")) return jsonResponse(200, { threads: [], message: { id: "m1" } });
    if (target.endsWith("/friends")) return jsonResponse(200, { friends: [], incoming_requests: [], outgoing_requests: [] });
    return jsonResponse(200, { ok: true });
  };
  t.after(() => {
    clearSessionToken();
    globalThis.fetch = originalFetch;
    if (originalStorage === undefined) delete globalThis.localStorage;
    else globalThis.localStorage = originalStorage;
  });

  await socialRegister({ handle: "ada", password: "secret", user_id: "user-1", display_name: "Ada" });
  assert.equal(getSessionToken(), "session-1");
  assert.equal(store.get(SESSION_STORAGE_KEY), "session-1");
  await socialMe();
  await socialUpdateMe({ share_activity: true });
  await searchUsers("ada");
  await getSocialFeed(30);
  await getFriends();
  await getMessages();
  await getMessages("user-2", 50);
  await sendMessage({ recipient_handle: "bea", ticker: "AAPL" });
  await getShareStock("AAPL");
  assert.equal(calls[0].options.headers.Authorization, undefined);
  assert.deepEqual(JSON.parse(calls[0].options.body), {
    handle: "ada",
    password: "secret",
    user_id: "user-1",
    display_name: "Ada",
  });
  for (const call of calls.slice(1)) {
    assert.equal(call.options.headers.Authorization, "Bearer session-1", call.url);
  }
  assert.equal(calls[1].url, "/api/social/me");
  assert.equal(calls[2].options.method, "PUT");
  assert.deepEqual(JSON.parse(calls[2].options.body), { share_activity: true });
  assert.equal(calls[3].url, "/api/users/search?q=ada");
  assert.equal(calls[4].url, "/api/social/feed?limit=30");
  assert.equal(calls[5].url, "/api/friends");
  assert.equal(calls[6].url, "/api/social/messages?limit=50");
  assert.equal(calls[7].url, "/api/social/messages?limit=50&with_user_id=user-2");
  assert.equal(calls[8].options.method, "POST");
  assert.equal(calls[9].url, "/api/social/share/stock/AAPL");
  assert.deepEqual(await socialLogout(), { ok: true });
  assert.equal(getSessionToken(), "");
  assert.equal(store.has(SESSION_STORAGE_KEY), false);
});

test("the iPhone client uses the same social routes and bearer token", async (t) => {
  const previous = process.env.EXPO_PUBLIC_API_URL;
  process.env.EXPO_PUBLIC_API_URL = "https://fund.example";
  const phone = await import("../../mobile/api.js");
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).endsWith("/social/login")) {
      return jsonResponse(200, {
        session_token: "phone-token",
        profile: { user_id: "user-3", handle: "bea", share_activity: false },
      });
    }
    return jsonResponse(200, { ok: true, items: [], threads: [] });
  };
  t.after(async () => {
    await phone.clearSessionToken();
    globalThis.fetch = originalFetch;
    if (previous === undefined) delete process.env.EXPO_PUBLIC_API_URL;
    else process.env.EXPO_PUBLIC_API_URL = previous;
  });

  await phone.clearSessionToken();
  await phone.socialLogin({ handle: "bea", password: "secret" });
  assert.equal(phone.getSessionToken(), "phone-token");
  await phone.getSocialFeed();
  await phone.socialLogout();
  assert.equal(calls[0].url, "https://fund.example/social/login");
  assert.equal(calls[0].options.headers.Authorization, undefined);
  assert.equal(calls[1].options.headers.Authorization, "Bearer phone-token");
  assert.equal(calls[1].url, "https://fund.example/social/feed?limit=30");
  assert.equal(calls[2].url, "https://fund.example/social/logout");
  assert.equal(phone.getSessionToken(), "");
});
