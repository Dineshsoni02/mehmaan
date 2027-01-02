"use client";

import { Toran } from "./toran";
import { LanguageButton, ThemeButton } from "./ui";

/** The top of a page that a guest opens from outside the restaurant. */
export function Welcome({ restaurant, title }: { restaurant: string; title: string }) {
  return (
    <header className="lamplight overflow-hidden bg-band text-on-band">
      <Toran />
      <div className="mx-auto flex max-w-lg items-start justify-between gap-3 px-5 pb-5">
        <div className="min-w-0">
          <p>{restaurant}</p>
          <h1 className="sign text-2xl">{title}</h1>
        </div>
        <div className="flex shrink-0">
          <LanguageButton className="text-on-band" />
          <ThemeButton cookie="mh_theme" className="text-on-band" />
        </div>
      </div>
    </header>
  );
}
