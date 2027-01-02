import { Demo } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { Login } from "./login";

type Query = { r?: string | string[]; as?: string | string[] };

export default async function LoginPage({ searchParams }: { searchParams: Promise<Query> }) {
  const { r, as } = await searchParams;
  // Null unless this is the local demo.
  const demo = await serverGet("/api/demo", Demo);
  return <Login restaurant={typeof r === "string" ? r.slice(0, 60) : ""} demo={demo} as={typeof as === "string" ? as : ""} />;
}
