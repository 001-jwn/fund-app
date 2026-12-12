// Same file in frontend/src and mobile. Keep the two copies identical.
// Beginner-facing copy and pure helpers for brand search and barcode lookup.

export const DISCOVER_COPY = {
  nav: {
    tabLabel: "Discover",
  },
  screen: {
    title: "Discover",
    subtitle: "See who owns the brands and products you use every day.",
    searchLabel: "Search a brand or product",
    searchPlaceholder: "Try Gatorade, PlayStation, Oreo, or Trader Joe's",
    searchButton: "Search",
    clearButton: "Clear",
    scanCtaMobile: "Scan barcode",
    scanCtaWeb: "Enter barcode",
    quickExamplesHeading: "Try one of these",
    quickExamples: [
      "Gatorade",
      "PlayStation",
      "Instagram",
      "Oreo",
      "Hoka",
      "Trader Joe's",
      "Red Bull",
    ],
    emptyPrompt: "Type a brand name or scan a barcode to find the company behind it.",
    searchingLabel: "Looking up that brand...",
    scanningLookupLabel: "Checking that barcode...",
  },
  states: {
    catalogPublic: {
      badge: "In your deck",
      bannerTemplate: "{brand} is owned by {parent_name} ({ticker}).",
      bannerSameNameTemplate: "{parent_name} ({ticker}) is a public company in fun(d).",
      scannedPrefixTemplate: "Scanned: {product_name}",
      helper: "Here is the company card. Like it to save it to your Matches.",
      likeButton: "Like",
      likedButton: "In Matches",
      alreadyMatchedNote: "Already in your Matches.",
    },
    otherPublic: {
      badge: "Public company",
      bannerTemplate: "{brand} is owned by {parent_name} ({ticker}).",
      bannerSameNameTemplate: "{parent_name} ({ticker}) is a public company.",
      scannedPrefixTemplate: "Scanned: {product_name}",
      explanationTemplate: "{parent_name} trades on the stock market under {ticker}, though it isn't in your fun(d) swipe deck yet.",
      helper: "We only show full cards for the 80 companies currently in fun(d).",
      actionButton: "Search another",
    },
    private: {
      badge: "Private company",
      bannerTemplate: "{brand} is privately owned.",
      bannerWithParentTemplate: "{brand} is owned by {parent_name}, a private company.",
      scannedPrefixTemplate: "Scanned: {product_name}",
      defaultExplanation: "This brand is privately owned, so its shares aren't traded on the public stock market.",
      whatThisMeansHeading: "What does private mean?",
      whatThisMeansBody: "Private companies are owned by founders, families, or private investors instead of trading shares on a public stock exchange.",
      actionButton: "Search another",
    },
    notFound: {
      badge: "Not matched yet",
      searchTitleTemplate: "We couldn't find \"{query}\" yet.",
      searchBody: "Check the spelling or try the parent company or brand name on the package.",
      barcodeWithProductTitleTemplate: "We found \"{product_name}\", but couldn't match its owner yet.",
      barcodeWithBrandTitleTemplate: "We scanned \"{brand}\" ({product_name}), but don't have its owner mapped yet.",
      barcodeWithBrandAction: "Search brand",
      barcodeUnknownTitle: "We couldn't recognize that barcode.",
      barcodeUnknownBody: "Not every barcode is in public product databases. Try typing the brand name from the package instead.",
      tryAgainButton: "Try again",
    },
  },
  scanner: {
    modalTitle: "Scan a barcode",
    frameHint: "Point your camera at the barcode on any snack, drink, box, or tag.",
    supportedFormatsHint: "Works with standard store barcodes (UPC and EAN).",
    closeButton: "Close",
    scanAgainButton: "Scan another",
    torchOnButton: "Flash on",
    torchOffButton: "Flash off",
    permissionTitle: "Allow camera access",
    permissionBody: "fun(d) needs your camera to read product barcodes. You can also type a brand name instead.",
    permissionAllowButton: "Allow camera",
    permissionDeniedTitle: "Camera access is off",
    permissionDeniedBody: "Turn on camera access for Expo Go in your iPhone Settings, or type a brand name or barcode below.",
    permissionSettingsButton: "Open Settings",
    manualEntryHeading: "Enter a barcode number",
    manualEntryPlaceholder: "e.g. 012000001598",
    manualEntryHelper: "Type the 8 to 14 digits printed under the barcode.",
    manualEntryButton: "Look up",
    invalidBarcodeError: "Barcodes should be 8 to 14 digits with no letters. Check the number under the stripes and try again.",
  },
  errors: {
    emptyQuery: "Type a brand, product, or company name to search.",
    networkUnavailable: "Couldn't reach the fun(d) server right now. Make sure the server is running and try again.",
    barcodeServiceUnavailable: "Barcode lookup is taking a break right now. Try typing the brand name from the package instead.",
    likeFailed: "Couldn't save that match right now. Try again in a moment.",
  },
};

