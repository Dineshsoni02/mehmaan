"use client";

import * as m from "motion/react-m";
import { useLang } from "@/lib/i18n";
import { Icon } from "./icons";

export function Stepper({
  name,
  quantity,
  onChange,
  max = 50,
}: {
  name: string;
  quantity: number;
  onChange: (next: number) => void;
  max?: number;
}) {
  const { t } = useLang();
  const button = "grid size-11 shrink-0 place-items-center disabled:opacity-40 -outline-offset-4";
  return (
    <div role="group" aria-label={`${t.quantity}: ${name}`} className="flex items-center justify-between rounded-md bg-haldi text-on-haldi">
      <button type="button" aria-label={t.less(name)} onClick={() => onChange(quantity - 1)} className={button}>
        <Icon name="minus" size={20} />
      </button>
      <output aria-live="polite" className="tnum optical min-w-5 text-center font-bold">
        <m.span key={quantity} className="inline-block" initial={{ scale: 1.5 }} animate={{ scale: 1 }} transition={{ duration: 0.2 }}>
          {quantity}
        </m.span>
      </output>
      <button type="button" aria-label={t.more(name)} disabled={quantity >= max} onClick={() => onChange(quantity + 1)} className={button}>
        <Icon name="plus" size={20} />
      </button>
    </div>
  );
}
