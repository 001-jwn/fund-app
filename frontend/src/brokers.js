// Same file in frontend/src and mobile. Keep the two copies identical.
// Public stock pages for the broker the person picked. fun(d) does not place trades.

export const DEFAULT_BROKER_ID = "robinhood";

export const BROKER_STORAGE_KEY = "fund_broker_id";

export const BROKER_DISCLOSURE_NOTE = "Opens in your broker — fun(d) is for discovery and doesn't execute trades.";

export const BROKERS = [
  { id: "robinhood", label: "Robinhood" },
  { id: "fidelity", label: "Fidelity" },
  { id: "schwab", label: "Charles Schwab" },
  { id: "webull", label: "Webull" },
  { id: "public", label: "Public" },
  { id: "yahoo", label: "Yahoo Finance" },
];

const BROKER_IDS = new Set(BROKERS.map((broker) => broker.id));

// www.webull.com/quote/AAPL returns 404. The public web quote that resolves
// for a plain ticker (NASDAQ or NYSE) is app.webull.com/quote/<TICKER>.
const STOCK_HOST = {
  robinhood: "robinhood.com",
  fidelity: "digital.fidelity.com",
  schwab: "www.schwab.com",
  webull: "app.webull.com",
  public: "public.com",
  yahoo: "finance.yahoo.com",
};

const PUBLIC_MATCH_TYPES = new Set(["catalog_public", "other_public"]);

// 1–5 character base, optional class suffix such as BRK.B or BRK-B.
const TICKER_PATTERN = /^[A-Za-z][A-Za-z0-9]{0,4}(?:[.-][A-Za-z0-9]{1,2})?$/;

export function normalizeBrokerId(id) {
  if (typeof id !== "string") return DEFAULT_BROKER_ID;
  const cleaned = id.trim().toLowerCase();
  if (BROKER_IDS.has(cleaned)) return cleaned;
  return DEFAULT_BROKER_ID;
}

export function getBrokerById(id) {
  const normalized = normalizeBrokerId(id);
  for (const broker of BROKERS) {
    if (broker.id === normalized) return broker;
  }
  return BROKERS[0];
}

export function openInBrokerLabel(brokerId) {
  return `Open in ${getBrokerById(brokerId).label}`;
}

export function discoverMatchType(item) {
  if (!item || typeof item !== "object") return "";
  const explicit = typeof item.match_type === "string" ? item.match_type.trim() : "";
  if (explicit) return explicit;
  return typeof item.state === "string" ? item.state.trim() : "";
}

export function isPublicDiscoverMatch(item) {
  return PUBLIC_MATCH_TYPES.has(discoverMatchType(item));
}

function cleanTicker(ticker) {
  if (typeof ticker !== "string") return null;
  const raw = ticker.trim();
  if (!raw || /[\s\u0000-\u001f\u007f]/.test(raw)) return null;
  if (!TICKER_PATTERN.test(raw)) return null;
  return raw.toUpperCase();
}

function stockUrl(brokerId, symbol) {
  const encoded = encodeURIComponent(symbol);
  if (brokerId === "robinhood") return `https://robinhood.com/stocks/${encoded}`;
  if (brokerId === "fidelity") {
    return `https://digital.fidelity.com/prgw/digital/research/quote/dashboard/summary?symbol=${encoded}`;
  }
  if (brokerId === "schwab") return `https://www.schwab.com/research/stocks/quotes/summary/${encoded}`;
  if (brokerId === "webull") return `https://app.webull.com/quote/${encoded}`;
  if (brokerId === "public") return `https://public.com/stocks/${encodeURIComponent(symbol.toLowerCase())}`;
  if (brokerId === "yahoo") return `https://finance.yahoo.com/quote/${encoded}`;
  return "";
}

function httpsStockUrl(url, hostname) {
  if (typeof url !== "string" || !url.startsWith("https://")) return null;
  if (/[\s\u0000-\u001f\u007f]/.test(url)) return null;
  if (/^javascript:/i.test(url)) return null;
  let parsed;
  try {
    parsed = new URL(url);
  } catch (_err) {
    return null;
  }
  if (parsed.protocol !== "https:") return null;
  if (parsed.hostname !== hostname) return null;
  if (parsed.username || parsed.password) return null;
  return url;
}

export function buildBrokerStockUrl(brokerId, ticker) {
  const symbol = cleanTicker(ticker);
  if (!symbol) return null;
  const id = normalizeBrokerId(brokerId);
  const host = STOCK_HOST[id];
  if (!host) return null;
  return httpsStockUrl(stockUrl(id, symbol), host);
}
