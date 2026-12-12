// Same file in frontend/src and mobile. Keep the two copies identical.
// Built-in 10 theme groups and 40 interest pills. Live /interests/pills
// counts and labels merge on top of this catalog and never replace it
// with a partial or malformed payload.

export const PILL_GROUPS = [
  {
    slug: "gaming",
    label: "Gaming & Play",
    legacy_label: "Gaming",
    emoji: "🎮",
    pills: [
      { slug: "console_pc_gaming", label: "Console & PC Gaming", emoji: "🕹️", group: "gaming", stock_count: 0 },
      { slug: "mobile_roblox", label: "Mobile & Roblox", emoji: "📱", group: "gaming", stock_count: 0 },
      { slug: "esports_gear", label: "Esports & Gear", emoji: "🎧", group: "gaming", stock_count: 0 },
      { slug: "board_games_toys", label: "Board Games & Toys", emoji: "🎲", group: "gaming", stock_count: 0 },
    ],
  },
  {
    slug: "travel",
    label: "Travel & Adventure",
    legacy_label: "Travel",
    emoji: "✈️",
    pills: [
      { slug: "airlines_flights", label: "Airlines & Flights", emoji: "🛫", group: "travel", stock_count: 0 },
      { slug: "hotels_stays", label: "Hotels & Stays", emoji: "🏨", group: "travel", stock_count: 0 },
      { slug: "cruises_resorts", label: "Cruises & Resorts", emoji: "🛳️", group: "travel", stock_count: 0 },
      { slug: "theme_parks", label: "Theme Parks", emoji: "🎢", group: "travel", stock_count: 0 },
    ],
  },
  {
    slug: "music",
    label: "Music & Audio",
    legacy_label: "Music",
    emoji: "🎵",
    pills: [
      { slug: "streaming_music", label: "Streaming Music", emoji: "🎶", group: "music", stock_count: 0 },
      { slug: "concerts_live", label: "Concerts & Live Events", emoji: "🎤", group: "music", stock_count: 0 },
      { slug: "headphones_audio", label: "Headphones & Audio", emoji: "🔊", group: "music", stock_count: 0 },
      { slug: "instruments_gear", label: "Instruments & Gear", emoji: "🎸", group: "music", stock_count: 0 },
    ],
  },
  {
    slug: "automobile",
    label: "Cars & Mobility",
    legacy_label: "Automobile",
    emoji: "🚗",
    pills: [
      { slug: "electric_vehicles", label: "Electric Vehicles", emoji: "⚡", group: "automobile", stock_count: 0 },
      { slug: "classic_sports_cars", label: "Classic & Sports Cars", emoji: "🏎️", group: "automobile", stock_count: 0 },
      { slug: "rideshare_delivery", label: "Rideshare & Delivery", emoji: "🚕", group: "automobile", stock_count: 0 },
      { slug: "auto_parts_diy", label: "Auto Parts & DIY", emoji: "🔧", group: "automobile", stock_count: 0 },
    ],
  },
  {
    slug: "food_drink",
    label: "Food & Drink",
    legacy_label: "Food & Drink",
    emoji: "☕",
    pills: [
      { slug: "coffee_cafes", label: "Coffee & Cafes", emoji: "☕", group: "food_drink", stock_count: 0 },
      { slug: "fast_casual_dining", label: "Fast Casual & Dining", emoji: "🍔", group: "food_drink", stock_count: 0 },
      { slug: "energy_cold_drinks", label: "Energy & Cold Drinks", emoji: "🥤", group: "food_drink", stock_count: 0 },
      { slug: "snacks_groceries", label: "Snacks & Groceries", emoji: "🛒", group: "food_drink", stock_count: 0 },
    ],
  },
  {
    slug: "tech_ai",
    label: "Tech & Future",
    legacy_label: "Tech & AI",
    emoji: "🤖",
    pills: [
      { slug: "ai_chips", label: "AI & Chips", emoji: "🧠", group: "tech_ai", stock_count: 0 },
      { slug: "smartphones_gadgets", label: "Smartphones & Gadgets", emoji: "📲", group: "tech_ai", stock_count: 0 },
      { slug: "cloud_cybersecurity", label: "Cloud & Cybersecurity", emoji: "☁️", group: "tech_ai", stock_count: 0 },
      { slug: "space_defense", label: "Space & Defense", emoji: "🚀", group: "tech_ai", stock_count: 0 },
    ],
  },
  {
    slug: "retail_apparel",
    label: "Style & Shopping",
    legacy_label: "Retail & Apparel",
    emoji: "👟",
    pills: [
      { slug: "sneakers_streetwear", label: "Sneakers & Streetwear", emoji: "👟", group: "retail_apparel", stock_count: 0 },
      { slug: "everyday_fashion", label: "Everyday Fashion", emoji: "👕", group: "retail_apparel", stock_count: 0 },
      { slug: "beauty_skincare", label: "Beauty & Skincare", emoji: "💄", group: "retail_apparel", stock_count: 0 },
      { slug: "home_diy", label: "Home & DIY", emoji: "🏠", group: "retail_apparel", stock_count: 0 },
    ],
  },
  {
    slug: "sports_fitness",
    label: "Sports & Fitness",
    legacy_label: "Sports & Fitness",
    emoji: "🏃",
    pills: [
      { slug: "running_gym", label: "Running & Gym", emoji: "🏋️", group: "sports_fitness", stock_count: 0 },
      { slug: "outdoor_camping", label: "Outdoor & Camping", emoji: "🏕️", group: "sports_fitness", stock_count: 0 },
      { slug: "pro_sports_leagues", label: "Pro Sports & Leagues", emoji: "🏟️", group: "sports_fitness", stock_count: 0 },
      { slug: "wearables_trackers", label: "Wearables & Trackers", emoji: "⌚", group: "sports_fitness", stock_count: 0 },
    ],
  },
  {
    slug: "streaming_media",
    label: "TV, Film & Social",
    legacy_label: "Streaming & Media",
    emoji: "🎬",
    pills: [
      { slug: "movies_streaming", label: "Movies & Streaming", emoji: "📺", group: "streaming_media", stock_count: 0 },
      { slug: "social_dating_apps", label: "Social & Dating Apps", emoji: "💬", group: "streaming_media", stock_count: 0 },
      { slug: "news_podcasts", label: "News & Podcasts", emoji: "🎙️", group: "streaming_media", stock_count: 0 },
      { slug: "learning_languages", label: "Learning & Languages", emoji: "📚", group: "streaming_media", stock_count: 0 },
    ],
  },
  {
    slug: "health_wellness",
    label: "Life, Money & Health",
    legacy_label: "Health & Wellness",
    emoji: "🌿",
    pills: [
      { slug: "health_wellness_care", label: "Health & Wellness", emoji: "💚", group: "health_wellness", stock_count: 0 },
      { slug: "pets_family", label: "Pets & Family", emoji: "🐾", group: "health_wellness", stock_count: 0 },
      { slug: "money_fintech", label: "Money & Fintech", emoji: "💳", group: "health_wellness", stock_count: 0 },
      { slug: "clean_energy_solar", label: "Clean Energy & Solar", emoji: "☀️", group: "health_wellness", stock_count: 0 },
    ],
  },
];

