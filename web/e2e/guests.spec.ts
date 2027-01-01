import { add, BOOKS, bookTable, closeSheet, createRestaurant, device, expect, PHONE, scan, sendOrder, signIn, TABLET, test } from "./helpers";

const details = { name: "Your details", exact: true } as const;

test("M-CRM-01 X-PRV-01 a guest says yes, is known next time, and is then forgotten", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, restaurant, "owner");
  await scan(phone, restaurant, "7");
  await add(phone, "Dal makhani");
  await sendOrder(phone);
  await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
  await expect(phone.getByText("Confirmed. The kitchen has it", { exact: true })).toBeVisible();
  await closeSheet(phone);

  await phone.getByRole("button", details).click();
  const sheet = phone.getByRole("dialog");
  // Nothing is ticked beforehand, and a number is only asked for after a yes to offers.
  for (const box of await sheet.getByRole("checkbox").all()) await expect(box).not.toBeChecked();
  await expect(sheet.getByLabel("Phone number for offers")).toHaveCount(0);
  await sheet.getByLabel("What should we call you?", { exact: false }).fill("Asha Test");
  await sheet.getByLabel("Start the menu with vegetarian dishes").check();
  await sheet.getByLabel("The restaurant may send me offers").check();
  await sheet.getByRole("button", { name: "Remember me" }).click();
  await expect(sheet.getByText("Check the phone number.", { exact: false })).toBeVisible();
  await sheet.getByLabel("Phone number for offers").fill("99999 00001");
  await sheet.getByRole("button", { name: "Remember me" }).click();
  await expect(sheet.getByText("Good to see you, Asha Test.")).toBeVisible();
  await expect(sheet.getByText("•••• 0001", { exact: false })).toBeVisible();

  // The next visit, at another table.
  await scan(phone, restaurant, "4");
  await expect(phone.getByRole("button", { name: "About Mutton rogan josh" })).toHaveCount(0);
  await phone.getByRole("button", details).click();
  await sheet.getByRole("button", { name: "Add Dal makhani" }).click();
  await expect(sheet.getByRole("button", { name: "One more Dal makhani" })).toBeVisible();

  await tablet.goto("/staff/customers");
  await tablet.getByRole("button", { name: /Asha Test/ }).click();
  await expect(tablet.getByRole("dialog")).toContainText("•••• 0001");
  await expect(tablet.getByRole("dialog")).toContainText("To be remembered: Yes");

  await sheet.getByRole("button", { name: "Delete my data" }).click();
  await sheet.getByRole("button", { name: "Delete it all" }).click();
  await expect(phone.getByRole("dialog")).toHaveCount(0);
  await expect(phone.getByRole("button", { name: "About Mutton rogan josh" })).toBeVisible();
  await phone.getByRole("button", details).click();
  await expect(sheet.getByRole("button", { name: "Remember me" })).toBeVisible();
  await tablet.reload();
  await expect(tablet.getByText("No guest has asked to be remembered yet.", { exact: false })).toBeVisible();
});