function clean(value) {
  return typeof value === "string" ? value.trim() : "";
}

export function fillTemplate(template, values) {
  return String(template == null ? "" : template).replace(/\{([A-Za-z0-9_]+)\}/g, (_, key) => {
    if (!values || values[key] == null) return "";
    return String(values[key]);
  });
}

// Digits only, length 8 to 14, after spaces and hyphens are removed.
export function normalizeBarcode(code) {
  const cleaned = String(code == null ? "" : code).trim().replace(/[\s-]+/g, "");
  if (/^\d{8,14}$/.test(cleaned)) return cleaned;
  return null;
}

export function barcodeValidationMessage(code) {
  if (normalizeBarcode(code)) return "";
  return DISCOVER_COPY.scanner.invalidBarcodeError;
}

export function blankQueryMessage(query) {
  if (clean(query)) return "";
  return DISCOVER_COPY.errors.emptyQuery;
}

export function discoverErrorMessage(err) {
  if (err && err.network) return DISCOVER_COPY.errors.networkUnavailable;
  const message = clean(err && err.message);
  if (!message) return DISCOVER_COPY.errors.networkUnavailable;
  if (/\bHTTP\b/i.test(message) || /\bstatus\s*[1-5]\d{2}\b/i.test(message) || /\b[1-5]\d{2}\b/.test(message)) {
    return DISCOVER_COPY.errors.networkUnavailable;
  }
  return message;
}

function stringList(value) {
  const set = new Set();
  const list = [];
  if (!Array.isArray(value)) return { set, list };
  for (const item of value) {
    if (typeof item !== "string" || !item || set.has(item)) continue;
    set.add(item);
    list.push(item);
  }
  return { set, list };
}

function likeOptions(options) {
  const source = Array.isArray(options) ? { likedTickers: options } : (options || {});
  return {
    liked: stringList(source.likedTickers).set,
    revoked: stringList(source.revokedTickers).set,
    local: stringList(source.localTickers).set,
    productName: clean(source.productName),
  };
}

export function scannedProductLine(productName) {
  const name = clean(productName);
  if (!name) return "";
  return fillTemplate(DISCOVER_COPY.states.catalogPublic.scannedPrefixTemplate, { product_name: name });
}

export function catalogLikeState(result, options) {
  const flags = likeOptions(options);
  const ticker = clean(result && result.ticker);
  let alreadyLiked = false;
  if (ticker && (flags.liked.has(ticker) || flags.local.has(ticker))) alreadyLiked = true;
  else if (ticker && flags.revoked.has(ticker)) alreadyLiked = false;
  else alreadyLiked = Boolean(result && result.already_liked);
  const copy = DISCOVER_COPY.states.catalogPublic;
  return {
    alreadyLiked,
    likeLabel: alreadyLiked ? copy.likedButton : copy.likeButton,
    alreadyMatchedNote: alreadyLiked ? copy.alreadyMatchedNote : "",
  };
}

