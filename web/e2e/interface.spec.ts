import AxeBuilder from "@axe-core/playwright";
import type { Browser, Locator, Page } from "@playwright/test";
import { add, BOOKS, bookTable, closeSheet, createRestaurant, device, expect, PHONE, scan, sendOrder, signIn, TABLET, TABLET_TALL, test, type Restaurant } from "./helpers";

/** Nothing wider than the screen, no cut-off text, no two controls on top of each other. */
async function checkLayout(page: Page, where: string) {
  await page.waitForTimeout(450); // let entrances finish
  const problems = await page.evaluate(() => {
    const found: string[] = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) found.push(`page is ${root.scrollWidth} wide in ${root.clientWidth}`);
    const label = (e: Element) => `<${e.tagName.toLowerCase()}> ${(e.getAttribute("aria-label") ?? e.textContent ?? "").trim().slice(0, 40)}`;
    const modal = document.querySelector("dialog[open]");
    const scope = modal ?? document.body;
    for (const e of scope.querySelectorAll<HTMLElement>("*")) {
      const style = getComputedStyle(e);
      if (e.classList.contains("sr-only") || e.closest(".sr-only") || !e.offsetParent) continue;
      const clips = style.overflowX === "hidden" || style.overflowX === "clip";
      if (clips && e.scrollWidth > e.clientWidth + 1 && e.textContent?.trim()) found.push(`cut off: ${label(e)}`);
    }
    // Things in a layer of their own (docks, sticky bars) lie over the page on purpose.
    const layer = (e: Element) => {
      for (let p: Element | null = e; p && p !== scope; p = p.parentElement) {
        if (["fixed", "sticky"].includes(getComputedStyle(p).position)) return p;
      }
      return scope;
    };
    /** The part that can be seen: what a list has scrolled out of view lies under nothing. */
    const visible = (e: Element) => {
      let { left, right, top, bottom } = e.getBoundingClientRect();
      for (let p = e.parentElement; p && p !== scope; p = p.parentElement) {
        if (getComputedStyle(p).overflowY !== "auto") continue;
        const frame = p.getBoundingClientRect();
        [left, right] = [Math.max(left, frame.left), Math.min(right, frame.right)];
        [top, bottom] = [Math.max(top, frame.top), Math.min(bottom, frame.bottom)];
      }
      return { left, right, top, bottom };
    };
    const controls = [...scope.querySelectorAll<HTMLElement>("button, a[href], input, select")]
      .filter((e) => e.checkVisibility({ opacityProperty: true }))
      .map((e) => ({ e, box: visible(e), layer: layer(e) }))
      .filter((c) => c.box.right > c.box.left && c.box.bottom > c.box.top);
    controls.forEach((a, i) => {
      for (const b of controls.slice(i + 1)) {
        if (a.layer !== b.layer || a.e.contains(b.e) || b.e.contains(a.e)) continue;
        // The clear button sits inside the search field by design.
        if (a.e.closest("label") && a.e.closest("label") === b.e.closest("label")) continue;
        const x = Math.min(a.box.right, b.box.right) - Math.max(a.box.left, b.box.left);
        const y = Math.min(a.box.bottom, b.box.bottom) - Math.max(a.box.top, b.box.top);
        if (x > 1 && y > 1) found.push(`overlap: ${label(a.e)} and ${label(b.e)}`);
      }
    });
    return found;
  });
  expect(problems, where).toEqual([]);
}

async function checkAccessible(page: Page, where: string) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  const serious = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => `${v.id}: ${v.nodes.map((n) => n.html.slice(0, 160)).join(" | ")}`), where).toEqual([]);
}

const check = async (page: Page, where: string) => {
  await checkLayout(page, where);
  await checkAccessible(page, where);
};

const offer = { name_en: "Ten percent off everything", name_hi: "पूरे मेन्यू पर दस प्रतिशत", percent_bp: 1000, max_discount_paise: 10000 };

