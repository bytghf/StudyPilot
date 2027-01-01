"use client";

import { useCallback, useEffect, useState } from "react";
import { BookOpen, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { KbDocumentScope, PdfTextSelection } from "@/contracts/generated/turn-protocol";
import { kbPageTarget } from "@/lib/chat-file-link";
import { PdfPageControls, requestVerifiedPage, type PdfPosition, type PdfResult } from "@/components/chat/VerifiedPdfPage";
import { isPdfPath } from "../controllers/kb-document-scope";
import { isPdfSelection, type PdfSelection, type SelectionDraft } from "../model/pdf-selection";
import PdfSelectionArea from "./PdfSelectionArea";

function fileUrl(scope: KbDocumentScope) {
  const path = scope.source_path.split("/").map(encodeURIComponent).join("/");
  return `/api/knowledge-bases/${encodeURIComponent(scope.kb_name)}/files/${path}?source_hash=${encodeURIComponent(scope.source_hash)}`;
}

type Reading = PdfPosition & {
  owner: string;
  file: string;
  open: boolean;
  revision: number;
  source?: { page: number; review: boolean; marker?: PdfSelection };
};

// 阅读页是会话内的视图状态。问答仍按整份文件的版本发出，不把翻页写入请求。
export function useChatPdfReader(owner: string, selected: KbDocumentScope | null, hideViewer: () => void, turn = owner, textOnly = false) {
  const [reading, setReading] = useState<Reading | null>(null);
  const file = selected && isPdfPath(selected.source_path) ? fileUrl(selected) : null;
  const current = reading?.owner === owner && reading.file === file ? reading : null;
  // Only keep a file identity and page number per open tab. The PDF and
  // its authorization are checked again whenever a tab becomes active.
  type PageTab = { id: string; scope: KbDocumentScope; page: number; total?: number };
  const [desk, setDesk] = useState<{ owner: string; tabs: PageTab[] }>({ owner, tabs: [] });
  if (desk.owner !== owner) setDesk({ owner, tabs: [] });
  const tabs = desk.owner === owner ? desk.tabs : [];
  useEffect(() => {
    if (!current?.open || !selected || !file) return;
    setDesk(prev => {
      if (prev.owner !== owner) return prev;
      const tab = { id: file, scope: selected, page: current.page, total: current.total };
      const prior = prev.tabs.find(item => item.id === file);
      if (prior && prior.page === tab.page && prior.total === tab.total) return prev;
      return { owner, tabs: prior ? prev.tabs.map(item => item.id === file ? tab : item) : [...prev.tabs, tab] };
    });
  }, [owner, file, selected, current]);
  const closeReader = () => {
    if (current) setReading({ ...current, open: false });
  };
  const forget = (id: string) => {
    setDesk(prev => ({ ...prev, tabs: prev.tabs.filter(tab => tab.id !== id) }));
    if (id === file) closeReader();
  };
  const draftKey = JSON.stringify([owner, file, turn]);
  const [pending, setPending] = useState<{ key: string; draft: SelectionDraft } | null>(null);
  if (pending && pending.key !== draftKey) setPending(null);
  const draft = pending?.key === draftKey ? pending.draft : null;
  const change = useCallback((next: SelectionDraft | null) => {
    setPending(next ? { key: draftKey, draft: next } : null);
  }, [draftKey]);
  const reject = useCallback(() => {
    setPending(prev => prev ? { key: prev.key, draft: {
      status: "invalid", error: "无法核实原页或选区，请重新选择 PDF。",
    } } : prev);
  }, []);
  const invalidate = useCallback(() => {
    reject();
    setReading(prev => prev?.owner === owner && prev.file === file ? null : prev);
    setDesk(prev => ({ ...prev, tabs: prev.tabs.filter(tab => tab.id !== file) }));
  }, [reject, file, owner]);
  const select = useCallback((scope: KbDocumentScope | null) => {
    setPending(null);
    if (!scope || !isPdfPath(scope.source_path)) {
      setReading(null);
      setDesk({ owner, tabs: [] });
      return;
    }
    hideViewer();
    const url = fileUrl(scope);
    const parked = tabs.find(tab => tab.id === url);
    setReading(prev => ({
      owner, file: url, open: true, page: parked?.page ?? 1, revision: (prev?.revision ?? 0) + 1,
      total: parked?.total ?? (prev?.owner === owner && prev.file === url ? prev.total : undefined),
    }));
  }, [owner, hideViewer, tabs]);

  const reuseText = (selection: PdfTextSelection) => {
    if (!file || draft) return;
    hideViewer();
    change({ status: "choosing", kind: "text", page: selection.page, reuse: selection });
    // 重新读取并核对原页。仅复用码点区间，不读取历史消息中的文字。
    setReading({ owner, file, open: true, page: selection.page, total: current?.total,
      revision: (current?.revision ?? 0) + 1 });
  };

  const openCitation = useCallback((url?: string, selection?: PdfSelection) => {
    const target = kbPageTarget(url);
    if (!file || !url || !target || target.url !== kbPageTarget(file + "#page=" + target.page)?.url) return false;
    hideViewer();
    const review = new URL(url, window.location.origin).searchParams.get("review") === "1";
    const marker = !review && isPdfSelection(selection) && selection.page === target.page ? selection : undefined;
    setReading(prev => ({
      owner, file, open: true, page: target.page, source: { page: target.page, review, marker },
      total: prev?.owner === owner && prev.file === file ? prev.total : undefined,
      revision: (prev?.revision ?? 0) + 1,
    }));
    return true;
  }, [owner, file, hideViewer]);

  const rememberTotal = useCallback((total: number) => {
    setReading(prev => prev?.owner === owner && prev.file === file && prev.total === undefined
      ? { ...prev, total } : prev);
  }, [owner, file]);
  const move = useCallback((page: number, total?: number) => {
    setReading(prev => prev?.owner === owner && prev.file === file
      ? { ...prev, page, total: prev.total ?? total, revision: prev.revision + 1 } : prev);
  }, [owner, file]);
  const reopen = () => {
    if (!current) return select(selected);
    hideViewer();
    setReading({ ...current, open: true, revision: current.revision + 1 });
  };
  return {
    select, openCitation, reopen, reuseText, draft, change, invalidate, page: current?.page,
    tabs, file, forget, closeReader,
    panel: current?.open && selected ? (
      <ChatPdfReader
        key={JSON.stringify([owner, file, current.revision])}
        filename={selected.source_path}
        reading={current}
        textOnly={textOnly}
        draft={draft}
        change={change}
        invalidate={invalidate}
        reject={reject}
        rememberTotal={rememberTotal}
        move={move}
        onClose={closeReader}
      />
    ) : null,
  };
}

function ChatPdfReader({ filename, textOnly, reading, rememberTotal, move, onClose, draft, change, invalidate, reject }: {
  filename: string;
  textOnly: boolean;
  reading: Reading;
  draft: SelectionDraft | null;
  change: (draft: SelectionDraft | null) => void;
  invalidate: () => void;
  reject: () => void;
  rememberTotal: (total: number) => void;
  move: (page: number, total?: number) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [result, setResult] = useState<PdfResult>();
  const { file, page, source } = reading;
  // 每次定位由 revision 重新挂载。保留请求开始时的总页数，首读回填不会触发重复请求。
  const [total] = useState(reading.total);
  useEffect(() => {
    // 原始引用越界不能用末页替代。旧服务缺页数时，只在主动翻页后探知末页。
    const target = kbPageTarget(file + "#page=" + page);
    return requestVerifiedPage(target, page === source?.page && !total ? undefined : { page, total },
      !!source?.review, next => {
        if (total === undefined && next.available && next.pagePreview.total !== undefined) {
          rememberTotal(next.pagePreview.total);
        }
        if (!next.available) reject();
        setResult(next);
      }, last => move(last, last));
  }, [file, page, source, total, move, rememberTotal, reject]);

  const preview = result?.available ? result.pagePreview : null;
  const label = t("Page {{page}}", { page });
  const button = "shrink-0 rounded-md px-2 py-1.5 text-xs text-[var(--primary)] hover:bg-[var(--muted)] focus-visible:outline-2";
  return (
    <aside
      aria-label={t("阅读原文")} data-kb-page-open="true"
      className="flex h-full min-h-0 min-w-0 flex-col border-t border-[var(--border)] bg-[var(--background)]"
    >
      <header className="flex shrink-0 items-center gap-2 border-b border-[var(--border)] px-3 py-2">
        <BookOpen size={17} className="shrink-0 text-[var(--primary)]" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-sm font-medium" title={filename}>{filename}</h2>
          <p className="text-xs text-[var(--muted-foreground)]" aria-live="polite">
            {source?.page === page ? (source.review ? t("核对原页") : t("引用原页")) : t("正在阅读")}
            {` · PDF ${label}`}
            {preview?.total && t(" / 共 {{count}} 页", { count: preview.total })}
          </p>
        </div>
        {source && source.page !== page && (
          <button type="button" className={button} onClick={() => move(source.page, preview?.total)}>
            {source.review ? t("返回核对原页") : t("返回引用原页")}
          </button>
        )}
        <button type="button" className={button} aria-label={t("关闭阅读器")} title={t("关闭阅读器")} onClick={onClose}>
          <X size={17} aria-hidden="true" />
        </button>
      </header>
      {preview && <PdfPageControls reading={preview} onReadPage={next => move(next, preview.total)} />}
      {preview ? (
        <PdfSelectionArea
          file={file} page={page} total={preview.total} image={preview.image} alt={`${filename} PDF ${label}`}
          marker={page === source?.page ? source.marker : undefined}
          textOnly={textOnly} draft={draft} change={change} invalidate={invalidate} onClose={onClose}
          onImageError={() => {
            reject();
            setResult({ available: false, failure: t("原页图片无法显示，请重试。") });
          }}
        />
      ) : (
        <div className="min-h-0 flex-1 overflow-auto bg-[var(--muted)]/40 p-2">
          <div role="status" className="flex h-full flex-col items-center justify-center gap-2 px-4 text-center text-sm">
            {result && !result.available ? result.failure : t("正在核对原页…")}
            {result && <button type="button" className={button} onClick={() => move(page, reading.total)}>{t("重新读取")}</button>}
          </div>
        </div>
      )}
    </aside>
  );
}
