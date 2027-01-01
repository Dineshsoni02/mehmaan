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

export const test = base.extend<{ restaurant: Restaurant }>({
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
  return context.newPage();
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
