import { OwnBooking } from "@/lib/schemas";
import { serverGet } from "@/lib/server";
import { BookingStatus } from "./status";

export default async function BookingPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <BookingStatus token={token} initial={await serverGet(`/api/bookings/${encodeURIComponent(token)}`, OwnBooking)} />;
}
