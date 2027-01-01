import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import ChatDocumentPicker from "@/features/chat/components/ChatDocumentPicker";
import { selectKbDocument } from "@/features/chat/controllers/kb-document-scope";

import { initI18n } from "@/i18n/init";

initI18n("zh");
const path = "练习 #2/题目 & 解析.PDF";
const scope = { kb_name: "试验库", source_path: path, source_hash: "8".repeat(64) };
const files = [
  { name: path, type: "file" }, { name: path, type: "file" },
  { name: "目录.pdf", type: "folder" }, { name: "../题.pdf", type: "file" },
  { name: "文本.txt", type: "file" },
];

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

async function show(lookup: (signal: AbortSignal) => Promise<Response>) {
  const onChange = vi.fn();
  const onError = vi.fn();
  vi.stubGlobal("fetch", async (url: string, options: RequestInit) => {
    const parsed = new URL(url, window.location.origin);
    if (parsed.pathname.endsWith("/files")) return Response.json({ files });
    expect(parsed.searchParams.get("source_path")).toBe(path);
    return lookup(options.signal!);
  });
  const view = render(
    <ChatDocumentPicker libraries={["试验库"]} names={{}} selection={null} invalid=""
      disabled={false} onChange={onChange} onError={onError} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "选择单份 PDF" }));
  const pick = await screen.findByRole("button", { name: path });
  return { ...view, onChange, onError, pick };
}

it("只展示安全且不重复的 PDF 路径，中文、空格、井号和 & 在版本请求中保持原样", async () => {
  const { pick, onChange } = await show(async () => Response.json(scope));
  expect(screen.queryAllByRole("button", { name: /\.pdf$/i })).toEqual([pick]);
  await act(async () => { fireEvent.click(pick); });
  expect(onChange).toHaveBeenCalledWith(scope);
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("核验中关闭会实际中止请求，迟到的成功结果不能改变范围", async () => {
  let complete!: (value: Response) => void;
  let signal!: AbortSignal;
  const { pick, onChange, onError } = await show(abort => {
    signal = abort;
    return new Promise(resolve => { complete = resolve; });
  });
  await act(async () => { fireEvent.click(pick); });
  fireEvent.click(screen.getByRole("button", { name: "关闭文件选择" }));
  expect(signal.aborted).toBe(true);
  expect(onError).toHaveBeenCalledWith(expect.stringContaining("取消核验"));
  await act(async () => { complete(Response.json(scope)); });
  expect(onChange).not.toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("超时后解除按钮锁定，不采用旧版本，刷新可重新选择", async () => {
  let attempts = 0;
  const { pick, onChange, onError } = await show(signal => {
    if (++attempts > 1) return Promise.resolve(Response.json(scope));
    return new Promise((_, reject) => signal.addEventListener("abort", () => reject(signal.reason)));
  });
  vi.useFakeTimers();
  await act(async () => { fireEvent.click(pick); });
  expect(pick).toBeDisabled();
  await act(async () => { await vi.advanceTimersByTimeAsync(20_001); });
  expect(pick).toBeEnabled();
  expect(onChange).not.toHaveBeenCalled();
  expect(onError).toHaveBeenCalledWith(expect.stringContaining("核验超时"));
  vi.useRealTimers();
  fireEvent.click(screen.getByRole("button", { name: "刷新文件列表" }));
  const retry = await screen.findByRole("button", { name: path });
  await act(async () => { fireEvent.click(retry); });
  expect(onChange).toHaveBeenCalledWith(scope);
});

it.each([{ kb_name: "别的库" }, { source_path: "其他.pdf" }, { source_hash: "unknown" }])(
  "拒绝接口返回的错误版本信息 %o", async fields => {
    vi.stubGlobal("fetch", async () => Response.json({ ...scope, ...fields }));
    await expect(selectKbDocument(scope.kb_name, path)).rejects.toThrow("重新选择");
  },
);
