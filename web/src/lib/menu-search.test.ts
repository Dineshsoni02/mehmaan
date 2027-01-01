import assert from "node:assert/strict";
import { test } from "node:test";
import { matches, noFilters } from "./menu-search.ts";
import type { Item } from "./schemas.ts";

const dal: Item = {
  id: "1",
  category_id: "1",
  name_en: "Dal makhani",
  name_hi: "दाल मखनी",
  name_roman: "daal makhni",
  description_en: "Black lentils with butter",
  description_hi: "काली दाल",
  price_paise: 24000,
  diet: "veg",
  spice: 1,
  allergens: ["milk"],
  art: "",
  available: false,
  portions_left: null,
  option_groups: [],
};

test("search finds English, Hindi, romanised and partial words", () => {
  for (const text of ["dal", "DAL butter", "दाल", "daal makhni", "makh", "  "]) {
    assert.ok(matches(dal, { ...noFilters, text }), text);
  }
  assert.ok(!matches(dal, { ...noFilters, text: "dal paneer" }));
});

test("filters", () => {
  assert.ok(matches(dal, { ...noFilters, veg: true, mild: true }));
  assert.ok(matches({ ...dal, diet: "vegan" }, { ...noFilters, veg: true }));
  assert.ok(!matches({ ...dal, diet: "egg" }, { ...noFilters, veg: true }));
  assert.ok(!matches(dal, { ...noFilters, vegan: true }));
  assert.ok(!matches(dal, { ...noFilters, cheap: true }));
  assert.ok(!matches(dal, { ...noFilters, available: true }));
  assert.ok(!matches({ ...dal, spice: 2 }, { ...noFilters, mild: true }));
});