test("M-CRM-02 M-CRM-03 the owner writes a draft, copies it and takes the list", async ({ browser }) => {
  const r = await createRestaurant({ history: true, offer: { name_en: "Monsoon thali", name_hi: "बरसाती थाली", percent_bp: 1000, max_discount_paise: 10000 } });
  const page = await device(browser, TABLET, { permissions: ["clipboard-read", "clipboard-write"] });
  await signIn(page, r, "owner");
  await page.getByRole("link", { name: "More", exact: true }).click();
  await page.getByRole("link", { name: "Guests", exact: true }).click();
  await page.getByRole("button", { name: "Lapsed 2" }).click();
  await expect(page.getByRole("button", { name: /Farah Madeup/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Asha Test/ })).toHaveCount(0);

  await page.goto("/staff/messages");
  await expect(page.getByText("Nothing is sent from here.", { exact: false })).toBeVisible();
  await page.getByRole("button", { name: "New draft" }).click();
  await page.getByRole("radio", { name: /Lapsed/ }).check();
  await page.getByLabel("With an offer").selectOption({ label: "Monsoon thali" });
  await page.getByRole("button", { name: "Write a draft" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0); // until then nothing behind it takes text
  const english = page.getByLabel("Text in English");
  await expect(english).toHaveValue(/Monsoon thali/);
  await english.fill(`${await english.inputValue()}\nSee you soon!`);
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: "Save" })).toHaveCount(0);
  await page.getByRole("button", { name: "Copy English" }).click();
  await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toContain("See you soon!");
  await expect(page.getByText("2 guests said yes to messages")).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download the list" }).click();
  expect((await download).suggestedFilename()).toMatch(/\.csv$/);
  await page.reload();
  await expect(english).toHaveValue(/See you soon!/);
  await page.getByRole("button", { name: "Delete draft" }).click();
  await expect(page.getByText("No drafts yet.")).toBeVisible();
});

test("the owner reads the report with pointer and keys, and as a table", async ({ browser }) => {
  const r = await createRestaurant({ history: true });
  const page = await device(browser, TABLET);
  await signIn(page, r, "owner");
  await page.goto("/staff/reports");
  await page.getByRole("button", { name: "30 days" }).click();
  const chart = page.getByRole("figure").filter({ hasText: "Busy hours" });
  const plot = chart.getByRole("group", { name: "Busy hours" });
  await plot.focus();
  const before = await chart.locator("[aria-live]").textContent();
  await page.keyboard.press("ArrowLeft");
  await expect(chart.locator("[aria-live]")).not.toHaveText(before ?? "");
  await chart.getByText("Show as a table").click();
  await expect(chart.getByRole("row")).toHaveCount(25);
});

test("the owner opens one chat and sees what led to the answer; staff cannot", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE);
  await scan(phone, restaurant, "7");
  await phone.getByRole("button", { name: "Ask", exact: true }).click();
  await phone.getByRole("dialog").getByRole("textbox").fill("Something spicy with paneer, and html");
  await phone.keyboard.press("Enter");
  await expect(phone.getByText("Bold", { exact: false }).last()).toBeVisible();

  const owner = await device(browser, TABLET);
  await signIn(owner, restaurant, "owner");
  await owner.goto("/staff/chats");
  await owner.getByRole("link", { name: /Something spicy/ }).click();
  await expect(owner.getByRole("heading", { name: "Table 7" })).toBeVisible();
  await owner.getByText(/^\d+ steps?/).click();
  await expect(owner.getByText("claude-", { exact: false }).first()).toBeVisible();
  expect(await owner.evaluate(() => "hacked" in window)).toBe(false);

  const staff = await device(browser, TABLET);
  await signIn(staff, restaurant);
  await staff.goto("/staff/more");
  await expect(staff.getByRole("link", { name: "Offers" })).toBeVisible();
  await expect(staff.getByRole("link", { name: "Guests" })).toHaveCount(0);
  await staff.goto("/staff/chats");
  await expect(staff.getByText("Something spicy")).toHaveCount(0);
  await expect(staff.getByText("Only the owner can do this.")).toBeVisible();
});

test("X-PRV-01 a guest deletes a booking with name and number", async ({ browser }) => {
  const r = await createRestaurant(BOOKS);
  const guest = await device(browser, PHONE);
  const tablet = await device(browser, TABLET);
  await signIn(tablet, r);
  await guest.goto(`/book/${r.slug}`);
  await bookTable(guest, "Asha Test");
  await tablet.goto("/staff/bookings");
  await expect(tablet.getByText("Asha Test")).toBeVisible();
  await guest.getByRole("button", { name: "Delete my name and number" }).click();
  await guest.getByRole("button", { name: "Delete it all" }).click();
  await expect(guest.getByText("Your booking, name and number are deleted.")).toBeVisible();
  await expect(tablet.getByText("Asha Test")).toHaveCount(0);
});
