"use client";

import type { ReactNode } from "react";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import type { Item } from "@/lib/schemas";
import { DishArt } from "./dish-art";
import { Allergens, DietMark, SpiceMark } from "./dish-marks";

export function DishDetails({ item, children }: { item: Item; children?: ReactNode }) {
  const { t, lang } = useLang();
  return (
    <div className="flex flex-col gap-4">
      <DishArt art={item.art} name={item.name_en} className="h-44 rounded-lg p-3" />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="display tnum text-xl">{rupees(item.price_paise)}</span>
        <span className="inline-flex items-center gap-1.5 text-sm">
          <DietMark diet={item.diet} /> {t.diet[item.diet]}
        </span>
        <span className="inline-flex items-center gap-1.5 text-sm">
          <SpiceMark spice={item.spice} /> {t.spice[item.spice]}
        </span>
      </div>
      <p>{(lang === "hi" ? item.description_hi : item.description_en) || item.description_en}</p>
      {children}
      <Allergens item={item} />
    </div>
  );
}
