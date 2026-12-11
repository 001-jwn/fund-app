import assert from "node:assert/strict";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { NETWORK_ERROR, getCollections } from "./api.js";
import {
  COLLECTIONS_ERROR,
  COLLECTIONS_LOADING,
  collectionsAfterFailure,
  collectionsModel,
  collectionsViewState,
  safeNewsUrl,
} from "./collectionsView.js";

const require = createRequire(import.meta.url);
const esbuild = require("esbuild");
const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

const HELPER = "Companies share their results every three months.";
const SECOND_HELPER = "This second helper must stay hidden.";
const PRICE_HELPER = "This price helper must stay hidden.";
const UPDATED = "Updated Fri, Nov 13, 4:00 PM ET";
const RAW_UPDATED_AT = "2026-11-13T21:00:00+00:00";

function item(fields) {
  return {
    ticker: "EA",
    name: "Electronic Arts",
    fact_line: "Expected to share results on Thu, Nov 19, after the market closes.",
    headline: null,
    news_source: null,
    news_date_label: null,
    news_url: null,
    ...fields,
  };
}

function collection(fields) {
  return {
    id: "earnings_week",
    name: "Upcoming results",
    subtitle: "Expected to share quarterly results in the next 7 days, soonest first.",
    updated_label: UPDATED,
    updated_at: RAW_UPDATED_AT,
    helper: HELPER,
    items: [item()],
    ...fields,
  };
}

function payload() {
  return {
    sections: [
      {
        interest: "Gaming",
        collections: [
          collection(),
          collection({
            id: "moving",
            name: "Price moves",
            subtitle: "Prices that moved the most since the last check.",
            helper: PRICE_HELPER,
            items: [
              item({
                ticker: "AMD",
                name: "AMD",
                fact_line: "AMD is up 3.0% today.",
              }),
            ],
          }),
          collection({
            id: "in_news",
            name: "In the news",
            subtitle: "Headlines from the last few days.",
            helper: "Do not show a news helper.",
            items: [
              item({
                ticker: "SONY",
                name: "Sony",
                fact_line: "Do not show this fact.",
                headline: "Sony announces a game",
                news_source: "Reuters",
                news_date_label: "Nov 13",
                news_url: "https://example.com/sony",
              }),
              item({
                ticker: "LYV",
                name: "Live Nation",
                fact_line: "Do not show this either.",
                headline: "Live Nation adds a tour",
                news_source: "",
                news_date_label: "Nov 11",
                news_url: "http://news.example/lyv",
              }),
              item({
                ticker: "NTDOY",
                name: "  ",
                fact_line: "Do not use this fallback.",
                headline: "Nintendo ships a game",
                news_source: null,
                news_date_label: "Nov 12",
                news_url: "javascript:alert(1)",
              }),
              item({
                ticker: "RBLX",
                name: "Roblox",
                fact_line: "Roblox was mentioned today.",
                headline: null,
                news_source: null,
                news_date_label: null,
                news_url: "https://example.com/should-not-link",
              }),
            ],
          }),
        ],
      },
      {
        interest: "Music",
        collections: [
          collection({
            subtitle: "Music companies expected to share results soon.",
            helper: SECOND_HELPER,
            updated_label: "Updated Fri, Nov 13, 5:00 PM ET",
            items: [
              item({
                ticker: "SPOT",
                name: "Spotify",
                fact_line: "Expected to share results on Fri, Nov 20.",
              }),
            ],
          }),
        ],
      },
      {
        interest: "Tech",
        collections: [
          collection({
            id: "moving",
            name: "Should not appear",
            subtitle: "Outside the canonical interests.",
            items: [item({ ticker: "AAPL", name: "Apple", fact_line: "Should not appear." })],
          }),
        ],
      },
    ],
  };
}

