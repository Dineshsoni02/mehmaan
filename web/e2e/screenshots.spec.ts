import { add, closeSheet, device, PHONE, scan, sendOrder, signIn, TABLET, test, TABLET_TALL } from "./helpers";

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
