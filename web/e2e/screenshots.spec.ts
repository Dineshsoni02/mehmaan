import { add, BOOKS, bookTable, closeSheet, createRestaurant, device, PHONE, scan, sendOrder, signIn, TABLET, test, TABLET_TALL } from "./helpers";

/** Pictures for a person to look at, see `make shots`. They check little, but they run with
 *  the other tests, or nobody notices when a screen they walk through has changed. */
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
      await tablet.goto("/staff/offers");
      await tablet.getByRole("button", { name: "Add offer" }).click();
      await tablet.waitForTimeout(600);
      await tablet.screenshot({ path: `${dir}/staff-offer-form.png` });
    }
  });
}

for (const [scheme, lang] of [["light", "en"], ["dark", "hi"]] as const) {
  test(`decisions ${scheme}`, async ({ browser }) => {
    const hi = lang === "hi";
    const r = await createRestaurant({ ...BOOKS, goodwill_limit_paise: 25000 });
    const phone = await device(browser, { width: 390, height: 844 }, { colorScheme: scheme, deviceScaleFactor: 2 });
    const shot = async (page: typeof phone, name: string) => {
      await page.waitForTimeout(900);
      await page.screenshot({ path: `${dir}/${name}-${scheme}.png`, fullPage: page !== phone });
    };
    await phone.goto(`/book/${r.slug}`);
    if (hi) await phone.getByRole("button", { name: /Show in Hindi/ }).click();
    await shot(phone, "book");
    await bookTable(phone, "Asha Test");
    await shot(phone, "booking");
    const tablet = await device(browser, TABLET);
    await signIn(tablet, r, "owner");
    await phone.goto(`/book/${r.slug}`);
    await bookTable(phone, "Ravi Example");
    await scan(phone, r, "7");
    await phone.getByRole("button", { name: hi ? /कुल्फ़ी.*जोड़ें/ : "Add Kulfi" }).first().click();
    await phone.getByRole("button", { name: hi ? /^ऑर्डर देखें/ : /^View order/ }).click();
    await phone.getByRole("button", { name: hi ? /^ऑर्डर भेजें/ : /^Send order/ }).click();
    await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
    await phone.getByRole("button", { name: hi ? "रद्द करने के लिए पूछें" : "Ask to cancel" }).click();
    await shot(phone, "ask-to-cancel");
    await phone.getByRole("button", { name: hi ? "स्टाफ़ से पूछें" : "Ask staff" }).click();
    await shot(phone, "asked-to-cancel");
    await closeSheet(phone, hi ? "बंद करें" : "Close");
    await phone.getByRole("button", { name: hi ? "पूछें" : "Ask", exact: true }).click();
    for (const text of [hi ? "मुझे टेबल बुक करनी है" : "A table for four tomorrow", "My soup was cold, a kulfi instead?"]) {
      await phone.getByRole("dialog").getByRole("textbox").fill(text);
      await phone.keyboard.press("Enter");
      await phone.waitForTimeout(1500);
    }
    await tablet.context().addCookies([
      { name: "mh_staff_theme", value: scheme, url: tablet.url() },
      { name: "mh_staff_lang", value: lang, url: tablet.url() },
    ]);
    await tablet.goto("/staff/requests");
    await tablet.getByRole("listitem").first().waitFor();
    await shot(tablet, "staff-approvals");
    await tablet.getByRole("button", { name: hi ? /^डिश भेजें/ : /^Send the dish/ }).click();
    await phone.waitForTimeout(2500);
    await shot(phone, "chat-answers");
    await tablet.goto("/staff/bookings");
    await tablet.getByRole("button", { name: hi ? /^पक्का करें/ : /^Confirm/ }).first().click();
    await shot(tablet, "staff-bookings");
    await tablet.goto("/staff/settings");
    await tablet.waitForLoadState("networkidle");
    await shot(tablet, "staff-settings-all");
  });
}

for (const [scheme, lang] of [["light", "en"], ["dark", "hi"], ["dark", "en"], ["light", "hi"]] as const) {
  test(`guests and reports ${scheme} ${lang}`, async ({ browser }) => {
    const hi = lang === "hi";
    const r = await createRestaurant({
      ...BOOKS,
      history: true,
      offer: { name_en: "Lunch thali hour", name_hi: "दोपहर की छूट", percent_bp: 1000, max_discount_paise: 10000 },
    });
    const phone = await device(browser, { width: 390, height: 844 }, { colorScheme: scheme, deviceScaleFactor: 2 });
    await scan(phone, r, "7");
    if (hi) await phone.getByRole("button", { name: /Show in Hindi/ }).click();
    await phone.getByRole("button", { name: hi ? "पूछें" : "Ask", exact: true }).click();
    await phone.getByRole("dialog").getByRole("textbox").fill(hi ? "कुछ तीखा पनीर वाला" : "Something spicy with paneer");
    await phone.keyboard.press("Enter");
    await phone.getByText(hi ? /जोड़ सकता हूँ/ : /I can add one/).waitFor();
    await closeSheet(phone, hi ? "बंद करें" : "Close");
    await phone.getByRole("button", { name: hi ? "आपकी जानकारी" : "Your details", exact: true }).click();
    await phone.getByRole("dialog").getByRole("checkbox").last().check();
    await phone.waitForTimeout(600);
    await phone.screenshot({ path: `${dir}/details-${scheme}-${lang}.png` });
    const last = phone.getByRole("button", { name: hi ? "मेरा डेटा मिटाएँ" : "Delete my data" });
    await last.click();
    await phone.getByRole("button", { name: hi ? "सब मिटाएँ" : "Delete it all" }).scrollIntoViewIfNeeded();
    await phone.screenshot({ path: `${dir}/details-end-${scheme}-${lang}.png` });

    const page = await device(browser, TABLET);
    await signIn(page, r, "owner");
    await page.goto("/staff/messages");
    await page.getByRole("button", { name: "New draft" }).click();
    await page.getByRole("dialog").getByRole("combobox").selectOption({ index: 1 });
    await page.waitForTimeout(600);
    await page.screenshot({ path: `${dir}/draft-form.png` });
    await page.getByRole("button", { name: "Write a draft" }).click();
    await page.getByLabel("Text in English").waitFor();
    await page.context().addCookies([
      { name: "mh_staff_theme", value: scheme, url: page.url() },
      { name: "mh_staff_lang", value: lang, url: page.url() },
    ]);
    for (const name of ["more", "customers", "messages", "reports", "chats"]) {
      await page.goto(`/staff/${name}`);
      await page.getByRole("heading", { level: 1 }).waitFor();
      for (const [size, where] of [[TABLET, "tablet"], [PHONE, "phone"]] as const) {
        await page.setViewportSize(size);
        await page.waitForTimeout(300);
        await page.screenshot({ path: `${dir}/${name}-${where}-${scheme}-${lang}.png`, fullPage: true });
      }
      if (name === "customers") {
        await page.getByRole("button", { name: /Asha Test/ }).click();
        await page.waitForTimeout(900);
        await page.screenshot({ path: `${dir}/customer-${scheme}-${lang}.png` });
      }
      await page.setViewportSize(TABLET);
    }
    await page.getByRole("link", { name: /पनीर|paneer/ }).click();
    await page.locator("summary").first().click();
    await page.waitForTimeout(300);
    await page.screenshot({ path: `${dir}/chat-trace-${scheme}-${lang}.png`, fullPage: true });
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
