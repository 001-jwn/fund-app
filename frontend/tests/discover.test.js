import assert from "node:assert/strict";
import { createRequire } from "node:module";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { likeCompany, discoverBarcode, discoverSearch } from "../src/api.js";
import {
  DISCOVER_COPY,
  barcodeResultModel,
  barcodeValidationMessage,
  blankQueryMessage,
  discoverErrorMessage,
  normalizeBarcode,
  searchResultModel,
  withLikedState,
} from "../src/discoverView.js";

const require = createRequire(import.meta.url);
const esbuild = require("esbuild");
const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const copyPath = path.join(repoRoot, "backend/app/seed/discovery_copy.json");

function read(relative) {
  return fs.readFileSync(path.join(repoRoot, relative), "utf8");
}

function camelize(value) {
  if (Array.isArray(value)) return value.map(camelize);
  if (!value || typeof value !== "object") return value;
  const out = {};
  for (const [key, item] of Object.entries(value)) {
    const name = key.replace(/_([a-z])/g, (_, letter) => letter.toUpperCase());
    out[name] = camelize(item);
  }
  return out;
}

function visibleText(html) {
  return html
    .replace(/<[^>]+>/g, "\n")
    .split("\n")
    .map((line) => line.replace(/&#x27;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, '"').trim())
    .filter(Boolean);
}

function catalogResult(overrides = {}) {
  return {
    state: "catalog_public",
    brand_name: "Gatorade",
    parent_name: "PepsiCo, Inc.",
    ticker: "PEP",
    ownership_line: "Gatorade is owned by PepsiCo, Inc. (PEP).",
    note: null,
    already_liked: false,
    card: {
      ticker: "PEP",
      company_name: "PepsiCo, Inc.",
      short_name: "PepsiCo",
      why_line: "Gatorade is one of its drink brands.",
      how_they_make_money: "Sells drinks and snacks.",
      bull_case: "People buy these drinks every week.",
      bear_case: "Shoppers can switch brands.",
    },
    ...overrides,
  };
}

test("discover copy matches the beginner micro-copy", () => {
  const spec = JSON.parse(fs.readFileSync(copyPath, "utf8"));
  assert.equal(DISCOVER_COPY.nav.tabLabel, spec.nav.tab_label);
  assert.deepEqual(DISCOVER_COPY.screen, camelize(spec.screen));
  assert.deepEqual(DISCOVER_COPY.states, camelize(spec.states));
  const scanner = camelize(spec.scanner);
  delete scanner.permissionIosUsageDescription;
  assert.deepEqual(DISCOVER_COPY.scanner, scanner);
  assert.deepEqual(DISCOVER_COPY.errors, camelize(spec.errors));
  assert.equal(
    JSON.parse(read("mobile/app.json")).expo.ios.infoPlist.NSCameraUsageDescription,
    spec.scanner.permission_ios_usage_description,
  );
});

test("barcode normalization keeps 8 to 14 digits and drops spaces and hyphens", () => {
  assert.equal(normalizeBarcode("  0120-0000 1598 "), "012000001598");
  assert.equal(normalizeBarcode("0120 00001598"), "012000001598");
  assert.equal(normalizeBarcode("12345678"), "12345678");
  assert.equal(normalizeBarcode("12345678901234"), "12345678901234");
  for (const bad of ["", "   ", "1234567", "123456789012345", "01200000A598", "abcdefgh", null, undefined, "12-34-56"]) {
    assert.equal(normalizeBarcode(bad), null, String(bad));
    assert.equal(barcodeValidationMessage(bad), DISCOVER_COPY.scanner.invalidBarcodeError, String(bad));
  }
  assert.equal(barcodeValidationMessage("0120-0000-1598"), "");
});

test("a blank search is rejected locally with the empty-query sentence", () => {
  assert.equal(blankQueryMessage(""), DISCOVER_COPY.errors.emptyQuery);
  assert.equal(blankQueryMessage("   "), DISCOVER_COPY.errors.emptyQuery);
  assert.equal(blankQueryMessage(null), DISCOVER_COPY.errors.emptyQuery);
  assert.equal(blankQueryMessage("Oreo"), "");
  const web = read("frontend/src/Discover.jsx");
  const phone = read("mobile/Discover.js");
  for (const source of [web, phone]) {
    const body = source.slice(source.indexOf("async function runSearch"), source.indexOf("async function runBarcode"));
    assert.ok(body.indexOf("blankQueryMessage") !== -1);
    assert.ok(body.indexOf("blankQueryMessage") < body.indexOf("discoverSearch"));
    const barcode = source.slice(source.indexOf("async function runBarcode"), source.indexOf("function clearAll"));
    assert.ok(barcode.indexOf("barcodeValidationMessage") < barcode.indexOf("discoverBarcode"));
  }
});

test("network failures use the discover sentence and hide raw status codes", () => {
  assert.equal(discoverErrorMessage({ network: true, message: "HTTP 500" }), DISCOVER_COPY.errors.networkUnavailable);
  assert.equal(discoverErrorMessage({ message: "status 404" }), DISCOVER_COPY.errors.networkUnavailable);
  assert.equal(discoverErrorMessage({ message: "" }), DISCOVER_COPY.errors.networkUnavailable);
  assert.equal(
    discoverErrorMessage({ message: "We couldn't find your saved picks. Please choose your interests again." }),
    "We couldn't find your saved picks. Please choose your interests again.",
  );
});

test("search maps all four discover states and a miss", () => {
  const catalog = searchResultModel({
    query: "Gatorade",
    results: [catalogResult()],
    empty_message: null,
  }, []);
  assert.equal(catalog.kind, "results");
  assert.equal(catalog.items[0].badge, "In your deck");
  assert.equal(catalog.items[0].ownershipLine, "Gatorade is owned by PepsiCo, Inc. (PEP).");
  assert.equal(catalog.items[0].scannedLine, "");
  assert.equal(catalog.items[0].showLike, true);
  assert.equal(catalog.items[0].likeLabel, "Like");
  assert.equal(catalog.items[0].alreadyLiked, false);
  assert.equal(catalog.items[0].card.ticker, "PEP");
  assert.equal(catalog.items[0].helper, DISCOVER_COPY.states.catalogPublic.helper);

  const other = searchResultModel({
    query: "Neutrogena",
    results: [{
      state: "other_public",
      brand_name: "Neutrogena",
      parent_name: "Kenvue Inc.",
      ticker: "KVUE",
      ownership_line: "Neutrogena is owned by Kenvue Inc. (KVUE).",
      note: "Consumer health company spun off from Johnson & Johnson in 2023.",
      already_liked: false,
      card: { ticker: "KVUE" },
    }],
  }, []);
  assert.equal(other.items[0].badge, "Public company");
  assert.equal(other.items[0].explanation, "Consumer health company spun off from Johnson & Johnson in 2023.");
  assert.equal(other.items[0].helper, DISCOVER_COPY.states.otherPublic.helper);
  assert.equal(other.items[0].actionLabel, "Search another");
  assert.equal(other.items[0].card, null);
  assert.equal(other.items[0].showLike, false);

  const plainOther = searchResultModel({
    query: "Acme",
    results: [{
      state: "other_public",
      brand_name: "Acme",
      parent_name: "Acme Holdings",
      ticker: "ACME",
      ownership_line: "Acme is owned by Acme Holdings (ACME).",
      note: "  ",
    }],
  }, []);
  assert.equal(
    plainOther.items[0].explanation,
    "Acme Holdings trades on the stock market under ACME, though it isn't in your fun(d) swipe deck yet.",
  );

  const privateResult = searchResultModel({
    query: "Trader Joe's",
    results: [{
      state: "private",
      brand_name: "Trader Joe's",
      parent_name: "Trader Joe's (Aldi Nord)",
      ticker: null,
      ownership_line: "Trader Joe's is owned by Trader Joe's (Aldi Nord), a private company.",
      note: "Owned by the Albrecht family's Aldi Nord group, so its shares aren't traded on any public stock market.",
      card: { ticker: "TJ" },
    }],
  }, []);
  assert.equal(privateResult.items[0].badge, "Private company");
  assert.match(privateResult.items[0].explanation, /Albrecht/);
  assert.equal(privateResult.items[0].card, null);
  assert.equal(privateResult.items[0].privateCallout.heading, "What does private mean?");
  assert.equal(privateResult.items[0].privateCallout.body, DISCOVER_COPY.states.private.whatThisMeansBody);
  assert.equal(privateResult.items[0].actionLabel, "Search another");

  const privateDefault = searchResultModel({
    query: "Quiet Co",
    results: [{
      state: "private",
      brand_name: "Quiet Co",
      ownership_line: "Quiet Co is privately owned.",
      note: "",
    }],
  }, []);
  assert.equal(privateDefault.items[0].explanation, DISCOVER_COPY.states.private.defaultExplanation);

  const miss = searchResultModel({
    query: "zzzznotabrand",
    results: [],
    empty_message: 'We couldn\'t find "zzzznotabrand" yet. Check the spelling or try the parent company or brand name on the package.',
  }, []);
  assert.equal(miss.kind, "not_found");
  assert.equal(miss.badge, "Not matched yet");
  assert.equal(miss.title, 'We couldn\'t find "zzzznotabrand" yet.');
  assert.equal(miss.body, "Check the spelling or try the parent company or brand name on the package.");
});

test("barcode results cover the deck, other public, private, and every miss", () => {
  const deck = barcodeResultModel({
    state: "catalog_public",
    lookup_available: true,
    product_name: "THIRST QUENCHER",
    scanned_brand: "Gatorade",
    result: catalogResult(),
  }, []);
  assert.equal(deck.items[0].badge, "In your deck");
  assert.equal(deck.items[0].scannedLine, "Scanned: THIRST QUENCHER");
  assert.equal(deck.items[0].showLike, true);

  const other = barcodeResultModel({
    state: "other_public",
    lookup_available: true,
    product_name: "Cleansing Towelettes",
    result: {
      state: "other_public",
      brand_name: "Neutrogena",
      parent_name: "Kenvue Inc.",
      ticker: "KVUE",
      ownership_line: "Neutrogena is owned by Kenvue Inc. (KVUE).",
      note: null,
    },
  }, []);
  assert.equal(other.items[0].badge, "Public company");
  assert.equal(other.items[0].scannedLine, "Scanned: Cleansing Towelettes");
  assert.match(other.items[0].explanation, /Kenvue Inc\./);
  assert.equal(other.items[0].actionLabel, "Search another");

  const privately = barcodeResultModel({
    state: "private",
    lookup_available: true,
    product_name: "Energy Drink",
    result: {
      state: "private",
      brand_name: "Red Bull",
      ownership_line: "Red Bull is owned by Red Bull GmbH, a private company.",
      note: "Privately owned by the Mateschitz and Yoovidhya families in Austria and Thailand, so it has no public stock.",
    },
  }, []);
  assert.equal(privately.items[0].badge, "Private company");
  assert.equal(privately.items[0].scannedLine, "Scanned: Energy Drink");
  assert.match(privately.items[0].explanation, /Mateschitz/);
  assert.ok(privately.items[0].privateCallout);

  const paused = barcodeResultModel({
    state: "not_found",
    lookup_available: false,
    scanned_brand: "Gatorade",
    product_name: "Gatorade",
    message: "",
  }, []);
  assert.equal(paused.variant, "unavailable");
  assert.equal(paused.title, DISCOVER_COPY.errors.barcodeServiceUnavailable);
  assert.equal(paused.searchBrandLabel, "");

  const pausedMessage = barcodeResultModel({
    state: "not_found",
    lookup_available: false,
    message: "Barcode lookup is taking a break right now. Try typing the brand name from the package instead.",
  }, []);
  assert.equal(pausedMessage.title, DISCOVER_COPY.errors.barcodeServiceUnavailable);

  const brand = barcodeResultModel({
    state: "not_found",
    lookup_available: true,
    scanned_brand: "Zedunko",
    product_name: "Zedunko Soda",
    message: 'We scanned "Zedunko" (Zedunko Soda), but don\'t have its owner mapped yet.',
  }, []);
  assert.equal(brand.variant, "brand");
  assert.equal(brand.scannedBrand, "Zedunko");
  assert.match(brand.title, /Zedunko/);
  assert.equal(brand.searchBrandLabel, "Search brand");

  const product = barcodeResultModel({
    state: "not_found",
    lookup_available: true,
    product_name: "Mystery Crunch",
    scanned_brand: " ",
  }, []);
  assert.equal(product.variant, "product");
  assert.equal(product.title, 'We found "Mystery Crunch", but couldn\'t match its owner yet.');
  assert.equal(product.searchBrandLabel, "");

  const unknown = barcodeResultModel({
    state: "not_found",
    lookup_available: true,
    product_name: null,
    scanned_brand: null,
    message: "We couldn't recognize that barcode.",
  }, []);
  assert.equal(unknown.variant, "unknown");
  assert.equal(unknown.title, "We couldn't recognize that barcode.");
  assert.equal(unknown.body, DISCOVER_COPY.states.notFound.barcodeUnknownBody);
  assert.equal(unknown.tryAgainLabel, "Try again");
  assert.equal(unknown.scanAnotherLabel, "Scan another");
});

test("already_liked updates the Like button without another search", () => {
  const payload = { query: "Gatorade", results: [catalogResult()], empty_message: null };
  const before = searchResultModel(payload, []);
  assert.equal(before.items[0].likeLabel, "Like");
  assert.equal(before.items[0].alreadyMatchedNote, "");

  const fromMatches = searchResultModel(payload, ["PEP"]);
  assert.equal(fromMatches.items[0].alreadyLiked, true);
  assert.equal(fromMatches.items[0].likeLabel, "In Matches");
  assert.equal(fromMatches.items[0].alreadyMatchedNote, "Already in your Matches.");

  const fromServer = searchResultModel({
    query: "Gatorade",
    results: [catalogResult({ already_liked: true })],
  }, []);
  assert.equal(fromServer.items[0].likeLabel, "In Matches");

  const updated = withLikedState(before, ["PEP"]);
  assert.equal(updated.items[0].alreadyLiked, true);
  assert.equal(updated.items[0].likeLabel, "In Matches");
  assert.equal(updated.items[0].card.ticker, "PEP");
  assert.equal(before.items[0].alreadyLiked, false);

  const revoked = withLikedState(fromServer, { revokedTickers: ["PEP"] });
  assert.equal(revoked.items[0].alreadyLiked, false);
  assert.equal(revoked.items[0].likeLabel, "Like");

  const local = withLikedState(before, { localTickers: ["PEP"] });
  assert.equal(local.items[0].likeLabel, "In Matches");
});

test("discover requests and discover likes use the backend contract", async (t) => {
  const original = globalThis.fetch;
  const calls = [];
  globalThis.fetch = async (url, options = {}) => {
    calls.push({ url: String(url), options });
    return {
      ok: true,
      status: 200,
      json: async () => ({ ok: true, results: [], query: "Gatorade" }),
    };
  };
  t.after(() => {
    globalThis.fetch = original;
  });

  await discoverSearch("Gatorade", "user-1", 8);
  await discoverSearch("Oreo");
  await discoverBarcode("012000001598", "user-1");
  await discoverBarcode("12345678", "");
  await likeCompany("user-1", "PEP", "discover");
  await likeCompany("user-1", "KO");

  assert.equal(calls[0].url, "/api/discover/search?q=Gatorade&limit=8&user_id=user-1");
  assert.equal(calls[1].url, "/api/discover/search?q=Oreo&limit=8");
  assert.equal(calls[1].url.includes("user_id"), false);
  assert.equal(calls[2].url, "/api/discover/barcode/012000001598?user_id=user-1");
  assert.equal(calls[3].url, "/api/discover/barcode/12345678");
  assert.deepEqual(JSON.parse(calls[4].options.body), { user_id: "user-1", ticker: "PEP", source: "discover" });
  assert.equal(calls[4].options.method, "POST");
  assert.deepEqual(JSON.parse(calls[5].options.body), { user_id: "user-1", ticker: "KO" });
  assert.equal(Object.hasOwn(JSON.parse(calls[5].options.body), "source"), false);

  const previous = process.env.EXPO_PUBLIC_API_URL;
  process.env.EXPO_PUBLIC_API_URL = "http://127.0.0.1:9";
  const phone = await import("../../mobile/api.js");
  t.after(() => {
    if (previous === undefined) delete process.env.EXPO_PUBLIC_API_URL;
    else process.env.EXPO_PUBLIC_API_URL = previous;
  });
  calls.length = 0;
  await phone.discoverSearch("Hoka", "user-2", 4);
  await phone.discoverBarcode("00000000", "user-2");
  await phone.likeCompany("user-2", "NKE", "discover");
  await phone.likeCompany("user-2", "NKE");
  assert.equal(calls[0].url, "http://127.0.0.1:9/discover/search?q=Hoka&limit=4&user_id=user-2");
  assert.equal(calls[1].url, "http://127.0.0.1:9/discover/barcode/00000000?user_id=user-2");
  assert.deepEqual(JSON.parse(calls[2].options.body), { user_id: "user-2", ticker: "NKE", source: "discover" });
  assert.equal(Object.hasOwn(JSON.parse(calls[3].options.body), "source"), false);
});

test("shared pure modules stay byte-identical and FINNHUB stays out of the clients", () => {
  const pairs = [
    ["frontend/src/theme.js", "mobile/theme.js"],
    ["frontend/src/collectionsView.js", "mobile/collectionsView.js"],
    ["frontend/src/cardText.js", "mobile/cardText.js"],
    ["frontend/src/discoverView.js", "mobile/discoverView.js"],
    ["frontend/src/alertView.js", "mobile/alertView.js"],
  ];
  for (const [web, phone] of pairs) {
    assert.equal(read(web), read(phone), web);
  }
  const pkg = JSON.parse(read("mobile/package.json"));
  assert.equal(pkg.dependencies["expo-camera"], "~58.0.14");
  assert.deepEqual(Object.keys(pkg.dependencies).sort(), [
    "@react-native-async-storage/async-storage",
    "expo",
    "expo-camera",
    "expo-status-bar",
    "react",
    "react-native",
    "react-native-safe-area-context",
  ]);
  const hits = [];
  for (const relative of ["frontend/src", "frontend/index.html", "mobile"]) {
    const full = path.join(repoRoot, relative);
    const stat = fs.statSync(full);
    if (stat.isDirectory()) {
      const stack = [full];
      while (stack.length) {
        const dir = stack.pop();
        for (const name of fs.readdirSync(dir)) {
          if (name === "node_modules" || name === "dist" || name === ".expo") continue;
          const child = path.join(dir, name);
          if (fs.statSync(child).isDirectory()) stack.push(child);
          else if (fs.readFileSync(child).includes("FINNHUB")) hits.push(path.relative(repoRoot, child));
        }
      }
    } else if (fs.readFileSync(full).includes("FINNHUB")) {
      hits.push(relative);
    }
  }
  assert.deepEqual(hits, []);
});

test("web and iPhone discover screens keep the scanner and the swipe deck", () => {
  const web = read("frontend/src/App.jsx");
  const phone = read("mobile/App.js");
  const webDiscover = read("frontend/src/Discover.jsx");
  const phoneDiscover = read("mobile/Discover.js");
  for (const source of [web, phone]) {
    assert.match(source, /Discover/);
    assert.match(source, /screen === "discover"/);
    assert.match(source, /likeCompany\(userId, ticker\)/);
    assert.match(source, /onDiscoverLiked/);
    assert.match(source, /getMatches\(userId\)/);
  }
  assert.match(web, />\s*Discover\s*</);
  assert.match(phone, /label="Discover"/);
  assert.match(web, /PanResponder|window\.scrollTo/);
  assert.match(phone, /PanResponder/);
  assert.match(phone, /swipeDecision\(/);
  assert.match(phone, /onPanResponderTerminationRequest: \(\) => false/);
  assert.match(webDiscover, /placeholder=\{COPY\.screen\.searchPlaceholder\}/);
  assert.match(webDiscover, /likeCompany\(userId, item\.ticker, "discover"\)/);
  assert.match(phoneDiscover, /likeCompany\(userId, item\.ticker, "discover"\)/);
  assert.match(phoneDiscover, /CameraView/);
  assert.match(phoneDiscover, /useCameraPermissions/);
  assert.match(phoneDiscover, /barcodeScannerSettings=\{\{ barcodeTypes: \["upc_a", "upc_e", "ean13", "ean8"\] \}\}/);
  assert.match(phoneDiscover, /onBarcodeScanned=\{acceptingScan \? onBarcodeScanned : undefined\}/);
  assert.match(phoneDiscover, /enableTorch=\{torch\}/);
  assert.match(phoneDiscover, /scanLock\.current/);
  assert.match(phoneDiscover, /Linking\.openSettings\(\)/);
  assert.match(phoneDiscover, /COPY\.scanner\.torchOnButton/);
  assert.match(phoneDiscover, /COPY\.scanner\.torchOffButton/);
  assert.equal(webDiscover.includes("CameraView"), false);
  assert.equal(webDiscover.includes("expo-camera"), false);
});

test("discover screens render the four states in plain language", async () => {
  const outfile = path.join(repoRoot, "frontend/tests/.discover-render.mjs");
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
  try {
    const loaded = await import(pathToFileURL(outfile).href);
    const { createElement } = await import("react");
    const { renderToStaticMarkup } = await import("react-dom/server");
    const render = (element) => visibleText(renderToStaticMarkup(element));

    const screenHtml = renderToStaticMarkup(createElement(loaded.default, {
      userId: "user-1",
      likedTickers: [],
      onLiked() {},
      renderCard: () => null,
    }));
    const screen = visibleText(screenHtml);
    assert.equal(screen.includes(DISCOVER_COPY.screen.title), true);
    assert.equal(screen.includes(DISCOVER_COPY.screen.subtitle), true);
    assert.match(screenHtml, /placeholder="Try Gatorade, PlayStation, Oreo, or Trader Joe(?:'|&#x27;)s"/);
    assert.equal(screen.includes("Gatorade"), true);
    assert.equal(screen.includes("Trader Joe's"), true);
    assert.equal(screen.includes(DISCOVER_COPY.screen.scanCtaWeb), true);
    assert.equal(screen.includes(DISCOVER_COPY.screen.emptyPrompt), true);

    const catalog = searchResultModel({ query: "Gatorade", results: [catalogResult()] }, []);
    const catalogText = render(createElement(loaded.DiscoverResults, {
      model: catalog,
      likingTicker: "",
      onLike() {},
      onSearchAnother() {},
      onSearchBrand() {},
      onTryAgain() {},
      onScanAnother() {},
      renderCard: () => createElement("p", null, "Company card"),
    }));
    assert.equal(catalogText.includes("In your deck"), true);
    assert.equal(catalogText.includes("Gatorade is owned by PepsiCo, Inc. (PEP)."), true);
    assert.equal(catalogText.includes("Company card"), true);
    assert.equal(catalogText.includes("Like"), true);
    assert.equal(catalogText.includes(DISCOVER_COPY.states.catalogPublic.helper), true);

    const liked = withLikedState(catalog, ["PEP"]);
    const likedText = render(createElement(loaded.DiscoverResults, {
      model: liked,
      likingTicker: "",
      onLike() {},
      onSearchAnother() {},
      onSearchBrand() {},
      onTryAgain() {},
      onScanAnother() {},
      renderCard: () => createElement("p", null, "Company card"),
    }));
    assert.equal(likedText.includes("In Matches"), true);
    assert.equal(likedText.includes("Already in your Matches."), true);

    const other = searchResultModel({
      query: "Neutrogena",
      results: [{
        state: "other_public",
        ownership_line: "Neutrogena is owned by Kenvue Inc. (KVUE).",
        note: "Consumer health company spun off from Johnson & Johnson in 2023.",
        parent_name: "Kenvue Inc.",
        ticker: "KVUE",
      }],
    }, []);
    const otherText = render(createElement(loaded.DiscoverResults, { model: other, onSearchAnother() {} }));
    assert.equal(otherText.includes("Public company"), true);
    assert.equal(otherText.includes("Search another"), true);
    assert.equal(otherText.includes("Consumer health company spun off from Johnson & Johnson in 2023."), true);

    const privately = searchResultModel({
      query: "Trader Joe's",
      results: [{
        state: "private",
        ownership_line: "Trader Joe's is owned by Trader Joe's (Aldi Nord), a private company.",
        note: "Owned by the Albrecht family's Aldi Nord group, so its shares aren't traded on any public stock market.",
      }],
    }, []);
    const privateText = render(createElement(loaded.DiscoverResults, { model: privately, onSearchAnother() {} }));
    assert.equal(privateText.includes("Private company"), true);
    assert.equal(privateText.includes("What does private mean?"), true);
    assert.equal(privateText.includes(DISCOVER_COPY.states.private.whatThisMeansBody), true);
    assert.equal(privateText.includes("Search another"), true);

    const miss = searchResultModel({
      query: "zzzznotabrand",
      results: [],
      empty_message: 'We couldn\'t find "zzzznotabrand" yet. Check the spelling or try the parent company or brand name on the package.',
    }, []);
    const missText = render(createElement(loaded.DiscoverResults, { model: miss }));
    assert.equal(missText.includes("Not matched yet"), true);
    assert.equal(missText.includes('We couldn\'t find "zzzznotabrand" yet.'), true);
    assert.equal(missText.includes("Check the spelling or try the parent company or brand name on the package."), true);

    const brand = barcodeResultModel({
      state: "not_found",
      lookup_available: true,
      scanned_brand: "Zedunko",
      product_name: "Zedunko Soda",
      message: 'We scanned "Zedunko" (Zedunko Soda), but don\'t have its owner mapped yet.',
    }, []);
    const brandText = render(createElement(loaded.DiscoverResults, {
      model: brand,
      onSearchBrand() {},
    }));
    assert.equal(brandText.includes("Search brand"), true);
    assert.equal(brandText.some((line) => line.includes("Zedunko")), true);

    const unknown = barcodeResultModel({ state: "not_found", lookup_available: true }, []);
    const unknownText = render(createElement(loaded.DiscoverResults, {
      model: unknown,
      onTryAgain() {},
      onScanAnother() {},
    }));
    assert.equal(unknownText.includes("We couldn't recognize that barcode."), true);
    assert.equal(unknownText.includes("Try again"), true);
    assert.equal(unknownText.includes("Scan another"), true);
  } finally {
    fs.rmSync(outfile, { force: true });
  }
});
