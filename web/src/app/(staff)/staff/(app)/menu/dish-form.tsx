"use client";

import { useState } from "react";
import { Button, Field, inputClass, Notice } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { parseRupees } from "@/lib/money";
import { StaffItem, type Category } from "@/lib/schemas";
import { errorText } from "@/lib/strings";

const diets = ["veg", "vegan", "egg", "non_veg"] as const;

export function DishForm({
  item,
  categories,
  onSaved,
}: {
  item: StaffItem | null;
  categories: Category[];
  onSaved: (item: StaffItem) => void;
}) {
  const { t, name } = useLang();
  const [known, setKnown] = useState(item ? item.allergens !== null : false);
  const [priceError, setPriceError] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  // One key per open form: pressing Save again after a timeout cannot add a second dish.
  const [key, setKey] = useState(() => crypto.randomUUID());

  async function submit(form: FormData) {
    const price = parseRupees(String(form.get("price")));
    setPriceError(price === null);
    if (price === null) return;
    setBusy(true);
    setError(null);
    try {
      const saved = await api(item ? `/api/staff/menu/items/${item.id}` : "/api/staff/menu/items", {
        method: item ? "PUT" : "POST",
        key,
        schema: StaffItem,
        body: {
          category_id: form.get("category"),
          name_en: form.get("name_en"),
          name_hi: form.get("name_hi"),
          name_roman: form.get("name_roman"),
          description_en: form.get("description_en"),
          description_hi: form.get("description_hi"),
          price_paise: price,
          // Percent with two decimals at most, so this is the same exact parsing.
          tax_rate_bp: parseRupees(String(form.get("tax"))) ?? 500,
          diet: form.get("diet"),
          spice: Number(form.get("spice")),
          allergens: known ? form.getAll("allergen") : null,
          art: item?.art ?? "",
          archived: form.get("archived") === "on",
        },
      });
      onSaved(saved);
    } catch (e) {
      setError(e);
      setKey(crypto.randomUUID());
      setBusy(false);
    }
  }

  const text = (field: "name_en" | "name_hi" | "name_roman" | "description_en" | "description_hi", label: string, required = false) => (
    <Field label={label}>
      {(p) => (
        <input {...p} name={field} lang={field.endsWith("hi") ? "hi" : undefined} required={required} maxLength={field.startsWith("name") ? 80 : 240} defaultValue={item?.[field]} className={inputClass} />
      )}
    </Field>
  );

  return (
    <form
      className="grid gap-4 sm:grid-cols-2"
      onSubmit={(event) => {
        event.preventDefault();
        void submit(new FormData(event.currentTarget));
      }}
    >
      {text("name_en", t.nameEn, true)}
      {text("name_hi", t.nameHi, true)}
      {text("description_en", t.descEn)}
      {text("description_hi", t.descHi)}
      {text("name_roman", t.nameRoman)}
      <Field label={t.section}>
        {(p) => (
          <select {...p} name="category" defaultValue={item?.category_id} className={inputClass}>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>
                {name(c)}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={t.price} error={priceError ? t.priceInvalid : undefined}>
        {(p) => (
          <input {...p} name="price" inputMode="decimal" required defaultValue={item ? plainAmount(item.price_paise) : ""} className={inputClass} />
        )}
      </Field>
      <Field label={t.taxRate}>
        {(p) => <input {...p} name="tax" inputMode="decimal" defaultValue={plainAmount(item?.tax_rate_bp ?? 500)} className={inputClass} />}
      </Field>
      <Field label={t.dietLabel}>
        {(p) => (
          <select {...p} name="diet" defaultValue={item?.diet ?? "veg"} className={inputClass}>
            {diets.map((d) => (
              <option key={d} value={d}>
                {t.diet[d]}
              </option>
            ))}
          </select>
        )}
      </Field>
      <Field label={t.spiceLabel}>
        {(p) => (
          <select {...p} name="spice" defaultValue={item?.spice ?? 0} className={inputClass}>
            {t.spice.map((label, i) => (
              <option key={label} value={i}>
                {label}
              </option>
            ))}
          </select>
        )}
      </Field>

      <fieldset className="flex flex-col gap-2 rounded-md border border-line p-3 sm:col-span-2">
        <legend className="px-1 text-sm font-semibold">{t.allergenInfo}</legend>
        {[false, true].map((value) => (
          <label key={String(value)} className="flex min-h-11 items-center gap-3">
            <input type="radio" name="known" checked={known === value} onChange={() => setKnown(value)} className="size-5 accent-leaf" />
            {value ? t.allergenKnown : t.allergenNotKnown}
          </label>
        ))}
        {known && (
          <div className="grid grid-cols-2 gap-x-4 sm:grid-cols-4">
            {Object.entries(t.allergenNames).map(([id, label]) => (
              <label key={id} className="flex min-h-11 items-center gap-2 text-sm">
                <input type="checkbox" name="allergen" value={id} defaultChecked={item?.allergens?.includes(id)} className="size-5 accent-leaf" />
                {label}
              </label>
            ))}
          </div>
        )}
      </fieldset>

      <label className="flex min-h-11 items-center gap-3 sm:col-span-2">
        <input type="checkbox" name="archived" defaultChecked={item?.archived} className="size-5 accent-leaf" />
        {t.hideDish}
      </label>
      <div className="flex flex-col gap-3 sm:col-span-2">
        {error !== null && <Notice tone="alert">{errorText(t, error)}</Notice>}
        <Button type="submit" look="primary" big busy={busy}>
          {t.save}
        </Button>
      </div>
    </form>
  );
}

/** 25050 to "250.50": the same digits, for an input. */
function plainAmount(hundredths: number): string {
  const text = String(hundredths).padStart(3, "0");
  return text.endsWith("00") ? text.slice(0, -2) : `${text.slice(0, -2)}.${text.slice(-2)}`;
}
