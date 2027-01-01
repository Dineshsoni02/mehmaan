import { Scan } from "./scan";

export default async function TablePage({ params }: PageProps<"/t/[token]">) {
  const { token } = await params;
  return <Scan token={token} />;
}
