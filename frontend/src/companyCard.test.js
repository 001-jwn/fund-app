import assert from "node:assert/strict";
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";

const require = createRequire(import.meta.url);
const esbuild = require("esbuild");
const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

function visibleText(html) {
  return html
    .replace(/<[^>]+>/g, "\n")
    .split("\n")
    .map((line) => line.replace(/&#x27;/g, "'").replace(/&amp;/g, "&").trim())
    .filter(Boolean);
}

async function loadCard() {
  const outfile = path.join(repoRoot, "frontend/src/.company-card-render.mjs");
  await esbuild.build({
    absWorkingDir: repoRoot,
    entryPoints: [path.join(repoRoot, "frontend/src/App.jsx")],
    bundle: true,
    format: "esm",
    platform: "node",
    jsx: "automatic",
    loader: { ".js": "jsx" },
    external: ["react", "react-dom", "react/jsx-runtime", "react/jsx-dev-runtime"],
    nodePaths: [path.join(repoRoot, "frontend/node_modules")],
    outfile,
  });
  const loaded = await import(pathToFileURL(outfile).href);
  const { createElement } = await import("react");
  const { renderToStaticMarkup } = await import("react-dom/server");
  return (props) => renderToStaticMarkup(createElement(loaded.CompanyCard, props));
}

function baseCard(overrides) {
  return {
    ticker: "NVDA",
    short_name: "NVIDIA",
    company_name: "NVIDIA Corporation",
    why_line: "Games use these chips.",
    short_description: "Designs graphics chips.",
    current_price: 210.5,
    price_change_percent: 1.25,
    price_available: true,
    news_available: true,
    news_status: "ready",
    latest_news_headline: "NVIDIA ships a new chip",
    latest_news_summary: "The chip is for games.",
    news_date_label: "Nov 5",
    quarterly_summary: "Revenue rose.",
    quarter_label: "Quarter ended Oct 26",
    ...overrides,
  };
}

test("the swipe card renders with news and without news", async () => {
  const outfile = path.join(repoRoot, "frontend/src/.company-card-render.mjs");
  let render;
  try {
  render = await loadCard();
  const withNewsHtml = render({ card: baseCard(), showNews: true });
  const withNews = visibleText(withNewsHtml);
  assert.equal(withNewsHtml.includes("1M TREND"), false);
  assert.equal(withNews.includes("NVIDIA (NVDA)"), true);
  assert.equal(withNews.includes("NVIDIA ships a new chip"), true);
  assert.equal(withNews.includes("The chip is for games."), true);
  assert.equal(withNews.includes("Nov 5"), true);
  assert.equal(withNews.includes("Price: US$210.50, up 1.3%"), true);

  const quietHtml = render({
    card: baseCard({
      ticker: "AMD",
      short_name: "AMD",
      company_name: "Advanced Micro Devices, Inc.",
      news_status: "none",
      news_available: false,
      latest_news_headline: null,
      latest_news_summary: null,
      news_date_label: null,
      news_message: "No recent news about this company yet.",
      current_price: null,
      price_change_percent: null,
      price_available: false,
    }),
    showNews: true,
  });
  const quiet = visibleText(quietHtml);
  assert.equal(quietHtml.includes("1M TREND"), false);
  assert.equal(quietHtml.includes("Since you liked it"), false);
  assert.equal(quiet.includes("No recent news about this company yet."), true);
  assert.equal(quiet.includes("AMD"), true);
  assert.equal(quiet.includes("AMD (AMD)"), false);
  assert.equal(quiet.includes("Price:"), false);
  assert.equal(quiet.includes("Price: not available"), false);

  const missingHtml = render({
    card: baseCard({
      news_available: false,
      news_status: "unavailable",
      latest_news_headline: null,
      latest_news_summary: null,
      news_date_label: null,
    }),
    showNews: true,
  });
  const missing = visibleText(missingHtml);
  assert.equal(missing.join(" ").includes("Latest news: not available"), true);
  assert.equal(missing.includes("NVIDIA ships a new chip"), false);

  const rich = render({
    card: baseCard({
      interest: "food_drink",
      interest_tags: ["music", "food_drink"],
      how_they_make_money: "They sell coffee.",
      bull_case: "Stores stay busy.",
      bear_case: "Beans cost more.",
      sparkline_points: [{ close: 10 }, { price: 12 }, 11],
      pct_since_liked: 4.2,
      liked_price: 123.45,
    }),
    showNews: true,
    appearance: "night",
    userInterests: ["food_drink"],
  });
  const richText = visibleText(rich);
  assert.equal(richText.includes("Food & Drink · NVDA"), true);
  assert.equal(richText.includes("How they make money"), true);
  assert.equal(richText.includes("They sell coffee."), true);
  assert.equal(richText.includes("Good sign"), true);
  assert.equal(richText.includes("Watch out"), true);
  assert.equal(richText.includes("1M TREND"), true);
  assert.match(rich, /<polyline\b/);
  assert.equal(rich.includes("NaN"), false);
  assert.equal(rich.includes("#34D399"), true);
  assert.equal(richText.includes("Since you liked it: +4.2% · liked at $123.45"), true);

  const hiddenBadge = render({
    card: baseCard({ sparkline_points: [3], pct_since_liked: Number.NaN, how_they_make_money: "   " }),
    showNews: false,
  });
  assert.equal(hiddenBadge.includes("1M TREND"), false);
  assert.equal(hiddenBadge.includes("Since you liked it"), false);
  assert.equal(hiddenBadge.includes("How they make money"), false);
  assert.equal(hiddenBadge.includes("NaN"), false);
  } finally {
    fs.rmSync(outfile, { force: true });
  }
});
