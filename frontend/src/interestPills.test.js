import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { collectionsModel } from "./collectionsView.js";
import {
  PILL_GROUPS,
  categoryPillChoices,
  expandLegacyInterestsToPills,
  filterPillGroups,
  getMatchedPillBadges,
  interestsForPicker,
  isGroupFullySelected,
  mergePillCatalog,
  normalizeInterestSelection,
  pillDisplayLabels,
  toggleGroupPills,
  togglePill,
} from "./interestPills.js";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");

const EXPECTED = [
  ["gaming", "Gaming & Play", "Gaming", "🎮", [
    ["console_pc_gaming", "Console & PC Gaming"],
    ["mobile_roblox", "Mobile & Roblox"],
    ["esports_gear", "Esports & Gear"],
    ["board_games_toys", "Board Games & Toys"],
  ]],
  ["travel", "Travel & Adventure", "Travel", "✈️", [
    ["airlines_flights", "Airlines & Flights"],
    ["hotels_stays", "Hotels & Stays"],
    ["cruises_resorts", "Cruises & Resorts"],
    ["theme_parks", "Theme Parks"],
  ]],
  ["music", "Music & Audio", "Music", "🎵", [
    ["streaming_music", "Streaming Music"],
    ["concerts_live", "Concerts & Live Events"],
    ["headphones_audio", "Headphones & Audio"],
    ["instruments_gear", "Instruments & Gear"],
  ]],
  ["automobile", "Cars & Mobility", "Automobile", "🚗", [
    ["electric_vehicles", "Electric Vehicles"],
    ["classic_sports_cars", "Classic & Sports Cars"],
    ["rideshare_delivery", "Rideshare & Delivery"],
    ["auto_parts_diy", "Auto Parts & DIY"],
  ]],
  ["food_drink", "Food & Drink", "Food & Drink", "☕", [
    ["coffee_cafes", "Coffee & Cafes"],
    ["fast_casual_dining", "Fast Casual & Dining"],
    ["energy_cold_drinks", "Energy & Cold Drinks"],
    ["snacks_groceries", "Snacks & Groceries"],
  ]],
  ["tech_ai", "Tech & Future", "Tech & AI", "🤖", [
    ["ai_chips", "AI & Chips"],
    ["smartphones_gadgets", "Smartphones & Gadgets"],
    ["cloud_cybersecurity", "Cloud & Cybersecurity"],
    ["space_defense", "Space & Defense"],
  ]],
  ["retail_apparel", "Style & Shopping", "Retail & Apparel", "👟", [
    ["sneakers_streetwear", "Sneakers & Streetwear"],
    ["everyday_fashion", "Everyday Fashion"],
    ["beauty_skincare", "Beauty & Skincare"],
    ["home_diy", "Home & DIY"],
  ]],
  ["sports_fitness", "Sports & Fitness", "Sports & Fitness", "🏃", [
    ["running_gym", "Running & Gym"],
    ["outdoor_camping", "Outdoor & Camping"],
    ["pro_sports_leagues", "Pro Sports & Leagues"],
    ["wearables_trackers", "Wearables & Trackers"],
  ]],
  ["streaming_media", "TV, Film & Social", "Streaming & Media", "🎬", [
    ["movies_streaming", "Movies & Streaming"],
    ["social_dating_apps", "Social & Dating Apps"],
    ["news_podcasts", "News & Podcasts"],
    ["learning_languages", "Learning & Languages"],
  ]],
  ["health_wellness", "Life, Money & Health", "Health & Wellness", "🌿", [
    ["health_wellness_care", "Health & Wellness"],
    ["pets_family", "Pets & Family"],
    ["money_fintech", "Money & Fintech"],
    ["clean_energy_solar", "Clean Energy & Solar"],
  ]],
];

function slugs(groups) {
  return groups.flatMap((group) => group.pills.map((pill) => pill.slug));
}

test("the built-in catalog is 10 groups and 40 pills in locked order", () => {
  assert.equal(PILL_GROUPS.length, 10);
  assert.equal(slugs(PILL_GROUPS).length, 40);
  assert.equal(new Set(slugs(PILL_GROUPS)).size, 40);
  EXPECTED.forEach((row, index) => {
    const group = PILL_GROUPS[index];
    assert.equal(group.slug, row[0]);
    assert.equal(group.label, row[1]);
    assert.equal(group.legacy_label, row[2]);
    assert.equal(group.emoji, row[3]);
    assert.deepEqual(group.pills.map((pill) => [pill.slug, pill.label]), row[4]);
    for (const pill of group.pills) {
      assert.equal(pill.group, group.slug);
      assert.equal(pill.stock_count, 0);
      assert.equal(typeof pill.emoji, "string");
      assert.ok(pill.emoji.length > 0);
    }
  });
  assert.equal(PILL_GROUPS[0].pills[0].emoji, "🕹️");
  const web = fs.readFileSync(new URL("./interestPills.js", import.meta.url), "utf8");
  const phone = fs.readFileSync(new URL("../../mobile/interestPills.js", import.meta.url), "utf8");
  assert.equal(web, phone);
});

