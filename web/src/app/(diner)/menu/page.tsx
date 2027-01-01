import { Cart, DinerOrders, Menu, Visit } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { DinerApp } from "./diner-app";

/** Rendered with the data already in it, so the first paint on a phone is the menu. */
export default async function MenuPage() {
  const [visit, menu, cart, orders] = await Promise.all([
    serverGet("/api/diner/session", Visit),
    serverGet("/api/diner/menu", Menu),
    serverGet("/api/diner/cart", Cart),
    serverGet("/api/diner/orders", DinerOrders),
  ]);
  return <DinerApp initial={visit && menu && cart && orders ? { visit, menu, cart, orders } : null} />;
}
