// Same file in frontend/src and mobile. Keep the two copies identical.
// Pure helpers for calm alert settings. No network, no storage, no native modules.

export const DEFAULT_QUIET_HOURS_START = "22:00";

export const DEFAULT_QUIET_HOURS_END = "08:00";

export const DEFAULT_TIMEZONE = "America/New_York";

export const DEFAULT_MAX_PER_DAY = 2;

export const QUIET_START_PRESETS = ["21:00", "22:00", "23:00"];

export const QUIET_END_PRESETS = ["07:00", "08:00", "09:00"];

export const ALERT_TYPE_OPTIONS = [
  { key: "alert_big_moves", label: "Big daily moves" },
  { key: "alert_earnings", label: "Fresh earnings" },
  { key: "alert_sec_filings", label: "Material SEC filings" },
];

export const CALM_ALERTS_TITLE = "Calm alerts";

export const CALM_ALERTS_HELP =
  "A few notes a day about stocks you liked. Off until you turn this on.";

export const ALERTS_ENTRY_LABEL = "Alerts";

export const CLOSE_LABEL = "Close";

export const TRY_AGAIN_LABEL = "Try again";

export const QUIET_HOURS_TITLE = "Quiet hours";

export const QUIET_START_LABEL = "Start";

export const QUIET_END_LABEL = "End";

export const PREFERENCES_LOADING_NOTE = "Loading alert settings...";

export const PREFERENCES_UNAVAILABLE_NOTE =
  "Alert settings aren't available right now. The rest of the app still works.";

export const PUSH_DELIVERY_NOTE =
  "Your choices save to your account now. Push delivery turns on by itself once a push token is registered.";

export const PUSH_DELIVERY_ON_NOTE =
  "Your choices save to your account now. Push delivery is on for this account.";

const WRITABLE_KEYS = [
  "enabled",
  "quiet_hours_start",
  "quiet_hours_end",
  "timezone",
  "alert_big_moves",
  "alert_earnings",
  "alert_sec_filings",
];

const CLOCK_PATTERN = /^(\d{1,2}):(\d{2})$/;

export function timezoneFrom(resolved) {
  if (typeof resolved === "string" && resolved.trim()) return resolved.trim();
  return DEFAULT_TIMEZONE;
}

export function deviceTimezone() {
  try {
    const options = Intl.DateTimeFormat().resolvedOptions();
    return timezoneFrom(options && options.timeZone);
  } catch (_err) {
    return DEFAULT_TIMEZONE;
  }
}

function asBool(value, fallback) {
  if (value === true || value === false) return value;
  return fallback;
}