test("mergePillCatalog keeps the fallback and overlays live counts and labels", () => {
  const before = JSON.stringify(PILL_GROUPS);
  const merged = mergePillCatalog({
    total_pills: 40,
    total_curated_stocks: 160,
    groups: [
      {
        slug: "food_drink",
        label: "Food & Drink",
        emoji: "☕",
        pills: [
          { slug: "coffee_cafes", label: "Coffee & Cafes", emoji: "🍵", stock_count: 8 },
          { slug: "not_a_number", label: "Nope", stock_count: "lots" },
        ],
      },
      {
        slug: "gaming",
        pills: [
          { slug: "console_pc_gaming", stock_count: "12" },
          { slug: "", label: "Missing" },
          null,
        ],
      },
      { slug: "", label: "Skip me" },
      null,
    ],
  });
  assert.equal(JSON.stringify(PILL_GROUPS), before);
  assert.equal(merged.total_pills, 40);
  assert.equal(merged.total_curated_stocks, 160);
  assert.equal(merged.groups.length, 10);
  const coffee = merged.groups.find((group) => group.slug === "food_drink").pills[0];
  assert.equal(coffee.stock_count, 8);
  assert.equal(coffee.emoji, "🍵");
  assert.equal(coffee.label, "Coffee & Cafes");
  const snacks = merged.groups.find((group) => group.slug === "food_drink").pills[3];
  assert.equal(snacks.slug, "snacks_groceries");
  assert.equal(snacks.stock_count, 0);
  const gaming = merged.groups[0];
  assert.equal(gaming.pills[0].stock_count, 12);
  assert.equal(gaming.pills.length, 4);
  assert.equal(merged.groups.find((group) => group.slug === "travel").label, "Travel & Adventure");

  const extra = mergePillCatalog({
    groups: [
      {
        slug: "travel",
        pills: [{ slug: "console_pc_gaming", stock_count: 3, label: "Still Gaming" }],
      },
      {
        slug: "city_life",
        label: "City Life",
        emoji: "🏙️",
        pills: [{ slug: "downtown", label: "Downtown", emoji: "🌆", stock_count: 2 }],
      },
    ],
  });
  assert.equal(extra.groups[0].pills[0].label, "Still Gaming");
  assert.equal(extra.groups[0].pills[0].stock_count, 3);
  assert.equal(extra.groups[1].pills.some((pill) => pill.slug === "console_pc_gaming"), false);
  assert.equal(extra.groups.at(-1).slug, "city_life");
  assert.equal(extra.groups.at(-1).pills[0].stock_count, 2);
  assert.equal(extra.total_pills, 41);

  const fallback = mergePillCatalog(null);
  assert.equal(fallback.total_pills, 40);
  assert.equal(fallback.total_curated_stocks, 0);
  assert.equal(mergePillCatalog({ groups: "nope" }).groups.length, 10);
  assert.equal(mergePillCatalog({ total_pills: -3, total_curated_stocks: "soon" }).total_pills, 40);
});

test("expandLegacyInterestsToPills resolves legacy keys and keeps pill slugs", () => {
  const gaming = expandLegacyInterestsToPills(["gaming"]);
  assert.deepEqual(gaming, ["console_pc_gaming", "mobile_roblox", "esports_gear", "board_games_toys"]);
  assert.deepEqual(
    expandLegacyInterestsToPills(["coffee_cafes", "gaming", "console_pc_gaming", "nope", "", null]),
    ["coffee_cafes", ...gaming],
  );
  assert.deepEqual(expandLegacyInterestsToPills(["Health & Wellness"]), [
    "health_wellness_care",
    "pets_family",
    "money_fintech",
    "clean_energy_solar",
  ]);
  assert.deepEqual(expandLegacyInterestsToPills(["Coffee & Cafes"]), ["coffee_cafes"]);
  assert.deepEqual(expandLegacyInterestsToPills("gaming"), []);
  assert.deepEqual(expandLegacyInterestsToPills([]), []);

  const catalog = mergePillCatalog(null);
  assert.deepEqual(interestsForPicker({
    interests: ["gaming"],
    resolved_pills: ["ai_chips", "coffee_cafes"],
  }, catalog), ["ai_chips", "coffee_cafes"]);
  assert.deepEqual(interestsForPicker({ interests: ["travel"], resolved_pills: [] }, catalog), [
    "airlines_flights",
    "hotels_stays",
    "cruises_resorts",
    "theme_parks",
  ]);
  assert.deepEqual(normalizeInterestSelection(["coffee_cafes", "gaming", "made_up", "coffee_cafes"], catalog), [
    "coffee_cafes",
    "gaming",
  ]);
});

