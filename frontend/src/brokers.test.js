import assert from "node:assert/strict";
import { createRequire } from "node:module";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { searchResultModel } from "./discoverView.js";
import {
  BROKER_DISCLOSURE_NOTE,
  BROKER_STORAGE_KEY,
  BROKERS,
  DEFAULT_BROKER_ID,
  buildBrokerStockUrl,
  discoverMatchType,
  getBrokerById,
  isPublicDiscoverMatch,
  normalizeBrokerId,
  openInBrokerLabel,
} from "./brokers.js";

const require = createRequire(import.meta.url);
const esbuild = require("esbuild");
const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

const DISCLOSURE = "Opens in your broker — fun(d) is for discovery and doesn't execute trades.";

const EXPECTED = [
  ["robinhood", "Robinhood", "https://robinhood.com/stocks/AAPL"],
  ["fidelity", "Fidelity", "https://digital.fidelity.com/prgw/digital/research/quote/dashboard/summary?symbol=AAPL"],
  ["schwab", "Charles Schwab", "https://www.schwab.com/research/stocks/quotes/summary/AAPL"],
  ["webull", "Webull", "https://app.webull.com/quote/AAPL"],
  ["public", "Public", "https://public.com/stocks/aapl"],
  ["yahoo", "Yahoo Finance", "https://finance.yahoo.com/quote/AAPL"],
];

function read(relative) {
  return fs.readFileSync(path.join(repoRoot, relative), "utf8");
}

test("the website and iPhone broker modules stay byte-identical", () => {
  const web = fs.readFileSync(new URL("./brokers.js", import.meta.url));
  const phone = fs.readFileSync(new URL("../../mobile/brokers.js", import.meta.url));
  assert.equal(web.equals(phone), true);
  assert.equal(web.toString("utf8"), phone.toString("utf8"));
});

test("Robinhood is the default broker, in the saved order", () => {
  assert.equal(DEFAULT_BROKER_ID, "robinhood");
  assert.equal(BROKER_STORAGE_KEY, "fund_broker_id");
  assert.equal(BROKER_DISCLOSURE_NOTE, DISCLOSURE);
  assert.deepEqual(
    BROKERS.map((broker) => [broker.id, broker.label]),
    EXPECTED.map(([id, label]) => [id, label]),
  );
  assert.equal(BROKERS[0].id, DEFAULT_BROKER_ID);
  assert.equal(getBrokerById(undefined).id, "robinhood");
  assert.equal(getBrokerById(null).label, "Robinhood");
  assert.equal(getBrokerById("").label, "Robinhood");
  assert.equal(getBrokerById("not-a-broker").id, "robinhood");
  assert.equal(openInBrokerLabel("nope"), "Open in Robinhood");
  assert.equal(openInBrokerLabel("schwab"), "Open in Charles Schwab");
  assert.equal(openInBrokerLabel("yahoo"), "Open in Yahoo Finance");
});

test("broker ids normalize to a known id, or Robinhood", () => {
  assert.equal(normalizeBrokerId("robinhood"), "robinhood");
  assert.equal(normalizeBrokerId("  Fidelity "), "fidelity");
  assert.equal(normalizeBrokerId("SCHWAB"), "schwab");
  assert.equal(normalizeBrokerId("Webull"), "webull");
  assert.equal(normalizeBrokerId("public"), "public");
  assert.equal(normalizeBrokerId("yahoo"), "yahoo");
  for (const id of [null, undefined, 1, {}, [], "robin hood", "charles schwab", "javascript:alert(1)", "https://evil.test"]) {
    assert.equal(normalizeBrokerId(id), "robinhood", String(id));
  }
});

test("each broker opens an https stock page for AAPL", () => {
  for (const [id, , url] of EXPECTED) {
    const built = buildBrokerStockUrl(id, "AAPL");
    assert.equal(built, url, id);
    assert.equal(built.startsWith("https://"), true, id);
    assert.equal(built.includes("javascript:"), false, id);
    const parsed = new URL(built);
    assert.equal(parsed.protocol, "https:");
    assert.equal(parsed.username, "");
    assert.equal(parsed.password, "");
    assert.equal(buildBrokerStockUrl(id.toUpperCase(), " aapl "), url, id);
  }
  assert.equal(buildBrokerStockUrl("not-a-broker", "AAPL"), EXPECTED[0][2]);
  assert.equal(buildBrokerStockUrl("public", "Brk.B"), "https://public.com/stocks/brk.b");
  assert.equal(buildBrokerStockUrl("yahoo", "BRK.B"), "https://finance.yahoo.com/quote/BRK.B");
  assert.equal(buildBrokerStockUrl("fidelity", "BRK-B"),
    "https://digital.fidelity.com/prgw/digital/research/quote/dashboard/summary?symbol=BRK-B");
});

