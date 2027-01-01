import { device, expect, PHONE, scan, signIn, TABLET, test } from "./helpers";

test("owner adds a dish and marks another out of stock; the diner sees both", async ({ browser, restaurant }) => {
  const staff = await device(browser, TABLET);
  await signIn(staff, restaurant, "owner");
  await staff.goto("/staff/menu");
  await staff.getByRole("button", { name: "Add dish" }).click();
  await staff.getByLabel("Name in English").fill("Corn soup");
  await staff.getByLabel("Name in Hindi").fill("भुट्टे का सूप");
  await staff.getByLabel("Price in rupees").fill("120.50");
  await staff.getByRole("button", { name: "Save" }).click();
  await expect(staff.getByText("Corn soup")).toBeVisible();
  await expect(staff.getByText("₹120.50")).toBeVisible();

  const kulfi = staff.getByRole("switch", { name: "Kulfi: in stock" });
  await kulfi.click();
  await expect(kulfi).not.toBeChecked();

  const phone = await device(browser, PHONE);
  await scan(phone, restaurant);
  await expect(phone.getByText("₹120.50")).toBeVisible();
  const card = phone.getByRole("listitem").filter({ hasText: "Pistachio" });
  await expect(card.getByText("Sold out")).toBeVisible();

  // The new dish has no allergen data, and the screen says so instead of guessing.
  await phone.getByRole("button", { name: "About Corn soup" }).click();
  await expect(phone.getByRole("dialog").getByText("We don't have allergen information")).toBeVisible();
});

test("a replaced table code stops working for links and for phones already inside", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "4");

  const staff = await device(browser, TABLET);
  await signIn(staff, restaurant);
  await staff.goto("/staff/tables");
  await staff.getByRole("button", { name: "QR code: 4", exact: true }).click();
  const before = await staff.getByRole("link", { name: "Open as a diner" }).getAttribute("href");
  await staff.getByRole("button", { name: "Make a new code" }).click();
  await staff.getByRole("button", { name: "Replace the code" }).click();
  const link = staff.getByRole("link", { name: "Open as a diner" });
  await expect(link).not.toHaveAttribute("href", before ?? "");

  await phone.reload();
  await expect(phone.getByText("This visit has ended")).toBeVisible();
  await phone.goto(restaurant.links["4"]);
  await expect(phone.getByText("This table code no longer works")).toBeVisible();
  await phone.goto(new URL((await link.getAttribute("href")) ?? "").pathname);
  await phone.waitForURL("**/menu");
});
