import { fireEvent, render, screen, within } from "@testing-library/react";
import { useRef } from "react";
import { afterEach, expect, it, vi } from "vitest";
import SessionViewerPanel, {
  type SessionViewerPanelHandle,
} from "@/components/chat/home/SessionViewerPanel";
import { ChatMessageList } from "@/features/chat/messages";
import { useChatPdfReader } from "@/features/chat/components/ChatPdfReader";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { compactTracePreview } from "@/features/chat/trace/memory";
import { getKnowledgeBaseDocumentScope } from "@/features/knowledge/api/client";
import { ensureLanguage, initI18n } from "@/i18n/init";
import { buildSessionActivity } from "@/lib/session-activity";

vi.mock("@/components/tasks/TaskPanelSection", () => ({ default: () => null }));
vi.mock("@/hooks/usePartnerRoster", () => ({
  usePartner: () => undefined,
  usePartnerRoster: () => ({ partners: [], loading: false, error: false }),
}));
vi.mock("@/hooks/usePartnerGroups", () => ({
  usePartnerGroups: () => ({ groups: [], loading: false, error: false }),
}));
const i18n = initI18n("zh");
await ensureLanguage("zh");
await i18n.changeLanguage("zh");
afterEach(() => vi.unstubAllGlobals());

const scope = {
  kb_name: "account:kb:数学",
  source_path: "讲义/第 1 册 #2.pdf",
  source_hash: "a".repeat(64),
};
const row = {
  type: "rag",
  kb_name: scope.kb_name,
  document_key: scope.source_path,
  source_digest: scope.source_hash,
  page_index: 0, page: "", page_label: "封面",
  source: "C:/user/private/unsafe.pdf",
  url: "https://invalid.example/other.pdf",
};
function sources(...rows: unknown[]): StreamEvent {
  return { timestamp: 1, type: "sources", source: "chat", stage: "responding", content: "",
    metadata: { sources: rows } };
}

function Chat({ events, readerSession }: { events: StreamEvent[]; readerSession?: string }) {
  const viewer = useRef<SessionViewerPanelHandle>(null);
  const reader = useChatPdfReader(readerSession ?? "", readerSession ? scope : null, () => {});
  return (
    <>
      {reader.panel}
      <ChatMessageList
        messages={[
          { id: 1, role: "user", content: "请解释例题" },
          { id: 2, role: "assistant", capability: "chat", content: "先求交点。", events },
        ]}
        onPreviewAttachment={(file) => {
          if (!reader.openCitation(file.url, file.readerSelection)) viewer.current?.openFileTab(file);
        }}
        isStreaming={false}
        onCopyAssistantMessage={vi.fn()}
        onRegenerateMessage={vi.fn()}
      />
      <SessionViewerPanel ref={viewer} open sessionId="session-files"
        activity={buildSessionActivity([])} onClose={vi.fn()} onAutoOpen={() => {}} />
    </>
  );
}

it.each(["text", "region", "invalid", "outside"])("restores only verified read-only %s markers", async kind => {
  const marker = kind === "region" ? { kind, page: 2, rect: [0.1, 0.2, 0.4, 0.6] } :
    { kind: "text", page: kind === "invalid" ? 1 : 2, start: 1, end: kind === "outside" ? 99 : 4 };
  const event = sources({
    type: "rag", kb_name: scope.kb_name, reader_selection: marker,
    source_ref: { kb_ref: scope.kb_name, document_key: scope.source_path, source_digest: scope.source_hash, page_index: 1 },
  });
  const headers = { "x-source-document-id": scope.source_hash, "x-source-page-count": "2" };
  const text = vi.fn(async () => Response.json({
    source_hash: scope.source_hash, page: 2, page_count: 2,
    lines: [{ text: "😀示例题内容", rect: [0, 0, 0.8, 0.3] }],
  }, { headers }));
  vi.stubGlobal("fetch", (input: string) => {
    if (String(input).includes("/source-text?")) return text();
    if (String(input).includes("/source-page?")) return Promise.resolve(new Response(new Uint8Array([1]), {
      headers: { ...headers, "content-type": "image/png" },
    }));
    return Promise.resolve(Response.json({}));
  });
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:selection";
    static revokeObjectURL = vi.fn();
  });
  const compact = compactTracePreview([event]).events;
  const { container } = render(<Chat events={compact} readerSession="scope" />);
  fireEvent.click(within(screen.getByRole("region", { name: "PDF 来源" })).getByRole("link"));
  expect(await screen.findByRole("img", { name: /PDF 第 2 页/ })).toBeVisible();
  if (kind === "region") expect(await screen.findByText(/引用区域/)).toBeVisible();
  if (kind === "text") expect((await screen.findByText("示例题")).tagName).toBe("MARK");
  if (kind === "outside") expect(await screen.findByText(/无法核对文字位置/)).toBeVisible();
  if (kind === "invalid" || kind === "region") expect(text).not.toHaveBeenCalled();
  if (kind !== "text") expect(container.querySelector("mark")).toBeNull();
  expect(screen.queryByRole("button", { name: "确认选区" })).toBeNull();
  expect(screen.queryByRole("button", { name: "取消选择" })).toBeNull();
});