export function normalizeClock(value, fallback) {
  if (typeof value !== "string") return fallback;
  const match = CLOCK_PATTERN.exec(value.trim());
  if (!match) return fallback;
  const hour = Number(match[1]);
  const minute = Number(match[2]);
  if (!Number.isInteger(hour) || hour < 0 || hour > 23) return fallback;
  if (!Number.isInteger(minute) || minute < 0 || minute > 59) return fallback;
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`;
}

export function formatQuietHour(value) {
  const clock = normalizeClock(value, "");
  if (!clock) return "";
  const hour = Number(clock.slice(0, 2));
  const minute = clock.slice(3);
  const suffix = hour >= 12 ? "PM" : "AM";
  let hour12 = hour % 12;
  if (hour12 === 0) hour12 = 12;
  return `${hour12}:${minute} ${suffix}`;
}

export function quietHourChoices(presets, current) {
  const values = [];
  const source = Array.isArray(presets) ? presets : [];
  for (const item of source) {
    const clock = normalizeClock(item, "");
    if (clock && !values.includes(clock)) values.push(clock);
  }
  const selected = normalizeClock(current, "");
  if (selected && !values.includes(selected)) values.push(selected);
  return values.map((value) => ({ value, label: formatQuietHour(value) }));
}

export function normalizeMaxPerDay(value) {
  const number = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(number) || number < 1) return DEFAULT_MAX_PER_DAY;
  return Math.floor(number);
}

export function defaultPreferences() {
  return {
    user_id: "",
    enabled: false,
    quiet_hours_start: DEFAULT_QUIET_HOURS_START,
    quiet_hours_end: DEFAULT_QUIET_HOURS_END,
    timezone: deviceTimezone(),
    alert_big_moves: true,
    alert_earnings: true,
    alert_sec_filings: true,
    max_per_day: DEFAULT_MAX_PER_DAY,
    has_push_token: false,
  };
}

export function normalizePreferences(raw) {
  const defaults = defaultPreferences();
  const source = raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {};
  const timezone = typeof source.timezone === "string" && source.timezone.trim()
    ? source.timezone.trim()
    : defaults.timezone;
  return {
    user_id: typeof source.user_id === "string" ? source.user_id.trim() : "",
    enabled: asBool(source.enabled, defaults.enabled),
    quiet_hours_start: normalizeClock(source.quiet_hours_start, defaults.quiet_hours_start),
    quiet_hours_end: normalizeClock(source.quiet_hours_end, defaults.quiet_hours_end),
    timezone,
    alert_big_moves: asBool(source.alert_big_moves, defaults.alert_big_moves),
    alert_earnings: asBool(source.alert_earnings, defaults.alert_earnings),
    alert_sec_filings: asBool(source.alert_sec_filings, defaults.alert_sec_filings),
    max_per_day: Object.prototype.hasOwnProperty.call(source, "max_per_day")
      ? normalizeMaxPerDay(source.max_per_day)
      : defaults.max_per_day,
    has_push_token: asBool(source.has_push_token, defaults.has_push_token),
  };
}

export function preferencesPutBody(userId, patch) {
  const body = { user_id: typeof userId === "string" ? userId.trim() : "" };
  const source = patch && typeof patch === "object" && !Array.isArray(patch) ? patch : {};
  for (const key of WRITABLE_KEYS) {
    if (!Object.prototype.hasOwnProperty.call(source, key)) continue;
    const value = source[key];
    if (key === "enabled" || key.startsWith("alert_")) {
      if (typeof value === "boolean") body[key] = value;
      continue;
    }
    if (key === "quiet_hours_start" || key === "quiet_hours_end") {
      const clock = normalizeClock(value, "");
      if (clock) body[key] = clock;
      continue;
    }
    if (key === "timezone" && typeof value === "string" && value.trim()) {
      body[key] = value.trim();
    }
  }
  return body;
}

export function normalizeApiBase(value) {
  if (typeof value !== "string") return "";
  const trimmed = value.trim();
  if (!trimmed) return "";
  return trimmed.replace(/\/+$/, "");
}

export function hostFromDevUri(hostUri) {
  if (typeof hostUri !== "string") return "";
  let text = hostUri.trim();
  if (!text) return "";
  text = text.replace(/^[a-z][a-z0-9+.-]*:\/\//i, "");
  const slash = text.indexOf("/");
  if (slash >= 0) text = text.slice(0, slash);
  if (!text) return "";
  if (text.startsWith("[")) {
    const end = text.indexOf("]");
    return end > 1 ? text.slice(1, end) : "";
  }
  const colon = text.lastIndexOf(":");
  if (colon > 0 && /^\d+$/.test(text.slice(colon + 1))) return text.slice(0, colon);
  return text;
}

export function resolveDevApiBase({ configured, hostUri, localFallback = "http://localhost:8000" } = {}) {
  const fromEnv = normalizeApiBase(configured);
  if (fromEnv) return fromEnv;
  const host = hostFromDevUri(hostUri);
  if (host) return host.includes(":") ? `http://[${host}]:8000` : `http://${host}:8000`;
  return normalizeApiBase(localFallback) || "http://localhost:8000";
}

export function calmCapNote(maxPerDay) {
  const count = normalizeMaxPerDay(maxPerDay);
  return `Up to ${count} a day, and only for stocks you liked.`;
}

export function quietHoursSummary(start, end) {
  const from = formatQuietHour(start);
  const to = formatQuietHour(end);
  if (!from || !to) return "No alerts between these times.";
  return `${from} to ${to}. No alerts between these times.`;
}

export function timezoneLine(timezone) {
  return `Timezone · ${timezoneFrom(timezone)}`;
}

export function pushDeliveryNote(hasPushToken) {
  if (hasPushToken === true) return PUSH_DELIVERY_ON_NOTE;
  return PUSH_DELIVERY_NOTE;
}
