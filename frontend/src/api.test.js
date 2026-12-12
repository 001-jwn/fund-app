import assert from "node:assert/strict";
import test from "node:test";
import {
  GENERIC_ERROR,
  NETWORK_ERROR,
  getHealth,
  getNotificationPreferences,
  messageForHttpError,
  putNotificationPreferences,
  registerPushToken,
  webApiBase,
} from "./api.js";

const CODES = {
  not_found: "We couldn't find that. Please try again.",
  bad_request: "That didn't work. Please try again.",
  rate_limited: "Lots of requests right now. Wait a moment and try again.",
  data_unavailable: "This information isn't available yet. Check back a little later.",
  server_error: "Something went wrong. Try again.",
};

test("a string detail is shown, and a code fills in only when detail is empty", () => {
  assert.deepEqual(messageForHttpError(404, { detail: "User not found.", code: "not_found" }), {
    message: "User not found.",
    network: false,
    specific: true,
  });
  for (const [code, message] of Object.entries(CODES)) {
    assert.equal(messageForHttpError(400, { code }).message, message, code);
    assert.equal(messageForHttpError(400, { detail: "  ", code }).message, message, code);
  }
  assert.equal(messageForHttpError(404, { detail: "Saved picks are missing." }).message, "Saved picks are missing.");
});

test("a list detail, an unknown code, or status text becomes the generic sentence", () => {
  const listBody = { detail: [{ loc: ["body", "interests"], msg: "field required", type: "missing" }] };
  const listResult = messageForHttpError(422, listBody);
  assert.equal(listResult.message, GENERIC_ERROR);
  assert.equal(listResult.specific, false);
  assert.equal(JSON.stringify(listResult).includes("field required"), false);
  assert.equal(JSON.stringify(listResult).includes("["), false);

  const unknown = messageForHttpError(400, { code: "teapot" });
  assert.equal(unknown.message, GENERIC_ERROR);
  assert.equal(unknown.message.includes("teapot"), false);
  assert.equal(unknown.message.includes("400"), false);

  assert.equal(messageForHttpError(404, null).message, GENERIC_ERROR);
  assert.equal(messageForHttpError(400, "Internal Server Error").message, GENERIC_ERROR);
});

test("a 5xx without a code is a network failure, even when detail is a string", () => {
  for (const body of [null, "Internal Server Error", { detail: "Internal Server Error" }, { detail: ["nope"] }, {}]) {
    const result = messageForHttpError(500, body);
    assert.equal(result.message, NETWORK_ERROR);
    assert.equal(result.network, true);
    assert.equal(result.message.includes("Internal Server Error"), false);
    assert.equal(result.message.includes("500"), false);
  }
});

test("a 5xx with a code shows detail, or the generic sentence when detail is missing", () => {
  assert.deepEqual(messageForHttpError(500, { detail: "The server had a problem.", code: "server_error" }), {
    message: "The server had a problem.",
    network: false,
    specific: true,
  });
  assert.equal(messageForHttpError(503, { code: "server_error" }).message, GENERIC_ERROR);
  assert.equal(messageForHttpError(500, { code: "rate_limited" }).message, GENERIC_ERROR);
  assert.equal(messageForHttpError(500, { code: "server_error" }).network, false);
});

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: "Internal Server Error",
    json: async () => body,
  };
}

function textResponse(status) {
  return {
    ok: false,
    status,
    statusText: "Internal Server Error",
    json: async () => {
      throw new Error("not json");
    },
  };
}

test("request() uses the same sentences and never the status text", async (t) => {
  const original = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = original;
  });

  globalThis.fetch = async () => {
    throw new Error("connect ECONNREFUSED");
  };
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, NETWORK_ERROR);
    assert.equal(err.network, true);
    assert.equal(err.message.includes("ECONNREFUSED"), false);
    return true;
  });

  globalThis.fetch = async () => textResponse(500);
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, NETWORK_ERROR);
    assert.equal(err.network, true);
    assert.equal(err.status, 500);
    assert.equal(err.message.includes("Internal Server Error"), false);
    return true;
  });

  globalThis.fetch = async () => jsonResponse(500, { detail: "Internal Server Error" });
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, NETWORK_ERROR);
    assert.equal(err.network, true);
    return true;
  });

  globalThis.fetch = async () => jsonResponse(500, { detail: "Database is busy.", code: "server_error" });
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, "Database is busy.");
    assert.equal(err.specific, true);
    assert.equal(err.code, "server_error");
    assert.equal(err.network, false);
    return true;
  });

  globalThis.fetch = async () => jsonResponse(500, { code: "server_error" });
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, GENERIC_ERROR);
    assert.equal(err.specific, true);
    return true;
  });

  globalThis.fetch = async () => jsonResponse(429, { code: "rate_limited" });
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, CODES.rate_limited);
    assert.equal(err.network, false);
    return true;
  });

  globalThis.fetch = async () => jsonResponse(422, { detail: [{ msg: "bad" }] });
  await assert.rejects(getHealth(), (err) => {
    assert.equal(err.message, GENERIC_ERROR);
    assert.equal(err.specific, false);
    assert.equal(err.message.includes("bad"), false);
    return true;
  });
});

