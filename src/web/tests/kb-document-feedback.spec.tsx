import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, afterEach, expect, it, vi } from "vitest";
import { ChatMessageList } from "@/features/chat/messages";
import { ensureLanguage, initI18n } from "@/i18n/init";

beforeEach(async () => {
  const i18n = initI18n("zh");
  await ensureLanguage("zh");
  await i18n.changeLanguage("zh");
  vi.stubGlobal("fetch", async () => Response.json({}));
});
afterEach(() => vi.unstubAllGlobals());

// From test_kb_document_web.py. Consume the actual source metadata from that
// run, and return the destination passed to the production preview callback.
if (process.env.STUDYPILOT_SOURCE_CASE) {
  it("向预览传递本轮实际检索命中的文件和物理页", async () => {
    const { sources, question } = JSON.parse(process.env.STUDYPILOT_SOURCE_CASE!);
    const preview = vi.fn();
    render(
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: question },
          { id: 2, role: "assistant", capability: "chat", content: "检索结果如下。", events: [{
            type: "sources", source: "chat", stage: "responding", content: "", timestamp: 1,
            metadata: { sources },
          }] },
        ]}
        isStreaming={false}
        onPreviewAttachment={preview}
        onCopyAssistantMessage={async () => undefined}
        onRegenerateMessage={() => undefined}
      />,
    );
    const labels = screen.getAllByRole("link", { name: /数学讲义\.pdf · 第 [23] 页/ });
    expect(labels).toHaveLength(2);
    for (const label of labels) fireEvent.click(label);
    expect(preview).toHaveBeenCalledTimes(2);
    const urls = preview.mock.calls.map(([attachment]) => attachment.url);
    const { writeFileSync } = await import("node:fs");
    const { join } = await import("node:path");
    writeFileSync(join(process.env.DEEPTUTOR_HOME!, "chat-pages01.json"), JSON.stringify(urls), {
      encoding: "utf8", flag: "wx",
    });
  });
}

// Only verify rendering. Deciding which evidence is missing belongs to retrieval.
it.each([
  "未能确定唯一、完整的题目。请指定讲义和页码，或补充题干、续页与解析。",
  "缺少可核验的页表。请补充页表图片或查看原页后再计算。",
])("消息区完整呈现后端的中文补充提示，不添加虚构来源或页码 — %s", async notice => {
  const { container } = render(
    <ChatMessageList
      messages={[
        { id: 1, role: "user", content: "请解释这道题", parentMessageId: null },
        { id: 2, role: "assistant", content: notice, parentMessageId: 1 },
      ]}
      isStreaming={false}
      onCopyAssistantMessage={async () => undefined}
      onRegenerateMessage={() => undefined}
    />,
  );
  expect(await screen.findByText(notice)).toBeVisible();
  expect(container.querySelector("a[href*='source_hash'], a[href*='#page=']")).toBeNull();
});
