import { copyFileSync, mkdirSync, writeFileSync } from "node:fs";
import type { Page } from "@playwright/test";
import { add, closeSheet, createRestaurant, expect, scan, signIn, test } from "../e2e/helpers";

/** One evening in a minute and a half: the guest's phone and the staff tablet, side by side.
 *  The assistant is not in it, because here only a stand-in would answer. */
test("film", async ({ browser }) => {
  const r = await createRestaurant({
    history: true,
    offer: { name_en: "Lunch thali hour", name_hi: "दोपहर की छूट", percent_bp: 1000, max_discount_paise: 10000 },
  });
  const film = async (width: number, height: number) => {
    const size = { width, height };
    const context = await browser.newContext({ viewport: size, hasTouch: true, recordVideo: { dir: ".demo/parts", size } });
    return context.newPage();
  };
  const [phone, tablet] = await Promise.all([film(390, 768), film(1024, 768)]);
  const look = (page: Page, ms = 1600) => page.waitForTimeout(ms);

  await Promise.all([signIn(tablet, r, "owner"), scan(phone, r, "7")]);
  await look(phone);
  await phone.getByRole("button", { name: "About Paneer butter masala" }).click();
  await look(phone);
  await closeSheet(phone);
  await add(phone, "Dal makhani");
  await add(phone, "Kulfi");
  await look(phone);
  await phone.getByRole("button", { name: /^View order/ }).click();
  await look(phone);
  await phone.getByRole("button", { name: /^Send order/ }).click();
  await look(phone);
  await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
  await expect(phone.getByText("Confirmed. The kitchen has it", { exact: true })).toBeVisible();
  await look(phone);
  await phone.getByRole("button", { name: "Ask to cancel" }).click();
  await look(phone);
  await phone.getByRole("button", { name: "Ask staff" }).click();
  await tablet.getByRole("link", { name: "See requests" }).click();
  await look(tablet, 2500);
  await tablet.getByRole("button", { name: "Keep the order: Table 7" }).click();
  await look(phone, 2500);
  await tablet.goto("/staff/orders");
  await tablet.getByRole("button", { name: "Start cooking: Table 7" }).click();
  await expect(phone.getByText("Being cooked now").first()).toBeVisible();
  await look(phone);
  await closeSheet(phone);
  await phone.getByRole("button", { name: "Your details", exact: true }).click();
  const sheet = phone.getByRole("dialog");
  await sheet.getByLabel("What should we call you?", { exact: false }).fill("Asha Test");
  await look(phone);
  await sheet.getByRole("button", { name: "Remember me" }).click();
  await expect(sheet.getByText("Good to see you, Asha Test.")).toBeVisible();
  await look(phone, 2000);
  await closeSheet(phone);
  await phone.getByRole("button", { name: /Show in Hindi/ }).click();
  await look(phone);
  await tablet.goto("/staff/reports");
  await tablet.getByRole("button", { name: "30 days" }).click();
  await look(tablet, 2500);
  await tablet.mouse.move(600, 500);
  await tablet.mouse.wheel(0, 500);
  await look(tablet, 2500);
  await tablet.goto("/staff/customers");
  await look(tablet, 2500);
  await tablet.getByRole("button", { name: /Meera Sample/ }).click();
  await look(tablet, 2500);

  const videos = [phone.video(), tablet.video()];
  await Promise.all([phone.context().close(), tablet.context().close()]);
  mkdirSync(".demo", { recursive: true });
  for (const [i, name] of ["phone", "tablet"].entries()) copyFileSync(await videos[i]!.path(), `.demo/${name}.webm`);
  writeFileSync(
    ".demo/index.html",
    `<!doctype html><meta charset="utf-8"><title>mehmaan, made-up data</title>
<style>body{margin:0;background:#222;color:#eee;font:16px system-ui;padding:24px}div{display:flex;gap:24px}video{height:80vh;max-width:70vw;border-radius:12px}</style>
<p>mehmaan: a guest's phone and the staff tablet. The restaurant, the people and all numbers are made up.</p>
<div><video src="phone.webm" muted></video><video src="tablet.webm" muted></video></div>
<p><button onclick="document.querySelectorAll('video').forEach(v=>{v.currentTime=0;v.play()})">Play both</button></p>`,
  );
});
