import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import {
  ALERT_TYPE_OPTIONS,
  CALM_ALERTS_TITLE,
  DEFAULT_MAX_PER_DAY,
  DEFAULT_QUIET_HOURS_END,
  DEFAULT_QUIET_HOURS_START,
  DEFAULT_TIMEZONE,
  PREFERENCES_UNAVAILABLE_NOTE,
  PUSH_DELIVERY_NOTE,
  QUIET_END_PRESETS,
  QUIET_START_PRESETS,
  calmCapNote,
  defaultPreferences,
  deviceTimezone,
  formatQuietHour,
  hostFromDevUri,
  normalizeApiBase,
  normalizeClock,
  normalizePreferences,
  preferencesPutBody,
  pushDeliveryNote,
  quietHourChoices,
  quietHoursSummary,
  resolveDevApiBase,
  timezoneFrom,
  timezoneLine,
} from "./alertsView.js";

test("the website and iPhone copies of alertsView stay the same", () => {
  const web = fs.readFileSync(new URL("./alertsView.js", import.meta.url), "utf8");
  const phone = fs.readFileSync(new URL("../../mobile/alertsView.js", import.meta.url), "utf8");
  assert.equal(web, phone);
});

test("defaults keep calm alerts off and the quiet window at 10 PM to 8 AM", () => {
  const prefs = defaultPreferences();
  assert.equal(prefs.enabled, false);
  assert.equal(prefs.quiet_hours_start, DEFAULT_QUIET_HOURS_START);
  assert.equal(prefs.quiet_hours_end, DEFAULT_QUIET_HOURS_END);
  assert.equal(prefs.timezone, deviceTimezone());
  assert.equal(prefs.alert_big_moves, true);
  assert.equal(prefs.alert_earnings, true);
  assert.equal(prefs.alert_sec_filings, true);
  assert.equal(prefs.max_per_day, DEFAULT_MAX_PER_DAY);
  assert.equal(prefs.has_push_token, false);
  assert.equal(prefs.user_id, "");
  assert.equal(timezoneFrom(""), DEFAULT_TIMEZONE);
  assert.equal(timezoneFrom("  "), DEFAULT_TIMEZONE);
  assert.equal(timezoneFrom(null), DEFAULT_TIMEZONE);
  assert.equal(timezoneFrom(" America/Chicago "), "America/Chicago");
  assert.equal(deviceTimezone(), timezoneFrom(Intl.DateTimeFormat().resolvedOptions().timeZone));
});

test("normalization fills missing fields and keeps a valid server payload", () => {
  assert.deepEqual(normalizePreferences(null).enabled, false);
  assert.deepEqual(normalizePreferences({
    user_id: " user-1 ",
    enabled: true,
    quiet_hours_start: "21:00",
    quiet_hours_end: "7:00",
    timezone: " Europe/London ",
    alert_big_moves: false,
    alert_earnings: true,
    alert_sec_filings: false,
    max_per_day: 5,
    has_push_token: true,
  }), {
    user_id: "user-1",
    enabled: true,
    quiet_hours_start: "21:00",
    quiet_hours_end: "07:00",
    timezone: "Europe/London",
    alert_big_moves: false,
    alert_earnings: true,
    alert_sec_filings: false,
    max_per_day: 5,
    has_push_token: true,
  });

  const broken = normalizePreferences({
    enabled: "yes",
    quiet_hours_start: "25:00",
    quiet_hours_end: "noon",
    timezone: "  ",
    alert_big_moves: 1,
    max_per_day: 0,
    has_push_token: "false",
  });
  assert.equal(broken.enabled, false);
  assert.equal(broken.quiet_hours_start, "22:00");
  assert.equal(broken.quiet_hours_end, "08:00");
  assert.equal(broken.timezone, deviceTimezone());
  assert.equal(broken.alert_big_moves, true);
  assert.equal(broken.max_per_day, 2);
  assert.equal(broken.has_push_token, false);
  assert.equal(normalizePreferences({ max_per_day: 2.9 }).max_per_day, 2);
  assert.equal(normalizePreferences({ max_per_day: "4" }).max_per_day, 4);
});

test("quiet hours format as 12-hour times and presets stay selectable", () => {
  assert.equal(formatQuietHour("22:00"), "10:00 PM");
  assert.equal(formatQuietHour("08:00"), "8:00 AM");
  assert.equal(formatQuietHour("00:00"), "12:00 AM");
  assert.equal(formatQuietHour("12:00"), "12:00 PM");
  assert.equal(formatQuietHour("21:00"), "9:00 PM");
  assert.equal(formatQuietHour("23:00"), "11:00 PM");
  assert.equal(formatQuietHour("07:00"), "7:00 AM");
  assert.equal(formatQuietHour("09:00"), "9:00 AM");
  assert.equal(formatQuietHour(" 9:05 "), "9:05 AM");
  assert.equal(formatQuietHour("24:00"), "");
  assert.equal(formatQuietHour("10:00 PM"), "");
  assert.equal(normalizeClock("8:00", ""), "08:00");

  assert.deepEqual(
    quietHourChoices(QUIET_START_PRESETS, "22:00").map((choice) => choice.label),
    ["9:00 PM", "10:00 PM", "11:00 PM"]
  );
  assert.deepEqual(
    quietHourChoices(QUIET_END_PRESETS, "08:00").map((choice) => choice.label),
    ["7:00 AM", "8:00 AM", "9:00 AM"]
  );
  const extra = quietHourChoices(QUIET_START_PRESETS, "20:15");
  assert.equal(extra[extra.length - 1].value, "20:15");
  assert.equal(extra[extra.length - 1].label, "8:15 PM");
  assert.equal(quietHoursSummary("22:00", "08:00"), "10:00 PM to 8:00 AM. No alerts between these times.");
  assert.equal(timezoneLine("America/New_York"), "Timezone · America/New_York");
  assert.equal(calmCapNote(undefined), "Up to 2 a day, and only for stocks you liked.");
  assert.equal(calmCapNote(5), "Up to 5 a day, and only for stocks you liked.");
});