function visibleText(html) {
  return html
    .replace(/<[^>]+>/g, "\n")
    .split("\n")
    .map((line) => line
      .replace(/&#x27;/g, "'")
      .replace(/&quot;/g, '"')
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .trim())
    .filter(Boolean);
}

function anchorsFrom(html) {
  const found = [];
  const re = /<a\b([^>]*)>([^<]*)<\/a>/gi;
  let match;
  while ((match = re.exec(html))) {
    const attrs = match[1];
    const href = /href="([^"]*)"/.exec(attrs);
    const target = /target="([^"]*)"/.exec(attrs);
    const rel = /rel="([^"]*)"/.exec(attrs);
    found.push({
      text: match[2].replace(/&amp;/g, "&"),
      href: href ? href[1].replace(/&amp;/g, "&") : "",
      target: target ? target[1] : "",
      rel: rel ? rel[1] : "",
    });
  }
  return found;
}

async function loadSection(which) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "fund-collections-"));
  const outfile = path.join(dir, "collections.mjs");
  const alias = {};
  let entry = path.join(repoRoot, "frontend/src/Collections.jsx");
  if (which === "phone") {
    const shim = path.join(dir, "react-native.mjs");
    fs.writeFileSync(
      shim,
      `import { createElement } from "react";
export const View = (props) => createElement("div", props, props.children);
export const Text = (props) => createElement("span", props, props.children);
export const Pressable = (props) => createElement("button", props, props.children);
export const Linking = { openURL: async () => {} };
export const StyleSheet = { create: (styles) => styles };
`
    );
    entry = path.join(repoRoot, "mobile/Collections.js");
    alias["react-native"] = shim;
    const frontendReact = path.join(repoRoot, "frontend/node_modules/react");
    alias.react = frontendReact;
    alias["react/jsx-runtime"] = path.join(frontendReact, "jsx-runtime.js");
    alias["react/jsx-dev-runtime"] = path.join(frontendReact, "jsx-dev-runtime.js");
  }
  await esbuild.build({
    absWorkingDir: repoRoot,
    entryPoints: [entry],
    bundle: true,
    format: "esm",
    platform: "node",
    jsx: "automatic",
    loader: { ".js": "jsx" },
    nodePaths: [path.join(repoRoot, "frontend/node_modules")],
    outfile,
    alias,
  });
  const loaded = await import(pathToFileURL(outfile).href);
  const { createElement } = await import("react");
  const { renderToString } = await import("react-dom/server");
  return (props) => {
    const next = which === "phone" ? { styles: {}, onLinkError() {}, ...props } : props;
    return renderToString(createElement(loaded.default, next));
  };
}

test("the website and iPhone collection helpers stay the same", () => {
  const web = fs.readFileSync(new URL("./collectionsView.js", import.meta.url), "utf8");
  const phone = fs.readFileSync(new URL("../../mobile/collectionsView.js", import.meta.url), "utf8");
  assert.equal(web, phone);
});

test("news links accept only http and https urls", () => {
  assert.equal(safeNewsUrl("https://example.com/sony"), "https://example.com/sony");
  assert.equal(safeNewsUrl(" http://news.example/lyv "), "http://news.example/lyv");
  assert.equal(safeNewsUrl("HTTPS://example.com/c"), "HTTPS://example.com/c");
  for (const bad of [
    "",
    "   ",
    null,
    undefined,
    "javascript:alert(1)",
    "javascript:https://example.com",
    "data:text/html,hi",
    "ftp://example.com/a",
    "notes://x",
    "//example.com",
    "http://",
    "https://",
    "https://example.com/a b",
    "not a url",
  ]) {
    assert.equal(safeNewsUrl(bad), "", String(bad));
  }
});

