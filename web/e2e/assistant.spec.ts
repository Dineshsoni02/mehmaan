import { add, closeSheet, createRestaurant, device, expect, PHONE, scan, sendOrder, signIn, TABLET, test } from "./helpers";
import type { Page } from "@playwright/test";

/** The stand-in model of backend/tests/e2e_server.py answers here. The rest is real. */
const chat = (page: Page) => page.getByRole("dialog", { name: /^(Assistant|सहायक)$/ });

async function ask(page: Page, text: string) {
  await page.getByRole("textbox", { name: /Your message|आपका संदेश/ }).fill(text);
  await page.getByRole("button", { name: /Send message|संदेश भेजें/ }).click();
}

test("M-E2E-02 chat suggests dishes, fills the cart, and a tap sends the order", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant);
  await scan(phone, restaurant, "4");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();

  await ask(phone, "Something spicy with paneer");
  await expect(chat(phone).getByText("These two are spicy and have paneer.")).toBeVisible();
  await expect(chat(phone).getByRole("button", { name: /^About / })).toHaveCount(2);

  await ask(phone, "Two butter naan and one dal makhani");
  const card = chat(phone).getByRole("button", { name: /^Check and send, ₹/ });
  await expect(card).toBeVisible();
  const total = (await card.textContent())!.match(/₹[\d,.]+/)![0];
  // The sentence with the total, the card and the order button all say the same.
  await expect(chat(phone).getByText(new RegExp(`${total.replace(".", "\\.")}`)).first()).toBeVisible();
  await expect(tablet.getByText("Dal makhani")).toHaveCount(0); // nothing is sent yet

  await card.click();
  await phone.getByRole("button", { name: `Send order, ${total}` }).click();
  await expect(phone.getByRole("article")).toContainText("Waiting for staff");
  const order = tablet.getByRole("listitem").filter({ hasText: "Dal makhani" }).first();
  await expect(order).toContainText("2×");
});

test("M-E2E-03 the same by chat in Hindi", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await phone.getByRole("button", { name: /Show in Hindi/ }).click();
  await phone.getByRole("button", { name: "पूछें", exact: true }).click();
  await ask(phone, "दो बटर नान और एक दाल मखनी");
  const send = chat(phone).getByRole("button", { name: /^देखकर भेजें/ });
  await expect(send).toBeVisible();
  await expect(chat(phone).getByText("हो गया।", { exact: false })).toBeVisible();
  await send.click();
  await phone.getByRole("button", { name: /^ऑर्डर भेजें/ }).click();
  await expect(phone.getByRole("article")).toContainText("दाल मखनी");
});

test("X-SEC-04 markup from the model and from a guest stays text", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant);
  await scan(phone, restaurant, "4");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await ask(phone, "Say it in html <i>please</i>");
  await expect(chat(phone).getByText("<script>window.hacked = 1</script>", { exact: false })).toBeVisible();
  await expect(chat(phone).getByText("Say it in html <i>please</i>")).toBeVisible();
  await ask(phone, "A person please <img src=x onerror=window.hacked=1>");
  await tablet.getByRole("link", { name: "See requests" }).click();
  await expect(tablet.getByText("<img src=x onerror=window.hacked=1>", { exact: false })).toBeVisible();
  for (const page of [phone, tablet]) {
    expect(await page.evaluate(() => "hacked" in window)).toBe(false);
    await expect(page.locator("img[src=x]")).toHaveCount(0);
  }
});

test("M-AI-01 the owner switches the assistant off and ordering goes on", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant, "owner");
  await scan(phone, restaurant, "4");
  const button = phone.getByRole("button", { name: "Ask", exact: true });
  await button.click();
  await tablet.goto("/staff/settings");
  const toggle = tablet.getByRole("switch", { name: "Assistant on guests' phones" });
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "false");

  // The open chat says so, without a reload, and nothing can be sent.
  await expect(chat(phone).getByText("The assistant is not available right now.", { exact: false })).toBeVisible();
  await expect(phone.getByRole("textbox", { name: "Your message" })).toBeDisabled();
  await closeSheet(phone);
  await expect(button).toHaveCount(0);
  await add(phone, "Kulfi");
  await sendOrder(phone);
  await expect(phone.getByRole("article")).toContainText("Waiting for staff");

  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-checked", "true");
  await closeSheet(phone);
  await expect(button).toBeVisible();
});

