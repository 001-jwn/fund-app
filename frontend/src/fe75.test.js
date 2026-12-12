import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { likeCompany } from "./api.js";
import {
  discoverLikeBody,
  discoverLikeHints,
  resultCardModel,
} from "./discoverView.js";
import {
  completeSentenceSnippet,
  formatNewsDateLabel,
  newsMetaLine,
  newsViewModel,
  safeNewsUrl,
} from "./newsView.js";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

function read(relative) {
  return fs.readFileSync(path.join(repoRoot, relative), "utf8");
}

test("news dates, sources, and urls stay readable when a field is missing", () => {
  assert.equal(formatNewsDateLabel("2026-12-12T15:04:05Z"), "Dec 12");
  assert.equal(formatNewsDateLabel(" 2026-11-05 "), "Nov 5");
  assert.equal(formatNewsDateLabel("Nov 5"), "Nov 5");
  assert.equal(formatNewsDateLabel(""), "");
  assert.equal(formatNewsDateLabel(null), "");

  assert.equal(newsMetaLine("Reuters", "Nov 5"), "Reuters · Nov 5");
  assert.equal(newsMetaLine("Reuters", ""), "Reuters");
  assert.equal(newsMetaLine("", "Nov 5"), "Nov 5");
  assert.equal(newsMetaLine(null, undefined), null);

  assert.equal(safeNewsUrl(" https://news.example/a "), "https://news.example/a");
  assert.equal(safeNewsUrl("http://news.example/b"), "http://news.example/b");
  assert.equal(safeNewsUrl("HTTPS://news.example/c"), "HTTPS://news.example/c");
  for (const bad of ["", "   ", null, "javascript:alert(1)", "data:text/html,hi", "ftp://news.example/a", "not a url"]) {
    assert.equal(safeNewsUrl(bad), "", String(bad));
  }
});

test("a news snippet stops at the last complete sentence and never ends on a fragment", () => {
  assert.equal(completeSentenceSnippet("The chip is for games."), "The chip is for games.");
  assert.equal(completeSentenceSnippet("The chip is for games. The"), "The chip is for games.");
  assert.equal(completeSentenceSnippet("Revenue rose 12%. The company said The"), "Revenue rose 12%.");
  assert.equal(completeSentenceSnippet("Wait! Really?"), "Wait! Really?");
  assert.equal(completeSentenceSnippet("Wait! The"), "Wait!");
  assert.equal(completeSentenceSnippet("Is this real? Maybe not"), "Is this real?");
  assert.equal(completeSentenceSnippet("Shares closed at $1.50 today."), "Shares closed at $1.50 today.");
  assert.equal(completeSentenceSnippet("Shares closed at $1.50"), null);
  assert.equal(completeSentenceSnippet("The"), null);
  assert.equal(completeSentenceSnippet("Hello world"), null);
  assert.equal(completeSentenceSnippet(""), null);
  assert.equal(completeSentenceSnippet("   "), null);
  assert.equal(completeSentenceSnippet(null), null);
  assert.equal(completeSentenceSnippet(undefined), null);
});

test("the news view model is a bold headline, a source-date line, a full sentence, and a safe link", () => {
  const model = newsViewModel({
    news_available: true,
    news_status: "ready",
    latest_news_headline: "NVIDIA ships a new chip",
    latest_news_source: "Reuters",
    latest_news_url: " https://news.example/nvda ",
    latest_news_published_at: "2026-11-05T18:00:00Z",
    latest_news_date: "2026-11-05",
    news_date_label: "Nov 5",
    latest_news_summary: "The chip is for games. The",
  });
  assert.equal(model.headline, "NVIDIA ships a new chip");
  assert.equal(model.meta, "Reuters · Nov 5");
  assert.equal(model.summary, "The chip is for games.");
  assert.equal(model.url, "https://news.example/nvda");

  const sourceOnly = newsViewModel({
    news_available: true,
    latest_news_headline: "A headline",
    latest_news_source: "Bloomberg",
    latest_news_summary: "Just a fragment",
    latest_news_url: "javascript:alert(1)",
  });
  assert.equal(sourceOnly.meta, "Bloomberg");
  assert.equal(sourceOnly.summary, null);
  assert.equal(sourceOnly.url, null);

  const dateOnly = newsViewModel({
    news_available: true,
    latest_news_headline: "A headline",
    latest_news_published_at: "2026-12-12T00:30:00Z",
    latest_news_summary: null,
  });
  assert.equal(dateOnly.meta, "Dec 12");
  assert.equal(dateOnly.summary, null);
  assert.equal(dateOnly.url, null);

  assert.equal(newsViewModel({ news_available: false, latest_news_headline: "Hidden" }), null);
  assert.equal(newsViewModel({ news_status: "none", news_available: true, latest_news_headline: "Hidden" }), null);
  assert.equal(newsViewModel({ news_available: true, latest_news_headline: "  " }), null);
  assert.equal(newsViewModel(null), null);
});