test("item titles use the name, then the ticker, and the helper is shown once", () => {
  const model = collectionsModel(payload());
  assert.deepEqual(model.map((section) => section.interest), ["Gaming", "Music"]);
  const gaming = model[0].collections;
  assert.deepEqual(gaming.map((block) => block.name), ["Upcoming results", "Price moves", "In the news"]);
  assert.equal(gaming[0].helper, HELPER);
  assert.equal(gaming[1].helper, "");
  assert.equal(gaming[2].helper, "");
  assert.equal(model[1].collections[0].helper, "");
  assert.equal(gaming[0].items[0].title, "Electronic Arts");
  assert.equal(gaming[1].items[0].title, "AMD");
  assert.equal(gaming[2].items[0].news.headline, "Sony announces a game");
  assert.equal(gaming[2].items[0].news.url, "https://example.com/sony");
  assert.equal(gaming[2].items[0].news.tail, " (Reuters, Nov 13).");
  assert.equal(gaming[2].items[0].factLine, "");
  assert.equal(gaming[2].items[1].news.url, "http://news.example/lyv");
  assert.equal(gaming[2].items[1].news.tail, " (Nov 11).");
  assert.equal(gaming[2].items[2].title, "NTDOY");
  assert.equal(gaming[2].items[2].news.url, "");
  assert.equal(gaming[2].items[2].news.tail, " (Nov 12).");
  assert.equal(gaming[2].items[3].news, null);
  assert.equal(gaming[2].items[3].factLine, "Roblox was mentioned today.");
  assert.equal(gaming[0].updatedLabel, UPDATED);
  assert.equal(JSON.stringify(model).includes(RAW_UPDATED_AT), false);

  const blankFirst = collectionsModel({
    sections: [
      {
        interest: "Gaming",
        collections: [collection({ helper: "   " })],
      },
      {
        interest: "Travel",
        collections: [collection({ helper: HELPER, items: [item({ ticker: "ABNB", name: "Airbnb" })] })],
      },
    ],
  });
  assert.equal(blankFirst[0].collections[0].helper, "");
  assert.equal(blankFirst[1].collections[0].helper, "");

  assert.deepEqual(collectionsModel({ sections: [] }), []);
  assert.deepEqual(collectionsModel(null), []);
  assert.deepEqual(collectionsModel({
    sections: [{ interest: "Automobile", collections: [{ id: "moving", name: "Price moves", items: [] }] }],
  }), []);
});

test("the lists render headings, copy, one helper, and safe news links", async () => {
  const render = await loadSection("web");
  const html = render({
    data: payload(),
    loading: false,
    error: false,
    cardsError: false,
    onRetry() {},
  });
  const text = visibleText(html).join("\n");
  const flat = visibleText(html).join("");
  assert.match(html, /<h2>Gaming<\/h2>/);
  assert.match(html, /<h2>Music<\/h2>/);
  assert.equal(html.includes(">Tech<"), false);
  assert.equal(html.includes("Living collections"), false);
  assert.equal(html.includes("Themes"), false);
  assert.equal(html.includes("see all"), false);
  assert.equal(html.includes("See all"), false);
  assert.equal(text.includes("Upcoming results"), true);
  assert.equal(text.includes("Price moves"), true);
  assert.equal(text.includes("In the news"), true);
  assert.equal(text.includes("Expected to share quarterly results in the next 7 days, soonest first."), true);
  assert.equal(text.includes(UPDATED), true);
  assert.equal(text.includes("Updated Fri, Nov 13, 5:00 PM ET"), true);
  assert.equal(text.includes(RAW_UPDATED_AT), false);
  assert.equal(text.split(HELPER).length - 1, 1);
  assert.equal(text.includes(SECOND_HELPER), false);
  assert.equal(text.includes(PRICE_HELPER), false);
  assert.equal(text.includes("Electronic Arts"), true);
  assert.equal(text.includes("Electronic Arts (EA)"), false);
  assert.equal(text.includes("AMD (AMD)"), false);
  assert.equal(text.includes("Expected to share results on Thu, Nov 19, after the market closes."), true);
  assert.equal(text.includes("AMD is up 3.0% today."), true);
  assert.equal(text.includes("Do not show this fact."), false);
  assert.equal(text.includes("Roblox was mentioned today."), true);
  assert.equal(flat.includes('"Sony announces a game" (Reuters, Nov 13).'), true);
  assert.equal(flat.includes('"Live Nation adds a tour" (Nov 11).'), true);
  assert.equal(flat.includes('"Nintendo ships a game" (Nov 12).'), true);
  assert.equal(text.includes("Should not appear"), false);

  const anchors = anchorsFrom(html);
  assert.deepEqual(anchors, [
    {
      text: "Sony announces a game",
      href: "https://example.com/sony",
      target: "_blank",
      rel: "noopener noreferrer",
    },
    {
      text: "Live Nation adds a tour",
      href: "http://news.example/lyv",
      target: "_blank",
      rel: "noopener noreferrer",
    },
  ]);
  assert.equal(html.includes("javascript:"), false);
  assert.equal(html.includes("https://example.com/should-not-link"), false);
});

