"use client";

import { useEffect, useState } from "react";
import { Blank, Button } from "@/components/ui";
import { api } from "@/lib/api";
import { errorText, type Strings } from "@/lib/strings";
import { useLang } from "@/lib/i18n";
import { Visit } from "@/lib/schemas";

/** Trades the token in the address for a session cookie, then leaves this address so
 *  the token is not kept in the history or shared by accident. Done by a request from
 *  the page, not by the page load itself, so a link preview does not open a visit. */
export function Scan({ token }: { token: string }) {
  const { t } = useLang();
  const [failure, setFailure] = useState<{ text: (t: Strings) => string; final: boolean } | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const stop = new AbortController();
    api("/api/diner/session", { body: { token }, schema: Visit, signal: stop.signal })
      .then(() => window.location.replace("/menu"))
      .catch((error) => {
        if (stop.signal.aborted) return;
        setFailure({ text: (s) => errorText(s, error), final: error?.code === "bad_table_code" });
      });
    return () => stop.abort();
  }, [token, attempt]);

  if (failure) {
    return (
      <main className="grid min-h-dvh place-items-center">
        <Blank
          icon={failure.final ? "qr" : "offline"}
          text={failure.text(t)}
          action={
            !failure.final && (
              <Button
                look="primary"
                onClick={() => {
                  setFailure(null);
                  setAttempt((n) => n + 1);
                }}
              >
                {t.retry}
              </Button>
            )
          }
        />
      </main>
    );
  }
  return (
    <main className="grid min-h-dvh place-items-center px-6">
      <p role="status" className="display animate-pulse text-2xl text-leaf">
        {t.openingMenu}
      </p>
    </main>
  );
}
