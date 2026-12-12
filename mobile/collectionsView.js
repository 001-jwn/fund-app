// Same file in frontend/src and mobile. Keep the two copies identical.

import { pillDisplayLabels } from "./interestPills.js";
import { CANONICAL_INTERESTS } from "./theme.js";

export const COLLECTIONS_LOADING = "Loading lists...";

export const COLLECTIONS_ERROR = "Couldn't load these lists. Try again.";

// Canonical theme labels, plus each pill and theme-group display label.
// "Tech" and "Sports" stay unknown and are still dropped.
const INTERESTS = new Set([
  ...CANONICAL_INTERESTS.map((item) => item.label),
  ...pillDisplayLabels(),
]);

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

// A news link only when the value is an http or https URL.
// javascript:, data:, blank, and other schemes stay plain text.
export function safeNewsUrl(value) {
  if (typeof value !== "string") return "";
  const raw = value.trim();
  if (!raw || /[\s\u0000-\u001f]/.test(raw)) return "";
  let parsed;
  try {
    parsed = new URL(raw);
  } catch (_err) {
    return "";
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return "";
  if (!parsed.hostname) return "";
  return raw;
}

function itemTitle(item) {
  const name = textOf(item && item.name);
  if (name) return name;
  return textOf(item && item.ticker);
}

function newsTail(item) {
  const source = textOf(item.news_source);
  const date = textOf(item.news_date_label);
  if (source && date) return ` (${source}, ${date}).`;
  if (date) return ` (${date}).`;
  if (source) return ` (${source}).`;
  return ".";
}

function presentItem(collectionId, item) {
  const title = itemTitle(item);
  const headline = textOf(item.headline);
  if (collectionId === "in_news" && headline) {
    return {
      title,
      factLine: "",
      news: {
        headline,
        url: safeNewsUrl(item.news_url),
        tail: newsTail(item),
      },
    };
  }
  return {
    title,
    factLine: typeof item.fact_line === "string" ? item.fact_line : "",
    news: null,
  };
}

// Server order. Unknown interests are dropped. A collection with no items is
// dropped. A helper is shown only under the first visible earnings_week list,
// and only when that list's helper is non-empty.
export function collectionsModel(data) {
  const sections = data && Array.isArray(data.sections) ? data.sections : [];
  const visible = [];
  let sawEarnings = false;
  for (const section of sections) {
    if (!section || typeof section !== "object") continue;
    const interest = textOf(section.interest);
    if (!INTERESTS.has(interest)) continue;
    const collections = Array.isArray(section.collections) ? section.collections : [];
    const blocks = [];
    for (const collection of collections) {
      if (!collection || typeof collection !== "object") continue;
      const items = Array.isArray(collection.items)
        ? collection.items.filter((item) => item && typeof item === "object")
        : [];
      if (items.length === 0) continue;
      const id = textOf(collection.id);
      let helper = "";
      // Only the first list of upcoming results on the screen gets the helper.
      if (id === "earnings_week" && !sawEarnings) {
        sawEarnings = true;
        helper = textOf(collection.helper);
      }
      blocks.push({
        id,
        name: textOf(collection.name),
        subtitle: textOf(collection.subtitle),
        updatedLabel: textOf(collection.updated_label),
        helper,
        items: items.map((item) => presentItem(id, item)),
      });
    }
    if (blocks.length === 0) continue;
    visible.push({ interest, collections: blocks });
  }
  return visible;
}

export const EMPTY_COLLECTIONS = { sections: [] };

// /cards reports a missing user with 404. /collections 404 means there is no
// list to show, including when that route is not on the server yet.
export function collectionsAfterFailure(err) {
  if (err && err.status === 404) {
    return { data: EMPTY_COLLECTIONS, error: false };
  }
  return { data: null, error: true };
}

export function collectionsViewState({ loading, error, cardsError, data }) {
  const sections = collectionsModel(data);
  if (cardsError && (loading || error || sections.length === 0)) {
    return { mode: "hidden", sections: [] };
  }
  // Keep lists that are already on screen while a refresh runs.
  if (loading && sections.length === 0) return { mode: "loading", sections: [] };
  if (error) return { mode: "error", sections: [] };
  if (sections.length === 0) return { mode: "hidden", sections: [] };
  return { mode: "ready", sections };
}