test("an empty list renders nothing", async () => {
  const render = await loadSection("web");
  for (const data of [
    null,
    {},
    { sections: [] },
    { sections: [{ interest: "Gaming", collections: [] }] },
    { sections: [{ interest: "Gaming", collections: [collection({ items: [] })] }] },
    { sections: [{ interest: "Sports", collections: [collection()] }] },
  ]) {
    const html = render({ data, loading: false, error: false, cardsError: false, onRetry() {} });
    assert.equal(html, "");
    assert.equal(html.includes("no lists"), false);
    assert.equal(html.includes(COLLECTIONS_LOADING), false);
  }
});

test("loading and error states, and no second error when cards already failed", async () => {
  const render = await loadSection("web");
  const loading = render({ data: null, loading: true, error: false, cardsError: false, onRetry() {} });
  assert.equal(visibleText(loading).join("\n"), COLLECTIONS_LOADING);
  assert.equal(loading.includes(COLLECTIONS_ERROR), false);

  const failed = render({ data: null, loading: false, error: true, cardsError: false, onRetry() {} });
  assert.equal(visibleText(failed).includes(COLLECTIONS_ERROR), true);
  assert.match(failed, /<button[^>]*>Try again<\/button>/);

  const hiddenLoad = render({ data: payload(), loading: true, error: false, cardsError: true, onRetry() {} });
  assert.equal(hiddenLoad, "");
  assert.equal(hiddenLoad.includes(COLLECTIONS_LOADING), false);

  const hiddenError = render({ data: payload(), loading: false, error: true, cardsError: true, onRetry() {} });
  assert.equal(hiddenError, "");
  assert.equal(hiddenError.includes(COLLECTIONS_ERROR), false);
  assert.equal(hiddenError.includes("Try again"), false);

  const stillThere = render({ data: payload(), loading: false, error: false, cardsError: true, onRetry() {} });
  assert.equal(stillThere.includes("Gaming"), true);

  const refresh = render({ data: payload(), loading: true, error: false, cardsError: false, onRetry() {} });
  assert.equal(refresh.includes(COLLECTIONS_LOADING), false);
  assert.equal(refresh.includes("Gaming"), true);
  assert.equal(refresh.includes("Electronic Arts"), true);
});

test("the iPhone lists use the same copy", async () => {
  const render = await loadSection("phone");
  const html = render({
    data: payload(),
    loading: false,
    error: false,
    cardsError: false,
  });
  const text = visibleText(html).join("\n");
  const flat = visibleText(html).join("");
  assert.equal(text.includes("Gaming"), true);
  assert.equal(text.includes("Music"), true);
  assert.equal(text.includes("Upcoming results"), true);
  assert.equal(text.includes(UPDATED), true);
  assert.equal(text.includes("Electronic Arts"), true);
  assert.equal(text.includes("Electronic Arts (EA)"), false);
  assert.equal(text.split(HELPER).length - 1, 1);
  assert.equal(text.includes(SECOND_HELPER), false);
  assert.equal(flat.includes('"Sony announces a game" (Reuters, Nov 13).'), true);
  assert.equal(flat.includes('"Live Nation adds a tour" (Nov 11).'), true);
  assert.equal(text.includes("javascript:"), false);
  assert.equal(html.includes("Living collections"), false);

  const empty = render({ data: { sections: [] }, loading: false, error: false, cardsError: false });
  assert.equal(empty, "");

  const loading = render({ data: null, loading: true, error: false, cardsError: false });
  assert.equal(visibleText(loading).join("\n"), COLLECTIONS_LOADING);

  const failed = render({ data: null, loading: false, error: true, cardsError: false });
  assert.equal(visibleText(failed).includes(COLLECTIONS_ERROR), true);
  assert.equal(visibleText(failed).includes("Try again"), true);

  const hidden = render({ data: null, loading: false, error: true, cardsError: true });
  assert.equal(hidden, "");

  const refresh = render({ data: payload(), loading: true, error: false, cardsError: false });
  assert.equal(refresh.includes(COLLECTIONS_LOADING), false);
  assert.equal(refresh.includes("Electronic Arts"), true);

  const phoneSource = fs.readFileSync(path.join(repoRoot, "mobile/Collections.js"), "utf8");
  assert.match(phoneSource, /Linking\.openURL\(url\)/);
  assert.match(phoneSource, /accessibilityRole="link"/);
  const webSource = fs.readFileSync(path.join(repoRoot, "frontend/src/Collections.jsx"), "utf8");
  assert.match(webSource, /target="_blank"/);
  assert.match(webSource, /rel="noopener noreferrer"/);
});