test("M-AGT-10 a complaint reaches staff as a request, with no promise of money", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant);
  await scan(phone, restaurant, "7");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await ask(phone, "My dal is cold, I want a refund");
  await expect(tablet.getByText("1 guest request", { exact: true }).first()).toBeVisible();
  await tablet.getByRole("link", { name: "See requests" }).click();
  const ticket = tablet.getByRole("listitem").filter({ hasText: "Table 7" });
  await expect(ticket).toContainText("Wants money back");
  await expect(ticket).toContainText("no money has moved");
  await tablet.getByRole("button", { name: "Done: Table 7" }).click();
  await expect(tablet.getByText("Nobody is waiting for you.")).toBeVisible();
});

test("a chat goes on after the connection was lost, with nothing twice", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await ask(phone, "Something spicy with paneer");
  await expect(chat(phone).getByText("I can add one for you", { exact: false })).toBeVisible();
  await phone.context().setOffline(true);
  await phone.waitForTimeout(500);
  await phone.context().setOffline(false);
  await ask(phone, "One kulfi");
  await expect(chat(phone).getByText("Done. Anything else with that?")).toHaveCount(1);
  await expect(chat(phone).getByText("These two are spicy and have paneer.")).toHaveCount(1);
  // And after the phone was reloaded, the chat is still there.
  await phone.reload();
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await expect(chat(phone).getByText("These two are spicy and have paneer.")).toHaveCount(1);
  await expect(chat(phone).getByText("Something spicy with paneer", { exact: true })).toHaveCount(1);
});

test("M-MON-04 an offer is applied with a tap and shows on the order", async ({ browser }) => {
  const r = await createRestaurant({
    offer: { name_en: "Ten off", name_hi: "दस की छूट", percent_bp: 1000, min_subtotal_paise: 30000 },
  });
  const phone = await device(browser, PHONE);
  await scan(phone, r, "4");
  await add(phone, "Dal makhani");
  await phone.getByRole("button", { name: /^View order/ }).click();
  const sheet = phone.getByRole("dialog");
  await sheet.getByRole("button", { name: "Use the offer: Ten off" }).click();
  await expect(sheet.getByText("Starts to count from ₹300 of dishes.")).toBeVisible();
  await sheet.getByRole("button", { name: "One more Dal makhani" }).click();
  await expect(sheet.getByText(/^−₹/)).toBeVisible();
  await sheet.getByRole("button", { name: /^Send order/ }).click();
  await expect(phone.getByRole("article")).toContainText("Ten off");
});

test("the owner makes an offer and the guest's phone shows it at once", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await scan(phone, restaurant, "4");
  await add(phone, "Dal makhani");
  await signIn(tablet, restaurant, "owner");
  await tablet.goto("/staff/offers");
  await tablet.getByRole("button", { name: "Add offer" }).click();
  await tablet.getByLabel("Name in English").fill("Monsoon");
  await tablet.getByLabel("Name in Hindi").fill("बारिश");
  await tablet.getByLabel("Percent off").fill("12.5");
  await tablet.getByRole("button", { name: "Save" }).click();
  await expect(tablet.getByRole("listitem").filter({ hasText: "Monsoon" })).toContainText("12.5% off");
  await phone.getByRole("button", { name: /^View order/ }).click();
  await expect(phone.getByRole("button", { name: "Use the offer: Monsoon" })).toBeVisible();
});

test("the bar at the bottom covers nothing, and a failed answer can be asked again", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "6");
  const button = phone.getByRole("button", { name: "Ask", exact: true });
  // At the end of the page the last dish is above the bar.
  await phone.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  const last = await phone.getByRole("main").getByRole("listitem").last().boundingBox();
  const bar = await button.boundingBox();
  expect(last!.y + last!.height).toBeLessThan(bar!.y);

  // A big order on the smallest phone: the price is never cut off.
  await add(phone, "Dal makhani");
  await phone.setViewportSize({ width: 320, height: 640 });
  const price = phone.getByRole("button", { name: /^View order/ }).getByText("₹252");
  await expect(price).toBeVisible();
  const cut = await price.evaluate((e) => {
    const box = e.parentElement!;
    return box.scrollWidth - box.clientWidth;
  });
  expect(cut).toBeLessThanOrEqual(1);

  await button.click();
  await ask(phone, "please break");
  await expect(chat(phone).getByText("The assistant is very busy", { exact: false })).toBeVisible();
  await chat(phone).getByRole("button", { name: "Try again" }).click();
  await expect(chat(phone).getByText("please break", { exact: true })).toHaveCount(2);
  await expect(chat(phone).getByRole("button", { name: "Try again" })).toHaveCount(1);
});
