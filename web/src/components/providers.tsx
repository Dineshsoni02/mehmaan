"use client";

import { LazyMotion, MotionConfig, domLayout } from "motion/react";
import { LanguageProvider, type Lang } from "@/lib/i18n";
import { ToastProvider } from "./ui";

export function Providers({
  lang,
  langCookie,
  nonce,
  children,
}: {
  lang: Lang;
  langCookie: string;
  nonce?: string;
  children: React.ReactNode;
}) {
  return (
    <LazyMotion features={domLayout} strict>
      <MotionConfig reducedMotion="user" nonce={nonce}>
        <LanguageProvider initial={lang} cookie={langCookie}>
          <ToastProvider>{children}</ToastProvider>
        </LanguageProvider>
      </MotionConfig>
    </LazyMotion>
  );
}
