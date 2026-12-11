// Same file in frontend/src and mobile. Keep the two copies identical.
// Day and night colors for the Milestone 5 deck. The phone draws these with
// React Native views. The website draws the hero with a CSS gradient.

import { roundHalfUpOneDecimal } from "./cardText.js";

export const THEME_STORAGE_KEY = "fund_theme_mode";

export const INTERESTS_STORAGE_KEY = "fund_user_interests";

export const APPEARANCE = {
  day: {
    canvas: "#F6F2EA",
    card: "#FFFFFF",
    cardBorder: "#E8DFD1",
    deckPeek: "#E9E1D4",
    text: "#1A1714",
    secondary: "#78716C",
    muted: "#A8A29E",
    tabbarBorder: "#E5DDD0",
    activeTab: "#EA580C",
    switchBg: "#FFFFFF",
    switchBorder: "#E5DDD0",
    switchInactive: "#78716C",
    switchActiveBg: "#1A1714",
    switchActiveText: "#FFFFFF",
    passBg: "#FFFFFF",
    passBorder: "#E5DDD0",
    passText: "#78716C",
    likeBg: "#EA580C",
    likeText: "#FFFFFF",
    moneyBg: "#FFF3EB",
    moneyBorder: "#FED7AA",
    moneyKicker: "#C2410C",
    moneyText: "#1F1B16",
    goodBg: "#ECFDF5",
    goodBorder: "#A7F3D0",
    goodKicker: "#047857",
    goodText: "#064E3B",
    watchBg: "#FFF1F2",
    watchBorder: "#FECDD3",
    watchKicker: "#BE123C",
    watchText: "#881337",
    changeUp: "#FEF08A",
    changeDown: "#FEF08A",
    sinceUpBg: "#ECFDF5",
    sinceUpText: "#047857",
    sinceDownBg: "#FFF1F2",
    sinceDownText: "#BE123C",
    link: "#C2410C",
    error: "#BE123C",
  },
  night: {
    canvas: "#000000",
    card: "#111318",
    cardBorder: "#252832",
    deckPeek: "#181A20",
    text: "#FFFFFF",
    secondary: "#9CA3AF",
    muted: "#6B7280",
    tabbarBorder: "#1E2028",
    activeTab: "#FFFFFF",
    switchBg: "#14161C",
    switchBorder: "#272A34",
    switchInactive: "#9CA3AF",
    switchActiveBg: "#FFFFFF",
    switchActiveText: "#000000",
    passBg: "#16181F",
    passBorder: "#2C303D",
    passText: "#9CA3AF",
    likeBg: "#EA580C",
    likeText: "#FFFFFF",
    moneyBg: "#1E1510",
    moneyBorder: "#572914",
    moneyKicker: "#FB923C",
    moneyText: "#F8FAFC",
    goodBg: "#062118",
    goodBorder: "#14533D",
    goodKicker: "#34D399",
    goodText: "#D1FAE5",
    watchBg: "#240B13",
    watchBorder: "#631D32",
    watchKicker: "#FB7185",
    watchText: "#FFE4E6",
    changeUp: "#6EE7B7",
    changeDown: "#FDA4AF",
    sinceUpBg: "#062118",
    sinceUpText: "#34D399",
    sinceDownBg: "#240B13",
    sinceDownText: "#FB7185",
    link: "#FB923C",
    error: "#FB7185",
  },
};

// ids are the locked canonical slugs, in the order onboarding shows them.
// Labels are what the card and living collections show.
const CATALOG = [
  { id: "gaming", label: "Gaming", day: ["#6366F1", "#4F46E5"], night: ["#4338CA", "#312E81"] },
  { id: "travel", label: "Travel", day: ["#0284C7", "#0369A1"], night: ["#0369A1", "#0C4A6E"] },
  { id: "music", label: "Music", day: ["#F97316", "#DC4C13"], night: ["#C2410C", "#7C2D12"] },
  { id: "automobile", label: "Automobile", day: ["#DC2626", "#B91C1C"], night: ["#991B1B", "#7F1D1D"] },
  { id: "food_drink", label: "Food & Drink", day: ["#D97706", "#B45309"], night: ["#92400E", "#78350F"] },
  { id: "tech_ai", label: "Tech & AI", day: ["#0D9488", "#0F766E"], night: ["#115E59", "#134E4A"] },
  { id: "retail_apparel", label: "Retail & Apparel", day: ["#DB2777", "#BE185D"], night: ["#9D174D", "#831843"] },
  { id: "sports_fitness", label: "Sports & Fitness", day: ["#059669", "#047857"], night: ["#065F46", "#064E3B"] },
  { id: "streaming_media", label: "Streaming & Media", day: ["#9333EA", "#7E22CE"], night: ["#6B21A8", "#581C87"] },
  { id: "health_wellness", label: "Health & Wellness", day: ["#2563EB", "#1D4ED8"], night: ["#1E40AF", "#1E3A8A"] },
];

