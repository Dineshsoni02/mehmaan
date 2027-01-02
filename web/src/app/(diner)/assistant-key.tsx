"use client";

import { useRouter } from "next/navigation";
import { useState, useSyncExternalStore, type FormEvent } from "react";
import { Button, Field, inputClass, Notice, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import type { Demo } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

const never = () => () => {};
const onThisComputer = () => ["localhost", "127.0.0.1"].includes(location.hostname);

/** Only in the local demo. The key goes to the server on this computer and is not kept in the
 *  browser: the server makes the calls, and a page's storage is open to every script on it. */
export function AssistantKey({ demo }: { demo: Demo }) {
  const { t } = useLang();
  const router = useRouter();
  const here = useSyncExternalStore(never, onThisComputer, () => true);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function send(method: "PUT" | "DELETE", body?: { key: string }) {
    setBusy(true);
    setError(undefined);
    try {
      await api("/api/demo/key", { method, body });
      setOpen(false);
      router.refresh();
    } catch (e) {
      setError(errorText(t, e));
    }
    setBusy(false);
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send("PUT", { key: String(new FormData(event.currentTarget).get("key")).trim() });
  }

  return (
    <section aria-labelledby="assistant" className="mt-4 flex flex-wrap items-center justify-between gap-4 rounded-lg bg-surface p-5 shadow-card">
      <div className="min-w-0 flex-1 basis-64">
        <h2 id="assistant" className="display text-xl">
          {t.demoAi}
        </h2>
        <p role="status" className="mt-1 text-muted">
          {demo.assistant ? t.demoAiOn(demo.assistant) : t.demoAiOff}
        </p>
        {!here && <p className="mt-1 text-sm text-muted">{t.demoAiHere}</p>}
      </div>
      {here && (
        <Button
          onClick={() => {
            setError(undefined);
            setOpen(true);
          }}
        >
          {demo.assistant ? t.demoAiChange : t.demoAiAdd}
        </Button>
      )}
      <Sheet open={open} onClose={() => setOpen(false)} title={t.demoAi}>
        <form onSubmit={save} className="flex flex-col gap-4">
          {error && <Notice tone="alert">{error}</Notice>}
          <Field label={t.demoKey} hint={t.demoKeyHint}>
            {(props) => (
              <input
                {...props}
                name="key"
                type="password"
                required
                minLength={20}
                maxLength={300}
                autoComplete="off"
                spellCheck={false}
                className={inputClass}
              />
            )}
          </Field>
          <p className="text-sm text-muted">{t.demoKeyFree}</p>
          <p className="text-sm text-muted">{t.demoKeyCost}</p>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" look="primary" busy={busy}>
              {t.demoKeySave}
            </Button>
            {demo.own_key && (
              <Button look="plain" busy={busy} onClick={() => void send("DELETE")}>
                {t.demoKeyRemove}
              </Button>
            )}
          </div>
        </form>
      </Sheet>
    </section>
  );
}
