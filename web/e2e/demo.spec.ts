import { add, device, expect, PHONE, sendOrder, TABLET, test } from "./helpers";

test("the demo start page: guest and staff, with one tap each", async ({ browser }) => {
  const tablet = await device(browser, TABLET);
  await tablet.goto("/");
  await expect(tablet.getByRole("heading", { name: "Try the whole restaurant" })).toBeVisible();
  await tablet.goto("/staff/login");
  await tablet.getByRole("button", { name: "Staff", exact: true }).click();
  await expect(tablet.getByLabel("Username")).toHaveValue("staff");
  await tablet.getByRole("button", { name: "Owner", exact: true }).click();
  await expect(tablet.getByLabel("Username")).toHaveValue("owner");
  await expect(tablet.getByLabel("Restaurant code")).toHaveValue("imli-lantern");
  await tablet.getByRole("button", { name: "Sign in" }).click();
  await expect(tablet.getByText("No new orders. You will hear a bell.")).toBeVisible();

  // A phone on the Wi-Fi opens plain http, where browsers take these two away.
  const phone = await device(browser, PHONE);
  await phone.context().addInitScript(() => {
    Object.defineProperty(crypto, "randomUUID", { value: undefined });
    Object.defineProperty(navigator, "clipboard", { value: undefined });
  });
  await phone.goto("/");
  await phone.getByLabel("Your table").selectOption("7");
  const opened = phone.context().waitForEvent("page");
  await phone.getByRole("link", { name: "Open the menu" }).click();
  const menu = await opened;
  await menu.waitForURL("**/menu");
  expect(await menu.evaluate(() => typeof crypto.randomUUID)).toBe("undefined");
  await add(menu, "Dal makhani");
  await sendOrder(menu);
  await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
  await expect(menu.getByText("Confirmed. The kitchen has it", { exact: true })).toBeVisible();

  // Copying a link still works without the browser's clipboard.
  await tablet.context().addInitScript(() => Object.defineProperty(navigator, "clipboard", { value: undefined }));
  await tablet.goto("/staff/tables");
  await tablet.getByRole("button", { name: /code/i }).first().click();
  await tablet.getByRole("button", { name: "Copy link" }).click();
  await expect(tablet.getByText("Copied")).toBeVisible();
});