export const CATEGORY_LABELS = CATALOG.map((item) => item.label);

export const CANONICAL_INTERESTS = CATALOG.map(({ id, label }) => ({ id, label }));

const FALLBACK_CATEGORY = {
  id: "company",
  label: "Company",
  fallback: true,
  day: ["#78716C", "#57534E"],
  night: ["#3F3F46", "#27272A"],
};

const BY_KEY = new Map();

function normalizeKey(value) {
  return String(value)
    .trim()
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

function registerCategory(item) {
  const keys = new Set([item.id]);
  for (const seed of [item.label, item.id]) {
    const key = normalizeKey(seed);
    if (key) keys.add(key);
    const compact = key.replace(/ and /g, " ");
    if (compact) keys.add(compact);
  }
  for (const key of keys) BY_KEY.set(key, item);
}

for (const item of CATALOG) registerCategory(item);

export function storedThemeMode(value) {
  if (value === "day" || value === "night" || value === "auto") return value;
  return "auto";
}

// "auto" follows the system. A missing system scheme stays on day.
export function resolveAppearance(mode, systemScheme) {
  const choice = storedThemeMode(mode);
  if (choice === "day" || choice === "night") return choice;
  if (systemScheme === "dark" || systemScheme === "night") return "night";
  return "day";
}

export function lookupCategory(value) {
  if (typeof value !== "string") return null;
  const raw = value.trim().toLowerCase();
  if (!raw) return null;
  if (BY_KEY.has(raw)) return BY_KEY.get(raw);
  const key = normalizeKey(value);
  return BY_KEY.get(key) || BY_KEY.get(key.replace(/ and /g, " ")) || null;
}

// Display label for a canonical slug or a label. Unknown values stay blank.
export function formatCategoryLabel(value) {
  if (value && typeof value === "object" && typeof value.label === "string") return value.label;
  const found = lookupCategory(typeof value === "string" ? value : "");
  return found ? found.label : "";
}

export function categoryGradient(category, appearance) {
  const resolved = typeof category === "string"
    ? (lookupCategory(category) || FALLBACK_CATEGORY)
    : (category || FALLBACK_CATEGORY);
  const night = appearance === "night";
  const pair = night ? resolved.night : resolved.day;
  return {
    from: pair[0],
    to: pair[1],
    accent: pair[0],
    label: resolved.label,
    fallback: Boolean(resolved.fallback),
  };
}

// Prefer a tag the user picked. Otherwise the first known tag.
// Cards from the current API carry one `interest` and no tags yet.
export function primaryCategory(card, userInterests) {
  const tags = [];
  const rawTags = card && Array.isArray(card.interest_tags) ? card.interest_tags : [];
  for (const tag of rawTags) {
    const found = lookupCategory(tag);
    if (found && !tags.some((item) => item.label === found.label)) tags.push(found);
  }
  if (tags.length === 0) {
    return lookupCategory(card && card.interest) || FALLBACK_CATEGORY;
  }
  const picked = new Set();
  if (Array.isArray(userInterests)) {
    for (const interest of userInterests) {
      const found = lookupCategory(interest);
      if (found) picked.add(found.label);
    }
  }
  if (picked.size > 0) {
    const match = tags.find((item) => picked.has(item.label));
    if (match) return match;
  }
  return tags[0];
}

export function categoryKicker(card, userInterests) {
  const label = formatCategoryLabel(primaryCategory(card, userInterests));
  const ticker = textOf(card && card.ticker).toUpperCase();
  if (!label) return ticker;
  if (!ticker) return label;
  return `${label} · ${ticker}`;
}

export function monogramLetter(card) {
  const source = textOf(card && card.company_name)
    || textOf(card && card.short_name)
    || textOf(card && card.ticker);
  const letter = source.charAt(0).toUpperCase();
  return letter || "?";
}

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

export function filledText(value) {
  return textOf(value);
}

function hexChannel(hex, start) {
  const value = Number.parseInt(hex.slice(start, start + 2), 16);
  return Number.isFinite(value) ? value : 0;
}

function hexRgb(hex) {
  const raw = typeof hex === "string" && hex[0] === "#" ? hex.slice(1) : "";
  const full = raw.length === 3
    ? raw.split("").map((part) => part + part).join("")
    : raw;
  return [hexChannel(full, 0), hexChannel(full, 2), hexChannel(full, 4)];
}

export function mixHex(from, to, amount) {
  const t = Number.isFinite(amount) ? Math.min(1, Math.max(0, amount)) : 0;
  const start = hexRgb(from);
  const end = hexRgb(to);
  const channels = start.map((value, index) => Math.round(value + (end[index] - value) * t));
  return `rgb(${channels[0]}, ${channels[1]}, ${channels[2]})`;
}

function sparklinePoint(point) {
  if (typeof point === "number") return Number.isFinite(point) ? point : null;
  if (!point || typeof point !== "object") return null;
  if (typeof point.close === "number" && Number.isFinite(point.close)) return point.close;
  if (typeof point.price === "number" && Number.isFinite(point.price)) return point.price;
  return null;
}

// Null when there are fewer than two finite points. The box stays hidden.
export function sparklineSeries(points) {
  if (!Array.isArray(points)) return null;
  const values = [];
  for (const point of points) {
    const value = sparklinePoint(point);
    if (value === null) continue;
    values.push(value);
  }
  if (values.length < 2) return null;
  let min = values[0];
  let max = values[0];
  for (const value of values) {
    if (value < min) min = value;
    if (value > max) max = value;
  }
  const first = values[0];
  const last = values[values.length - 1];
  const direction = last > first ? "up" : last < first ? "down" : "flat";
  return { values, min, max, flat: min === max, direction };
}

export function sparklineSegments(series, width, height) {
  const span = series.max - series.min;
  const count = series.values.length;
  const coords = series.values.map((value, index) => {
    const x = count === 1 ? width / 2 : (index / (count - 1)) * width;
    const y = span === 0 ? height / 2 : height - ((value - series.min) / span) * height;
    return { x, y };
  });
  const segments = [];
  for (let index = 1; index < coords.length; index += 1) {
    const start = coords[index - 1];
    const end = coords[index];
    const dx = end.x - start.x;
    const dy = end.y - start.y;
    const length = Math.hypot(dx, dy);
    const angle = Math.atan2(dy, dx);
    if (!Number.isFinite(length) || length === 0 || !Number.isFinite(angle)) continue;
    segments.push({
      x: (start.x + end.x) / 2,
      y: (start.y + end.y) / 2,
      length,
      angle,
    });
  }
  return { coords, segments };
}

function trimNum(value) {
  if (!Number.isFinite(value)) return "0";
  const rounded = Math.round(value * 10) / 10;
  return String(rounded);
}

export function sparklinePolyline(series, width, height) {
  const { coords } = sparklineSegments(series, width, height);
  return coords.map((point) => `${trimNum(point.x)},${trimNum(point.y)}`).join(" ");
}

export function sparklineStroke(appearance, direction) {
  if (appearance === "night") return direction === "down" ? "#FB7185" : "#34D399";
  return "#FFFFFF";
}

export function priceChangeColor(appearance, percent) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  if (typeof percent === "number" && Number.isFinite(percent) && percent < 0) return colors.changeDown;
  return colors.changeUp;
}

