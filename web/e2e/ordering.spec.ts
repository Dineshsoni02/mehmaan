import { add, closeSheet, column, createRestaurant, device, expect, PHONE, rings, scan, sendOrder, signIn, TABLET, test } from "./helpers";

test("M-E2E-01 a whole visit, from the code on the table to an empty table", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant);
  await expect(tablet.getByText("No new orders. You will hear a bell.")).toBeVisible();

  await scan(phone, restaurant, "7");
  await add(phone, "Paneer tikka", ["Medium"]);
  await add(phone, "Kulfi");
  await phone.getByRole("button", { name: "One more Kulfi" }).click();
  await expect(phone.getByRole("button", { name: /^View order/ })).toContainText("3 items");

  // The cart is on the server: closing the browser half way loses nothing.
  await phone.reload();
  await expect(phone.getByRole("button", { name: /^View order/ })).toContainText("3 items");
  await sendOrder(phone);
  const first = phone.getByRole("article", { name: "Order 1" });
  await expect(first).toContainText("Waiting for staff to confirm");
  await expect(first.getByRole("button", { name: "Cancel this order" })).toBeVisible();

  const fresh = column(tablet, /New/);
  await expect(fresh.getByRole("heading", { name: "Table 7" })).toBeVisible();
  await expect(fresh).toContainText("Medium");
  await fresh.getByRole("button", { name: "Accept: Table 7" }).click();
  await expect(first).toContainText("Confirmed. The kitchen has it");
  await expect(first.getByRole("button", { name: "Ask to cancel" })).toBeVisible();
  await expect(first.getByRole("button", { name: "Cancel this order" })).toBeHidden();

  await column(tablet, /kitchen/).getByRole("button", { name: "Start cooking: Table 7" }).click();
  await expect(first).toContainText("Being cooked now");
  await column(tablet, /kitchen/).getByRole("button", { name: "Ready: Table 7" }).click();
  await expect(first).toContainText("Ready. Coming to your table");
  await column(tablet, /^Ready/).getByRole("button", { name: "Served: Table 7" }).click();
  await expect(first).toContainText("Served. Enjoy!");

  // A second round belongs to the same visit.
  await closeSheet(phone);
  await add(phone, "Masala chai");
  await sendOrder(phone);
  await expect(phone.getByRole("article", { name: "Order 2" })).toBeVisible();
  await tablet.getByRole("link", { name: "Tables" }).click();
  await expect(tablet.getByText("In use, 2 rounds")).toBeVisible();
  await expect(tablet.getByRole("button", { name: "Clear table: 7" })).toBeDisabled();
  await tablet.getByRole("link", { name: /Orders/ }).click();
  await tablet.getByRole("button", { name: "Reject: Table 7" }).click();
  await tablet.getByRole("button", { name: "Kitchen is too busy" }).click();
  await expect(phone.getByRole("article", { name: "Order 2" })).toContainText("The kitchen can't take this order right now");

  await tablet.getByRole("link", { name: "Tables" }).click();
  await tablet.getByRole("button", { name: "Clear table: 7" }).click();
  await tablet.getByRole("dialog").getByRole("button", { name: "Clear table" }).click();
  await expect(phone.getByText("This visit has ended")).toBeVisible();
});

test("M-RT-03 a new order rings until someone has seen it, on every staff screen", async ({ browser, restaurant }) => {
  const first = await device(browser, TABLET);
  await signIn(first, restaurant);
  await first.goto("about:blank");
  // Browsers keep sound off until the first touch. Playwright's own scripts count as a
  // touch, so the rule is put back here, listening for real input only.
  await first.context().addInitScript(() => {
    let touched = false;
    for (const type of ["pointerdown", "keydown"]) addEventListener(type, () => (touched = true), true);
    window.AudioContext = class extends AudioContext {
      get state() {
        return touched ? super.state : "suspended";
      }
      resume() {
        return touched ? super.resume() : new Promise<void>(() => {});
      }
    };
  });
  const tablet = await first.context().newPage(); // a page nobody has touched yet
  await tablet.goto("/staff/menu"); // not the board, on purpose
  await expect(tablet.getByText("The bell is off")).toBeVisible();
  await tablet.getByRole("button", { name: /Start shift/ }).click();
  await expect(tablet.getByText("The bell is off")).toBeHidden();
  await expect.poll(() => rings(tablet)).toBe(1); // pressing it lets you hear it
  const before = 1;

  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await add(phone, "Dal makhani");
  await sendOrder(phone);

  const alert = tablet.getByRole("alert").filter({ hasText: "1 new order" });
  await expect(alert).toContainText("Table 4");
  await expect.poll(() => tablet.title()).toContain("1 new order");
  await expect.poll(() => rings(tablet), { timeout: 15_000 }).toBeGreaterThanOrEqual(before + 3);

  await alert.getByRole("button", { name: "I've seen it" }).click();
  await expect(alert).toBeHidden();
  const quiet = await rings(tablet);
  await tablet.waitForTimeout(5000);
  expect(await rings(tablet)).toBe(quiet);
  await expect.poll(() => tablet.title()).toBe("mehmaan staff");
  // Seen is not answered.
  await tablet.getByRole("link", { name: /Orders/ }).click();
  await expect(tablet.getByRole("button", { name: "Accept: Table 4" })).toBeVisible();
});

