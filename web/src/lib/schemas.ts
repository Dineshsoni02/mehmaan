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

const Totals = z.object({
  subtotal_paise: paise,
  discount_paise: paise,
  cgst_paise: paise,
  sgst_paise: paise,
  round_off_paise: paise,
  total_paise: paise,
});

const ChosenOption = z.object({
  id: z.uuid(),
  name_en: z.string(),
  name_hi: z.string(),
  price_delta_paise: paise,
});

export const CartLine = z.object({
  menu_item_id: z.uuid(),
  option_ids: z.array(z.uuid()),
  options: z.array(ChosenOption),
  name_en: z.string(),
  name_hi: z.string(),
  art: z.string(),
  diet: Diet,
  quantity: z.int(),
  unit_price_paise: paise,
  line_total_paise: paise,
  available: z.boolean(),
});

export const Cart = z.object({
  id: z.uuid().nullable(),
  version: z.int(),
  item_count: z.int(),
  lines: z.array(CartLine),
  offer: z
    .object({
      id: z.uuid(),
      name_en: z.string(),
      name_hi: z.string(),
      min_subtotal_paise: paise,
      problem: z.enum(["expired", "not_applicable", "below_minimum"]).nullable(),
    })
    .nullable(),
  totals: Totals,
});

export const OrderState = z.enum([
  "awaiting_staff",
  "accepted",
  "preparing",
  "ready",
  "served",
  "rejected",
  "cancelled",
]);

export const Order = z.object({
  id: z.uuid(),
  number: z.int(),
  round: z.int(),
  table: z.string(),
  state: OrderState,
  close_reason: z.string().nullable(),
  flags: z.array(z.string()),
  item_count: z.int(),
  lines: z.array(
    z.object({
      name_en: z.string(),
      name_hi: z.string(),
      diet: Diet,
      options: z.array(ChosenOption),
      quantity: z.int(),
      unit_price_paise: paise,
      line_total_paise: paise,
    }),
  ),
  offer_name_en: z.string().nullable(),
  offer_name_hi: z.string().nullable(),
  totals: Totals,
  submitted_at: z.string(),
  expires_at: z.string(),
  acknowledged_at: z.string().nullable(),
  state_changed_at: z.string(),
});

export const DinerOrder = Order.extend({ mine: z.boolean() });
export const DinerOrders = z.object({
  orders: z.array(DinerOrder),
  table_total_paise: paise,
  cursor: z.int(),
  now: z.string(),
});
export const Board = z.object({ orders: z.array(Order), cursor: z.int(), now: z.string() });

export const TableVisit = z.object({
  table_id: z.uuid(),
  since: z.string(),
  rounds: z.int(),
  unfinished: z.int(),
  total_paise: paise,
});

export const Settings = z.object({
  accept_timeout_s: z.int(),
  flag_items: z.int(),
  flag_value_paise: paise,
});

export type Option = z.infer<typeof Option>;
export type OptionGroup = z.infer<typeof OptionGroup>;
export type Item = z.infer<typeof Item>;
export type Category = z.infer<typeof Category>;
export type Menu = z.infer<typeof Menu>;
export type StaffItem = z.infer<typeof StaffItem>;
export type StaffMenu = z.infer<typeof StaffMenu>;
export const Assistant = z.object({ assistant: z.enum(["on", "off", "unavailable"]) });

export const DinerOffer = z.object({
  id: z.uuid(),
  name_en: z.string(),
  name_hi: z.string(),
  percent_bp: z.int().nullable(),
  amount_paise: paise.nullable(),
  max_discount_paise: paise.nullable(),
  min_subtotal_paise: paise,
  category_en: z.string().nullable(),
  category_hi: z.string().nullable(),
});

export const Offer = z.object({
  id: z.uuid(),
  name_en: z.string(),
  name_hi: z.string(),
  percent_bp: z.int().nullable(),
  amount_paise: paise.nullable(),
  max_discount_paise: paise.nullable(),
  min_subtotal_paise: paise,
  category_id: z.uuid().nullable(),
  starts_at: z.string(),
  ends_at: z.string(),
  active: z.boolean(),
});

export const Policy = z.object({
  title_en: z.string(),
  title_hi: z.string(),
  body_en: z.string(),
  body_hi: z.string(),
});
export const Policies = z.object({ policies: z.array(Policy) });

export const AssistantSettings = z.object({
  enabled: z.boolean(),
  status: z.enum(["on", "off", "unavailable"]),
  configured: z.boolean(),
  spent_today_usd_cents: z.number(),
  cap_usd_cents: z.int(),
});

export const Ticket = z.object({
  id: z.uuid(),
  kind: z.enum(["person", "complaint", "refund"]),
  table: z.string(),
  message: z.string(),
  created_at: z.string(),
  closed_at: z.string().nullable(),
});

export type Assistant = z.infer<typeof Assistant>;
export type DinerOffer = z.infer<typeof DinerOffer>;
export type Offer = z.infer<typeof Offer>;
export type Policy = z.infer<typeof Policy>;
export type Ticket = z.infer<typeof Ticket>;
export type Visit = z.infer<typeof Visit>;
export type Me = z.infer<typeof Me>;
export type DiningTable = z.infer<typeof DiningTable>;
export type Cart = z.infer<typeof Cart>;
export type CartLine = z.infer<typeof CartLine>;
export type OrderState = z.infer<typeof OrderState>;
export type Order = z.infer<typeof Order>;
export type DinerOrder = z.infer<typeof DinerOrder>;
export type DinerOrders = z.infer<typeof DinerOrders>;
export type Board = z.infer<typeof Board>;
export type TableVisit = z.infer<typeof TableVisit>;
export type Settings = z.infer<typeof Settings>;
