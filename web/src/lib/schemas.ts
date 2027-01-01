import { z } from "zod";

const paise = z.int();

export const Option = z.object({
  id: z.uuid(),
  name_en: z.string(),
  name_hi: z.string(),
  price_delta_paise: paise,
  in_stock: z.boolean(),
});

export const OptionGroup = z.object({
  id: z.uuid(),
  name_en: z.string(),
  name_hi: z.string(),
  min_select: z.int(),
  max_select: z.int(),
  options: z.array(Option),
});

export const Diet = z.enum(["veg", "vegan", "egg", "non_veg"]);

export const Item = z.object({
  id: z.uuid(),
  category_id: z.uuid(),
  name_en: z.string(),
  name_hi: z.string(),
  name_roman: z.string(),
  description_en: z.string(),
  description_hi: z.string(),
  price_paise: paise,
  diet: Diet,
  spice: z.int(),
  allergens: z.array(z.string()).nullable(),
  art: z.string(),
  available: z.boolean(),
  portions_left: z.int().nullable(),
  option_groups: z.array(OptionGroup),
});

export const Category = z.object({ id: z.uuid(), name_en: z.string(), name_hi: z.string() });
export const Menu = z.object({ categories: z.array(Category), items: z.array(Item) });

export const StaffItem = Item.extend({
  tax_rate_bp: z.int(),
  in_stock: z.boolean(),
  stock_count: z.int().nullable(),
  archived: z.boolean(),
});
export const StaffMenu = z.object({
  categories: z.array(Category),
  items: z.array(StaffItem),
});

export const Visit = z.object({
  restaurant_en: z.string(),
  restaurant_hi: z.string(),
  table: z.string(),
});

export const Me = z.object({
  username: z.string(),
  display_name: z.string(),
  role: z.enum(["owner", "staff"]),
  restaurant_en: z.string(),
  restaurant_hi: z.string(),
  timezone: z.string(),
  session_expires_at: z.string(),
});

export const DiningTable = z.object({
  id: z.uuid(),
  label: z.string(),
  seats: z.int(),
  active: z.boolean(),
  code_version: z.int(),
  link: z.url(),
});

export type Option = z.infer<typeof Option>;
export type OptionGroup = z.infer<typeof OptionGroup>;
export type Item = z.infer<typeof Item>;
export type Category = z.infer<typeof Category>;
export type Menu = z.infer<typeof Menu>;
export type StaffItem = z.infer<typeof StaffItem>;
export type StaffMenu = z.infer<typeof StaffMenu>;
export type Visit = z.infer<typeof Visit>;
export type Me = z.infer<typeof Me>;
export type DiningTable = z.infer<typeof DiningTable>;
