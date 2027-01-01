"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import type { LiveFeed } from "./live";

export function useFeed<T extends { cursor: number }>(create: () => LiveFeed<T>) {
  const [feed] = useState(create);
  useEffect(() => feed.start(), [feed]);
  const snapshot = useSyncExternalStore(feed.subscribe, feed.get, feed.get);
  return { feed, ...snapshot };
}

/** The current time, ticking. 0 while rendering on the server, so the two renders agree. */
export function useNow(everyMs = 1000): number {
  const [now, setNow] = useState(0);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    const first = setTimeout(tick, 0);
    const timer = setInterval(tick, everyMs);
    return () => {
      clearTimeout(first);
      clearInterval(timer);
    };
  }, [everyMs]);
  return now;
}
