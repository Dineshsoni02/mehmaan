"use client";

import { useState, type ReactNode } from "react";
import { DishCard } from "@/components/menu-browser";
import { Button, Field, inputClass, Notice, useToast } from "@/components/ui";
import { Icon } from "@/components/icons";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { GuestMe, type Item, type Menu } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

/** What the restaurant may know about a guest. Nothing is stored before "Remember me". */
export function DetailsPanel({
  initial,
  onChanged,
  menu,
  action,
  onOpenDish,
}: {
  initial: GuestMe;
  onChanged: (me: GuestMe) => void;
  menu: Menu;
  action: (item: Item) => ReactNode;
  onOpenDish: (item: Item) => void;
}) {
  const { t, lang } = useLang();
  const toast = useToast();
  const [me, setMe] = useState(initial);
  const [messages, setMessages] = useState(initial.messages);
  const [invalid, setInvalid] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [sure, setSure] = useState(false);
  const usual = me.usual.flatMap((id) => menu.items.filter((i) => i.id === id));

  async function save(form: FormData) {
    const phone = messages ? String(form.get("phone") ?? "").trim() : "";
    const bad = messages && !(phone ? /^\+?[\d\s().-]{8,}$/.test(phone) : me.phone_masked);
    setInvalid(bad);
    if (bad) return;
    setBusy(true);
    setError(null);
    try {
      await api("/api/diner/me", {
        method: "PUT",
        body: {
          remember: true,
          messages,
          name: String(form.get("name") ?? ""),
          diet: form.get("veg") ? "veg" : null,
          lang,
          ...(phone && { phone }),
        },
      });
      const next = await api("/api/diner/me", { schema: GuestMe });
      setMe(next);
      onChanged(next);
      toast(t.saved);
    } catch (e) {
      if (phone && e && typeof e === "object" && "code" in e && e.code === "invalid") setInvalid(true);
      else setError(e);
    }
    setBusy(false);
  }

  async function forget() {
    setBusy(true);
    try {
      await api("/api/diner/me", { method: "DELETE" });
      // The chat on this screen is gone as well, so start from nothing.
      location.reload();
    } catch (e) {
      toast(errorText(t, e), "alert");
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      {me.remembered && (
        <p className="flex items-center gap-2 font-semibold">
          <Icon name="check" className="shrink-0 text-leaf" /> {me.name ? t.rememberedName(me.name) : t.remembered}
        </p>
      )}
      {usual.length > 0 && (
        <section aria-labelledby="usual">
          <h3 id="usual" className="display pb-2 text-lg">
            {t.yourUsual}
          </h3>
          <ul className="flex flex-col gap-3">
            {usual.map((item) => (
              <DishCard key={item.id} item={item} outlined onOpen={() => onOpenDish(item)} action={action(item)} />
            ))}
          </ul>
        </section>
      )}
      <form
        key={String(me.remembered)}
        aria-labelledby="remember"
        className="flex flex-col gap-4"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void save(new FormData(event.currentTarget));
        }}
      >
        <div>
          <h3 id="remember" className="display pb-1 text-lg">
            {t.rememberTitle}
          </h3>
          <p className="text-sm text-muted">{t.rememberWhat(me.retain_days)}</p>
        </div>
        <Field label={t.rememberName}>
          {(p) => <input {...p} name="name" maxLength={60} autoComplete="given-name" defaultValue={me.name ?? ""} className={inputClass} />}
        </Field>
        <label className="flex min-h-11 cursor-pointer items-center gap-3">
          <input type="checkbox" name="veg" defaultChecked={me.diet === "veg"} className="size-5 shrink-0 accent-leaf" />
          {t.vegFirst}
        </label>
        <div className="flex flex-col gap-3 rounded-md border border-line p-3">
          <label className="flex min-h-11 cursor-pointer items-center gap-3 font-semibold">
            <input
              type="checkbox"
              checked={messages}
              onChange={(e) => setMessages(e.target.checked)}
              className="size-5 shrink-0 accent-leaf"
            />
            {t.messagesAsk}
          </label>
          <p className="text-sm text-muted">{t.messagesWhat}</p>
          {messages && (
            <Field
              label={t.messagesPhone}
              hint={me.phone_masked ? t.numberKept(me.phone_masked) : undefined}
              error={invalid ? t.phoneInvalid : undefined}
            >
              {(p) => <input {...p} name="phone" type="tel" inputMode="tel" autoComplete="tel" maxLength={30} className={inputClass} />}
            </Field>
          )}
        </div>
        {error !== null && <Notice tone="alert">{errorText(t, error)}</Notice>}
        <Button type="submit" look="primary" big busy={busy && !sure}>
          {me.remembered ? t.save : t.rememberMe}
        </Button>
      </form>
      <section aria-labelledby="forget" className="flex flex-col gap-3 border-t border-line pt-5">
        <h3 id="forget" className="display text-lg">
          {t.forgetTitle}
        </h3>
        <p className="text-sm text-muted">
          {t.forgetWhat} {!me.remembered && t.notRememberedNote(me.chat_days)}
        </p>
        {sure ? (
          <div role="group" aria-label={t.forgetSure}>
            <p className="pb-2 font-semibold">{t.forgetSure}</p>
            <div className="grid grid-cols-2 gap-2">
              <Button look="danger" busy={busy} onClick={forget}>
                {t.forgetYes}
              </Button>
              <Button onClick={() => setSure(false)}>{t.forgetNo}</Button>
            </div>
          </div>
        ) : (
          <Button className="self-start" onClick={() => setSure(true)}>
            <Icon name="trash" size={18} /> {t.forgetTitle}
          </Button>
        )}
      </section>
    </div>
  );
}