test("the phone client uses the same http sentences and a hosted or local origin", async (t) => {
  const previous = process.env.EXPO_PUBLIC_API_URL;
  process.env.EXPO_PUBLIC_API_URL = "http://127.0.0.1:9";
  const phone = await import("../../mobile/api.js");
  t.after(() => {
    if (previous === undefined) delete process.env.EXPO_PUBLIC_API_URL;
    else process.env.EXPO_PUBLIC_API_URL = previous;
  });

  assert.equal(phone.NETWORK_ERROR, NETWORK_ERROR);
  assert.equal(phone.GENERIC_ERROR, GENERIC_ERROR);
  for (const [status, body] of [
    [500, { detail: "Internal Server Error" }],
    [500, { detail: "Database is busy.", code: "server_error" }],
    [500, { code: "server_error" }],
    [429, { code: "rate_limited" }],
    [422, { detail: [{ msg: "bad" }] }],
    [404, { detail: "User not found.", code: "not_found" }],
    [400, { code: "bad_request" }],
    [409, { code: "data_unavailable" }],
    [404, { code: "not_found" }],
  ]) {
    assert.deepEqual(phone.messageForHttpError(status, body), messageForHttpError(status, body));
  }

  const original = globalThis.fetch;
  t.after(() => {
    globalThis.fetch = original;
  });
  globalThis.fetch = async () => {
    throw new Error("failed");
  };
  await assert.rejects(phone.getHealth(), (err) => {
    assert.equal(err.message, NETWORK_ERROR);
    assert.equal(err.network, true);
    return true;
  });

  let seen = "";
  globalThis.fetch = async (url, options) => {
    seen = `${options && options.method ? options.method : "GET"} ${url}`;
    return jsonResponse(200, { status: "ok" });
  };
  process.env.EXPO_PUBLIC_API_URL = " http://127.0.0.1:9/// ";
  assert.deepEqual(await phone.getHealth(), { status: "ok" });
  assert.equal(seen, "GET http://127.0.0.1:9/health");

  process.env.EXPO_PUBLIC_API_URL = "   ";
  await phone.getHealth();
  assert.equal(seen, "GET http://localhost:8000/health");

  delete process.env.EXPO_PUBLIC_API_URL;
  assert.equal(
    phone.phoneApiBase({ configured: "", hostUri: "exp://10.0.0.8:8081" }),
    "http://10.0.0.8:8000"
  );
  assert.equal(
    phone.phoneApiBase({ configured: " https://fund.example/ ", hostUri: "10.0.0.8:8081" }),
    "https://fund.example"
  );
  await phone.getHealth();
  assert.equal(seen, "GET http://localhost:8000/health");
});

test("hosted and local API origins stay trimmed, and calm alert routes match the contract", async (t) => {
  assert.equal(webApiBase(" https://fund.example.com/// "), "https://fund.example.com");
  assert.equal(webApiBase(""), "/api");
  assert.equal(webApiBase("   "), "/api");
  assert.equal(webApiBase(), "/api");

  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("/notifications/register")) {
      return jsonResponse(200, { ok: true, user_id: "user-1", registered: true });
    }
    return jsonResponse(200, {
      user_id: "user-1",
      enabled: true,
      quiet_hours_start: "22:00",
      quiet_hours_end: "08:00",
      timezone: "America/New_York",
      alert_big_moves: true,
      alert_earnings: false,
      alert_sec_filings: true,
      max_per_day: 2,
      has_push_token: false,
    });
  };
  t.after(() => {
    globalThis.fetch = original;
  });

  await getNotificationPreferences("user-1");
  await putNotificationPreferences("user-1", {
    enabled: true,
    max_per_day: 9,
    has_push_token: true,
    quiet_hours_start: "21:00",
  });
  assert.deepEqual(await registerPushToken("user-1", "   "), {
    ok: true,
    user_id: "user-1",
    registered: false,
  });
  assert.deepEqual(await registerPushToken("", "ExponentPushToken[abc]"), {
    ok: true,
    user_id: "",
    registered: false,
  });
  await registerPushToken("user-1", " ExponentPushToken[abc] ");

  assert.equal(calls[0].url, "/api/notifications/preferences?user_id=user-1");
  assert.equal(calls[1].options.method, "PUT");
  assert.equal(calls[1].url, "/api/notifications/preferences");
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    user_id: "user-1",
    enabled: true,
    quiet_hours_start: "21:00",
  });
  assert.equal(calls.length, 3);
  assert.equal(calls[2].options.method, "POST");
  assert.equal(calls[2].url, "/api/notifications/register");
  assert.deepEqual(JSON.parse(calls[2].options.body), {
    user_id: "user-1",
    expo_push_token: "ExponentPushToken[abc]",
  });

  const previous = process.env.EXPO_PUBLIC_API_URL;
  process.env.EXPO_PUBLIC_API_URL = " https://fund.example/ ";
  const phone = await import("../../mobile/api.js");
  t.after(() => {
    if (previous === undefined) delete process.env.EXPO_PUBLIC_API_URL;
    else process.env.EXPO_PUBLIC_API_URL = previous;
  });
  calls.length = 0;
  await phone.getNotificationPreferences("user-9");
  await phone.putNotificationPreferences("user-9", { alert_earnings: false });
  await phone.registerPushToken("user-9", "");
  await phone.registerPushToken("user-9", "ExponentPushToken[phone]");
  assert.equal(calls[0].url, "https://fund.example/notifications/preferences?user_id=user-9");
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    user_id: "user-9",
    alert_earnings: false,
  });
  assert.equal(calls.length, 3);
  assert.equal(calls[2].url, "https://fund.example/notifications/register");
});
