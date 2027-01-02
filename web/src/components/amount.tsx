"use client";

import { AnimatePresence } from "motion/react";
import * as m from "motion/react-m";
import { rupees } from "@/lib/money";

/** An amount that rolls to its new value, so a change is noticed. */
export function Amount({ paise, className = "" }: { paise: number; className?: string }) {
  return (
    <span className={`tnum relative inline-flex shrink-0 overflow-hidden ${className}`}>
      <AnimatePresence mode="popLayout" initial={false}>
        <m.span
          key={paise}
          initial={{ y: "70%", opacity: 0 }}
          animate={{ y: 0, opacity: 1 }}
          exit={{ y: "-70%", opacity: 0 }}
          transition={{ duration: 0.2, ease: [0.2, 0.8, 0.2, 1] }}
        >
          {rupees(paise)}
        </m.span>
      </AnimatePresence>
    </span>
  );
}