function likedPriceText(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0) return "";
  return `$${value.toFixed(2)}`;
}

// Null hides the badge. The copy never includes an empty or non-finite percent.
export function sinceLikedModel(match) {
  if (!match || typeof match.pct_since_liked !== "number" || !Number.isFinite(match.pct_since_liked)) {
    return null;
  }
  const rounded = roundHalfUpOneDecimal(match.pct_since_liked);
  if (!rounded) return null;
  const pctText = rounded === "0.0" || rounded === "-0.0"
    ? "0.0%"
    : (rounded.startsWith("-") ? `${rounded}%` : `+${rounded}%`);
  let text = `Since you liked it: ${pctText}`;
  const liked = likedPriceText(match.liked_price);
  if (liked) text += ` · liked at ${liked}`;
  return {
    text,
    tone: match.pct_since_liked >= 0 ? "up" : "down",
  };
}

export function sinceLikedColors(appearance, tone) {
  const colors = APPEARANCE[appearance === "night" ? "night" : "day"];
  if (tone === "down") return { bg: colors.sinceDownBg, text: colors.sinceDownText };
  return { bg: colors.sinceUpBg, text: colors.sinceUpText };
}

export function parseStoredInterests(raw) {
  if (typeof raw !== "string" || !raw.trim()) return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item) => typeof item === "string");
  } catch (_err) {
    return [];
  }
}
