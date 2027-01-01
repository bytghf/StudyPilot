import { act, renderHook } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  ChatStateAdapterProvider, useChatStateAdapter,
} from "@/features/chat/ChatStateAdapter";
import { buildStartTurnInput } from "@/features/chat/controllers/buildStartTurnInput";
import { getKnowledgeBaseDocumentScope } from "@/features/knowledge/api/client";
import { initI18n } from "@/i18n/init";
import { notify } from "@/lib/notifications";
import { readFailedSubmissions, storeFailedSubmission } from "@/lib/failed-submissions";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";

initI18n("zh");
const scope = { kb_name: "示例库", source_path: "合成/练习.pdf", source_hash: "a".repeat(64) };
const changed = { ...scope, source_hash: "b".repeat(64) };
const snapshot = {
  content: "旧问题", capability: "chat", language: "zh", enabledTools: [],
  knowledgeBases: [scope.kb_name], kbDocumentScope: scope,
};
const sent = vi.hoisted(() => vi.fn());
vi.mock("@/features/chat/transport/UnifiedTurnClient", () => ({
  UnifiedTurnClient: class {
    connected = true;
    connect() {}
    disconnect() {}
    setResumeState() {}
    send = sent;
    sendAwaitingAck = sent;
  },
}));
vi.mock("@/features/knowledge/api/client", () => ({ getKnowledgeBaseDocumentScope: vi.fn() }));
vi.mock("@/lib/notifications", () => ({ notify: vi.fn() }));
vi.mock("@/lib/session-api", () => ({
  getSession: async (id: string) => ({
    id, session_id: id, title: "测试", created_at: 1, updated_at: 2, status: "completed",
    preferences: { knowledge_bases: ["另一库"] },
    messages: [
      { id: 1, session_id: id, parent_message_id: null, role: "user",
        content: snapshot.content, created_at: 1, events: [], attachments: [],
        metadata: { request_snapshot: id === "s1" ? snapshot : {
          content: "旧问题", capability: "chat", knowledgeBases: id === "empty" ? null : ["库甲", "库乙"],
        } } },
      { id: 2, session_id: id, parent_message_id: 1, role: "assistant",
        content: "旧答复", created_at: 2, events: [], attachments: [] },
    ],
  }),
  getMessageTrace: async () => ({ events: [], total: 0 }),
}));

const lookup = vi.mocked(getKnowledgeBaseDocumentScope);
function setup() {
  const { result } = renderHook(useChatStateAdapter, { wrapper: ChatStateAdapterProvider });
  return result;
}

beforeEach(() => {
  updateRecoveryPrincipal({ enabled: false, authenticated: true });
  localStorage.clear();
  sessionStorage.clear();
  vi.clearAllMocks();
  lookup.mockResolvedValue(scope);
  sent.mockResolvedValue(true);
});

