import { add, closeSheet, createRestaurant, device, PHONE, scan, sendOrder, signIn, TABLET, test, TABLET_TALL } from "./helpers";

/** Pictures for a person to look at. Not a test: run with SHOTS=1, see `make shots`. */
test.skip(!process.env.SHOTS, "only for taking pictures");

const dir = process.env.SHOTS_DIR ?? ".shots";

for (const scheme of ["light", "dark"] as const) {
  test(`menu ${scheme}`, async ({ browser, restaurant }) => {
    const phone = await device(browser, { width: 390, height: 844 }, { colorScheme: scheme, deviceScaleFactor: 2 });
    await scan(phone, restaurant);
    await phone.screenshot({ path: `${dir}/menu-${scheme}.png` });
    await phone.getByRole("button", { name: "About Paneer butter masala" }).click();
    await phone.waitForTimeout(500);
    await phone.screenshot({ path: `${dir}/dish-${scheme}.png` });
  });
}

test("menu hindi and tablet", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE, { deviceScaleFactor: 2 });
  await scan(phone, restaurant);
  await phone.getByRole("button", { name: /Show in Hindi/ }).click();
  await phone.screenshot({ path: `${dir}/menu-hi.png`, fullPage: true });
  const tablet = await device(browser, TABLET_TALL);
  await scan(tablet, restaurant);
  await tablet.screenshot({ path: `${dir}/menu-tablet.png` });
});

for (const scheme of ["light", "dark"] as const) {
  test(`ordering ${scheme}`, async ({ browser, restaurant }) => {
    const phone = await device(browser, { width: 390, height: 844 }, { colorScheme: scheme, deviceScaleFactor: 2 });
    const tablet = await device(browser, TABLET);
    await signIn(tablet, restaurant, "owner");
    await tablet.context().addCookies([{ name: "mh_staff_theme", value: scheme, url: tablet.url() }]);
    await tablet.goto("/staff/orders");
    await scan(phone, restaurant, "7");
    await add(phone, "Paneer tikka", ["Medium"]);
    await add(phone, "Kulfi");
    await phone.getByRole("button", { name: "One more Kulfi" }).click();
    await phone.getByRole("button", { name: "About Paneer tikka" }).click();
    await phone.getByRole("dialog").getByText("Hot", { exact: true }).click();
    await phone.waitForTimeout(600);
    await phone.screenshot({ path: `${dir}/options-${scheme}.png` });
    await closeSheet(phone);
    await phone.getByRole("button", { name: "About Kulfi" }).scrollIntoViewIfNeeded();
    await phone.waitForTimeout(600);
    await phone.screenshot({ path: `${dir}/dock-${scheme}.png` });
    await phone.getByRole("button", { name: /^View order/ }).click();
    await phone.waitForTimeout(600);
    await phone.screenshot({ path: `${dir}/cart-${scheme}.png` });
    await phone.keyboard.press("Escape");
    await sendOrder(phone);
    await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
    await tablet.getByRole("button", { name: "Start cooking: Table 7" }).click();
    for (const table of ["4", "5"]) {
      const other = await device(browser, PHONE);
      await scan(other, restaurant, table);
      await add(other, "Dal makhani");
      await add(other, table === "4" ? "Mutton rogan josh" : "Masala chai");
      await sendOrder(other);
    }
    await tablet.waitForTimeout(1200);
    await tablet.screenshot({ path: `${dir}/board-${scheme}.png` });
    await phone.getByText("Being cooked now").first().waitFor();
    await phone.waitForTimeout(600);
    await phone.screenshot({ path: `${dir}/tracker-${scheme}.png` });
    await tablet.setViewportSize(TABLET_TALL);
    await tablet.waitForTimeout(600);
    await tablet.screenshot({ path: `${dir}/board-tall-${scheme}.png` });
    await tablet.setViewportSize(PHONE);
    await tablet.waitForTimeout(600);
    await tablet.screenshot({ path: `${dir}/board-phone-${scheme}.png`, fullPage: true });
    await tablet.setViewportSize(TABLET);
    await tablet.context().setOffline(true);
    await tablet.getByText("No connection to the restaurant system").waitFor();
    await tablet.screenshot({ path: `${dir}/board-offline-${scheme}.png` });
  });
}