test("other_public discover likes post the public hints and skip nulls, private, and not_found", () => {
  const other = resultCardModel({
    state: "other_public",
    brand_name: "Neutrogena",
    parent_name: "Kenvue Inc.",
    ticker: "KVUE",
    ownership_line: "Neutrogena is owned by Kenvue Inc. (KVUE).",
    note: "Consumer health company.",
    logo_url: "https://cdn.example/k.png",
    current_price: 21.5,
    price_change_percent: 1.25,
    short_description: null,
    card: { ticker: "KVUE", company_name: "Should not be the card" },
  }, []);
  assert.equal(other.showLike, true);
  assert.equal(other.likeLabel, "Like");
  assert.equal(other.card, null);
  assert.equal(other.companyName, "Kenvue Inc.");
  assert.deepEqual(discoverLikeBody("user-1", other.ticker, {
    company_name: other.companyName,
    logo_url: other.logoUrl,
    current_price: other.currentPrice,
    price_change_percent: other.priceChangePercent,
    short_description: other.shortDescription,
  }), {
    user_id: "user-1",
    ticker: "KVUE",
    source: "discover",
    company_name: "Kenvue Inc.",
    logo_url: "https://cdn.example/k.png",
    current_price: 21.5,
    price_change_percent: 1.25,
    short_description: "Consumer health company.",
  });

  assert.deepEqual(discoverLikeBody("user-1", "KVUE", {
    company_name: null,
    logo_url: undefined,
    current_price: null,
    price_change_percent: undefined,
    short_description: null,
    extra: "ignored",
  }), {
    user_id: "user-1",
    ticker: "KVUE",
    source: "discover",
  });
  assert.deepEqual(discoverLikeHints({
    company_name: "",
    parent_name: "Kenvue Inc.",
    logo_url: "javascript:alert(1)",
    logoUrl: "https://cdn.example/fallback.png",
    current_price: null,
    currentPrice: 18,
    price_change_percent: undefined,
    short_description: undefined,
    explanation: "Saved from search.",
  }), {
    company_name: "Kenvue Inc.",
    current_price: 18,
    short_description: "Saved from search.",
  });

  const privately = resultCardModel({
    state: "private",
    ticker: "TJ",
    brand_name: "Trader Joe's",
    ownership_line: "Trader Joe's is privately owned.",
  }, []);
  assert.equal(privately.showLike, false);
  assert.equal(resultCardModel({ state: "not_found", ticker: "ZZZZ" }, []).showLike, false);
  assert.equal(resultCardModel({ state: "other_public", ticker: "   ", parent_name: "Nowhere" }, []).showLike, false);
});

test("likeCompany sends discover hints and drops null or undefined ones", async (t) => {
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    calls.push({ url: String(url), options });
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  };
  t.after(() => {
    globalThis.fetch = original;
  });

  await likeCompany("user-1", "KVUE", "discover", {
    company_name: "Kenvue Inc.",
    logo_url: "https://cdn.example/k.png",
    current_price: 21.5,
    price_change_percent: -2.04,
    short_description: "Consumer health company.",
    extra: "nope",
  });
  await likeCompany("user-1", "KVUE", "discover", {
    company_name: null,
    logo_url: undefined,
    current_price: null,
    price_change_percent: undefined,
    short_description: null,
  });

  assert.deepEqual(JSON.parse(calls[0].options.body), {
    user_id: "user-1",
    ticker: "KVUE",
    source: "discover",
    company_name: "Kenvue Inc.",
    logo_url: "https://cdn.example/k.png",
    current_price: 21.5,
    price_change_percent: -2.04,
    short_description: "Consumer health company.",
  });
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[0].url.endsWith("/like"), true);
  assert.deepEqual(JSON.parse(calls[1].options.body), {
    user_id: "user-1",
    ticker: "KVUE",
    source: "discover",
  });
});

test("shared pure modules stay byte-identical, including the news view", () => {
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
