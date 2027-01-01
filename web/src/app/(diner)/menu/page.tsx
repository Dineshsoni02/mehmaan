import { z } from "zod";
import { Assistant, Cart, DinerOffer, DinerOrders, GuestMe, Menu, Visit } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { DinerApp } from "./diner-app";

/** Rendered with the data already in it, so the first paint on a phone is the menu. */
export default async function MenuPage() {
  const [visit, menu, cart, orders, offers, chat, me] = await Promise.all([
    serverGet("/api/diner/session", Visit),
    serverGet("/api/diner/menu", Menu),
    serverGet("/api/diner/cart", Cart),
    serverGet("/api/diner/orders", DinerOrders),
    serverGet("/api/diner/offers", z.array(DinerOffer)),
    serverGet("/api/diner/chat", Assistant),
    serverGet("/api/diner/me", GuestMe),
  ]);
  const complete = visit && menu && cart && orders && offers && chat && me;
  return <DinerApp initial={complete ? { visit, menu, cart, orders, offers, assistant: chat.assistant, me } : null} />;
}
