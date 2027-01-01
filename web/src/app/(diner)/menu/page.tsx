import { Menu, Visit } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { DinerApp } from "./diner-app";

/** Rendered with the data already in it, so the first paint on a phone is the menu. */
export default async function MenuPage() {
  const [visit, menu] = await Promise.all([
    serverGet("/api/diner/session", Visit),
    serverGet("/api/diner/menu", Menu),
  ]);
  return <DinerApp initial={visit && menu ? { visit, menu } : null} />;
}