for (const scheme of ["light", "dark"] as const) {
  for (const lang of ["en", "hi"] as const) {
    test(`X-UI-01 X-UI-04 M-E2E-03 diner screens, ${scheme}, ${lang}`, async ({ browser, restaurant }) => {
      const phone = await device(browser, PHONE, { colorScheme: scheme, reducedMotion: "reduce" });
      await scan(phone, restaurant, "4");
      await add(phone, "Paneer tikka", ["Medium"]);
      await add(phone, "Kulfi");
      await expect(phone.getByRole("button", { name: /^View order/ })).toContainText("2 items");
      const hindi = async () => {
        if (lang === "hi" && (await phone.locator("html").getAttribute("lang")) !== "hi") {
          await phone.getByRole("button", { name: /Show in Hindi/ }).click();
        }
      };
      await hindi();
      const dock = phone.getByRole("button", { name: lang === "hi" ? /^ऑर्डर देखें/ : /^View order/ });
      await check(phone, "menu, phone");
      await phone.setViewportSize(TABLET_TALL);
      await check(phone, "menu, tablet");
      await phone.setViewportSize(PHONE);
      await phone.getByRole("button", { name: lang === "hi" ? /^पनीर टिक्का.*/ : "About Paneer tikka" }).first().click();
      await check(phone, "dish");
      await phone.keyboard.press("Escape");
      await dock.click();
      await check(phone, "cart");
      await phone.getByRole("button", { name: lang === "hi" ? /^ऑर्डर भेजें/ : /^Send order/ }).click();
      await expect(phone.getByRole("article")).toBeVisible();
      await check(phone, "orders, phone");
      await phone.setViewportSize(TABLET_TALL);
      await check(phone, "orders, tablet");
    });

    test(`X-UI-01 X-UI-04 chat and offers, ${scheme}, ${lang}`, async ({ browser }) => {
      const r = await createRestaurant({
        offer: { name_en: "Ten percent off everything", name_hi: "पूरे मेन्यू पर दस प्रतिशत", percent_bp: 1000, max_discount_paise: 10000 },
      });
      const phone = await device(browser, PHONE, { colorScheme: scheme, reducedMotion: "reduce" });
      await scan(phone, r, "4");
      if (lang === "hi") await phone.getByRole("button", { name: /Show in Hindi/ }).click();
      await phone.getByRole("button", { name: lang === "hi" ? "पूछें" : "Ask", exact: true }).click();
      await check(phone, "chat, empty");
      const ask = async (text: string) => {
        await phone.getByRole("dialog").getByRole("textbox").fill(text);
        await phone.keyboard.press("Enter");
      };
      await ask(lang === "hi" ? "कुछ तीखा पनीर वाला" : "Something spicy with paneer");
      await expect(phone.getByText(lang === "hi" ? /जोड़ सकता हूँ/ : /I can add one/)).toBeVisible();
      await ask(lang === "hi" ? "दो बटर नान और एक दाल मखनी" : "Two butter naan and one dal makhani");
      const send = phone.getByRole("button", { name: lang === "hi" ? /^देखकर भेजें/ : /^Check and send/ });
      await expect(send).toBeVisible();
      await expect(phone.getByText(lang === "hi" ? /^हो गया/ : /^Done\./)).toBeVisible();
      await check(phone, "chat, phone");
      await phone.setViewportSize(TABLET_TALL);
      await check(phone, "chat, tablet");
      await phone.setViewportSize(PHONE);
      await send.click();
      await phone.getByRole("button", { name: lang === "hi" ? /^ऑफ़र लगाएँ/ : /^Use the offer/ }).click();
      await expect(phone.getByText(/^−₹/)).toBeVisible();
      await check(phone, "cart with an offer");
    });

    test(`X-UI-01 X-UI-04 booking and asking staff, ${scheme}, ${lang}`, async ({ browser }) => {
      const hi = lang === "hi";
      const r = await createRestaurant({ ...BOOKS, goodwill_limit_paise: 25000 });
      const phone = await device(browser, PHONE, { colorScheme: scheme, reducedMotion: "reduce" });
      await phone.goto(`/book/${r.slug}`);
      if (hi) await phone.getByRole("button", { name: /Show in Hindi/ }).click();
      await expect(phone.getByRole("radio").first()).toBeAttached();
      await check(phone, "booking form, phone");
      await phone.setViewportSize(TABLET_TALL);
      await check(phone, "booking form, tablet");
      await phone.setViewportSize(PHONE);
      await bookTable(phone, "Asha Test");
      await expect(phone.getByRole("heading", { name: hi ? "आपकी बुकिंग" : "Your booking" })).toBeVisible();
      await check(phone, "booking, phone");

      const tablet = await device(browser, TABLET, { reducedMotion: "reduce" });
      await signIn(tablet, r);
      await scan(phone, r, "7");
      await phone.getByRole("button", { name: hi ? /^कुल्फ़ी जोड़ें|कुल्फ़ी.*जोड़ें/ : "Add Kulfi" }).first().click();
      await phone.getByRole("button", { name: hi ? /^ऑर्डर देखें/ : /^View order/ }).click();
      await phone.getByRole("button", { name: hi ? /^ऑर्डर भेजें/ : /^Send order/ }).click();
      await tablet.getByRole("button", { name: "Accept: Table 7" }).click();
      await phone.getByRole("button", { name: hi ? "रद्द करने के लिए पूछें" : "Ask to cancel" }).click();
      await check(phone, "sure to ask");
      await phone.getByRole("button", { name: hi ? "स्टाफ़ से पूछें" : "Ask staff" }).click();
      await expect(phone.getByText(hi ? /^आपने रद्द करने को कहा है/ : /^You asked to cancel/)).toBeVisible();
      await check(phone, "asked");
      await closeSheet(phone, hi ? "बंद करें" : "Close");
      await phone.getByRole("button", { name: hi ? "पूछें" : "Ask", exact: true }).click();
      const ask = async (text: string) => {
        await phone.getByRole("dialog").getByRole("textbox").fill(text);
        await phone.keyboard.press("Enter");
      };
      await ask(hi ? "मुझे टेबल बुक करनी है" : "A table for four tomorrow");
      await expect(phone.getByRole("link", { name: hi ? "बुकिंग फ़ॉर्म खोलें" : "Open the booking form" })).toBeVisible();
      await ask("My soup was cold, a kulfi instead?");
      await tablet.goto("/staff/requests");
      await tablet.getByRole("button", { name: "Send the dish: Table 7" }).click();
      await expect(phone.getByText(hi ? /यह हमारी ओर से है/ : /this is on the house/)).toBeVisible();
      await check(phone, "chat with cards");

      await tablet.context().addCookies([
        { name: "mh_staff_theme", value: scheme, url: tablet.url() },
        { name: "mh_staff_lang", value: lang, url: tablet.url() },
      ]);
      for (const path of ["requests", "bookings"]) {
        await tablet.goto(`/staff/${path}`);
        await expect(tablet.getByRole("listitem").first()).toBeVisible();
        for (const size of [TABLET, TABLET_TALL, PHONE]) {
          await tablet.setViewportSize(size);
          await checkLayout(tablet, `${path} ${size.width}`);
        }
        await checkAccessible(tablet, path);
        await tablet.setViewportSize(TABLET);
      }
    });
  }

  for (const lang of ["en", "hi"]) {
    const look = async (page: Page, paths: string[]) => {
      await page.context().addCookies([{ name: "mh_staff_lang", value: lang, url: page.url() }]);
      for (const path of paths) {
        await page.goto(`/staff/${path}`);
        await expect(page.getByRole("heading", { level: 1 })).toBeAttached();
        for (const size of [TABLET, TABLET_TALL, PHONE]) {
          await page.setViewportSize(size);
          await checkLayout(page, `${path} ${size.width}`);
        }
        await checkAccessible(page, path);
        await page.setViewportSize(TABLET);
      }
    };
    const owner = async (browser: Browser, r: Restaurant) => {
      const page = await device(browser, TABLET, { reducedMotion: "reduce" });
      await page.goto(`/staff/login?r=${r.slug}`);
      await page.context().addCookies([{ name: "mh_staff_theme", value: scheme, url: page.url() }]);
      await page.reload();
      await check(page, "login");
      await signIn(page, r, "owner");
      return page;
    };

    test(`X-UI-01 X-UI-04 board, requests and tables, ${scheme}, ${lang}`, async ({ browser }) => {
      const restaurant = await createRestaurant({ offer });
      const phone = await device(browser, PHONE);
      for (const [table, dishes] of [["4", ["Dal makhani", "Kulfi"]], ["7", ["Masala chai"]], ["5", ["Butter naan"]]] as const) {
        await phone.context().clearCookies();
        await scan(phone, restaurant, table);
        for (const dish of dishes) await add(phone, dish, dish === "Butter naan" ? ["Extra butter"] : []);
        await sendOrder(phone);
      }
      await closeSheet(phone);
      await phone.getByRole("button", { name: "Ask", exact: true }).click();
      await phone.getByRole("dialog").getByRole("textbox").fill("My naan is cold, I want a refund");
      await phone.keyboard.press("Enter");
      await expect(phone.getByText(/told|staff/i).last()).toBeVisible();
      const page = await owner(browser, restaurant);
      await page.getByRole("button", { name: "Accept: Table 7" }).click();
      await expect(page.getByRole("button", { name: "Start cooking: Table 7" })).toBeVisible();
      await look(page, ["orders", "requests", "tables"]);
    });

    test(`X-UI-01 X-UI-04 the owner's pages, ${scheme}, ${lang}`, async ({ browser }) => {
      await look(await owner(browser, await createRestaurant({ offer })), ["menu", "offers", "settings"]);
    });

    test(`X-UI-01 X-UI-04 guests, messages, reports and chats, ${scheme}, ${lang}`, async ({ browser }) => {
      const hi = lang === "hi";
      const r = await createRestaurant({ offer, history: true });
      const phone = await device(browser, PHONE, { colorScheme: scheme, reducedMotion: "reduce" });
      await scan(phone, r, "4");
      if (hi) await phone.getByRole("button", { name: /Show in Hindi/ }).click();
      await phone.getByRole("button", { name: hi ? "पूछें" : "Ask", exact: true }).click();
      await phone.getByRole("dialog").getByRole("textbox").fill("My naan is cold, I want a refund");
      await phone.keyboard.press("Enter");
      await expect(phone.getByText(/told|staff|स्टाफ़/i).last()).toBeVisible();
      await closeSheet(phone, hi ? "बंद करें" : "Close");
      await phone.getByRole("button", { name: hi ? "आपकी जानकारी" : "Your details", exact: true }).click();
      await phone.getByRole("dialog").getByRole("checkbox").last().check();
      await check(phone, "your details, phone");
      await phone.setViewportSize(TABLET_TALL);
      await check(phone, "your details, tablet");

      const page = await owner(browser, r);
      await page.goto("/staff/messages");
      await page.getByRole("button", { name: "New draft" }).click();
      await page.getByRole("button", { name: "Write a draft" }).click();
      await expect(page.getByLabel("Text in English")).toBeVisible();
      await look(page, ["more", "customers", "messages", "reports", "chats"]);
      await page.getByRole("link", { name: /refund/ }).click();
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      await page.locator("summary").first().click();
      await check(page, "one chat");
      await page.setViewportSize(PHONE);
      await check(page, "one chat, phone");
      await page.goto("/staff/customers");
      await page.getByRole("button", { name: /Asha Test/ }).click();
      await expect(page.getByRole("dialog").getByRole("textbox")).toBeVisible();
      await check(page, "one guest");
    });
  }
}

