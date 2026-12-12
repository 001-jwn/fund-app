import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import { CANONICAL_INTERESTS, CATEGORY_LABELS } from "./theme.js";
import { collectionsModel } from "./collectionsView.js";

const LOCKED = [
  ["gaming", "Gaming"],
  ["travel", "Travel"],
  ["music", "Music"],
  ["automobile", "Automobile"],
  ["food_drink", "Food & Drink"],
  ["tech_ai", "Tech & AI"],
  ["retail_apparel", "Retail & Apparel"],
  ["sports_fitness", "Sports & Fitness"],
  ["streaming_media", "Streaming & Media"],
  ["health_wellness", "Health & Wellness"],
];

function read(url) {
  return fs.readFileSync(new URL(url, import.meta.url), "utf8");
}

function catalogPairs(source) {
  const start = source.indexOf("const CATALOG = [");
  assert.notEqual(start, -1);
  const block = source.slice(start, source.indexOf("];", start));
  const pairs = [];
  const re = /id:\s*"([^"]+)",\s*label:\s*"([^"]+)"/g;
  let match;
  while ((match = re.exec(block))) pairs.push([match[1], match[2]]);
  return pairs;
}

test("web and iPhone themes list all 10 canonical interests in locked order", () => {
  assert.equal(LOCKED.length, 10);
  assert.deepEqual(CANONICAL_INTERESTS.map((item) => [item.id, item.label]), LOCKED);
  assert.deepEqual(CATEGORY_LABELS, LOCKED.map((pair) => pair[1]));
  const web = read("./theme.js");
  const phone = read("../../mobile/theme.js");
  assert.equal(web, phone);
  assert.deepEqual(catalogPairs(web), LOCKED);
  assert.deepEqual(catalogPairs(phone), LOCKED);
});

test("web and iPhone onboarding share the interest pill picker", () => {
  const web = read("./App.jsx");
  const phone = read("../../mobile/App.js");
  const pickerWeb = read("./InterestPillPicker.jsx");
  const pickerPhone = read("../../mobile/InterestPillPicker.js");
  for (const source of [web, phone]) {
    assert.match(source, /<InterestPillPicker\b/);
    assert.match(source, /CANONICAL_INTERESTS\.map\(\(interest\)/);
    assert.match(source, /getInterestPills\(/);
    assert.match(source, /getUserInterests\(/);
    assert.match(source, /updateUserInterests\(/);
    assert.equal(source.includes("const INTERESTS = ["), false);
    assert.equal(source.includes("[x]"), false);
    assert.equal(source.includes("[ ]"), false);
  }
  for (const source of [pickerWeb, pickerPhone]) {
    assert.match(source, /Search \$\{total\} interests\.\.\./);
    assert.match(source, /selected/);
    assert.match(source, /Select all/);
    assert.match(source, /Clear search/);
  }
  assert.match(phone, /<ScrollView\b/);
  assert.match(phone, /PanResponder/);
  assert.match(web, /window\.scrollTo/);
});

test("living collections keep every canonical label and drop unknown ones", () => {
  const web = read("./collectionsView.js");
  const phone = read("../../mobile/collectionsView.js");
  assert.equal(web, phone);
  assert.match(web, /CANONICAL_INTERESTS\.map\(\(item\) => item\.label\)/);

  const labels = LOCKED.map((pair) => pair[1]);
  const kept = labels.map((interest) => ({
    interest,
    collections: [{
      id: "moving",
      name: "Price moves",
      subtitle: "",
      updated_label: "",
      helper: "",
      items: [{ ticker: "AAA", name: interest, fact_line: "Moved." }],
    }],
  }));
  const model = collectionsModel({
    sections: [
      ...kept,
      {
        interest: "Tech",
        collections: [{
          id: "moving",
          name: "Should not appear",
          items: [{ ticker: "AAPL", name: "Apple", fact_line: "No." }],
        }],
      },
      {
        interest: "Sports",
        collections: [{
          id: "moving",
          name: "Should not appear",
          items: [{ ticker: "NKE", name: "Nike", fact_line: "No." }],
        }],
      },
    ],
  });
  assert.deepEqual(model.map((section) => section.interest), labels);
  assert.equal(JSON.stringify(model).includes("Should not appear"), false);
  assert.equal(JSON.stringify(model).includes("Apple"), false);
});
