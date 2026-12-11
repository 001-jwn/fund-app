import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import {
  categoryGradient,
  categoryKicker,
  formatCategoryLabel,
  lookupCategory,
  primaryCategory,
  resolveAppearance,
  sinceLikedModel,
  sparklineSegments,
  sparklineSeries,
  sparklineStroke,
} from "./theme.js";

const CATEGORIES = [
  ["gaming", "Gaming", ["#6366F1", "#4F46E5"], ["#4338CA", "#312E81"]],
  ["travel", "Travel", ["#0284C7", "#0369A1"], ["#0369A1", "#0C4A6E"]],
  ["music", "Music", ["#F97316", "#DC4C13"], ["#C2410C", "#7C2D12"]],
  ["automobile", "Automobile", ["#DC2626", "#B91C1C"], ["#991B1B", "#7F1D1D"]],
  ["food_drink", "Food & Drink", ["#D97706", "#B45309"], ["#92400E", "#78350F"]],
  ["tech_ai", "Tech & AI", ["#0D9488", "#0F766E"], ["#115E59", "#134E4A"]],
  ["retail_apparel", "Retail & Apparel", ["#DB2777", "#BE185D"], ["#9D174D", "#831843"]],
  ["sports_fitness", "Sports & Fitness", ["#059669", "#047857"], ["#065F46", "#064E3B"]],
  ["streaming_media", "Streaming & Media", ["#9333EA", "#7E22CE"], ["#6B21A8", "#581C87"]],
  ["health_wellness", "Health & Wellness", ["#2563EB", "#1D4ED8"], ["#1E40AF", "#1E3A8A"]],
];

test("appearance resolves auto, day, and night", () => {
  assert.equal(resolveAppearance("auto", "dark"), "night");
  assert.equal(resolveAppearance("auto", "night"), "night");
  assert.equal(resolveAppearance("auto", "light"), "day");
  assert.equal(resolveAppearance("auto", null), "day");
  assert.equal(resolveAppearance("auto", undefined), "day");
  assert.equal(resolveAppearance("day", "dark"), "day");
  assert.equal(resolveAppearance("night", "light"), "night");
  assert.equal(resolveAppearance("nope", "dark"), "night");
  assert.equal(resolveAppearance(null, null), "day");
});

test("all 10 canonical slugs and display labels resolve to the same palette", () => {
  assert.equal(CATEGORIES.length, 10);
  for (const [slug, label, day, night] of CATEGORIES) {
    const fromSlug = lookupCategory(slug);
    const fromLabel = lookupCategory(label);
    const fromLower = lookupCategory(label.toLowerCase());
    const fromUpper = lookupCategory(label.toUpperCase());
    assert.equal(fromSlug.id, slug, slug);
    assert.equal(fromSlug.label, label, slug);
    assert.equal(fromLabel, fromSlug, label);
    assert.equal(fromLower, fromSlug, label.toLowerCase());
    assert.equal(fromUpper, fromSlug, label.toUpperCase());
    assert.deepEqual(fromSlug.day, day, slug);
    assert.deepEqual(fromSlug.night, night, slug);
    assert.equal(formatCategoryLabel(slug), label, slug);
    assert.equal(formatCategoryLabel(`  ${label}  `), label, label);
    assert.equal(formatCategoryLabel(slug.toUpperCase()), label, slug.toUpperCase());

    const painted = categoryGradient(slug, "day");
    assert.equal(painted.from, day[0], slug);
    assert.equal(painted.to, day[1], slug);
    assert.equal(painted.accent, day[0], slug);
    assert.equal(painted.label, label, slug);
    assert.equal(painted.fallback, false, slug);
    const nightPaint = categoryGradient(label, "night");
    assert.equal(nightPaint.from, night[0], label);
    assert.equal(nightPaint.to, night[1], label);
    assert.equal(categoryKicker({ ticker: "sbu x", interest: slug }).startsWith(`${label} · `), true, slug);
  }
});

test("a picked slug wins, and unknown tags fall back", () => {
  const card = { ticker: "SBUX", interest_tags: ["gaming", "food_drink"] };
  assert.equal(primaryCategory(card, ["food_drink"]).label, "Food & Drink");
  assert.equal(categoryKicker(card, ["FOOD & DRINK"]), "Food & Drink · SBUX");
  assert.equal(primaryCategory(card, ["travel"]).label, "Gaming");
  assert.equal(primaryCategory({ interest: "tech_ai", ticker: "NVDA" }, []).label, "Tech & AI");
  assert.equal(categoryKicker({ interest: "health_wellness", ticker: "HIMS" }), "Health & Wellness · HIMS");
  assert.equal(formatCategoryLabel("tech"), "");
  assert.equal(formatCategoryLabel("food"), "");
  assert.equal(lookupCategory("nope"), null);
  const fallback = categoryGradient("nope", "day");
  assert.equal(fallback.fallback, true);
  assert.equal(fallback.label, "Company");
  assert.equal(CATEGORIES.some((row) => row[2][0] === fallback.from), false);
});

