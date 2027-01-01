"use client";

import Link from "next/link";
import { useState } from "react";
import { Icon } from "@/components/icons";
import { Blank, Button, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { dayIn, dayLabel, timeIn } from "@/lib/dates";
import { useLang } from "@/lib/i18n";
import { Chats } from "@/lib/schemas";
import { errorText } from "@/lib/strings";
import { Tag, Waiting } from "../page-parts";
import { useResource } from "../shell";

const PAGE = 50;

export default function ChatsPage() {
  const { t, lang } = useLang();
  const toast = useToast();
  const list = useResource((signal) => api("/api/staff/chats", { schema: Chats, signal }));
  const [more, setMore] = useState(true);
  if (!list.data) return <Waiting error={list.error} retry={list.reload} />;
  const { chats, timezone } = list.data;

  async function older() {
    try {
      const before = encodeURIComponent(chats[chats.length - 1].started_at);
      const next = await api(`/api/staff/chats?before=${before}`, { schema: Chats });
      setMore(next.chats.length === PAGE);
      list.setData({ timezone, chats: [...chats, ...next.chats] });
    } catch (e) {
      toast(errorText(t, e), "alert");
    }
  }

  return (
    <main className="mx-auto max-w-3xl px-4 py-4">
      <h1 className="display text-xl">{t.chats}</h1>
      <p className="pb-4 text-sm text-muted">{t.chatsNote}</p>
      {chats.length === 0 && <Blank icon="chat" text={t.chatsNone} />}
      <ul className="flex flex-col gap-3">
        {chats.map((chat) => (
          <li key={chat.id}>
            <Link href={`/staff/chats/${chat.id}`} className="flex flex-col gap-2 rounded-lg bg-surface p-4">
              <span className="flex flex-wrap justify-between gap-x-3 text-sm text-muted">
                <span>{t.table(chat.table)}</span>
                <span className="tnum">
                  {dayLabel(dayIn(chat.started_at, timezone), lang)}, {timeIn(chat.started_at, timezone, lang)}
                </span>
              </span>
              <span className="line-clamp-2 font-semibold break-words">{chat.first_message}</span>
              <span className="flex flex-wrap items-center gap-1.5 text-sm">
                <Tag>{t.turnsN(chat.turns)}</Tag>
                {chat.failed > 0 && (
                  <span className="inline-flex items-center gap-1 rounded-sm bg-chilli-soft px-2 text-xs font-semibold">
                    <Icon name="alert" size={14} /> {t.failedN(chat.failed)}
                  </span>
                )}
                {chat.handed_over && <Tag>{t.handedOver}</Tag>}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {more && chats.length >= PAGE && (
        <Button className="mt-4" onClick={older}>
          {t.olderChats}
        </Button>
      )}
    </main>
  );
}
