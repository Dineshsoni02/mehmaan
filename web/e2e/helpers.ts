import { execFile } from "node:child_process";
import path from "node:path";
import { promisify } from "node:util";
import { expect, test as base, type Browser, type BrowserContextOptions, type Page } from "@playwright/test";

const run = promisify(execFile);

export type Restaurant = {
  slug: string;
  password: string;
  links: Record<string, string>;
  items: Record<string, string>;
};

/** Every test gets its own restaurant, so tests cannot disturb each other. */
export async function createRestaurant(settings: Record<string, unknown> = {}): Promise<Restaurant> {
  const { stdout } = await run(
    "uv",
    ["run", "--quiet", "python", "tests/e2e_db.py", "restaurant", JSON.stringify({ name_en: "Imli Lantern", ...settings })],
    { cwd: path.resolve(__dirname, "../../backend") },
  );
  return JSON.parse(stdout) as Restaurant;
}

export const test = base.extend<{ restaurant: Restaurant; devicesOff: void }>({
  // Otherwise every phone and tablet stays open, and live, until the last test.
  devicesOff: [
    async ({ browser }, provide) => {
      await provide();
      await Promise.all(browser.contexts().map((context) => context.close()));
    },
    { auto: true },
  ],
  restaurant: async ({}, provide) => {
    await provide(await createRestaurant());
  },
});

export { expect };

export const PHONE = { width: 360, height: 740 };
export const TABLET = { width: 1024, height: 768 };
export const TABLET_TALL = { width: 768, height: 1024 };

/** A separate device: its own cookies, its own size. */
export async function device(
  browser: Browser,
  viewport: { width: number; height: number },
  options: BrowserContextOptions = {},
): Promise<Page> {
  const context = await browser.newContext({ viewport, hasTouch: true, ...options });
  const page = await context.newPage();
  // Includes React finding that the server and the browser drew different pages.
  page.on("pageerror", (error) => {
    throw error;
  });
  return page;
}

export async function scan(page: Page, r: Restaurant, table = "4") {
  await page.goto(r.links[table]);
  await page.waitForURL("**/menu");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
}

export async function signIn(page: Page, r: Restaurant, username: "owner" | "staff" | "staff2" = "staff") {
  await page.goto(`/staff/login?r=${r.slug}`);
  await page.getByLabel("Username").fill(username);
  await page.getByLabel("Password").fill(r.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
}

/** Puts a dish in the order from the menu, choosing the named options if it has any. */
export async function add(page: Page, dish: string, options: string[] = []) {
  await page.getByRole("button", { name: `Add ${dish}` }).click();
  if (options.length === 0) return;
  const sheet = page.getByRole("dialog");
  for (const option of options) await sheet.getByText(option, { exact: true }).click();
  await sheet.getByRole("button", { name: /^Add for/ }).click();
  await expect(sheet).toBeHidden();
}

export async function sendOrder(page: Page) {
  await page.getByRole("button", { name: /^View order/ }).click();
  await page.getByRole("button", { name: /^Send order/ }).click();
  await expect(page.getByRole("dialog", { name: "Your table's orders" })).toBeVisible();
  await expect(page.getByRole("dialog")).toHaveCount(1); // the cart sheet has slid away
}

export const closeSheet = (page: Page, name = "Close") => page.getByRole("dialog").getByRole("button", { name }).click();

/** How often the bell has really rung on this page. */
export const rings = (page: Page) =>
  page.evaluate(() => Number(document.documentElement.dataset.bellRings ?? 0));

export const column = (page: Page, name: string | RegExp) => page.getByRole("region", { name });

/** For `createRestaurant`: takes bookings from 12:00 to 23:00. */
export const BOOKS = { bookings_enabled: true, booking_opens_min: 720, booking_closes_min: 1380 };

export async function chooseTomorrow(page: Page) {
  const day = page.locator("input[type=date]");
  await day.fill(
    await day.evaluate((e: HTMLInputElement) => new Date(Date.parse(`${e.min}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10)),
  );
}

/** On the public booking page: tomorrow at eight. Ends on the guest's own page. */
export async function bookTable(page: Page, name: string) {
  await chooseTomorrow(page);
  await page.getByText(/^8:00\s?pm$/i).click();
  await page.locator("input[name=name]").fill(name);
  await page.locator("input[name=phone]").fill("99999 00001");
  await page.locator("button[type=submit]").click();
  await page.waitForURL("**/booking/**");
}