test("the sparkline hides short series, keeps flat lines finite, and reads numbers or close/price", () => {
  assert.equal(sparklineSeries(null), null);
  assert.equal(sparklineSeries([]), null);
  assert.equal(sparklineSeries([1]), null);
  assert.equal(sparklineSeries([1, Number.NaN]), null);
  assert.equal(sparklineSeries([{ close: Number.NaN }]), null);

  const flat = sparklineSeries([5, 5, 5]);
  assert.equal(flat.flat, true);
  assert.equal(flat.direction, "flat");
  const laid = sparklineSegments(flat, 88, 36);
  assert.equal(laid.coords.length, 3);
  for (const point of laid.coords) {
    assert.equal(Number.isFinite(point.x), true);
    assert.equal(Number.isFinite(point.y), true);
    assert.equal(point.y, 18);
  }
  for (const segment of laid.segments) {
    assert.equal(Number.isFinite(segment.length), true);
    assert.equal(Number.isFinite(segment.angle), true);
    assert.equal(segment.angle, 0);
  }

  const numbers = sparklineSeries([10, 12, 9]);
  assert.deepEqual(numbers.values, [10, 12, 9]);
  assert.equal(numbers.direction, "down");
  const objects = sparklineSeries([{ close: 10, price: 1 }, { price: 12 }, 11]);
  assert.deepEqual(objects.values, [10, 12, 11]);
  assert.equal(objects.direction, "up");
  assert.equal(sparklineStroke("day", "down"), "#FFFFFF");
  assert.equal(sparklineStroke("night", "up"), "#34D399");
  assert.equal(sparklineStroke("night", "flat"), "#34D399");
  assert.equal(sparklineStroke("night", "down"), "#FB7185");
});

test("since you liked it formats a finite percent and hides everything else", () => {
  assert.equal(sinceLikedModel({ pct_since_liked: 4.2, liked_price: 123.45 }).text,
    "Since you liked it: +4.2% · liked at $123.45");
  assert.equal(sinceLikedModel({ pct_since_liked: 4.2 }).tone, "up");
  assert.equal(sinceLikedModel({ pct_since_liked: -4.2 }).text, "Since you liked it: -4.2%");
  assert.equal(sinceLikedModel({ pct_since_liked: -4.2 }).tone, "down");
  assert.equal(sinceLikedModel({ pct_since_liked: 0, liked_price: 10 }).text,
    "Since you liked it: 0.0% · liked at $10.00");
  assert.equal(sinceLikedModel({ pct_since_liked: 0 }).tone, "up");
  assert.equal(sinceLikedModel({ pct_since_liked: 1, liked_price: 0 }).text, "Since you liked it: +1.0%");
  assert.equal(sinceLikedModel({ pct_since_liked: 1, liked_price: -3 }).text, "Since you liked it: +1.0%");
  for (const pct of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY, "4.2"]) {
    assert.equal(sinceLikedModel({ pct_since_liked: pct, liked_price: 10 }), null, String(pct));
  }
  assert.equal(sinceLikedModel(null), null);
});

test("the website and iPhone theme modules stay the same", () => {
  const web = fs.readFileSync(new URL("./theme.js", import.meta.url), "utf8");
  const phone = fs.readFileSync(new URL("../../mobile/theme.js", import.meta.url), "utf8");
  assert.equal(web, phone);
});

test("a finished swipe does not snap the old card back to center", () => {
  const phone = fs.readFileSync(new URL("../../mobile/App.js", import.meta.url), "utf8");
  const web = fs.readFileSync(new URL("./App.jsx", import.meta.url), "utf8");
  assert.equal(phone.includes("pan.setValue({ x: 0, y: 0 })"), false);
  assert.match(phone, /key=\{current\.ticker\}/);
  assert.match(phone, /swipeDecision\(/);
  assert.match(phone, /SWIPE_DISTANCE_FRACTION/);
  assert.match(phone, /onPanResponderTerminationRequest: \(\) => false/);
  assert.match(phone, /useColorScheme\(/);
  assert.match(phone, /AsyncStorage\.setItem\(THEME_STORAGE_KEY/);
  assert.match(web, /<polyline\b/);
  assert.match(web, /localStorage\.setItem\(key, value\)/);
  assert.match(web, /THEME_STORAGE_KEY/);
  for (const source of [web, phone]) {
    const start = source.indexOf("const INTERESTS = [");
    const block = source.slice(start, source.indexOf("];", start));
    assert.match(block, /gaming/);
    assert.match(block, /automobile/);
    assert.equal(block.includes("food_drink"), false);
    assert.equal(block.includes("Food & Drink"), false);
  }
});