test("blank or unsafe tickers never become a link", () => {
  const bad = [
    "",
    "   ",
    null,
    undefined,
    12,
    "AA PL",
    "javascript:alert(1)",
    "https://evil.test",
    "http://evil.test/AAPL",
    "//evil.test",
    "../AAPL",
    "AAPL/../../etc",
    "AAPL?x=1",
    "AAPL#frag",
    "AAPL&symbol=MSFT",
    "<script>",
    "javascript",
    ".",
    "-AAPL",
    "12345",
    "AAAAAA",
    "AAPL\u0000",
    "\u0000AAPL",
  ];
  assert.equal(buildBrokerStockUrl("robinhood", "AAPL "), "https://robinhood.com/stocks/AAPL");
  assert.equal(buildBrokerStockUrl("robinhood", "\nAAPL\n"), "https://robinhood.com/stocks/AAPL");
  for (const ticker of bad) {
    for (const [id] of EXPECTED) {
      const built = buildBrokerStockUrl(id, ticker);
      assert.equal(built, null, `${id} ${String(ticker)}`);
    }
  }
  for (const [id] of EXPECTED) {
    const built = buildBrokerStockUrl(id, "AAPL");
    assert.equal(typeof built, "string");
    assert.equal(/^https:\/\//.test(built), true);
    assert.equal(/^javascript:/i.test(built), false);
    assert.equal(/^http:\/\//.test(built), false);
  }
});

test("discover broker links are only for public match types with a ticker", () => {
  assert.equal(discoverMatchType({ match_type: " private ", state: "catalog_public" }), "private");
  assert.equal(discoverMatchType({ state: " other_public " }), "other_public");
  assert.equal(discoverMatchType({ match_type: "", state: "catalog_public" }), "catalog_public");
  assert.equal(discoverMatchType(null), "");
  assert.equal(isPublicDiscoverMatch({ match_type: "catalog_public", ticker: "AAPL" }), true);
  assert.equal(isPublicDiscoverMatch({ state: "other_public", ticker: "KVUE" }), true);
  assert.equal(isPublicDiscoverMatch({ match_type: "private", state: "catalog_public", ticker: "AAPL" }), false);
  assert.equal(isPublicDiscoverMatch({ state: "private", ticker: "AAPL" }), false);
  assert.equal(isPublicDiscoverMatch({ state: "not_found", ticker: "AAPL" }), false);
  assert.equal(isPublicDiscoverMatch({ match_type: "not_found", state: "other_public" }), false);
  assert.equal(isPublicDiscoverMatch({}), false);
});

test("web saves the broker and links out, and iPhone opens https URLs", () => {
  const web = read("frontend/src/App.jsx");
  const phone = read("mobile/App.js");
  const webDiscover = read("frontend/src/Discover.jsx");
  const phoneDiscover = read("mobile/Discover.js");
  const webControls = read("frontend/src/BrokerControls.jsx");
  const phoneControls = read("mobile/BrokerControls.js");
  assert.match(web, /normalizeBrokerId\(readStored\(BROKER_STORAGE_KEY\)\)/);
  assert.match(web, /writeStored\(BROKER_STORAGE_KEY, next\)/);
  assert.match(web, /<BrokerPicker brokerId=\{brokerId\} onChange=\{chooseBroker\} \/>/);
  assert.match(web, /<BrokerOpenLink brokerId=\{brokerId\} ticker=\{match\.ticker\} \/>/);
  assert.match(phone, /AsyncStorage\.getItem\(BROKER_STORAGE_KEY\)/);
  assert.match(phone, /AsyncStorage\.setItem\(BROKER_STORAGE_KEY, next\)\.catch/);
  assert.match(phone, /<BrokerPicker brokerId=\{brokerId\} appearance=\{appearance\} onChange=\{chooseBroker\} \/>/);
  assert.match(phone, /<BrokerOpenButton/);
  assert.match(webDiscover, /isPublicDiscoverMatch\(item\)/);
  assert.match(phoneDiscover, /isPublicDiscoverMatch\(item\)/);
  assert.match(webControls, /target="_blank"/);
  assert.match(webControls, /rel="noopener noreferrer"/);
  assert.match(webControls, /href=\{url\}/);
  assert.match(webControls, /!url\.startsWith\("https:\/\/"\)/);
  assert.match(phoneControls, /!url\.startsWith\("https:\/\/"\)/);
  assert.match(phoneControls, /Linking\.openURL\(url\)\.catch/);
  assert.equal(webControls.includes("javascript:"), false);
  assert.equal(phoneControls.includes("javascript:"), false);
  assert.match(read("frontend/src/styles.css"), /a\.broker-open/);
  assert.match(read("frontend/src/styles.css"), /button\.broker-pill/);
});

test("public discover cards render the broker link and private cards do not", async () => {
  const outfile = path.join(repoRoot, "frontend/src/.brokers-render.mjs");
  const controlsOut = path.join(repoRoot, "frontend/src/.brokers-controls.mjs");
  try {
    await esbuild.build({
      absWorkingDir: repoRoot,
      entryPoints: [path.join(repoRoot, "frontend/src/Discover.jsx")],
      bundle: true,
      format: "esm",
      platform: "node",
      jsx: "automatic",
      external: ["react", "react-dom", "react/jsx-runtime", "react/jsx-dev-runtime"],
      outfile,
    });
    await esbuild.build({
      absWorkingDir: repoRoot,
      entryPoints: [path.join(repoRoot, "frontend/src/BrokerControls.jsx")],
      bundle: true,
      format: "esm",
      platform: "node",
      jsx: "automatic",
      external: ["react", "react-dom", "react/jsx-runtime", "react/jsx-dev-runtime"],
      outfile: controlsOut,
    });
    const loaded = await import(pathToFileURL(outfile).href);
    const controls = await import(pathToFileURL(controlsOut).href);
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const html = (props) => renderToStaticMarkup(createElement(loaded.DiscoverResults, {
      onSearchAnother() {},
      onLike() {},
      ...props,
    }));

    const catalog = searchResultModel({
      query: "Gatorade",
      results: [{
        state: "catalog_public",
        ticker: "PEP",
        ownership_line: "Gatorade is owned by PepsiCo, Inc. (PEP).",
        brand_name: "Gatorade",
      }],
    }, []);
    const catalogHtml = html({ model: catalog, brokerId: "fidelity" });
    assert.match(catalogHtml, /href="https:\/\/digital\.fidelity\.com\/prgw\/digital\/research\/quote\/dashboard\/summary\?symbol=PEP"/);
    assert.match(catalogHtml, /target="_blank"/);
    assert.match(catalogHtml, /rel="noopener noreferrer"/);
    assert.match(catalogHtml, /Open in Fidelity/);
    assert.match(catalogHtml, /Opens in your broker/);
    assert.equal(catalogHtml.includes("javascript:"), false);

    const other = searchResultModel({
      query: "Apple",
      results: [{ state: "other_public", ticker: "AAPL", ownership_line: "Apple (AAPL) is a public company.", parent_name: "Apple", brand_name: "Apple" }],
    }, []);
    const otherHtml = html({ model: other, brokerId: "yahoo" });
    assert.match(otherHtml, /href="https:\/\/finance\.yahoo\.com\/quote\/AAPL"/);
    assert.match(otherHtml, /Open in Yahoo Finance/);

    const privately = searchResultModel({
      query: "Trader Joe's",
      results: [{ state: "private", ownership_line: "Trader Joe's is privately owned.", ticker: "AAPL" }],
    }, []);
    const privateHtml = html({ model: privately, brokerId: "robinhood" });
    assert.equal(privateHtml.includes("broker-open"), false);
    assert.equal(privateHtml.includes("Open in"), false);
    assert.equal(privateHtml.includes("robinhood.com"), false);

    const miss = searchResultModel({ query: "zzzz", results: [] }, []);
    const missHtml = html({ model: miss, brokerId: "robinhood" });
    assert.equal(missHtml.includes("broker-open"), false);
    assert.equal(missHtml.includes("Open in"), false);

    const hidden = {
      kind: "results",
      items: [{
        state: "catalog_public",
        match_type: "not_found",
        ticker: "AAPL",
        badge: "In your deck",
        ownershipLine: "Apple",
        showLike: false,
        explanation: "",
        helper: "",
        scannedLine: "",
        alreadyMatchedNote: "",
        privateCallout: null,
        card: null,
        actionLabel: "",
      }],
    };
    const hiddenHtml = html({ model: hidden });
    assert.equal(hiddenHtml.includes("broker-open"), false);

    const blankTicker = searchResultModel({
      query: "Apple",
      results: [{ state: "other_public", ticker: "   ", ownership_line: "Apple", parent_name: "Apple", brand_name: "Apple" }],
    }, []);
    const blankHtml = html({ model: blankTicker, brokerId: "public" });
    assert.equal(blankHtml.includes("broker-open"), false);
    assert.equal(blankHtml.includes("public.com"), false);

    const pill = renderToStaticMarkup(createElement(controls.BrokerPicker, {
      brokerId: "webull",
      onChange() {},
    }));
    assert.match(pill, /Broker: Webull ▾/);
    assert.equal(pill.includes("role=\"listbox\""), false);

    const link = renderToStaticMarkup(createElement(controls.BrokerOpenLink, {
      brokerId: "public",
      ticker: "javascript:alert(1)",
    }));
    assert.equal(link, "");
    const safe = renderToStaticMarkup(createElement(controls.BrokerOpenLink, {
      brokerId: "public",
      ticker: "AAPL",
    }));
    assert.match(safe, /href="https:\/\/public\.com\/stocks\/aapl"/);
    assert.match(safe, /Open in Public/);
    assert.match(safe, /doesn(?:'|&#x27;)t execute trades/);
  } finally {
    fs.rmSync(outfile, { force: true });
    fs.rmSync(controlsOut, { force: true });
  }
});
