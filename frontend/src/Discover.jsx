import { useEffect, useMemo, useRef, useState } from "react";
import { BrokerOpenLink } from "./BrokerControls";
import { discoverBarcode, discoverSearch, likeCompany } from "./api";
import { DEFAULT_BROKER_ID, isPublicDiscoverMatch } from "./brokers";
import { stockPreviewFrom } from "./socialView";
import { PRICE_UNAVAILABLE, priceLine, safeLogoUrl } from "./cardText";
import {
  DISCOVER_COPY,
  barcodeResultModel,
  barcodeValidationMessage,
  blankQueryMessage,
  discoverErrorMessage,
  discoverLikeHints,
  normalizeBarcode,
  searchResultModel,
} from "./discoverView";
import { APPEARANCE, priceChangeColor } from "./theme";

const COPY = DISCOVER_COPY;

function badgeKind(state) {
  if (state === "catalog_public") return "catalog";
  if (state === "other_public") return "public";
  if (state === "private") return "private";
  return "miss";
}

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

function hasOwn(obj, key) {
  return Object.prototype.hasOwnProperty.call(obj, key);
}

export function discoverMarkName(result) {
  if (!result || typeof result !== "object") return "";
  return textOf(result.brand_name)
    || textOf(result.brandName)
    || textOf(result.parent_name)
    || textOf(result.parentName);
}

export function discoverMonogramLetter(result) {
  const letter = discoverMarkName(result).charAt(0).toUpperCase();
  return letter || "?";
}

// http(s) only. A failed load is remembered per brand and URL, so a new
// brand or a new URL is tried again and unsafe schemes stay on the monogram.
export function discoverLogoSrc(result, failed) {
  const safe = safeLogoUrl(result && result.logo_url);
  if (!safe) return "";
  const brand = discoverMarkName(result);
  if (
    failed
    && typeof failed === "object"
    && failed.url === safe
    && failed.brand === brand
  ) {
    return "";
  }
  return safe;
}

export function resolveDiscoverSource(item, raw) {
  const extra = item && typeof item === "object" ? item : {};
  const source = raw && typeof raw === "object" ? raw : {};
  return {
    state: textOf(extra.state) || textOf(source.state),
    logo_url: hasOwn(source, "logo_url") ? source.logo_url : extra.logo_url,
    brand_name: textOf(source.brand_name) || textOf(extra.brand_name) || textOf(extra.brandName),
    parent_name: textOf(source.parent_name) || textOf(extra.parent_name) || textOf(extra.parentName),
    ticker: textOf(source.ticker) || textOf(extra.ticker),
    current_price: hasOwn(source, "current_price") ? source.current_price : extra.current_price,
    price_change_percent: hasOwn(source, "price_change_percent")
      ? source.price_change_percent
      : extra.price_change_percent,
  };
}

export function discoverQuoteText(result) {
  if (!result || result.state !== "other_public") return "";
  if (result.current_price == null || result.price_change_percent == null) return "";
  const line = priceLine({
    current_price: result.current_price,
    price_change_percent: result.price_change_percent,
  });
  if (!line || line === PRICE_UNAVAILABLE) return "";
  return line;
}

// Night uses the deck's price colors. Day's price yellow is for the dark
// hero, so the cream canvas uses the since-liked up/down ink instead.
export function discoverQuoteColor(appearance, percent) {
  const down = typeof percent === "number" && Number.isFinite(percent) && percent < 0;
  if (appearance === "night") return priceChangeColor("night", percent);
  return down ? APPEARANCE.day.sinceDownText : APPEARANCE.day.sinceUpText;
}

function payloadResults(payload, origin) {
  if (!payload || typeof payload !== "object") return [];
  if (origin === "barcode") {
    return payload.result && typeof payload.result === "object" ? [payload.result] : [];
  }
  return Array.isArray(payload.results) ? payload.results : [];
}

