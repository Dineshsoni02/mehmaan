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
  slug: z.string(),
  timezone: z.string(),
  session_expires_at: z.string(),
});

/** The start page of the local demo. */
export const Demo = z.object({
  slug: z.string(),
  restaurant_en: z.string(),
  restaurant_hi: z.string(),
  address: z.url(),
  phones: z.boolean(),
  bookings: z.boolean(),
  assistant: z.string().nullable(),
  own_key: z.boolean(),
  tables: z.array(z.object({ label: z.string(), path: z.string().startsWith("/t/") })),
  accounts: z.array(z.object({ role: z.enum(["owner", "staff"]), username: z.string(), password: z.string() })),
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

export const DinerOrder = Order.extend({
  mine: z.boolean(),
  gift: z.boolean(),
  /** The wish to cancel an order that staff had accepted, and how it went. */
  cancel_request: z
    .object({
      status: z.enum(["pending", "approved", "executed", "rejected", "expired", "stopped"]),
      outcome: z.string().nullable(),
    })
    .nullable(),
});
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
  approval_timeout_s: z.int(),
  goodwill_limit_paise: paise,
  high_value_paise: paise,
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

export const Approval = z.object({
  id: z.uuid(),
  action: z.enum(["cancel_accepted_order", "give_item"]),
  args_hash: z.string(),
  status: z.enum(["pending", "approved", "executed", "rejected", "expired", "stopped"]),
  outcome: z.string().nullable(),
  table: z.string(),
  reason: z.string(),
  source: z.enum(["tap", "assistant"]),
  created_at: z.string(),
  expires_at: z.string(),
  decided_by: z.string().nullable(),
  order: Order.nullable(),
  dish_en: z.string().nullable(),
  dish_hi: z.string().nullable(),
  price_paise: paise.nullable(),
  chat: z.array(z.object({ who: z.enum(["guest", "assistant"]), text: z.string() })),
});

export const Inbox = z.object({
  approvals: z.array(Approval),
  tickets: z.array(Ticket),
  bookings_waiting: z.int(),
});

export const BookingRules = z.object({
  restaurant_en: z.string(),
  restaurant_hi: z.string(),
  enabled: z.boolean(),
  timezone: z.string(),
  today: z.string(),
  days_ahead: z.int(),
  opens_min: z.int(),
  closes_min: z.int(),
  closed_weekdays: z.array(z.int()),
  max_party: z.int(),
  stay_min: z.int(),
  retain_days: z.int(),
});

export const Slots = z.object({
  timezone: z.string(),
  slots: z.array(z.object({ starts_at: z.string(), free: z.boolean() })),
});

const BookingStatus = z.enum(["requested", "confirmed", "declined", "cancelled", "expired"]);

export const OwnBooking = z.object({
  restaurant_en: z.string(),
  restaurant_hi: z.string(),
  timezone: z.string(),
  status: BookingStatus,
  starts_at: z.string(),
  party_size: z.int(),
  with_table: z.boolean(),
});

export const StaffBooking = z.object({
  id: z.uuid(),
  status: BookingStatus,
  starts_at: z.string(),
  ends_at: z.string(),
  party_size: z.int(),
  table: z.string().nullable(),
  name: z.string(),
  phone_masked: z.string(),
  created_at: z.string(),
});
export const StaffBookings = z.object({ timezone: z.string(), bookings: z.array(StaffBooking) });

export type Approval = z.infer<typeof Approval>;
export type Inbox = z.infer<typeof Inbox>;
export type BookingRules = z.infer<typeof BookingRules>;
export type Slots = z.infer<typeof Slots>;
export type OwnBooking = z.infer<typeof OwnBooking>;
export type StaffBooking = z.infer<typeof StaffBooking>;
export type Assistant = z.infer<typeof Assistant>;
export type DinerOffer = z.infer<typeof DinerOffer>;
export type Offer = z.infer<typeof Offer>;
export type Policy = z.infer<typeof Policy>;
export type Ticket = z.infer<typeof Ticket>;
export type Visit = z.infer<typeof Visit>;
export type Me = z.infer<typeof Me>;
export type Demo = z.infer<typeof Demo>;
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

// --- Guests, messages, reports, chats --------------------------------------

export const GuestMe = z.object({
  remembered: z.boolean(),
  wording: z.int(),
  retain_days: z.int(),
  chat_days: z.int(),
  name: z.string().nullable(),
  phone_masked: z.string().nullable(),
  messages: z.boolean(),
  diet: z.enum(["veg"]).nullable(),
  usual: z.array(z.uuid()),
});

export const SEGMENTS = ["new", "regular", "lapsed", "high_value"] as const;
const Segment = z.enum(SEGMENTS);

export const Customer = z.object({
  id: z.uuid(),
  name: z.string().nullable(),
  phone_masked: z.string().nullable(),
  messages: z.boolean(),
  segments: z.array(Segment),
  visits: z.int(),
  spent_paise: paise,
  last_visit_at: z.string().nullable(),
  since: z.string(),
});
export const Customers = z.object({
  total: z.int(),
  segments: z.array(z.object({ segment: Segment, guests: z.int(), recipients: z.int() })),
  customers: z.array(Customer),
});
export const CustomerDetail = Customer.extend({
  diet: z.enum(["veg"]).nullable(),
  notes: z.string(),
  favourites: z.array(z.object({ name_en: z.string(), name_hi: z.string(), quantity: z.int() })),
  consents: z.array(z.object({ at: z.string(), purpose: z.enum(["remember", "messages"]), granted: z.boolean() })),
});
export const Erased = z.object({ guests: z.int(), bookings: z.int() });

export const Draft = z.object({
  id: z.uuid(),
  segment: Segment,
  body_en: z.string(),
  body_hi: z.string(),
  source: z.enum(["template", "assistant"]),
  created_at: z.string(),
  updated_at: z.string(),
});

export const Report = z.object({
  timezone: z.string(),
  first_day: z.string(),
  last_day: z.string(),
  days: z.array(z.object({ day: z.string(), orders: z.int() })),
  hours: z.array(z.int()),
  top: z.array(z.object({ name_en: z.string(), name_hi: z.string(), quantity: z.int() })),
  orders: z.int(),
  accepted: z.int(),
  rejected: z.int(),
  timed_out: z.int(),
  cancelled_by_staff: z.int(),
  accept_median_s: z.int().nullable(),
  accept_p90_s: z.int().nullable(),
  chat_days: z.int(),
  orders_with_assistant: z.int(),
  chats: z.int(),
  chats_completed: z.int(),
  handoffs: z.object({ person: z.int(), complaint: z.int(), refund: z.int() }),
  ai_cost_nano_usd: z.int(),
});

export const Chats = z.object({
  timezone: z.string(),
  chats: z.array(
    z.object({
      id: z.uuid(),
      table: z.string(),
      started_at: z.string(),
      turns: z.int(),
      failed: z.int(),
      handed_over: z.boolean(),
      cost_nano_usd: z.int(),
      first_message: z.string(),
    }),
  ),
});
const Loose = z.record(z.string(), z.unknown());
export const ChatDetail = z.object({
  id: z.uuid(),
  table: z.string(),
  started_at: z.string(),
  timezone: z.string(),
  turns: z.array(
    z.object({
      number: z.int(),
      message: z.string(),
      state: z.string(),
      skill: z.string().nullable(),
      error: z.string().nullable(),
      seconds: z.number().nullable(),
      input_tokens: z.int(),
      output_tokens: z.int(),
      cost_nano_usd: z.int(),
      steps: z.array(Loose),
      shown: z.array(Loose),
    }),
  ),
  approvals: z.array(
    z.object({
      action: z.enum(["cancel_accepted_order", "give_item"]),
      status: z.string(),
      outcome: z.string().nullable(),
      reason: z.string(),
      source: z.string(),
      created_at: z.string(),
      decided_at: z.string().nullable(),
      about: Loose,
    }),
  ),
  tickets: z.array(
    z.object({
      kind: z.enum(["person", "complaint", "refund"]),
      message: z.string(),
      created_at: z.string(),
      closed_at: z.string().nullable(),
    }),
  ),
});

export type GuestMe = z.infer<typeof GuestMe>;
export type Segment = z.infer<typeof Segment>;
export type Customer = z.infer<typeof Customer>;
export type Draft = z.infer<typeof Draft>;
export type Report = z.infer<typeof Report>;
export type ChatDetail = z.infer<typeof ChatDetail>;
