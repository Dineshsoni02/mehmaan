import { BookingRules } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { BookForm } from "./form";

type Query = Record<string, string | string[] | undefined>;
const one = (value: string | string[] | undefined) => (typeof value === "string" ? value : undefined);

export default async function BookPage({ params, searchParams }: { params: Promise<{ slug: string }>; searchParams: Promise<Query> }) {
  const { slug } = await params;
  const query = await searchParams;
  const rules = await serverGet(`/api/public/${encodeURIComponent(slug)}/booking`, BookingRules);
  const party = Number(one(query.party));
  return (
    <BookForm
      slug={slug}
      rules={rules}
      wish={{ party: Number.isInteger(party) && party >= 1 && party <= 50 ? party : 2, day: one(query.day), at: one(query.at) }}
    />
  );
}