test("M-RT-02 the board loses its connection, says so, and catches up by itself", async ({ browser, restaurant }) => {
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant);
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "5");
  await add(phone, "Dal makhani");

  await tablet.context().setOffline(true);
  const banner = tablet.getByText("No connection to the restaurant system");
  await expect(banner).toBeVisible();
  await sendOrder(phone);
  await expect(phone.getByRole("article", { name: "Order 1" })).toContainText("Waiting for staff");

  await tablet.context().setOffline(false);
  await expect(banner).toBeHidden();
  await expect(tablet.getByRole("heading", { name: "Table 5" })).toHaveCount(1);
});

test("the diner's connection drops while sending: nothing is lost and nothing is doubled", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await add(phone, "Kulfi");
  // The server gets the order, the answer never reaches the phone.
  let dropped = 0;
  await phone.route("**/api/diner/orders", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.fetch();
    dropped++;
    await route.abort();
  });
  await phone.getByRole("button", { name: /^View order/ }).click();
  await phone.getByRole("button", { name: /^Send order/ }).click();
  await expect.poll(() => dropped).toBe(3);
  await phone.unroute("**/api/diner/orders");
  await phone.reload();
  await phone.getByRole("button", { name: /Order 1: Waiting/ }).click();
  await expect(phone.getByRole("article")).toHaveCount(1);
});

test("a dish that runs out after it was added is named, and the rest can still be sent", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await add(phone, "Kulfi");
  await add(phone, "Masala chai");
  await phone.getByRole("button", { name: /^View order/ }).click();
  // Keep the phone from hearing about it, so that sending is what finds out.
  await phone.route("**/api/diner/menu", (route) => route.abort());
  await phone.route("**/api/diner/cart", (route) => route.abort());
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant);
  await tablet.goto("/staff/menu");
  await tablet.getByRole("switch", { name: "Kulfi: in stock" }).click();
  await expect(tablet.getByRole("switch", { name: "Kulfi: in stock" })).not.toBeChecked();

  await phone.getByRole("button", { name: /^Send order/ }).click();
  const cart = phone.getByRole("dialog");
  await expect(cart.getByRole("alert")).toContainText("Some dishes ran out");
  // Only now: the app repeats what was blocked, and would find out before the tap.
  await phone.unrouteAll();
  await expect(cart.getByRole("alert")).toContainText("Kulfi");
  await cart.getByRole("button", { name: "Remove: Kulfi" }).click();
  await cart.getByRole("button", { name: /^Send order/ }).click();
  await expect(phone.getByRole("article", { name: "Order 1" })).toContainText("Masala chai");
});

test("dishes show their photo with its credit, and the rest a drawing", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  const samosa = phone.getByRole("listitem").filter({ has: phone.getByRole("heading", { name: /Samosa/ }) });
  await expect
    .poll(() => samosa.locator("[data-dish] img").evaluate((img: HTMLImageElement) => img.naturalWidth))
    .toBeGreaterThan(0);
  const papad = phone.getByRole("listitem").filter({ has: phone.getByRole("heading", { name: "Masala papad" }) });
  await expect(papad.locator("[data-dish] svg").first()).toBeVisible();
  await samosa.getByRole("heading").getByRole("button").click();
  await expect(phone.getByRole("dialog").getByRole("link", { name: /^CC BY/ })).toBeVisible();
});

