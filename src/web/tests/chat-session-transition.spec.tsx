import { StrictMode } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import ChatLayout from "@/app/(workspace)/chat/layout";

const route = vi.hoisted(() => ({ sessionId: null as string | null }));

vi.mock("@/features/chat/controllers/useChatRouteSession", () => ({
  useChatRouteSession: () => route,
}));

vi.mock("@/features/chat/components/ChatWorkspace", () => ({
  default: ({ onSessionAssigned }: { onSessionAssigned: (id: string) => void }) => (
    <>
      <textarea aria-label="追问" />
      <button onClick={() => onSessionAssigned("created")}>收到会话 ID</button>
    </>
  ),
}));

const input = () => screen.getByRole("textbox", { name: "追问" });
const assign = () => fireEvent.click(screen.getByRole("button", { name: "收到会话 ID" }));

function openChat(id: string | null = null) {
  route.sessionId = id;
  const layout = () => (
    <StrictMode>
      <ChatLayout>{null}</ChatLayout>
    </StrictMode>
  );
  const view = render(layout());
  return (next: string | null) => {
    route.sessionId = next;
    view.rerender(layout());
  };
}

it("首次分配 ID 时，导航前后均沿用原输入框和追问草稿", () => {
  const navigate = openChat();
  const draft = input();
  fireEvent.change(draft, { target: { value: "第二问" } });
  assign();
  expect(input()).toBe(draft);
  expect(input()).toHaveValue("第二问");

  // 模拟服务端已经返回会话 ID，页面路由仍在等待的间隙。
  draft.focus();
  fireEvent.change(draft, { target: { value: "第二问为什么这样算？" } });
  navigate(null);
  navigate("created");
  navigate("created");
  expect(input()).toBe(draft);
  expect(input()).toHaveFocus();
  expect(input()).toHaveValue("第二问为什么这样算？");
});

it("没有分配通知时直接进入历史会话，不继承新聊天草稿", () => {
  const navigate = openChat();
  const draft = input();
  fireEvent.change(draft, { target: { value: "未发送" } });
  navigate("history");
  expect(input()).not.toBe(draft);
  expect(input()).toHaveValue("");
});

it("导航目标与通知 ID 不同，隔离草稿且丢弃过期通知", () => {
  const navigate = openChat();
  const draft = input();
  assign();
  fireEvent.change(draft, { target: { value: "仅属于新会话" } });
  navigate("other");
  expect(input()).not.toBe(draft);
  expect(input()).toHaveValue("");

  navigate(null);
  const fresh = input();
  fireEvent.change(fresh, { target: { value: "下一份草稿" } });
  navigate("created");
  expect(input()).not.toBe(fresh);
  expect(input()).toHaveValue("");
});

it.each([null, "other"])("已分配会话转到 %s 时重新挂载", (next) => {
  const navigate = openChat();
  assign();
  navigate("created");
  const current = input();
  fireEvent.change(current, { target: { value: "只留在当前会话" } });
  navigate(next);
  expect(input()).not.toBe(current);
  expect(input()).toHaveValue("");
});

it("直接打开历史会话后切到其他会话，重新挂载输入框", () => {
  const navigate = openChat("history-a");
  const first = input();
  fireEvent.change(first, { target: { value: "历史会话的追问" } });
  navigate("history-b");
  expect(input()).not.toBe(first);
  expect(input()).toHaveValue("");
});
