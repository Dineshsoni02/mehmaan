"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, Field, inputClass, LanguageButton, Notice, ThemeButton } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { Me, type Demo } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

/** `demo` holds the made-up accounts and is there only in the local demo. */
export function Login({ restaurant, demo, as }: { restaurant: string; demo: Demo | null; as: string }) {
  const { t } = useLang();
  const router = useRouter();
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [filled, setFilled] = useState(demo?.accounts.find((a) => a.role === as));

  async function submit(form: FormData) {
    setBusy(true);
    setError(null);
    try {
      await api("/api/staff/login", {
        body: {
          restaurant: form.get("restaurant"),
          username: form.get("username"),
          password: form.get("password"),
        },
        schema: Me,
      });
      router.replace("/staff");
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-sm flex-col justify-center px-5 py-8">
      <div className="mb-6 flex items-center justify-between">
        <h1 className="display text-2xl">{t.staffTitle}</h1>
        <div className="flex">
          <LanguageButton />
          <ThemeButton cookie="mh_staff_theme" />
        </div>
      </div>
      {demo && demo.accounts.length > 0 && (
        <div className="mb-6 rounded-lg bg-surface p-4">
          <p className="text-sm text-muted">{t.demoFill}</p>
          <div className="mt-2 grid grid-cols-2 gap-2">
            {demo.accounts.map((a) => (
              <Button key={a.role} aria-pressed={filled?.role === a.role} onClick={() => setFilled({ ...a })}>
                {t.demoRole[a.role]}
              </Button>
            ))}
          </div>
        </div>
      )}
      <form
        // A new account fills the fields again, also over something that was typed.
        key={filled?.role ?? "empty"}
        // POST, so a submit before the page is ready can never put a password in the address.
        method="post"
        className="flex flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit(new FormData(event.currentTarget));
        }}
      >
        <Field label={t.restaurantCode}>
          {(p) => (
            <input {...p} name="restaurant" defaultValue={filled ? demo?.slug : restaurant} required autoCapitalize="none" autoComplete="organization" spellCheck={false} className={inputClass} />
          )}
        </Field>
        <Field label={t.username}>
          {(p) => (
            <input {...p} name="username" defaultValue={filled?.username} required autoCapitalize="none" autoComplete="username" spellCheck={false} className={inputClass} />
          )}
        </Field>
        <Field label={t.password}>
          {(p) => <input {...p} name="password" type="password" defaultValue={filled?.password} required autoComplete="current-password" className={inputClass} />}
        </Field>
        {error !== null && <Notice tone="alert">{errorText(t, error)}</Notice>}
        <Button type="submit" look="primary" big busy={busy}>
          {busy ? t.signingIn : t.signIn}
        </Button>
      </form>
    </main>
  );
}
