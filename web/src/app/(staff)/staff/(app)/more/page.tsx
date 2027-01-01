"use client";

import Link from "next/link";
import { Icon } from "@/components/icons";
import { useLang } from "@/lib/i18n";
import { morePages, useMe } from "../shell";

export default function MorePage() {
  const { t } = useLang();
  const me = useMe();
  return (
    <main className="mx-auto max-w-lg px-4 py-4">
      <h1 className="display pb-4 text-xl">{t.moreMenu}</h1>
      <ul className="flex flex-col overflow-hidden rounded-lg bg-surface">
        {morePages(t, me.role === "owner").map((page) => (
          <li key={page.href} className="border-b border-line last:border-b-0">
            <Link href={page.href} className="flex min-h-15 items-center gap-4 px-4 font-semibold -outline-offset-4">
              <Icon name={page.icon} className="shrink-0 text-leaf" />
              <span className="optical flex-1">{page.label}</span>
              <Icon name="right" size={20} className="shrink-0 text-muted" />
            </Link>
          </li>
        ))}
      </ul>
    </main>
  );
}