/** Presses Tab until the control has focus, and insists on seeing where the focus is. */
async function tabTo(page: Page, target: Locator) {
  await expect(target).toBeVisible();
  for (let i = 0; i < 80; i++) {
    await page.keyboard.press("Tab");
    const visible = await page.evaluate(() => {
      const e = document.activeElement;
      if (!e || e === document.body) return true;
      return [null, "::after"].some((part) => {
        const s = getComputedStyle(e, part);
        return s.outlineStyle !== "none" && parseFloat(s.outlineWidth) >= 2;
      });
    });
    expect(visible, "the focused control shows an outline").toBe(true);
    if (await target.evaluate((e) => e === document.activeElement)) return;
  }
  throw new Error("could not reach the control with Tab");
}

test("X-UI-02 ordering and accepting with the keyboard only", async ({ browser, restaurant }) => {
  const diner = await device(browser, { width: 1000, height: 800 });
  await scan(diner, restaurant, "4");
  await tabTo(diner, diner.getByRole("searchbox"));
  await diner.keyboard.type("kulfi");
  await tabTo(diner, diner.getByRole("button", { name: "Add Kulfi" }));
  await diner.keyboard.press("Enter");
  await tabTo(diner, diner.getByRole("button", { name: /^View order/ }));
  await diner.keyboard.press("Enter");
  const send = diner.getByRole("button", { name: /^Send order/ });
  await expect(send).toBeEnabled();
  await tabTo(diner, send);
  await diner.keyboard.press("Enter");
  await expect(diner.getByRole("article")).toContainText("Waiting for staff");
  await diner.keyboard.press("Escape");
  await expect(diner.getByRole("dialog")).toHaveCount(0);
  // Focus is back where it was, and the page can scroll again.
  await expect(diner.getByRole("button", { name: /Order 1: Waiting/ })).toBeVisible();
  expect(await diner.evaluate(() => getComputedStyle(document.documentElement).overflowY)).not.toBe("hidden");

  const staff = await device(browser, TABLET);
  await signIn(staff, restaurant);
  await tabTo(staff, staff.getByRole("button", { name: "Accept: Table 4" }));
  await staff.keyboard.press("Enter");
  await expect(diner.getByRole("button", { name: /Order 1: Confirmed/ })).toBeVisible();
});

