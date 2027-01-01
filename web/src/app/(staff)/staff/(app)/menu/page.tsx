"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { DishArt } from "@/components/dish-art";
import { DietMark } from "@/components/dish-marks";
import { Icon } from "@/components/icons";
import { Blank, Button, Field, IconButton, inputClass, Sheet, Switch, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { matches, noFilters } from "@/lib/menu-search";
import { rupees } from "@/lib/money";
import { Category, StaffItem, StaffMenu } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { useBoard } from "../live-board";
import { useMe, useResource } from "../shell";
import { DishForm } from "./dish-form";

export default function MenuPage() {
  const { t, name } = useLang();
  const me = useMe();
  const toast = useToast();
  const owner = me.role === "owner";
  const menu = useResource((signal) => api("/api/staff/menu", { schema: StaffMenu, signal }));
  // Orders use up counted portions, so the numbers follow the board.
  const { cursor } = useBoard();
  const { reload } = menu;
  useEffect(() => reload(), [cursor, reload]);
  const [text, setText] = useState("");
  const [editing, setEditing] = useState<StaffItem | "new" | null>(null);
  const [addingSection, setAddingSection] = useState(false);

  const replace = (item: StaffItem) =>
    menu.setData((m) =>
      m && {
        ...m,
        items: m.items.some((i) => i.id === item.id)
          ? m.items.map((i) => (i.id === item.id ? item : i))
          : [...m.items, item],
      },
    );

  async function setStock(item: StaffItem, in_stock: boolean, stock_count: number | null) {
    replace({ ...item, in_stock, stock_count }); // show it at once, put it back if refused
    try {
      replace(
        await api(`/api/staff/menu/items/${item.id}/stock`, {
          method: "PUT",
          body: { in_stock, stock_count },
          schema: StaffItem,
        }),
      );
    } catch (error) {
      replace(item);
      toast(errorText(t, error), "alert");
    }
  }

  if (!menu.data) {
    return menu.error ? (
      <Blank icon="offline" text={errorText(t, menu.error)} action={<Button onClick={menu.reload}>{t.retry}</Button>} />
    ) : (
      <p role="status" className="p-6">
        {t.loading}
      </p>
    );
  }

  const { categories, items } = menu.data;
  return (
    <main className="mx-auto max-w-5xl px-4 py-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="display text-xl">{t.menu}</h1>
        <div className="flex flex-wrap gap-2">
          <Link
            href="/staff/offers"
            className="optical inline-flex min-h-11 items-center gap-2 rounded-md border border-control bg-surface px-4 text-sm font-semibold"
          >
            <Icon name="tag" size={18} /> {t.offers}
          </Link>
          {owner && <Button onClick={() => setAddingSection(true)}>{t.addSection}</Button>}
          {owner && (
            <Button look="primary" onClick={() => setEditing("new")}>
              {t.addDish}
            </Button>
          )}
        </div>
      </div>
      <input
        type="search"
        aria-label={t.search}
        placeholder={t.searchHint}
        value={text}
        onChange={(e) => setText(e.target.value)}
        className={`${inputClass} my-4`}
      />
      {categories.map((category) => {
        const rows = items.filter(
          (i) => i.category_id === category.id && matches(i, { ...noFilters, text }),
        );
        if (rows.length === 0 && text) return null;
        return (
          <section key={category.id} aria-label={name(category)} className="mb-6">
            <h2 className="mb-2 font-semibold text-muted">{name(category)}</h2>
            <ul className="divide-y divide-line overflow-hidden rounded-md bg-surface">
              {rows.map((item) => (
                <li key={item.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
                  <DishArt art={item.art} name={item.name_en} className="size-12 shrink-0 rounded-sm p-0.5" />
                  <div className="min-w-40 flex-1">
                    <p className="flex items-center gap-2 font-semibold">
                      <DietMark diet={item.diet} />
                      {name(item)}
                    </p>
                    <p className="flex flex-wrap gap-x-3 text-sm text-muted">
                      <span className="tnum">{rupees(item.price_paise)}</span>
                      {item.allergens === null && <span>{t.allergenMissing}</span>}
                      {item.archived && <span>{t.hidden}</span>}
                    </p>
                  </div>
                  <div className="ml-auto flex items-center gap-2">
                    <StockCount key={String(item.stock_count)} item={item} onSave={(n) => setStock(item, item.in_stock, n)} />
                    <span aria-hidden className="w-20 text-right text-sm font-semibold">
                      {item.in_stock ? t.inStock : t.outOfStock}
                    </span>
                    <Switch
                      checked={item.in_stock}
                      label={t.stockSwitch(name(item))}
                      onChange={(next) => setStock(item, next, item.stock_count)}
                    />
                    {owner && (
                      <IconButton icon="edit" label={`${t.editDish}: ${name(item)}`} onClick={() => setEditing(item)} />
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        );
      })}

      <Sheet open={editing !== null} onClose={() => setEditing(null)} title={editing === "new" ? t.addDish : t.editDish} wide>
        {editing !== null && (
          <DishForm
            item={editing === "new" ? null : editing}
            categories={categories}
            onSaved={(item) => {
              replace(item);
              setEditing(null);
              toast(t.saved);
            }}
          />
        )}
      </Sheet>
      <Sheet open={addingSection} onClose={() => setAddingSection(false)} title={t.addSection}>
        <SectionForm
          onSaved={(category) => {
            menu.setData((m) => m && { ...m, categories: [...m.categories, category] });
            setAddingSection(false);
          }}
        />
      </Sheet>
    </main>
  );
}

function StockCount({ item, onSave }: { item: StaffItem; onSave: (n: number | null) => void }) {
  const { t, name } = useLang();
  const [text, setText] = useState(item.stock_count === null ? "" : String(item.stock_count));
  const commit = () => {
    const next = text.trim() === "" ? null : Number(text);
    if (next !== null && (!Number.isInteger(next) || next < 0 || next > 10000)) {
      setText(item.stock_count === null ? "" : String(item.stock_count));
    } else if (next !== item.stock_count) onSave(next);
  };
  return (
    <input
      inputMode="numeric"
      aria-label={`${t.portions}: ${name(item)}`}
      title={`${t.portions}. ${t.portionsHint}`}
      placeholder="–"
      value={text}
      onChange={(e) => setText(e.target.value.replace(/\D/g, ""))}
      onBlur={commit}
      onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
      className="tnum min-h-11 w-16 rounded-sm border border-control bg-surface text-center placeholder:text-muted"
    />
  );
}

function SectionForm({ onSaved }: { onSaved: (category: Category) => void }) {
  const { t } = useLang();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={async (event) => {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        setBusy(true);
        try {
          onSaved(
            await api("/api/staff/menu/categories", {
              body: { name_en: form.get("en"), name_hi: form.get("hi") },
              schema: Category,
            }),
          );
        } catch (error) {
          toast(errorText(t, error), "alert");
          setBusy(false);
        }
      }}
    >
      <Field label={t.nameEn}>{(p) => <input {...p} name="en" required maxLength={80} className={inputClass} />}</Field>
      <Field label={t.nameHi}>{(p) => <input {...p} name="hi" lang="hi" required maxLength={80} className={inputClass} />}</Field>
      <Button type="submit" look="primary" busy={busy}>
        {t.save}
      </Button>
    </form>
  );
}