const LOGO_BADGE = {
  backgroundColor: "#FFFFFF",
  borderRadius: 11,
  width: 36,
  height: 36,
  padding: 4,
  overflow: "hidden",
  alignItems: "center",
  justifyContent: "center",
  display: "flex",
  flexShrink: 0,
};

const MONOGRAM_STYLE = {
  width: 36,
  height: 36,
  borderRadius: 11,
  background: "#FFFFFF",
  color: "#1A1714",
  border: "1px solid var(--card-border)",
  fontSize: 16,
  fontWeight: 700,
  lineHeight: "34px",
  textAlign: "center",
  flexShrink: 0,
};

export function CompanyMark({ result, failed = null }) {
  const [errored, setErrored] = useState(null);
  const broken = errored || failed;
  const src = discoverLogoSrc(result, broken);
  const brand = discoverMarkName(result);
  if (!src) {
    return (
      <div className="monogram discover-monogram" aria-hidden="true" style={MONOGRAM_STYLE}>
        {discoverMonogramLetter(result)}
      </div>
    );
  }
  return (
    <div className="logo-badge" style={LOGO_BADGE}>
      <img
        src={src}
        alt={brand ? `${brand} logo` : ""}
        onError={() => setErrored({ brand, url: src })}
        style={{ width: "100%", height: "100%", objectFit: "contain" }}
      />
    </div>
  );
}