describe("单文件提问与回放", () => {
  it("仅在协议顶层发送原始路径和版本，普通整库提问不附带限定", () => {
    const base = { content: "题目", knowledgeBases: [scope.kb_name], autoRoute: true };
    expect(buildStartTurnInput(base)).not.toHaveProperty("kb_document_scope");
    const command = buildStartTurnInput({ ...base, kbDocumentScope: scope });
    expect(command).toMatchObject({ kb_document_scope: scope, auto_route: false });
    expect(command.config).not.toHaveProperty("kb_document_scope");
    expect(() => buildStartTurnInput({ ...base, capabilityConfig: { kb_document_scope: scope } })).toThrow();
    expect(() => buildStartTurnInput({ ...base, kbDocumentScope: scope, knowledgeBases: [] })).toThrow();
  });

  it.each(["empty", "ordinary"])("无文件限定的旧快照可重发（%s）", async (id) => {
    const chat = setup();
    await act(async () => { await chat.current.loadSession(id); });
    await act(async () => { expect(await chat.current.editMessage(1, "改写")).toBe(true); });
    expect(lookup).not.toHaveBeenCalled();
    const command = sent.mock.calls[0][0];
    expect(command.knowledge_bases).toEqual(id === "empty" ? [] : ["库甲", "库乙"]);
    expect(command).not.toHaveProperty("kb_document_scope");
  });

  it("首问校验后才提交，并在用户气泡中保留同一份限定", async () => {
    const chat = setup();
    act(() => { chat.current.newSession({ knowledgeBases: ["另一库", scope.kb_name] }); });
    await act(async () => {
      expect(await chat.current.sendMessage("新问题", undefined, { auto_route: true },
        undefined, undefined, { kbDocumentScope: scope })).toBe(true);
    });
    expect(lookup).toHaveBeenCalledWith(scope.kb_name, scope.source_path, expect.any(AbortSignal));
    expect(sent).toHaveBeenCalledWith(expect.objectContaining({
      type: "start_turn", kb_document_scope: scope, auto_route: false, content: "新问题",
    }));
    expect(chat.current.state.messages[0]?.requestSnapshot?.kbDocumentScope).toEqual(scope);
  });

  it("复核发现旧版本或已取消选择时不提交消息", async () => {
    const chat = setup();
    act(() => { chat.current.newSession({ knowledgeBases: [scope.kb_name] }); });
    lookup.mockResolvedValueOnce(changed);
    await act(async () => {
      expect(await chat.current.sendMessage("问题", undefined, undefined, undefined, undefined,
        { kbDocumentScope: scope })).toBe(false);
      expect(await chat.current.sendMessage("问题", undefined, undefined, undefined, undefined,
        { kbDocumentScope: scope, isKbDocumentScopeCurrent: () => false })).toBe(false);
    });
    expect(notify).toHaveBeenCalledWith("文件版本或访问权限已变化，请重新选择 PDF。", { tone: "error" });
    expect(chat.current.state.messages).toHaveLength(0);
    expect(sent).not.toHaveBeenCalled();
  });

  it("复核期间切走会话时不得串发", async () => {
    const chat = setup();
    act(() => { chat.current.newSession({ knowledgeBases: [scope.kb_name] }); });
    let release!: (doc: typeof scope) => void;
    lookup.mockReturnValueOnce(new Promise(resolve => { release = resolve; }));
    const result = chat.current.sendMessage("问题", undefined, undefined, undefined, undefined,
      { kbDocumentScope: scope });
    act(() => { chat.current.newSession(); });
    release(scope);
    expect(await result).toBe(false);
    expect(sent).not.toHaveBeenCalled();
  });

  it("历史提问编辑时仍使用原文件与原库", async () => {
    const chat = setup();
    await act(async () => { await chat.current.loadSession("s1"); });
    expect(chat.current.state.messages[0].requestSnapshot?.kbDocumentScope).toEqual(scope);
    await act(async () => { expect(await chat.current.editMessage(1, "修订")).toBe(true); });
    expect(sent).toHaveBeenCalledWith(expect.objectContaining({
      type: "start_turn", kb_document_scope: scope, knowledge_bases: [scope.kb_name], content: "修订",
    }));
  });

  it("重新生成校验失败保留原答复，成功时带原文件约束", async () => {
    const chat = setup();
    await act(async () => { await chat.current.loadSession("s1"); });
    lookup.mockResolvedValueOnce(changed);
    await act(async () => { await chat.current.regenerateLastMessage(); });
    expect(sent).not.toHaveBeenCalled();
    expect(chat.current.state.messages.at(-1)?.content).toBe("旧答复");
    await act(async () => { await chat.current.regenerateLastMessage(); });
    expect(sent).toHaveBeenCalledWith(expect.objectContaining({
      type: "regenerate", session_id: "s1", overrides: expect.objectContaining({ kb_document_scope: scope }),
    }));
  });

  it.each([
    { kind: "text", page: 1, start: 0, end: 3001 },
    { kind: "text", page: 0, start: 3, end: 3 },
    { kind: "text", page: 2, start: 0, end: 1, text: "禁止附带正文" },
    { kind: "region", page: 1, rect: [0.5, 0, 0.2, 1] },
    { kind: "region", page: 1, rect: [0, 0, 0.5, 1], image: "禁止附带图像" },
    { kind: "region", page: 1, rect: [0, 0, 1, 1.1] },
    { kind: "region", page: 1, rect: [0, 0, NaN, 1] },
  ])("拒绝非法选区或夹带内容", selection => {
    expect(() => buildStartTurnInput({ content: "解释", knowledgeBases: [scope.kb_name],
      kbDocumentScope: { ...scope, selection } as typeof scope })).toThrow();
  });

  it("重试的选区与原快照不符时禁止更改选区或按整份发送", async () => {
    const chat = setup();
    const text = { ...scope, selection: { kind: "text" as const, page: 1, start: 0, end: 2 } };
    const command = buildStartTurnInput({ content: "离线", knowledgeBases: [scope.kb_name],
      kbDocumentScope: { ...text, selection: { ...text.selection, end: 3 } }, clientSubmissionId: "original", sessionId: "s1" });
    storeFailedSubmission("s1", {
      content: "离线", capability: "chat", submissionId: "original",
      requestSnapshot: { ...snapshot, kbDocumentScope: text, content: "离线", submissionRequest: command },
    });
    await act(async () => { await chat.current.loadSession("s1"); });
    const id = chat.current.state.messages.find(m => m.failedSubmission)?.id;
    expect(typeof id).toBe("number");
    await act(async () => { expect(await chat.current.retryFailedSubmission(Number(id))).toBe(false); });
    expect(sent).not.toHaveBeenCalled();
  });

  it("离线重试需复核，原文件不可用时保留草稿，再次提交沿用原编号和版本", async () => {
    const chat = setup();
    const command = buildStartTurnInput({ content: "离线", knowledgeBases: [scope.kb_name],
      kbDocumentScope: scope, clientSubmissionId: "original", sessionId: "s1" });
    storeFailedSubmission("s1", {
      content: "离线", capability: "chat", submissionId: "original",
      requestSnapshot: { ...snapshot, content: "离线", submissionRequest: command },
    });
    await act(async () => { await chat.current.loadSession("s1"); });
    const id = chat.current.state.messages.find(m => m.failedSubmission)?.id;
    expect(typeof id).toBe("number");
    lookup.mockRejectedValueOnce(new Error("403"));
    await act(async () => { expect(await chat.current.retryFailedSubmission(Number(id))).toBe(false); });
    expect(sent).not.toHaveBeenCalled();
    expect(chat.current.state.messages.find(m => m.id === id)?.failedSubmission).toBe(true);
    expect(readFailedSubmissions("s1")[0]?.submissionId).toBe("original");
    await act(async () => { expect(await chat.current.retryFailedSubmission(Number(id))).toBe(true); });
    expect(sent).toHaveBeenCalledWith(command);
  });
});