function otherExplanation(result) {
  const note = clean(result && result.note);
  if (note) return note;
  return fillTemplate(DISCOVER_COPY.states.otherPublic.explanationTemplate, {
    parent_name: clean(result && result.parent_name),
    ticker: clean(result && result.ticker),
  });
}

function privateExplanation(result) {
  const note = clean(result && result.note);
  if (note) return note;
  return DISCOVER_COPY.states.private.defaultExplanation;
}

export function resultCardModel(result, options) {
  const source = result && typeof result === "object" ? result : {};
  const state = clean(source.state);
  const flags = likeOptions(options);
  const scannedLine = scannedProductLine(flags.productName);
  const ownershipLine = clean(source.ownership_line);
  const brandName = clean(source.brand_name);
  const ticker = clean(source.ticker);
  if (state === "catalog_public") {
    const like = catalogLikeState(source, options);
    return {
      state,
      badge: DISCOVER_COPY.states.catalogPublic.badge,
      ownershipLine,
      scannedLine,
      explanation: "",
      helper: DISCOVER_COPY.states.catalogPublic.helper,
      alreadyMatchedNote: like.alreadyMatchedNote,
      card: source.card && typeof source.card === "object" ? source.card : null,
      ticker,
      serverLiked: Boolean(source.already_liked),
      alreadyLiked: like.alreadyLiked,
      likeLabel: like.likeLabel,
      showLike: true,
      actionLabel: "",
      privateCallout: null,
      brandName,
      productName: flags.productName,
    };
  }
  if (state === "other_public") {
    return {
      state,
      badge: DISCOVER_COPY.states.otherPublic.badge,
      ownershipLine,
      scannedLine,
      explanation: otherExplanation(source),
      helper: DISCOVER_COPY.states.otherPublic.helper,
      alreadyMatchedNote: "",
      card: null,
      ticker,
      serverLiked: false,
      alreadyLiked: false,
      likeLabel: "",
      showLike: false,
      actionLabel: DISCOVER_COPY.states.otherPublic.actionButton,
      privateCallout: null,
      brandName,
      productName: flags.productName,
    };
  }
  if (state === "private") {
    return {
      state,
      badge: DISCOVER_COPY.states.private.badge,
      ownershipLine,
      scannedLine,
      explanation: privateExplanation(source),
      helper: "",
      alreadyMatchedNote: "",
      card: null,
      ticker: "",
      serverLiked: false,
      alreadyLiked: false,
      likeLabel: "",
      showLike: false,
      actionLabel: DISCOVER_COPY.states.private.actionButton,
      privateCallout: {
        heading: DISCOVER_COPY.states.private.whatThisMeansHeading,
        body: DISCOVER_COPY.states.private.whatThisMeansBody,
      },
      brandName,
      productName: flags.productName,
    };
  }
  return {
    state: "not_found",
    badge: DISCOVER_COPY.states.notFound.badge,
    ownershipLine,
    scannedLine,
    explanation: "",
    helper: "",
    alreadyMatchedNote: "",
    card: null,
    ticker: "",
    serverLiked: false,
    alreadyLiked: false,
    likeLabel: "",
    showLike: false,
    actionLabel: "",
    privateCallout: null,
    brandName,
    productName: flags.productName,
  };
}

function searchMissBody(query, emptyMessage) {
  const copy = DISCOVER_COPY.states.notFound;
  const title = fillTemplate(copy.searchTitleTemplate, { query });
  const helper = copy.searchBody;
  const empty = clean(emptyMessage);
  if (!empty || empty === title) return { title, body: helper };
  if (empty.startsWith(title)) {
    const rest = empty.slice(title.length).trim();
    return { title, body: rest || helper };
  }
  return { title, body: empty };
}