test("a collections 404 is an empty list and does not log the user out", () => {
  assert.deepEqual(collectionsAfterFailure({ status: 404, message: "Not Found" }), {
    data: { sections: [] },
    error: false,
  });
  assert.deepEqual(collectionsAfterFailure({ status: 500 }), { data: null, error: true });
  assert.deepEqual(collectionsAfterFailure(null), { data: null, error: true });

  const first = collectionsViewState({ loading: true, error: false, cardsError: false, data: null });
  assert.equal(first.mode, "loading");
  const again = collectionsViewState({
    loading: true,
    error: false,
    cardsError: false,
    data: payload(),
  });
  assert.equal(again.mode, "ready");
  assert.equal(again.sections[0].interest, "Gaming");

  const empty = collectionsViewState({
    loading: false,
    error: false,
    cardsError: false,
    data: { sections: [] },
  });
  assert.equal(empty.mode, "hidden");

  for (const relative of ["frontend/src/App.jsx", "mobile/App.js"]) {
    const source = fs.readFileSync(path.join(repoRoot, relative), "utf8");
    const start = source.indexOf("getCollections(userId)");
    const end = source.indexOf(".finally", start);
    const block = source.slice(start, end);
    assert.equal(block.includes("forgetUser"), false, relative);
    assert.match(block, /collectionsAfterFailure\(err\)/);
    assert.match(source, /getCards\([\s\S]*forgetUser\(SESSION_MISSING\)/);
  }
});

test("getCollections calls /collections with user_id and an optional interest", async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url) => {
    seen.push(String(url));
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({ sections: [] }),
    };
  };
  t.after(() => {
    globalThis.fetch = original;
  });

  assert.deepEqual(await getCollections("user-1"), { sections: [] });
  assert.equal(seen[0], "/api/collections?user_id=user-1");
  await getCollections("user-1", "Gaming");
  assert.equal(seen[1], "/api/collections?user_id=user-1&interest=Gaming");
  await getCollections("user-1", "");
  assert.equal(seen[2], "/api/collections?user_id=user-1");

  globalThis.fetch = async () => ({
    ok: false,
    status: 500,
    statusText: "Internal Server Error",
    json: async () => ({ detail: "Internal Server Error" }),
  });
  await assert.rejects(getCollections("user-1"), (err) => {
    assert.equal(err.message, NETWORK_ERROR);
    assert.equal(err.network, true);
    assert.equal(err.message.includes("500"), false);
    assert.equal(err.message.includes("Internal Server Error"), false);
    return true;
  });

  const previous = process.env.EXPO_PUBLIC_API_URL;
  process.env.EXPO_PUBLIC_API_URL = "http://127.0.0.1:9";
  t.after(() => {
    if (previous === undefined) delete process.env.EXPO_PUBLIC_API_URL;
    else process.env.EXPO_PUBLIC_API_URL = previous;
  });
  const phone = await import("../../mobile/api.js");
  let phoneUrl = "";
  globalThis.fetch = async (url) => {
    phoneUrl = String(url);
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({ sections: [] }),
    };
  };
  await phone.getCollections("abc", "Music");
  assert.equal(phoneUrl, "http://127.0.0.1:9/collections?user_id=abc&interest=Music");
  await phone.getCollections("abc");
  assert.equal(phoneUrl, "http://127.0.0.1:9/collections?user_id=abc");
});
