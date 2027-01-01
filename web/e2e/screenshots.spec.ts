import { device, PHONE, scan, signIn, TABLET, test, TABLET_TALL } from "./helpers";

/** Pictures for a person to look at. Not a test: run with SHOTS=1, see `make shots`. */
test.skip(!process.env.SHOTS, "only for taking pictures");

const dir = process.env.SHOTS_DIR ?? "test-results/shots";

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

test("staff", async ({ browser, restaurant }) => {
  const page = await device(browser, TABLET);
  await page.goto(`/staff/login?r=${restaurant.slug}`);
  await page.screenshot({ path: `${dir}/login.png` });
  await signIn(page, restaurant, "owner");
  for (const name of ["menu", "tables", "codes"]) {
    await page.goto(`/staff/${name}`);
    await page.getByRole("heading", { level: 1 }).waitFor();
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: `${dir}/staff-${name}.png` });
  }
});