function textOf(value) {
  return typeof value === "string" ? value.trim() : "";
}

function cleanSlug(value) {
  const slug = textOf(value);
  if (!slug || slug.length > 80) return "";
  return slug;
}

function cleanLabel(value) {
  const label = textOf(value);
  if (!label || label.length > 80) return "";
  return label;
}

function cleanEmoji(value) {
  const emoji = textOf(value);
  if (!emoji || emoji.length > 16) return "";
  return emoji;
}

function cleanCount(value) {
  if (typeof value === "number" && Number.isFinite(value) && value >= 0) return Math.round(value);
  if (typeof value === "string" && /^\d+$/.test(value.trim())) return Number(value.trim());
  return null;
}

function humanizeSlug(slug) {
  return slug
    .split(/[_-]+/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function fold(value) {
  return textOf(value)
    .toLowerCase()
    .replace(/&/g, " and ")
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
}

export function groupsOf(groups) {
  if (Array.isArray(groups)) return groups;
  if (groups && typeof groups === "object" && Array.isArray(groups.groups)) return groups.groups;
  return PILL_GROUPS;
}

function clonePill(pill, groupSlug) {
  const slug = cleanSlug(pill && pill.slug);
  return {
    slug,
    label: cleanLabel(pill && pill.label) || humanizeSlug(slug),
    emoji: cleanEmoji(pill && pill.emoji),
    group: groupSlug,
    stock_count: cleanCount(pill && pill.stock_count) ?? 0,
  };
}

function cloneGroup(group) {
  const slug = cleanSlug(group && group.slug);
  const pills = group && Array.isArray(group.pills) ? group.pills : [];
  return {
    slug,
    label: cleanLabel(group && group.label) || humanizeSlug(slug),
    legacy_label: cleanLabel(group && group.legacy_label) || cleanLabel(group && group.label) || humanizeSlug(slug),
    emoji: cleanEmoji(group && group.emoji),
    pills: pills.map((pill) => clonePill(pill, slug)).filter((pill) => pill.slug),
  };
}

function indexPills(groups) {
  const map = new Map();
  for (const group of groups) {
    for (const pill of group.pills) map.set(pill.slug, pill);
  }
  return map;
}

// Live counts, labels, and emoji overlay the built-in catalog.
// Missing groups and pills stay. Junk fields are ignored.
export function mergePillCatalog(apiPayload) {
  const groups = PILL_GROUPS.map(cloneGroup);
  const bySlug = new Map(groups.map((group) => [group.slug, group]));
  const payload = apiPayload && typeof apiPayload === "object" && !Array.isArray(apiPayload) ? apiPayload : null;
  const apiGroups = payload && Array.isArray(payload.groups) ? payload.groups : [];
  let knownPills = indexPills(groups);

  for (const raw of apiGroups) {
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) continue;
    const slug = cleanSlug(raw.slug);
    if (!slug) continue;
    let group = bySlug.get(slug);
    if (!group) {
      group = {
        slug,
        label: cleanLabel(raw.label) || humanizeSlug(slug),
        legacy_label: cleanLabel(raw.legacy_label) || cleanLabel(raw.label) || humanizeSlug(slug),
        emoji: cleanEmoji(raw.emoji),
        pills: [],
      };
      groups.push(group);
      bySlug.set(slug, group);
    } else {
      const label = cleanLabel(raw.label);
      const legacy = cleanLabel(raw.legacy_label);
      const emoji = cleanEmoji(raw.emoji);
      if (label) group.label = label;
      if (legacy) group.legacy_label = legacy;
      if (emoji) group.emoji = emoji;
    }
    const pills = Array.isArray(raw.pills) ? raw.pills : [];
    for (const rawPill of pills) {
      if (!rawPill || typeof rawPill !== "object" || Array.isArray(rawPill)) continue;
      const pillSlug = cleanSlug(rawPill.slug);
      if (!pillSlug) continue;
      const existing = knownPills.get(pillSlug);
      if (existing) {
        const label = cleanLabel(rawPill.label);
        const emoji = cleanEmoji(rawPill.emoji);
        if (label) existing.label = label;
        if (emoji) existing.emoji = emoji;
        if (Object.prototype.hasOwnProperty.call(rawPill, "stock_count")) {
          const count = cleanCount(rawPill.stock_count);
          if (count !== null) existing.stock_count = count;
        }
        continue;
      }
      const created = {
        slug: pillSlug,
        label: cleanLabel(rawPill.label) || humanizeSlug(pillSlug),
        emoji: cleanEmoji(rawPill.emoji),
        group: slug,
        stock_count: cleanCount(rawPill.stock_count) ?? 0,
      };
      group.pills.push(created);
      knownPills.set(pillSlug, created);
    }
  }

  const totalPills = groups.reduce((sum, group) => sum + group.pills.length, 0);
  const totalStocks = groups.reduce(
    (sum, group) => sum + group.pills.reduce((count, pill) => count + pill.stock_count, 0),
    0,
  );
  return {
    total_pills: payload ? (cleanCount(payload.total_pills) ?? totalPills) : totalPills,
    total_curated_stocks: payload ? (cleanCount(payload.total_curated_stocks) ?? totalStocks) : totalStocks,
    groups,
  };
}

function lookupTables(groups) {
  const pills = new Map();
  const legacy = new Map();
  const pillLabels = [];
  for (const group of groupsOf(groups)) {
    if (!group || typeof group !== "object") continue;
    const slug = cleanSlug(group.slug);
    const pillSlugs = [];
    for (const pill of Array.isArray(group.pills) ? group.pills : []) {
      const pillSlug = cleanSlug(pill && pill.slug);
      if (!pillSlug) continue;
      pillSlugs.push(pillSlug);
      pills.set(pillSlug, pill);
      pills.set(fold(pillSlug), pill);
      const label = cleanLabel(pill && pill.label);
      if (label) pillLabels.push([fold(label), pill]);
    }
    if (!slug) continue;
    legacy.set(slug, pillSlugs);
    legacy.set(fold(slug), pillSlugs);
    const label = cleanLabel(group.label);
    const oldLabel = cleanLabel(group.legacy_label);
    if (label) legacy.set(fold(label), pillSlugs);
    if (oldLabel) legacy.set(fold(oldLabel), pillSlugs);
  }
  // A pill label that is also a legacy group label stays a group expansion.
  // "Health & Wellness" is both, and the group key wins.
  for (const [key, pill] of pillLabels) {
    if (!legacy.has(key)) pills.set(key, pill);
  }
  return { pills, legacy };
}

// Legacy group keys (gaming, travel, ...) become their four pill slugs.
// Pill slugs pass through. Unknown values are dropped. Order is kept.
export function expandLegacyInterestsToPills(interests, groups) {
  const tables = lookupTables(groups);
  const list = Array.isArray(interests) ? interests : [];
  const out = [];
  const seen = new Set();
  function pushSlug(slug) {
    if (!slug || seen.has(slug)) return;
    seen.add(slug);
    out.push(slug);
  }
  for (const item of list) {
    if (typeof item !== "string") continue;
    const raw = item.trim();
    if (!raw) continue;
    const folded = fold(raw);
    const asPill = tables.pills.get(raw) || tables.pills.get(folded);
    if (asPill) {
      pushSlug(asPill.slug);
      continue;
    }
    const expanded = tables.legacy.get(raw) || tables.legacy.get(folded);
    if (expanded) {
      for (const slug of expanded) pushSlug(slug);
    }
  }
  return out;
}

export function interestsForPicker(payload, groups) {
  if (payload && Array.isArray(payload.resolved_pills) && payload.resolved_pills.length > 0) {
    return expandLegacyInterestsToPills(payload.resolved_pills, groups);
  }
  const interests = payload && Array.isArray(payload.interests)
    ? payload.interests
    : (Array.isArray(payload) ? payload : []);
  return expandLegacyInterestsToPills(interests, groups);
}

export function normalizeInterestSelection(interests, groups) {
  const allowed = new Set();
  for (const group of groupsOf(groups)) {
    const slug = cleanSlug(group && group.slug);
    if (slug) allowed.add(slug);
    for (const pill of group && Array.isArray(group.pills) ? group.pills : []) {
      const pillSlug = cleanSlug(pill && pill.slug);
      if (pillSlug) allowed.add(pillSlug);
    }
  }
  const out = [];
  const seen = new Set();
  for (const item of Array.isArray(interests) ? interests : []) {
    if (typeof item !== "string") continue;
    const slug = item.trim();
    if (!slug || seen.has(slug) || !allowed.has(slug)) continue;
    seen.add(slug);
    out.push(slug);
  }
  return out;
}

function matchesQuery(query, ...fields) {
  for (const field of fields) {
    const folded = fold(field);
    if (folded && folded.includes(query)) return true;
  }
  return false;
}

// Empty query returns every group. A group label or legacy label match
// keeps that group's pills. Otherwise only pills whose label or slug match.
export function filterPillGroups(groups, query) {
  const list = groupsOf(groups).filter((group) => group && typeof group === "object");
  const q = fold(query);
  if (!q) return list.slice();
  const out = [];
  for (const group of list) {
    const pills = Array.isArray(group.pills) ? group.pills : [];
    const groupHit = matchesQuery(q, group.label, group.legacy_label, group.slug);
    const matched = groupHit
      ? pills.slice()
      : pills.filter((pill) => pill && matchesQuery(q, pill.label, pill.slug));
    if (matched.length === 0) continue;
    out.push({ ...group, pills: matched });
  }
  return out;
}

function selectedList(selected) {
  if (!Array.isArray(selected)) return [];
  return selected.filter((item) => typeof item === "string" && item.trim()).map((item) => item.trim());
}

// Search results span every theme. With no search, only the active theme's pills show.
export function categoryPillChoices(groups, query, activeGroup) {
  const list = groupsOf(groups);
  if (fold(query)) {
    return filterPillGroups(list, query).flatMap((group) => {
      const pills = Array.isArray(group.pills) ? group.pills : [];
      return pills.map((pill) => ({ ...pill, group: group.slug }));
    });
  }
  const active = list.find((group) => group && group.slug === activeGroup);
  if (!active || !Array.isArray(active.pills)) return [];
  return active.pills.map((pill) => ({ ...pill, group: active.slug }));
}

export function pillSlugsOf(group) {
  if (!group || typeof group !== "object" || !Array.isArray(group.pills)) return [];
  const slugs = [];
  for (const pill of group.pills) {
    const slug = cleanSlug(pill && pill.slug);
    if (slug) slugs.push(slug);
  }
  return slugs;
}

export function togglePill(selected, slug) {
  const current = selectedList(selected);
  const key = cleanSlug(slug);
  if (!key) return current.slice();
  if (current.includes(key)) return current.filter((item) => item !== key);
  return current.concat(key);
}

export function isGroupFullySelected(selected, group) {
  const slugs = pillSlugsOf(group);
  if (slugs.length === 0) return false;
  const have = new Set(selectedList(selected));
  return slugs.every((slug) => have.has(slug));
}

export function toggleGroupPills(selected, group) {
  const slugs = pillSlugsOf(group);
  const current = selectedList(selected);
  if (slugs.length === 0) return current.slice();
  if (isGroupFullySelected(current, group)) {
    const drop = new Set(slugs);
    return current.filter((item) => !drop.has(item));
  }
  const have = new Set(current);
  const next = current.slice();
  for (const slug of slugs) {
    if (!have.has(slug)) next.push(slug);
  }
  return next;
}

export function pillDisplayLabels(groups) {
  const labels = [];
  const seen = new Set();
  for (const group of groupsOf(groups)) {
    if (!group || typeof group !== "object") continue;
    const names = [group.label, group.legacy_label];
    for (const pill of Array.isArray(group.pills) ? group.pills : []) {
      if (pill && pill.label) names.push(pill.label);
    }
    for (const name of names) {
      const label = cleanLabel(name);
      if (!label || seen.has(label)) continue;
      seen.add(label);
      labels.push(label);
    }
  }
  return labels;
}

function pillIndex(catalog) {
  const map = new Map();
  for (const group of groupsOf(catalog)) {
    for (const pill of group && Array.isArray(group.pills) ? group.pills : []) {
      const slug = cleanSlug(pill && pill.slug);
      if (!slug || map.has(slug)) continue;
      map.set(slug, {
        slug,
        label: cleanLabel(pill.label) || humanizeSlug(slug),
        emoji: cleanEmoji(pill.emoji),
      });
    }
  }
  return map;
}

function slugList(value) {
  if (!Array.isArray(value)) return [];
  const out = [];
  const seen = new Set();
  for (const item of value) {
    const slug = cleanSlug(item);
    if (!slug || seen.has(slug)) continue;
    seen.add(slug);
    out.push(slug);
  }
  return out;
}

// matched_pills win. interest_pills is the fallback when that list is
// missing or empty. The array is capped; overflow is the hidden count.
export function getMatchedPillBadges(card, catalog, maxBadges = 3) {
  const matched = slugList(card && card.matched_pills);
  const source = matched.length > 0 ? matched : slugList(card && card.interest_pills);
  const limit = Number.isFinite(maxBadges) && maxBadges > 0 ? Math.floor(maxBadges) : 0;
  const index = pillIndex(catalog);
  const badges = [];
  for (const slug of source) {
    const known = index.get(slug);
    badges.push(known || { slug, label: humanizeSlug(slug), emoji: "" });
  }
  const visible = badges.slice(0, limit);
  visible.overflow = Math.max(0, badges.length - visible.length);
  return visible;
}