export function DiscoverResults({
  model,
  results,
  appearance = "day",
  brokerId = DEFAULT_BROKER_ID,
  renderCard,
  onLike,
  onSearchAnother,
  onSearchBrand,
  onTryAgain,
  onScanAnother,
  likingTicker,
  onShare,
}) {
  if (!model) return null;
  if (model.kind === "not_found") {
    const hasActions = Boolean(model.searchBrandLabel || model.tryAgainLabel || model.scanAnotherLabel);
    return (
      <div className="discover-result">
        <p className="badge badge-miss">{model.badge}</p>
        <p className="discover-title">{model.title}</p>
        {model.body ? <p className="discover-copy">{model.body}</p> : null}
        {hasActions ? (
          <div className="actions">
            {model.searchBrandLabel ? (
              <button type="button" className="primary" onClick={() => onSearchBrand(model.scannedBrand)}>
                {model.searchBrandLabel}
              </button>
            ) : null}
            {model.tryAgainLabel ? (
              <button type="button" onClick={onTryAgain}>{model.tryAgainLabel}</button>
            ) : null}
            {model.scanAnotherLabel ? (
              <button type="button" onClick={onScanAnother}>{model.scanAnotherLabel}</button>
            ) : null}
          </div>
        ) : null}
      </div>
    );
  }
  return (
    <div className="discover-list">
      {model.items.map((item, index) => {
        const source = resolveDiscoverSource(item, Array.isArray(results) ? results[index] : undefined);
        const marked = item.state === "private" || item.state === "other_public";
        const quote = marked ? discoverQuoteText(source) : "";
        const title = item.ownershipLine || discoverMarkName(source);
        const preview = isPublicDiscoverMatch(item) ? stockPreviewFrom(item.card, source, item) : null;
        return (
          <article key={`${item.state}-${item.ticker || item.brandName}-${index}`} className="discover-result">
            <p className={`badge badge-${badgeKind(item.state)}`}>{item.badge}</p>
            {marked ? (
              <div className="discover-head">
                <CompanyMark result={source} />
                {title || quote ? (
                  <div className="discover-head-copy">
                    {title ? <p className="ownership">{title}</p> : null}
                    {quote ? (
                      <p
                        className="discover-quote"
                        style={{ color: discoverQuoteColor(appearance, source.price_change_percent) }}
                      >
                        {quote}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </div>
            ) : (
              item.ownershipLine ? <p className="ownership">{item.ownershipLine}</p> : null
            )}
            {item.scannedLine ? <p className="scanned">{item.scannedLine}</p> : null}
            {item.explanation ? <p className="discover-copy">{item.explanation}</p> : null}
            {item.helper ? <p className="helper">{item.helper}</p> : null}
            {item.alreadyMatchedNote ? <p className="helper">{item.alreadyMatchedNote}</p> : null}
            {item.privateCallout ? (
              <div className="callout">
                <p className="callout-title">{item.privateCallout.heading}</p>
                <p>{item.privateCallout.body}</p>
              </div>
            ) : null}
            {item.card && renderCard ? <div className="discover-card">{renderCard(item.card)}</div> : null}
            {item.showLike ? (
              <button
                type="button"
                className={item.alreadyLiked ? "discover-liked" : "primary"}
                disabled={item.alreadyLiked || likingTicker === item.ticker}
                onClick={() => onLike(item, source)}
              >
                {item.likeLabel}
              </button>
            ) : null}
            {preview ? (
              <button type="button" className="share-btn" onClick={() => onShare && onShare(preview)}>Share</button>
            ) : null}
            {isPublicDiscoverMatch(item) ? (
              <BrokerOpenLink brokerId={brokerId} ticker={item.ticker} />
            ) : null}
            {item.actionLabel ? (
              <button type="button" onClick={onSearchAnother}>{item.actionLabel}</button>
            ) : null}
          </article>
        );
      })}
    </div>
  );
}

export default function DiscoverScreen({
  userId,
  likedTickers = [],
  onLiked,
  renderCard,
  appearance = "day",
  brokerId = DEFAULT_BROKER_ID,
  onShare,
}) {
  const [query, setQuery] = useState("");
  const [barcodeInput, setBarcodeInput] = useState("");
  const [barcodeOpen, setBarcodeOpen] = useState(false);
  const [barcodeError, setBarcodeError] = useState("");
  const [status, setStatus] = useState("idle");
  const [errorMessage, setErrorMessage] = useState("");
  const [likeError, setLikeError] = useState("");
  const [payload, setPayload] = useState(null);
  const [origin, setOrigin] = useState("");
  const [lastAction, setLastAction] = useState(null);
  const [localLiked, setLocalLiked] = useState([]);
  const [revoked, setRevoked] = useState([]);
  const [likingTicker, setLikingTicker] = useState("");
  const generation = useRef(0);
  const searchRef = useRef(null);
  const barcodeRef = useRef(null);
  const seenMatches = useRef(false);
  const prevMatches = useRef([]);
  const likedKey = Array.isArray(likedTickers) ? likedTickers.join("\n") : "";

  useEffect(() => {
    const next = Array.isArray(likedTickers)
      ? likedTickers.filter((ticker) => typeof ticker === "string" && ticker)
      : [];
    if (!seenMatches.current) {
      seenMatches.current = true;
      prevMatches.current = next;
      return;
    }
    const prev = prevMatches.current;
    prevMatches.current = next;
    const nextSet = new Set(next);
    const dropped = prev.filter((ticker) => !nextSet.has(ticker));
    setRevoked((old) => {
      const kept = old.filter((ticker) => !nextSet.has(ticker));
      for (const ticker of dropped) {
        if (!kept.includes(ticker)) kept.push(ticker);
      }
      return kept;
    });
    setLocalLiked((old) => old.filter((ticker) => nextSet.has(ticker)));
  }, [likedKey]);

  const likeFlags = useMemo(() => ({
    likedTickers: Array.isArray(likedTickers) ? likedTickers : [],
    localTickers: localLiked,
    revokedTickers: revoked,
  }), [likedKey, localLiked, revoked]);

  const model = useMemo(() => {
    if (!payload) return null;
    if (origin === "barcode") return barcodeResultModel(payload, likeFlags);
    return searchResultModel(payload, likeFlags);
  }, [payload, origin, likeFlags]);

  const busy = status === "searching" || status === "checking";

  async function runSearch(text) {
    const local = blankQueryMessage(text);
    if (local) {
      generation.current += 1;
      setStatus("error");
      setErrorMessage(local);
      setPayload(null);
      setOrigin("search");
      setLikeError("");
      setLastAction(null);
      return;
    }
    const nextQuery = String(text).trim();
    setQuery(nextQuery);
    const id = ++generation.current;
    setStatus("searching");
    setErrorMessage("");
    setBarcodeError("");
    setLikeError("");
    setPayload(null);
    setOrigin("search");
    setLastAction({ type: "search", query: nextQuery });
    try {
      const data = await discoverSearch(nextQuery, userId);
      if (id !== generation.current) return;
      setPayload(data);
      setStatus("ready");
    } catch (err) {
      if (id !== generation.current) return;
      setStatus("error");
      setErrorMessage(discoverErrorMessage(err));
    }
  }

  async function runBarcode(raw) {
    const message = barcodeValidationMessage(raw);
    if (message) {
      setBarcodeError(message);
      return;
    }
    const code = normalizeBarcode(raw);
    setBarcodeInput(code);
    setBarcodeError("");
    const id = ++generation.current;
    setStatus("checking");
    setErrorMessage("");
    setLikeError("");
    setPayload(null);
    setOrigin("barcode");
    setLastAction({ type: "barcode", code });
    try {
      const data = await discoverBarcode(code, userId);
      if (id !== generation.current) return;
      setPayload(data);
      setStatus("ready");
    } catch (err) {
      if (id !== generation.current) return;
      setStatus("error");
      setErrorMessage(discoverErrorMessage(err));
    }
  }

  function clearAll() {
    generation.current += 1;
    setQuery("");
    setBarcodeInput("");
    setBarcodeError("");
    setPayload(null);
    setOrigin("");
    setStatus("idle");
    setErrorMessage("");
    setLikeError("");
    setLastAction(null);
    searchRef.current?.focus();
  }

  function searchAnother() {
    generation.current += 1;
    setQuery("");
    setPayload(null);
    setOrigin("");
    setStatus("idle");
    setErrorMessage("");
    setLikeError("");
    setLastAction(null);
    searchRef.current?.focus();
  }

  function searchBrand(brand) {
    const next = typeof brand === "string" ? brand : "";
    setQuery(next);
    setBarcodeOpen(false);
    runSearch(next);
  }

  function scanAnother() {
    setBarcodeOpen(true);
    setBarcodeInput("");
    setBarcodeError("");
    barcodeRef.current?.focus();
  }

  function retry() {
    if (!lastAction) return;
    if (lastAction.type === "barcode") runBarcode(lastAction.code);
    else runSearch(lastAction.query);
  }

  async function like(item, source) {
    if (!item || !item.ticker || item.alreadyLiked || likingTicker) return;
    setLikingTicker(item.ticker);
    setLikeError("");
    try {
      const hints = discoverLikeHints({
        ...(item.card && typeof item.card === "object" ? item.card : {}),
        company_name: item.companyName,
        parent_name: (source && source.parent_name) || item.parentName,
        logo_url: source && source.logo_url,
        logoUrl: item.logoUrl,
        current_price: source && source.current_price,
        currentPrice: item.currentPrice,
        price_change_percent: source && source.price_change_percent,
        priceChangePercent: item.priceChangePercent,
        short_description: item.shortDescription,
        explanation: item.explanation,
      });
      await likeCompany(userId, item.ticker, "discover", hints);
      setLocalLiked((prev) => (prev.includes(item.ticker) ? prev : [...prev, item.ticker]));
      setRevoked((prev) => prev.filter((ticker) => ticker !== item.ticker));
      const preview = item.card && typeof item.card === "object" ? item.card : {
        ticker: item.ticker,
        company_name: hints.company_name || item.brandName || item.ticker,
        logo_url: hints.logo_url ?? null,
        current_price: hints.current_price ?? null,
        price_change_percent: hints.price_change_percent ?? null,
        short_description: hints.short_description ?? null,
        is_curated: false,
        interest: "Discover",
        why_line: "Saved from Discover",
        price_available: hints.current_price != null && hints.price_change_percent != null,
        news_available: false,
        news_status: "unavailable",
      };
      if (onLiked) await onLiked(preview);
    } catch (_err) {
      setLikeError(COPY.errors.likeFailed);
    } finally {
      setLikingTicker("");
    }
  }

  return (
    <section className="discover">
      <h2>{COPY.screen.title}</h2>
      <p className="subtitle">{COPY.screen.subtitle}</p>
      <form
        className="discover-search"
        onSubmit={(event) => {
          event.preventDefault();
          runSearch(query);
        }}
      >
        <label className="discover-label" htmlFor="discover-query">{COPY.screen.searchLabel}</label>
        <div className="discover-search-row">
          <input
            id="discover-query"
            ref={searchRef}
            value={query}
            placeholder={COPY.screen.searchPlaceholder}
            onChange={(event) => setQuery(event.target.value)}
            autoComplete="off"
          />
          <button type="submit" className="primary" disabled={busy}>{COPY.screen.searchButton}</button>
          <button type="button" onClick={clearAll}>{COPY.screen.clearButton}</button>
        </div>
      </form>
      <p className="discover-label">{COPY.screen.quickExamplesHeading}</p>
      <div className="chips">
        {COPY.screen.quickExamples.map((example) => (
          <button key={example} type="button" className="chip" onClick={() => runSearch(example)} disabled={busy}>
            {example}
          </button>
        ))}
      </div>
      <button type="button" className="texty discover-toggle" onClick={() => setBarcodeOpen((open) => !open)}>
        {COPY.screen.scanCtaWeb}
      </button>
      {barcodeOpen ? (
        <form
          className="barcode-panel"
          onSubmit={(event) => {
            event.preventDefault();
            runBarcode(barcodeInput);
          }}
        >
          <p className="discover-label">{COPY.scanner.manualEntryHeading}</p>
          <div className="discover-search-row">
            <input
              ref={barcodeRef}
              value={barcodeInput}
              placeholder={COPY.scanner.manualEntryPlaceholder}
              inputMode="numeric"
              autoComplete="off"
              onChange={(event) => {
                setBarcodeInput(event.target.value);
                if (barcodeError) setBarcodeError("");
              }}
            />
            <button type="submit" className="primary" disabled={busy}>{COPY.scanner.manualEntryButton}</button>
          </div>
          <p className="helper">{COPY.scanner.manualEntryHelper}</p>
          {barcodeError ? <p className="error">{barcodeError}</p> : null}
        </form>
      ) : null}
      {status === "idle" ? <p className="discover-copy">{COPY.screen.emptyPrompt}</p> : null}
      {status === "searching" ? <p className="state">{COPY.screen.searchingLabel}</p> : null}
      {status === "checking" ? <p className="state">{COPY.screen.scanningLookupLabel}</p> : null}
      {status === "error" && errorMessage ? <p className="error">{errorMessage}</p> : null}
      {status === "error" && lastAction ? (
        <button type="button" onClick={retry}>{COPY.states.notFound.tryAgainButton}</button>
      ) : null}
      {likeError ? <p className="error">{likeError}</p> : null}
      <DiscoverResults
        model={status === "ready" ? model : null}
        results={status === "ready" ? payloadResults(payload, origin) : []}
        appearance={appearance === "night" ? "night" : "day"}
        brokerId={brokerId}
        renderCard={renderCard}
        onLike={like}
        onSearchAnother={searchAnother}
        onSearchBrand={searchBrand}
        onTryAgain={retry}
        onScanAnother={scanAnother}
        likingTicker={likingTicker}
        onShare={onShare}
      />
    </section>
  );
}
