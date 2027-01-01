import type { Item } from "./schemas";

export type Filters = {
  text: string;
  veg: boolean;
  vegan: boolean;
  mild: boolean;
  cheap: boolean;
  available: boolean;
};

export const noFilters: Filters = {
  text: "",
  veg: false,
  vegan: false,
  mild: false,
  cheap: false,
  available: false,
};

export const CHEAP_PAISE = 15000;

const plain = (s: string) => s.normalize("NFC").toLowerCase();

/** Every word must appear somewhere: in the English, Hindi or romanised name, or in a
 *  description. A 42-dish menu needs nothing cleverer, and it works offline. */
export function matches(item: Item, f: Filters): boolean {
  if (f.veg && item.diet !== "veg" && item.diet !== "vegan") return false;
  if (f.vegan && item.diet !== "vegan") return false;
  if (f.mild && item.spice > 1) return false;
  if (f.cheap && item.price_paise >= CHEAP_PAISE) return false;
  if (f.available && !item.available) return false;
  const words = plain(f.text).split(/\s+/).filter(Boolean);
  if (words.length === 0) return true;
  const text = plain(
    [item.name_en, item.name_hi, item.name_roman, item.description_en, item.description_hi].join(" "),
  );
  return words.every((word) => text.includes(word));
}