export function searchResultModel(payload, options) {
  const query = clean(payload && payload.query);
  const results = payload && Array.isArray(payload.results) ? payload.results : [];
  if (results.length === 0) {
    const text = searchMissBody(query, payload && payload.empty_message);
    return {
      kind: "not_found",
      origin: "search",
      badge: DISCOVER_COPY.states.notFound.badge,
      title: text.title,
      body: text.body,
      variant: "search",
      scannedBrand: "",
      productName: "",
      searchBrandLabel: "",
      tryAgainLabel: "",
      scanAnotherLabel: "",
    };
  }
  return {
    kind: "results",
    origin: "search",
    items: results.map((result) => resultCardModel(result, options)),
  };
}

function barcodeBrandTitle(payload, scanned, product) {
  const message = clean(payload && payload.message);
  if (message) return message;
  if (product) {
    return fillTemplate(DISCOVER_COPY.states.notFound.barcodeWithBrandTitleTemplate, {
      brand: scanned,
      product_name: product,
    });
  }
  return `We scanned "${scanned}", but don't have its owner mapped yet.`;
}

export function barcodeResultModel(payload, options) {
  const copy = DISCOVER_COPY.states.notFound;
  const badge = copy.badge;
  if (payload && payload.lookup_available === false) {
    return {
      kind: "not_found",
      origin: "barcode",
      badge,
      title: clean(payload.message) || DISCOVER_COPY.errors.barcodeServiceUnavailable,
      body: "",
      variant: "unavailable",
      scannedBrand: "",
      productName: "",
      searchBrandLabel: "",
      tryAgainLabel: copy.tryAgainButton,
      scanAnotherLabel: "",
    };
  }
  const result = payload && payload.result && typeof payload.result === "object" ? payload.result : null;
  const state = clean(payload && payload.state);
  if (result && state && state !== "not_found") {
    return {
      kind: "results",
      origin: "barcode",
      items: [resultCardModel(result, { ...(Array.isArray(options) ? { likedTickers: options } : (options || {})), productName: payload.product_name })],
    };
  }
  const scanned = clean(payload && payload.scanned_brand);
  const product = clean(payload && payload.product_name);
  if (scanned) {
    return {
      kind: "not_found",
      origin: "barcode",
      badge,
      title: barcodeBrandTitle(payload, scanned, product),
      body: "",
      variant: "brand",
      scannedBrand: scanned,
      productName: product,
      searchBrandLabel: copy.barcodeWithBrandAction,
      tryAgainLabel: "",
      scanAnotherLabel: "",
    };
  }
  if (product) {
    return {
      kind: "not_found",
      origin: "barcode",
      badge,
      title: fillTemplate(copy.barcodeWithProductTitleTemplate, { product_name: product }),
      body: "",
      variant: "product",
      scannedBrand: "",
      productName: product,
      searchBrandLabel: "",
      tryAgainLabel: "",
      scanAnotherLabel: "",
    };
  }
  return {
    kind: "not_found",
    origin: "barcode",
    badge,
    title: copy.barcodeUnknownTitle,
    body: copy.barcodeUnknownBody,
    variant: "unknown",
    scannedBrand: "",
    productName: "",
    searchBrandLabel: "",
    tryAgainLabel: copy.tryAgainButton,
    scanAnotherLabel: DISCOVER_COPY.scanner.scanAgainButton,
  };
}

export function withLikedState(model, options) {
  if (!model || model.kind !== "results" || !Array.isArray(model.items)) return model;
  const nextOptions = Array.isArray(options) ? { likedTickers: options } : { ...(options || {}) };
  return {
    ...model,
    items: model.items.map((item) => resultCardModel({
      state: item.state,
      ownership_line: item.ownershipLine,
      note: item.state === "private" || item.state === "other_public" ? item.explanation : "",
      card: item.card,
      ticker: item.ticker,
      brand_name: item.brandName,
      already_liked: Boolean(item.serverLiked),
    }, { ...nextOptions, productName: item.productName || "" })),
  };
}
