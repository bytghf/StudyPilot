"use client";

import { useCallback, useState, type ReactNode } from "react";

import ChatWorkspace from "@/features/chat/components/ChatWorkspace";
import { useChatRouteSession } from "@/features/chat/controllers/useChatRouteSession";

// 首次发问后，服务器给原对话分配 ID。路由跳转期间可能正在校验下一问的 PDF。
// 仅延续这一次绑定，切换对话或返回新聊天时仍重置草稿、选区和发送校验。
export default function ChatLayout({ children }: { children: ReactNode }) {
  const { sessionId } = useChatRouteSession();
  const [view, setView] = useState({
    route: sessionId,
    assigned: null as string | null,
    key: 0,
  });

  const onSessionAssigned = useCallback((id: string) => {
    setView((prev) =>
      prev.route === null && prev.assigned !== id ? { ...prev, assigned: id } : prev,
    );
  }, []);

  if (sessionId !== view.route) {
    const sameChat = view.route === null && sessionId === view.assigned;
    setView({ route: sessionId, assigned: null, key: sameChat ? view.key : view.key + 1 });
  }

  return (
    <>
      <ChatWorkspace key={view.key} onSessionAssigned={onSessionAssigned} />
      {children}
    </>
  );
}
