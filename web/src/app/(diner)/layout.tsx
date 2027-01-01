import type { Metadata, Viewport } from "next";
import { cookies } from "next/headers";
import "../globals.css";

export const metadata: Metadata = {
  title: "mehmaan",
  description: "Order from your table.",
  robots: { index: false },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default async function DinerLayout({ children }: { children: React.ReactNode }) {
  const jar = await cookies();
  const lang = jar.get("mh_lang")?.value === "hi" ? "hi" : "en";
  const saved = jar.get("mh_theme")?.value;
  const theme = saved === "light" || saved === "dark" ? saved : "system";
  return (
    <html lang={lang} data-theme={theme}>
      <body>{children}</body>
    </html>
  );
}
