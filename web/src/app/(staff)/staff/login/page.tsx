import { Login } from "./login";

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ r?: string }> }) {
  const { r } = await searchParams;
  return <Login restaurant={typeof r === "string" ? r.slice(0, 60) : ""} />;
}