it("selects one relative path, never caches it, and rejects a mismatched server response", async () => {
  const get = vi.fn()
    .mockResolvedValueOnce(Response.json(scope))
    .mockResolvedValueOnce(Response.json({ ...scope, source_path: "另一本.pdf" }));
  vi.stubGlobal("fetch", get);
  expect(await getKnowledgeBaseDocumentScope(scope.kb_name, scope.source_path)).toEqual(scope);
  const url = new URL(get.mock.calls[0][0], location.origin);
  expect(url.pathname).toBe("/api/knowledge-bases/" + encodeURIComponent(scope.kb_name) + "/document-scope");
  expect(url.searchParams.get("source_path")).toBe(scope.source_path);
  expect(get.mock.calls[0][1].cache).toBe("no-store");
  await expect(getKnowledgeBaseDocumentScope(scope.kb_name, scope.source_path)).rejects.toThrow("重新选择");
  expect(get).toHaveBeenCalledTimes(2);
});

it("opens physical page 2 from a structured text citation after trace compaction", async () => {
  const get = vi.fn().mockResolvedValueOnce(new Response(new Uint8Array([1]), {
    headers: { "content-type": "image/png", "x-source-document-id": scope.source_hash },
  })).mockResolvedValueOnce(Response.json({ detail: "The source changed" }, { status: 422 }));
  vi.stubGlobal("fetch", (input: string) => String(input).includes("/source-page?")
    ? get(input)
    : Promise.resolve(Response.json({})));
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:page";
    static revokeObjectURL = vi.fn();
  });
  const event = sources(row, { ...row, page_index: 1, page_label: "i", page: 88 }, row);
  const { rerender } = render(<Chat events={[event]} />);
  const links = () => within(screen.getByRole("region", { name: "PDF 来源" })).getAllByRole("link");
  expect(links().map((link) => link.textContent)).toEqual(
    [1, 2].map((n) => scope.source_path + " · 第 " + n + " 页"),
  );
  rerender(<Chat events={compactTracePreview([event, event]).events} />);
  expect(links()).toHaveLength(2);
  const href = new URL((links()[1] as HTMLAnchorElement).href);
  expect(href.origin).toBe(location.origin);
  expect(href.hash).toBe("#page=2");
  expect(href.searchParams.get("source_hash")).toBe(scope.source_hash);
  fireEvent.click(links()[1]);
  expect(get).toHaveBeenCalledOnce();
  expect(await screen.findByRole("img", { name: /第 1 册 #2\.pdf PDF 第\s*2\s*页/ })).toBeVisible();
  const preview = new URL(get.mock.calls[0][0], location.origin);
  expect(preview.pathname).toBe("/api/knowledge-bases/" + encodeURIComponent(scope.kb_name) + "/source-page");
  expect(preview.searchParams.get("source_path")).toBe(scope.source_path);
  expect(preview.searchParams.get("page")).toBe("2");
  expect(preview.searchParams.get("source_hash")).toBe(scope.source_hash);
  fireEvent.click(links()[1]);
  expect(await screen.findByText(/原件已更换或移除/)).toBeVisible();
  expect(screen.queryByRole("img", { name: /PDF 第 2 页/ })).toBeNull();
});

it("never invents a page or follows a path, conflicting version, or rejected evidence", () => {
  const event = sources({ ...row, page_index: undefined, page: 5, page_label: "11" },
    { ...row, source_digest: "" }, { ...row, page_index: -1 },
    { ...row, document_key: "../private.pdf" }, { ...row, exercise_incomplete: true });
  const { rerender } = render(<Chat events={[event]} />);
  expect(screen.getByText(/无法核实版本或页码/)).toBeVisible();
  expect(document.querySelector("[data-chat-file-link]")).toBeNull();
  rerender(<Chat events={[sources(row, { ...row, source_digest: "b".repeat(64) })]} />);
  expect(document.querySelector("[data-chat-file-link]")).toBeNull();
  rerender(<Chat events={[sources(row), { ...event, metadata: { trace_kind: "insufficient_evidence" } }]} />);
  expect(screen.queryByRole("region", { name: "PDF 来源" })).toBeNull();
});

function notice(review: unknown): StreamEvent {
  return { type: "content", source: "chat", stage: "responding", timestamp: 1, content: "缺少题目条件。",
    metadata: { trace_kind: "insufficient_evidence", review_pages: review } };
}

const locator = {
  kb_name: scope.kb_name, document_key: scope.source_path,
  source_digest: scope.source_hash, page_indices: [1],
};

it("holds the first verified count across citations, without requesting a known invalid page", async () => {
  const page = (count: string) => new Response(new Uint8Array([1]), {
    headers: { "content-type": "image/png", "x-source-document-id": scope.source_hash, "x-source-page-count": count },
  });
  const get = vi.fn().mockResolvedValueOnce(page("3")).mockResolvedValueOnce(page("5"));
  vi.stubGlobal("fetch", (input: string) => String(input).includes("/source-page?")
    ? get(input) : Promise.resolve(Response.json({})));
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:first";
    static revokeObjectURL = vi.fn();
  });
  render(<Chat events={[sources(row, { ...row, page_index: 1 }, { ...row, page_index: 3 })]} readerSession="one" />);
  const links = within(screen.getByRole("region", { name: "PDF 来源" })).getAllByRole("link");
  fireEvent.click(links[0]);
  expect(await screen.findByText(/共 3 页/)).toBeVisible();
  fireEvent.click(links[2]);
  expect(await screen.findByText(/页码超出 PDF 范围/)).toBeVisible();
  expect(get).toHaveBeenCalledOnce();
  fireEvent.click(links[1]);
  expect(await screen.findByText(/页码与资料不符/)).toBeVisible();
  expect(get).toHaveBeenCalledTimes(2);
  expect(screen.queryByRole("img", { name: /PDF 第/ })).toBeNull();
});