test("the PUT body is a user id plus only writable fields", () => {
  assert.deepEqual(preferencesPutBody(" user-1 ", {
    enabled: true,
    quiet_hours_start: "21:00",
    quiet_hours_end: "bad",
    timezone: " America/New_York ",
    alert_big_moves: false,
    alert_earnings: true,
    alert_sec_filings: false,
    max_per_day: 9,
    has_push_token: true,
    extra: "nope",
  }), {
    user_id: "user-1",
    enabled: true,
    quiet_hours_start: "21:00",
    timezone: "America/New_York",
    alert_big_moves: false,
    alert_earnings: true,
    alert_sec_filings: false,
  });
  assert.deepEqual(preferencesPutBody(null, null), { user_id: "" });
  assert.equal(pushDeliveryNote(false), PUSH_DELIVERY_NOTE);
  assert.equal(pushDeliveryNote(true).includes("Push delivery is on"), true);
  assert.deepEqual(ALERT_TYPE_OPTIONS.map((option) => option.label), [
    "Big daily moves",
    "Fresh earnings",
    "Material SEC filings",
  ]);
  assert.equal(CALM_ALERTS_TITLE, "Calm alerts");
  assert.equal(PREFERENCES_UNAVAILABLE_NOTE.includes("rest of the app still works"), true);
});

test("API origins trim trailing slashes and blank values fall back to the dev host", () => {
  assert.equal(normalizeApiBase(" https://fund.example.com/// "), "https://fund.example.com");
  assert.equal(normalizeApiBase("https://fund.example.com/"), "https://fund.example.com");
  assert.equal(normalizeApiBase("   "), "");
  assert.equal(normalizeApiBase(""), "");
  assert.equal(normalizeApiBase(null), "");
  assert.equal(normalizeApiBase(undefined), "");
  assert.equal(hostFromDevUri("exp://10.0.0.8:8081"), "10.0.0.8");
  assert.equal(hostFromDevUri("10.0.0.8:8081"), "10.0.0.8");
  assert.equal(hostFromDevUri("http://192.168.1.20:8081/"), "192.168.1.20");
  assert.equal(hostFromDevUri("[::1]:8081"), "::1");
  assert.equal(hostFromDevUri("   "), "");
  assert.equal(
    resolveDevApiBase({ configured: " https://fund.example/ ", hostUri: "10.0.0.8:8081" }),
    "https://fund.example"
  );
  assert.equal(
    resolveDevApiBase({ configured: "  ", hostUri: "exp://10.0.0.8:8081" }),
    "http://10.0.0.8:8000"
  );
  assert.equal(resolveDevApiBase({ configured: "", hostUri: "" }), "http://localhost:8000");
  assert.equal(resolveDevApiBase({ hostUri: "[::1]:8081" }), "http://[::1]:8000");
  assert.equal(resolveDevApiBase(), "http://localhost:8000");
});

test("calm alerts open from the header and fail soft without a push permission prompt", () => {
  const web = fs.readFileSync(new URL("./App.jsx", import.meta.url), "utf8");
  const phone = fs.readFileSync(new URL("../../mobile/App.js", import.meta.url), "utf8");
  const webSheet = fs.readFileSync(new URL("./CalmAlerts.jsx", import.meta.url), "utf8");
  const phoneSheet = fs.readFileSync(new URL("../../mobile/CalmAlerts.js", import.meta.url), "utf8");
  for (const source of [web, phone]) {
    assert.match(source, /<CalmAlerts/);
    assert.match(source, /ALERTS_ENTRY_LABEL/);
    assert.match(source, /setAlertsOpen\(false\)/);
    assert.match(source, /label="Swipe"|Swipe\s*</);
    assert.match(source, /Discover/);
    assert.match(source, /Matches/);
  }
  assert.match(web, /className="alerts-entry"/);
  assert.match(phone, /accessibilityLabel=\{ALERTS_ENTRY_LABEL\}/);
  assert.equal(phone.includes("<TabButton\n                label={ALERTS_ENTRY_LABEL}"), false);
  for (const source of [webSheet, phoneSheet]) {
    assert.match(source, /PREFERENCES_UNAVAILABLE_NOTE/);
    assert.match(source, /getNotificationPreferences/);
    assert.match(source, /putNotificationPreferences/);
    assert.match(source, /registerPushToken\(userId, ""\)/);
    assert.match(source, /calmCapNote/);
    assert.match(source, /QUIET_START_PRESETS/);
    assert.match(source, /QUIET_END_PRESETS/);
    assert.match(source, /disabled=\{typesDimmed\}|disabled=\{typesLocked\}/);
  }
  assert.equal(phoneSheet.includes("requestPermissions"), false);
  assert.equal(phoneSheet.includes("expo-notifications"), false);
  assert.equal(webSheet.includes("expo-notifications"), false);
  assert.match(phone, /PanResponder/);
  assert.match(phone, /swipeDecision\(/);
  assert.match(web, /window\.scrollTo/);
});