test("X-UI-03 with reduced motion nothing moves and ordering works", async ({ browser, restaurant }) => {
  const phone = await device(browser, PHONE, { reducedMotion: "reduce" });
  const tablet = await device(browser, TABLET, { reducedMotion: "reduce" });
  for (const page of [phone, tablet]) {
    // Watches every frame. An element may start out of place and jump home; one that is
    // seen in two different places on the way is moving.
    await page.addInitScript(() => {
      const seen = new Set<string>();
      const places = new WeakMap<Element, Set<string>>();
      (window as unknown as { moved: Set<string> }).moved = seen;
      const look = () => {
        for (const a of document.getAnimations()) {
          const effect = a.effect as KeyframeEffect | null;
          const ms = Number(effect?.getComputedTiming().duration ?? 0);
          if (ms < 1 || a.playState !== "running") continue;
          for (const k of effect?.getKeyframes() ?? []) {
            for (const name of ["transform", "translate", "scale", "top", "left"]) if (name in k) seen.add(name);
          }
        }
        for (const e of document.querySelectorAll<HTMLElement>("[style*=transform]")) {
          const at = e.style.transform;
          if (at === "" || at === "none" || at.startsWith("scaleX")) continue; // progress bars
          const before = places.get(e) ?? new Set();
          places.set(e, before.add(at));
          if (before.size > 1) seen.add([...before].join(" then "));
        }
        requestAnimationFrame(look);
      };
      requestAnimationFrame(look);
    });
  }
  await signIn(tablet, restaurant);
  await scan(phone, restaurant, "4");
  await add(phone, "Kulfi");
  await sendOrder(phone);
  await tablet.getByRole("button", { name: "Accept: Table 4" }).click();
  await expect(phone.getByRole("article")).toContainText("Confirmed");
  await tablet.getByRole("button", { name: "Start cooking: Table 4" }).click();
  await expect(phone.getByRole("article")).toContainText("Being cooked now");
  await closeSheet(phone);
  for (const page of [phone, tablet]) {
    expect(await page.evaluate(() => [...(window as unknown as { moved: Set<string> }).moved])).toEqual([]);
  }
});