it.each([false, true])("keeps verified count on return from a failed or pending page", async pending => {
  const page = (total: string) => new Response(new Uint8Array([1]), {
    headers: { "content-type": "image/png", "x-source-document-id": scope.source_hash, "x-source-page-count": total },
  });
  let finish!: (response: Response) => void;
  const get = vi.fn()
    .mockResolvedValueOnce(page("3"))
    .mockImplementationOnce(() => pending ? new Promise<Response>(resolve => { finish = resolve; }) : new Response(null, { status: 503 }))
    .mockResolvedValueOnce(page("5"));
  vi.stubGlobal("fetch", (input: string) => String(input).includes("/source-page?")
    ? get(input) : Promise.resolve(Response.json({})));
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:review";
    static revokeObjectURL = vi.fn();
  });
  render(<Chat events={[notice(locator)]} readerSession="one" />);
  fireEvent.click(within(screen.getByRole("region", { name: "核对原页" })).getByRole("link"));
  expect(await screen.findByText(/共 3 页/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  if (!pending) expect(await screen.findByText(/无法读取原页/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "返回核对原页" }));
  if (pending) finish(page("3"));
  expect(await screen.findByText(/页码与资料不符/)).toBeVisible();
  expect(get).toHaveBeenCalledTimes(3);
  expect(screen.queryByRole("img", { name: /PDF 第/ })).toBeNull();
});