for (const [scheme, lang] of [["light", "en"], ["dark", "hi"]] as const) {
  test(`chat ${scheme}`, async ({ browser }) => {
    const r = await createRestaurant({
      offer: { name_en: "Lunch thali hour", name_hi: "दोपहर की छूट", percent_bp: 1000, max_discount_paise: 10000, min_subtotal_paise: 30000 },
    });
    const hi = lang === "hi";
    const phone = await device(browser, { width: 390, height: 844 }, { colorScheme: scheme, deviceScaleFactor: 2 });
    await scan(phone, r, "7");
    if (hi) await phone.getByRole("button", { name: /Show in Hindi/ }).click();
    const shot = async (name: string) => {
      await phone.waitForTimeout(900);
      await phone.screenshot({ path: `${dir}/${name}-${scheme}.png` });
    };
    await shot("menu-ask");
    await phone.getByRole("button", { name: hi ? "पूछें" : "Ask", exact: true }).click();
    await shot("chat-empty");
    const ask = async (text: string) => {
      await phone.getByRole("dialog").getByRole("textbox").fill(text);
      await phone.keyboard.press("Enter");
    };
    await ask(hi ? "कुछ तीखा पनीर वाला" : "Something spicy with paneer");
    await phone.getByText(hi ? /जोड़ सकता हूँ/ : /I can add one/).waitFor();
    await shot("chat-dishes");
    await ask(hi ? "दो बटर नान और एक दाल मखनी" : "Two butter naan and one dal makhani");
    await phone.getByRole("button", { name: hi ? /^देखकर भेजें/ : /^Check and send/ }).waitFor();
    await shot("chat-cart");
    await phone.getByRole("button", { name: hi ? /^देखकर भेजें/ : /^Check and send/ }).click();
    await phone.getByRole("button", { name: hi ? /^ऑफ़र लगाएँ/ : /^Use the offer/ }).click();
    await shot("cart-offer");
    await phone.keyboard.press("Escape");
    await phone.waitForTimeout(600);
    if (!hi) {
      const tablet = await device(browser, TABLET);
      await signIn(tablet, r, "owner");
      await phone.getByRole("button", { name: "Ask", exact: true }).click();
      await phone.getByRole("dialog").getByRole("textbox").fill("My dal is cold, I want a refund");
      await phone.keyboard.press("Enter");
      await tablet.getByRole("link", { name: "See requests" }).waitFor();
      await tablet.waitForTimeout(500);
      await tablet.screenshot({ path: `${dir}/board-request.png` });
      for (const name of ["requests", "offers", "settings"]) {
        await tablet.goto(`/staff/${name}`);
        await tablet.getByRole("heading", { level: 1 }).waitFor();
        await tablet.waitForLoadState("networkidle");
        await tablet.screenshot({ path: `${dir}/staff-${name}.png`, fullPage: true });
      }
      await tablet.getByRole("switch").waitFor();
      await tablet.goto("/staff/offers");
      await tablet.getByRole("button", { name: "Add offer" }).click();
      await tablet.waitForTimeout(600);
      await tablet.screenshot({ path: `${dir}/staff-offer-form.png` });
    }
  });
}

test("staff", async ({ browser, restaurant }) => {
  const page = await device(browser, TABLET);
  await page.goto(`/staff/login?r=${restaurant.slug}`);
  await page.screenshot({ path: `${dir}/login.png` });
  await signIn(page, restaurant, "owner");
  for (const name of ["menu", "tables", "codes", "settings"]) {
    await page.goto(`/staff/${name}`);
    await page.getByRole("heading", { level: 1 }).waitFor();
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${dir}/staff-${name}.png` });
  }
});
