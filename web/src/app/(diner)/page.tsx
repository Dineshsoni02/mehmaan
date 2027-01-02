import { Demo } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { Start } from "./start";

export default async function Home() {
  // Null unless this is the local demo.
  const demo = await serverGet("/api/demo", Demo);
  if (demo) return <Start demo={demo} />;
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-4 px-6">
      <h1 className="display text-3xl text-leaf">Scan the code on your table</h1>
      <p className="text-muted">It opens the menu for your table. You can order from your phone.</p>
      <p lang="hi" className="text-muted">
        अपनी टेबल का कोड स्कैन करें। मेन्यू आपके फ़ोन पर खुल जाएगा।
      </p>
    </main>
  );
}
