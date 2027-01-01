import type { Metadata, Viewport } from "next";
import { cookies, headers } from "next/headers";
import { Providers } from "@/components/providers";
import "../globals.css";

export const metadata: Metadata = { title: "mehmaan staff", robots: { index: false } };
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

/** Its own root layout: dark by default, with its own language and theme cookies, so a
 *  shared tablet and a diner's phone never change each other. */
export default async function StaffLayout({ children }: { children: React.ReactNode }) {
  const jar = await cookies();
  const lang = jar.get("mh_staff_lang")?.value === "hi" ? "hi" : "en";
  const theme = jar.get("mh_staff_theme")?.value === "light" ? "light" : "dark";
  const nonce = (await headers()).get("x-nonce") ?? undefined;
  return (
    <html lang={lang} data-theme={theme}>
      <body>
        <Providers lang={lang} langCookie="mh_staff_lang" nonce={nonce}>
          {children}
        </Providers>
      </body>
    </html>
  );
}
