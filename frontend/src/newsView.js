// Same file in frontend/src and mobile. Keep the two copies identical.
// Latest-news view model for Swipe and Matches cards.

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

// A news link only when the value is an http or https URL.
// javascript:, data:, blank, and other schemes stay closed.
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

// Returns the index just after a sentence closer, or 0 when this mark is not
// the end of a sentence. A period between digits is a decimal, not a stop.
function sentenceEndAfter(text, index) {
  const mark = text[index];
  if (mark !== "." && mark !== "!" && mark !== "?") return 0;
  const prev = index > 0 ? text[index - 1] : "";
  const next = index + 1 < text.length ? text[index + 1] : "";
  if (mark === "." && /\d/.test(prev) && /\d/.test(next)) return 0;
  let cursor = index + 1;
  while (cursor < text.length && /["'”’)\]]/.test(text[cursor])) cursor += 1;
  if (cursor < text.length && !/\s/.test(text[cursor])) return 0;
  return cursor;
}

// Keep text through the last complete sentence. A fragment with no `.`, `!`,
// or `?` (for example a cutoff that ends on "The") becomes null.
export function completeSentenceSnippet(value) {
  const text = textOf(value);
  if (!text) return null;
  let end = 0;
  for (let index = 0; index < text.length; index += 1) {
    const stop = sentenceEndAfter(text, index);
    if (stop) end = stop;
  }
  if (!end) return null;
  const snippet = text.slice(0, end).trim();
  if (!snippet) return null;
  const bare = snippet.replace(/["'”’)\]]+$/g, "");
  if (!/[.!?]$/.test(bare)) return null;
  return snippet;
}

// Human date. An ISO-8601 UTC value uses its calendar day. A ready-made
// label such as "Nov 5" is kept as written.
export function formatNewsDateLabel(value) {
  const raw = textOf(value);
  if (!raw) return "";
  const iso = /^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$/.exec(raw);
  if (!iso) return raw;
  const month = Number(iso[2]);
  const day = Number(iso[3]);
  if (month < 1 || month > 12 || day < 1 || day > 31) return raw;
  return `${MONTHS[month - 1]} ${day}`;
}

export function newsMetaLine(source, date) {
  const left = textOf(source);
  const right = textOf(date);
  if (left && right) return `${left} · ${right}`;
  if (left) return left;
  if (right) return right;
  return null;
}

function newsDate(card) {
  return formatNewsDateLabel(card.news_date_label)
    || formatNewsDateLabel(card.latest_news_date)
    || formatNewsDateLabel(card.latest_news_published_at);
}

export function newsViewModel(card) {
  if (!card || typeof card !== "object") return null;
  if (card.news_status === "none") return null;
  if (card.news_available === false) return null;
  const headline = textOf(card.latest_news_headline);
  if (!headline) return null;
  const source = textOf(card.latest_news_source);
  const date = newsDate(card);
  const url = safeNewsUrl(card.latest_news_url);
  return {
    headline,
    source: source || null,
    date: date || null,
    meta: newsMetaLine(source, date),
    summary: completeSentenceSnippet(card.latest_news_summary),
    url: url || null,
  };
}
