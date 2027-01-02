"use client";

import { useId, type ReactNode } from "react";
import { useLang } from "@/lib/i18n";
import { rupees } from "@/lib/money";
import { photoOf } from "@/lib/photos";
import type { Item, OptionGroup } from "@/lib/schemas";
import { DishArt } from "./dish-art";
import { Allergens, DietMark, SpiceMark } from "./dish-marks";

export function DishDetails({ item, children }: { item: Item; children?: ReactNode }) {
  const { t, lang } = useLang();
  const photo = photoOf(item.name_en);
  return (
    <div className="flex flex-col gap-4">
      <DishArt art={item.art} name={item.name_en} className="h-52 rounded-lg p-3" steam sizes="(min-width: 32rem) 30rem, 100vw" />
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
      {photo && (
        <p className="text-xs text-muted">
          {t.photoBy}{" "}
          <a href={photo.source} target="_blank" rel="noreferrer" className="underline">
            {photo.by}
          </a>
          ,{" "}
          <a href={photo.licenceUrl} target="_blank" rel="noreferrer" className="underline">
            {photo.licence}
          </a>
        </p>
      )}
    </div>
  );
}

/** Nothing is chosen in advance: a spice level nobody picked is a wrong order. */
export function OptionPicker({
  group,
  chosen,
  onChange,
}: {
  group: OptionGroup;
  chosen: string[];
  onChange: (next: string[]) => void;
}) {
  const { t, name } = useLang();
  const id = useId();
  const single = group.max_select === 1 && group.min_select === 1;
  return (
    <fieldset>
      <legend className="flex w-full items-baseline justify-between pb-2">
        <span className="font-semibold">{name(group)}</span>
        <span className="text-sm text-muted">{group.min_select > 0 ? t.choose(group.min_select) : t.optional}</span>
      </legend>
      <div className="flex flex-col gap-2">
        {group.options.map((option) => {
          const on = chosen.includes(option.id);
          const full = !single && !on && chosen.length >= group.max_select;
          return (
            <label
              key={option.id}
              className={`flex min-h-12 items-center gap-3 rounded-md border px-3 ${on ? "border-leaf bg-leaf-soft" : "border-control"} ${option.in_stock ? "cursor-pointer" : "opacity-60"}`}
            >
              <input
                type={single ? "radio" : "checkbox"}
                name={id}
                checked={on}
                disabled={!option.in_stock || full}
                onChange={() =>
                  onChange(single ? [option.id] : on ? chosen.filter((x) => x !== option.id) : [...chosen, option.id])
                }
                className="size-5 shrink-0 accent-leaf"
              />
              <span className="optical flex-1">{name(option)}</span>
              <span className="optical tnum text-sm text-muted">
                {!option.in_stock ? t.soldOut : option.price_delta_paise ? `${option.price_delta_paise > 0 ? "+" : ""}${rupees(option.price_delta_paise)}` : ""}
              </span>
            </label>
          );
        })}
      </div>
    </fieldset>
  );
}