it.each([false, true])("keeps direct PDF source and review pages scoped to the active session", async review => {
  const get = vi.fn<(input: string) => Promise<Response>>(async () => new Response(new Uint8Array([1]), {
    headers: { "content-type": "image/png", "x-source-document-id": scope.source_hash, "x-source-page-count": "2" },
  }));
  vi.stubGlobal("fetch", (input: string) => String(input).includes("/source-page?")
    ? get(input) : Promise.resolve(Response.json({})));
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:reader";
    static revokeObjectURL = revoke;
  });
  const events = [review ? notice(locator) : sources({ ...row, page_index: 1 })];
  const { rerender } = render(<Chat events={events} readerSession="one" />);
  const group = within(screen.getByRole("region", { name: review ? "核对原页" : "PDF 来源" }));
  fireEvent.click(group.getByRole("link"));
  const panel = within(await screen.findByRole("complementary", { name: "阅读原文" }));
  expect(await panel.findByRole("img", { name: /PDF 第 2 页/ })).toBeVisible();
  expect(panel.getByText(review ? /核对原页 · PDF/ : /引用原页 · PDF/)).toBeVisible();
  fireEvent.click(panel.getByRole("button", { name: "上一页" }));
  expect(await screen.findByRole("img", { name: /PDF 第 1 页/ })).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: review ? "返回核对原页" : "返回引用原页" }));
  expect(await screen.findByRole("img", { name: /PDF 第 2 页/ })).toBeVisible();
  expect(get.mock.calls.map(([url]) => new URL(url, location.origin).searchParams.get("page"))).toEqual(["2", "1", "2"]);
  rerender(<Chat events={events} readerSession="two" />);
  expect(screen.queryByRole("complementary", { name: "阅读原文" })).toBeNull();
  expect(revoke).toHaveBeenCalledTimes(3);
});

it("opens only the located review pages after reload and clears the image on revocation or replacement", async () => {
  const request = vi.fn()
    .mockResolvedValueOnce(new Response(new Uint8Array([1]), {
      headers: { "content-type": "image/png", "x-source-document-id": scope.source_hash },
    }))
    .mockResolvedValueOnce(new Response(null, { status: 403 }))
    .mockResolvedValueOnce(Response.json({ detail: "The source changed" }, { status: 422 }));
  vi.stubGlobal("fetch", (input: string) => String(input).includes("/source-page?")
    ? request(input) : Promise.resolve(Response.json({})));
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = () => "blob:review";
    static revokeObjectURL = vi.fn();
  });
  const raw = notice({ ...locator, content: "不能留下正文", url: "https://invalid.example" });
  const events = compactTracePreview([raw]).events;
  expect(events[0].metadata.review_pages).toEqual(locator);
  expect(events[0].content).toBe("");
  render(<Chat events={events} />);
  expect(screen.queryByRole("region", { name: "PDF 来源" })).toBeNull();
  const group = within(screen.getByRole("region", { name: "核对原页" }));
  const link = group.getByRole("link");
  expect(group.getByText(/仅供核对题目条件/)).toBeVisible();
  expect(link.textContent).toContain("第 2 页");
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(link);
  expect(await screen.findByRole("img", { name: /PDF 第\s*2\s*页/ })).toBeVisible();
  expect(screen.getByText(/核对原页 · PDF/)).toBeVisible();
  const page = new URL(request.mock.calls[0][0], location.origin);
  expect(page.pathname).toBe("/api/knowledge-bases/" + encodeURIComponent(scope.kb_name) + "/source-page");
  expect(page.searchParams.get("page")).toBe("2");
  expect(page.searchParams.get("source_path")).toBe(scope.source_path);
  expect(page.searchParams.get("source_hash")).toBe(scope.source_hash);
  fireEvent.click(link);
  expect(await screen.findByText(/当前账号无法查看/)).toBeVisible();
  expect(screen.queryByRole("img", { name: /PDF 第 2 页/ })).toBeNull();
  fireEvent.click(link);
  expect(await screen.findByText(/原件已更换或移除/)).toBeVisible();
  expect(request).toHaveBeenCalledTimes(3);
});

it("offers only verified review pages, with no inferred page or competing citation", () => {
  const live = notice({ ...locator, page_indices: [1, 0, 1] });
  const { rerender } = render(<Chat events={[sources(row), live]} />);
  const region = screen.getByRole("region", { name: "核对原页" });
  expect(within(region).getAllByRole("link").map((link) => link.textContent))
    .toEqual([1, 2].map((n) => scope.source_path + " · 第 " + n + " 页"));
  expect(screen.queryByRole("region", { name: "PDF 来源" })).toBeNull();
  for (const invalid of [
    undefined, { ...locator, document_key: "../secret.pdf" },
    { ...locator, source_digest: "" }, { ...locator, page_indices: [-1] },
    { ...locator, page_indices: [null] }, { ...locator, page_indices: [] },
  ]) {
    rerender(<Chat events={[sources(row), notice(invalid)]} />);
    expect(document.querySelector("[data-chat-file-link]")).toBeNull();
  }
  rerender(<Chat events={[live, notice({ ...locator, source_digest: "b".repeat(64) })]} />);
  expect(document.querySelector("[data-chat-file-link]")).toBeNull();
});