test("nobody answers: the diner is told to call staff", async ({ browser }) => {
  const restaurant = await createRestaurant({ accept_timeout_s: 4 });
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await add(phone, "Masala chai");
  await sendOrder(phone);
  await expect(phone.getByRole("article")).toContainText("Nobody answered in time", { timeout: 15_000 });
  await closeSheet(phone);
  await phone.reload();
  await expect(phone.getByRole("button", { name: /Nobody answered in time/ })).toBeVisible();
});

test("two tablets answer the same order, and a step can be undone", async ({ browser, restaurant }) => {
  const [one, two] = [await device(browser, TABLET), await device(browser, TABLET)];
  await signIn(one, restaurant, "staff");
  await signIn(two, restaurant, "staff2");
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await add(phone, "Dal makhani");
  await sendOrder(phone);
  await expect(two.getByRole("button", { name: "Accept: Table 4" })).toBeVisible();
  // The second tablet does not hear that the first one accepted.
  await two.route("**/api/staff/board", (route) => route.abort());
  await one.getByRole("button", { name: "Accept: Table 4" }).click();
  await expect(one.getByRole("button", { name: "Start cooking: Table 4" })).toBeVisible();
  await two.getByRole("button", { name: "Accept: Table 4" }).click();
  await expect(two.getByText("Someone else already changed this order")).toBeVisible();
  await expect(two.getByRole("button", { name: "Start cooking: Table 4" })).toBeVisible();

  await one.getByRole("button", { name: "Start cooking: Table 4" }).click();
  await expect(one.getByRole("button", { name: "Ready: Table 4" })).toBeVisible();
  await one.getByRole("button", { name: "Undo: Table 4" }).click();
  await expect(one.getByRole("button", { name: "Start cooking: Table 4" })).toBeVisible();
  await one.waitForTimeout(5500);
  await expect(phone.getByRole("article")).toContainText("Confirmed");
  // Leaving the page sends a step at once instead of losing it.
  await one.getByRole("button", { name: "Start cooking: Table 4" }).click();
  await one.goto("about:blank");
  await expect(phone.getByRole("article")).toContainText("Being cooked now", { timeout: 4000 });
});

test("the diner cancels before staff accept, and the owner sets the limits", async ({ browser, restaurant }) => {
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant, "owner");
  await tablet.goto("/staff/settings");
  const flag = tablet.getByLabel("Flag orders with more dishes than");
  await flag.fill("2");
  // The page has more forms, each with its own Save.
  await tablet.locator("form").filter({ has: flag }).getByRole("button", { name: "Save" }).click();
  await expect(tablet.getByText("Saved")).toBeVisible();
  await tablet.getByRole("link", { name: /Orders/ }).click();

  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");
  await add(phone, "Tandoori roti");
  for (let i = 0; i < 2; i++) await phone.getByRole("button", { name: "One more Tandoori roti" }).click();
  await sendOrder(phone);
  await expect(column(tablet, /New/)).toContainText("Unusually large");
  await phone.getByRole("button", { name: "Cancel this order" }).click();
  await phone.getByRole("group", { name: "Cancel this order?" }).getByRole("button", { name: "Cancel this order" }).click();
  await expect(phone.getByRole("article")).toContainText("You cancelled this order.");
  await expect(tablet.getByText("Cancelled by the diner")).toBeVisible();
});

test("a dish flies into the order, leaves nothing behind, and stays put if motion is reduced", async ({ browser, restaurant }) => {
  for (const reducedMotion of ["no-preference", "reduce"] as const) {
    const phone = await device(browser, PHONE);
    await phone.emulateMedia({ reducedMotion });
    await scan(phone, restaurant, "8");
    await phone.evaluate(() => {
      const seen = window as unknown as { flew: number };
      seen.flew = 0;
      new MutationObserver((all) => {
        for (const m of all) for (const n of m.addedNodes) if ((n as HTMLElement).dataset?.dish !== undefined) seen.flew++;
      }).observe(document.body, { childList: true });
    });
    await add(phone, "Dal makhani");
    await expect(phone.getByRole("button", { name: /^View order/ })).toBeVisible();
    await expect(phone.locator("body > [data-dish]")).toHaveCount(0);
    const flew = await phone.evaluate(() => (window as unknown as { flew: number }).flew);
    expect(flew).toBe(reducedMotion === "reduce" ? 0 : 1);
  }
});
