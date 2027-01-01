import type { Page } from "@playwright/test";
import { add, BOOKS, bookTable, chooseTomorrow, closeSheet, createRestaurant, device, expect, PHONE, scan, sendOrder, signIn, TABLET, test, type Restaurant } from "./helpers";

async function ask(page: Page, text: string) {
  const box = page.getByRole("dialog").getByRole("textbox");
  await box.fill(text);
  await box.press("Enter");
}

/** An order that staff have accepted, with the phone still showing it. */
async function accepted(phone: Page, tablet: Page, r: Restaurant) {
  await signIn(tablet, r);
  await scan(phone, r, "7");
  await add(phone, "Dal makhani");
  await sendOrder(phone);
  await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
  await expect(phone.getByText("Confirmed. The kitchen has it", { exact: true })).toBeVisible();
}

test("M-ORD-06 a guest asks to cancel an accepted order, and staff decide", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await accepted(phone, tablet, restaurant);
  const askStaff = async () => {
    await phone.getByRole("button", { name: "Ask to cancel" }).click();
    await phone.getByRole("button", { name: "Ask staff" }).click();
    await expect(phone.getByText("You asked to cancel. Staff are deciding.", { exact: false })).toBeVisible();
  };
  await askStaff();
  await tablet.getByRole("link", { name: "See requests" }).click();
  const card = tablet.getByRole("listitem").filter({ hasText: "Table 7" }).first();
  await expect(card).toContainText("Wants to cancel an order");
  await expect(card).toContainText("Dal makhani");
  await tablet.getByRole("button", { name: "Keep the order: Table 7" }).click();
  await expect(phone.getByText("Staff could not cancel this.", { exact: false })).toBeVisible();

  await askStaff();
  await tablet.getByRole("button", { name: "Cancel the order: Table 7" }).click();
  await expect(phone.getByText("Staff cancelled this order as you asked.", { exact: true })).toBeVisible();
  await expect(tablet.getByText("Nobody is waiting for you.")).toBeVisible();
  await expect(tablet.getByText("Approved and done.", { exact: false })).toBeVisible();
});

test("M-AGT-08 X-APR-04 the assistant asks, two tablets answer, one counts", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const [one, two] = [await device(browser, TABLET), await device(browser, TABLET)];
  await accepted(phone, one, restaurant);
  await closeSheet(phone);
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await ask(phone, "Please cancel my order");
  await expect(phone.getByText("I have asked the staff to decide.", { exact: false })).toBeVisible();
  await signIn(two, restaurant, "staff2");
  for (const tablet of [one, two]) await tablet.goto("/staff/requests");
  await expect(two.getByRole("button", { name: "Keep the order: Table 7" })).toBeVisible();
  await two.context().setOffline(true); // it still shows the question when the other one answers
  await one.getByRole("button", { name: "Cancel the order: Table 7" }).click();
  await expect(phone.getByText("Staff have cancelled it.", { exact: false })).toBeVisible();
  await two.getByRole("button", { name: "Keep the order: Table 7" }).click();
  await two.context().setOffline(false);
  await expect(two.getByText("Approved and done.", { exact: false }).first()).toBeVisible();
  await expect(two.getByRole("button", { name: "Keep the order: Table 7" })).toHaveCount(0);
});

test("X-APR-07 a dish on the house is sent only after staff agree", async ({ browser }) => {
  const r = await createRestaurant({ goodwill_limit_paise: 25000 });
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, r);
  await scan(phone, r, "7");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await ask(phone, "My soup was cold. Could we get a kulfi instead?");
  await expect(phone.getByText("I have asked the staff to decide.", { exact: false })).toBeVisible();
  await tablet.goto("/staff/requests");
  const card = tablet.getByRole("listitem").filter({ hasText: "Table 7" }).first();
  await expect(card).toContainText("Kulfi");
  await expect(card).toContainText("No money is paid back.");
  await card.getByText("What was said").click();
  await expect(card).toContainText("Guest: My soup was cold.");
  await tablet.getByRole("button", { name: "Send the dish: Table 7" }).click();
  await expect(phone.getByText("this is on the house", { exact: false })).toBeVisible();
  await closeSheet(phone);
  await phone.getByRole("button", { name: /orders/i }).first().click();
  await expect(phone.getByRole("article").filter({ hasText: "on the house" })).toContainText("₹0");
});

test("M-BKG-01 M-BKG-03 a table is booked, confirmed and given back", async ({ browser }) => {
  const r = await createRestaurant(BOOKS);
  // A guest whose phone is set to another part of the world sees the restaurant's time.
  const guest = await device(browser, PHONE, { timezoneId: "America/New_York" });
  const tablet = await device(browser, TABLET);
  await signIn(tablet, r);
  await guest.goto(`/book/${r.slug}`);
  await guest.getByRole("button", { name: "One more How many people" }).click();
  await bookTable(guest, "Asha Test");
  await expect(guest.getByText("Sent. The restaurant still has to confirm.")).toBeVisible();
  await expect(guest.getByText("3 people")).toBeVisible();

  await tablet.getByRole("link", { name: /^1 Waiting for an answer ?Bookings$/ }).click();
  const row = tablet.getByRole("listitem").filter({ hasText: "Asha Test" });
  await expect(row).toContainText("8:00 pm");
  await expect(row).toContainText("•••• 0001");
  await row.getByRole("button", { name: "Show" }).click();
  await expect(row.getByRole("link")).toHaveText("+919999900001");
  await row.getByRole("button", { name: "Confirm: Asha Test" }).click();
  await expect(guest.getByText("Confirmed. See you there!")).toBeVisible({ timeout: 15_000 });
  await guest.getByRole("button", { name: "Cancel the booking" }).click();
  await guest.getByRole("group").getByRole("button", { name: "Cancel the booking" }).click();
  await expect(guest.getByText("This booking is cancelled.")).toBeVisible();
  await expect(tablet.getByText("No bookings.")).toBeVisible();
});

test("the assistant opens the booking form with the wish filled in", async ({ browser }) => {
  const r = await createRestaurant(BOOKS);
  const phone = await device(browser, PHONE);
  await scan(phone, r, "4");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await ask(phone, "A table for four tomorrow at eight, please");
  const opened = phone.waitForEvent("popup");
  await phone.getByRole("link", { name: "Open the booking form" }).click();
  const form = await opened;
  await expect(form.getByRole("radio", { name: "8:00 pm" })).toBeChecked();
  await expect(form.getByRole("status").first()).toContainText("4");
});

test("the owner sets when tables can be booked", async ({ browser, restaurant }) => {
  const tablet = await device(browser, TABLET);
  const guest = await device(browser, PHONE);
  await guest.goto(`/book/${restaurant.slug}`);
  await expect(guest.getByText("This restaurant takes no bookings here at the moment.")).toBeVisible();
  await signIn(tablet, restaurant, "owner");
  await tablet.goto("/staff/settings");
  const form = tablet.getByRole("form", { name: "Take bookings online" });
  await form.getByRole("switch").click();
  await form.getByLabel("First guests from").fill("18:00");
  await form.getByLabel("Everyone gone by").fill("01:00"); // the night after
  await form.getByRole("button", { name: "Save" }).click();
  await expect(tablet.getByText("Saved", { exact: false }).first()).toBeVisible();
  await guest.reload();
  await chooseTomorrow(guest);
  await expect(guest.getByText("6:00 pm", { exact: true })).toBeVisible();
  await expect(guest.getByText("11:30 pm", { exact: true })).toBeVisible();
  await expect(guest.getByText("5:30 pm", { exact: true })).toHaveCount(0);
});
