import { Chat } from "./chat";

export default async function ChatPage({ params }: { params: Promise<{ id: string }> }) {
  return <Chat id={(await params).id} />;
}