test("filterPillGroups matches pill, slug, group, and legacy labels", () => {
  const all = filterPillGroups(PILL_GROUPS, "  ");
  assert.equal(all.length, 10);
  assert.equal(all[0], PILL_GROUPS[0]);
  const coffee = filterPillGroups(PILL_GROUPS, "Coffee");
  assert.deepEqual(slugs(coffee), ["coffee_cafes"]);
  const gaming = filterPillGroups(PILL_GROUPS, "gaming");
  assert.equal(gaming.length, 1);
  assert.equal(gaming[0].pills.length, 4);
  assert.equal(filterPillGroups(mergePillCatalog(null), "Tech & AI")[0].slug, "tech_ai");
  assert.deepEqual(slugs(filterPillGroups(PILL_GROUPS, "sneakers_streetwear")), ["sneakers_streetwear"]);
  assert.deepEqual(filterPillGroups(PILL_GROUPS, "zzzz"), []);
  const choices = categoryPillChoices(PILL_GROUPS, "", "music");
  assert.equal(choices.length, 4);
  assert.equal(choices[0].group, "music");
  assert.equal(categoryPillChoices(PILL_GROUPS, "", "").length, 0);
  assert.deepEqual(categoryPillChoices(PILL_GROUPS, "cafes", "").map((pill) => pill.slug), ["coffee_cafes"]);
});

test("togglePill and toggleGroupPills select and clear without mutating", () => {
  const start = ["coffee_cafes"];
  const added = togglePill(start, "ai_chips");
  assert.deepEqual(added, ["coffee_cafes", "ai_chips"]);
  assert.deepEqual(start, ["coffee_cafes"]);
  assert.deepEqual(togglePill(added, "ai_chips"), ["coffee_cafes"]);
  assert.deepEqual(togglePill(added, "  "), added);
  const group = PILL_GROUPS[0];
  assert.equal(isGroupFullySelected(added, group), false);
  const all = toggleGroupPills(["coffee_cafes"], group);
  assert.deepEqual(all, ["coffee_cafes", ...group.pills.map((pill) => pill.slug)]);
  assert.equal(isGroupFullySelected(all, group), true);
  assert.deepEqual(toggleGroupPills(all, group), ["coffee_cafes"]);
  assert.equal(isGroupFullySelected([], { pills: [] }), false);
  assert.deepEqual(toggleGroupPills(["ai_chips"], { pills: [] }), ["ai_chips"]);
});

test("getMatchedPillBadges prefers matched pills and caps with an overflow count", () => {
  const card = {
    matched_pills: ["coffee_cafes", "sneakers_streetwear", "running_gym", "ai_chips", "coffee_cafes"],
    interest_pills: ["theme_parks"],
  };
  const badges = getMatchedPillBadges(card, PILL_GROUPS);
  assert.equal(badges.length, 3);
  assert.equal(badges.overflow, 1);
  assert.deepEqual(badges.map((badge) => badge.label), [
    "Coffee & Cafes",
    "Sneakers & Streetwear",
    "Running & Gym",
  ]);
  assert.equal(badges[0].emoji, "☕");
  const one = getMatchedPillBadges(card, mergePillCatalog(null), 1);
  assert.deepEqual(one.map((badge) => badge.slug), ["coffee_cafes"]);
  assert.equal(one.overflow, 3);

  const fallback = getMatchedPillBadges({ interest_pills: ["theme_parks", "made_up_pill"] }, null);
  assert.equal(fallback.length, 2);
  assert.equal(fallback.overflow, 0);
  assert.equal(fallback[0].label, "Theme Parks");
  assert.equal(fallback[1].label, "Made Up Pill");
  assert.equal(fallback[1].emoji, "");

  assert.equal(getMatchedPillBadges({ matched_pills: [], interest_pills: ["ai_chips"] }).length, 1);
  assert.equal(getMatchedPillBadges({ matched_pills: ["", "  "] , interest_pills: ["ai_chips"] })[0].slug, "ai_chips");
  assert.equal(getMatchedPillBadges(null).length, 0);
  assert.equal(getMatchedPillBadges(card, PILL_GROUPS, 0).overflow, 4);
});

test("living collections keep pill labels and still drop unknown themes", () => {
  const labels = pillDisplayLabels();
  assert.equal(labels.includes("Coffee & Cafes"), true);
  assert.equal(labels.includes("Gaming & Play"), true);
  assert.equal(labels.includes("Gaming"), true);
  const model = collectionsModel({
    sections: [
      {
        interest: "Coffee & Cafes",
        collections: [{
          id: "moving",
          name: "Price moves",
          items: [{ ticker: "SBUX", name: "Starbucks", fact_line: "Up." }],
        }],
      },
      {
        interest: "Gaming & Play",
        collections: [{
          id: "in_news",
          name: "In the news",
          items: [{ ticker: "SONY", name: "Sony", headline: "A game" }],
        }],
      },
      {
        interest: "Tech",
        collections: [{
          id: "moving",
          name: "Should not appear",
          items: [{ ticker: "AAPL", name: "Apple", fact_line: "No." }],
        }],
      },
    ],
  });
  assert.deepEqual(model.map((section) => section.interest), ["Coffee & Cafes", "Gaming & Play"]);
  assert.equal(JSON.stringify(model).includes("Should not appear"), false);
});

test("interest pill requests keep the old collections signature and add pill", async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url: String(url), method: options && options.method ? options.method : "GET", body: options && options.body });
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({ ok: true }),
    };
  };
  t.after(() => {
    globalThis.fetch = original;
  });
  const api = await import("./api.js");
  await api.getInterestPills();
  assert.equal(seen[0].url, "/api/interests/pills");
  await api.getUserInterests("user-1");
  assert.equal(seen[1].url, "/api/users/user-1/interests");
  await api.updateUserInterests("user-1", ["coffee_cafes", "ai_chips"]);
  assert.equal(seen[2].method, "PUT");
  assert.equal(seen[2].url, "/api/users/user-1/interests");
  assert.deepEqual(JSON.parse(seen[2].body), { interests: ["coffee_cafes", "ai_chips"] });
  await api.getCollections("user-1");
  assert.equal(seen[3].url, "/api/collections?user_id=user-1");
  await api.getCollections("user-1", "gaming");
  assert.equal(seen[4].url, "/api/collections?user_id=user-1&interest=gaming");
  await api.getCollections("user-1", "", "coffee_cafes");
  assert.equal(seen[5].url, "/api/collections?user_id=user-1&pill=coffee_cafes");
  await api.getCollections({ userId: "user-1", interest: "music", pill: "streaming_music" });
  assert.equal(seen[6].url, "/api/collections?user_id=user-1&interest=music&pill=streaming_music");

  const previous = process.env.EXPO_PUBLIC_API_URL;
  process.env.EXPO_PUBLIC_API_URL = "http://127.0.0.1:9";
  t.after(() => {
    if (previous === undefined) delete process.env.EXPO_PUBLIC_API_URL;
    else process.env.EXPO_PUBLIC_API_URL = previous;
  });
  const phone = await import("../../mobile/api.js");
  let phoneCall = null;
  globalThis.fetch = async (url, options) => {
    phoneCall = { url: String(url), method: options && options.method ? options.method : "GET", body: options && options.body };
    return {
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({ ok: true }),
    };
  };
  await phone.getCollections("abc", "", "ai_chips");
  assert.equal(phoneCall.url, "http://127.0.0.1:9/collections?user_id=abc&pill=ai_chips");
  await phone.updateUserInterests("abc", ["running_gym"]);
  assert.equal(phoneCall.method, "PUT");
  assert.equal(phoneCall.url, "http://127.0.0.1:9/users/abc/interests");
  assert.deepEqual(JSON.parse(phoneCall.body), { interests: ["running_gym"] });
  await phone.getInterestPills();
  assert.equal(phoneCall.url, "http://127.0.0.1:9/interests/pills");
});

test("swipe and categories wire pills without dropping gestures or logos", () => {
  const web = fs.readFileSync(path.join(repoRoot, "frontend/src/App.jsx"), "utf8");
  const phone = fs.readFileSync(path.join(repoRoot, "mobile/App.js"), "utf8");
  for (const source of [web, phone]) {
    assert.match(source, /getMatchedPillBadges\(/);
    assert.match(source, /function CompanyMark\(/);
    assert.match(source, /<InterestPillPicker\b/);
    assert.match(source, /categoryPillChoices\(/);
    assert.match(source, /getCollections\(userId/);
    assert.match(source, /compactBadges/);
  }
  assert.match(phone, /PanResponder/);
  assert.match(phone, /swipeDecision\(/);
  assert.match(phone, /onPanResponderTerminationRequest: \(\) => false/);
  assert.match(phone, /swipeScrollRef\.current\?\.scrollTo\(\{ y: 0, animated: true \}\)/);
  assert.match(web, /window\.scrollTo\?\.\(\{ top: 0, behavior: "smooth" \}\)/);
  const css = fs.readFileSync(path.join(repoRoot, "frontend/src/styles.css"), "utf8");
  assert.match(css, /--canvas:\s*#F6F2EA/);
  assert.match(css, /--canvas:\s*#000000/);
  assert.match(css, /\.pill-chip\.on/);
});
