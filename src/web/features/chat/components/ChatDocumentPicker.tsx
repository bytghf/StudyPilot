"use client";

import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { BookOpen, ChevronDown, FileText, RefreshCw, Search, X } from "lucide-react";
import { listKnowledgeBaseFiles } from "@/features/knowledge/api/client";
import { isPdfPath, selectKbDocument } from "../controllers/kb-document-scope";
import type { KbDocumentScope } from "@/contracts/generated/turn-protocol";
import type { SelectionDraft } from "../model/pdf-selection";

type Props = {
  hasMessages?: boolean;
  libraries: readonly string[];
  names: Record<string, string>;
  selection: KbDocumentScope | null;
  invalid: string;
  disabled: boolean;
  onChange: (scope: KbDocumentScope | null) => void;
  onRead?: () => void;
  onReuseText?: () => void;
  textOnly?: boolean;
  onPickVision?: () => void;
  visionUnavailable?: boolean;
  draft?: SelectionDraft | null;
  clearDraft?: () => void;
  onError: (message: string) => void;
};

const action = "shrink-0 rounded-lg px-2 py-1.5 text-xs font-medium hover:bg-[var(--muted)] disabled:opacity-50";

function PdfChooser({ libraries, names, selection, onChange, onError, close }:
  Props & { close: () => void }) {
  const { t } = useTranslation();
  const title = useId();
  const dialog = useRef<HTMLDialogElement>(null);
  const pending = useRef<AbortController | null>(null);
  const [kb, setKb] = useState(() =>
    selection && libraries.includes(selection.kb_name) ? selection.kb_name : libraries[0]);
  const [paths, setPaths] = useState<string[] | null>(null);
  const [filter, setFilter] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [refresh, reload] = useState(0);

  useEffect(() => {
    const el = dialog.current!;
    if (el.showModal) el.showModal();
    else el.open = true;
    return () => {
      pending.current?.abort();
      pending.current = null;
      el.close?.();
    };
  }, []);

  useEffect(() => {
    let active = true;
    listKnowledgeBaseFiles(kb, { force: true }).then(files => {
      if (!active) return;
      const pdf = files.filter(file => file.type !== "folder" && isPdfPath(file.name));
      setPaths([...new Set(pdf.map(file => file.name))].sort((a, b) =>
        a.localeCompare(b, "zh-CN", { numeric: true })));
    }).catch(() => {
      if (active) setError("无法读取文件列表，请确认知识库权限后刷新。");
    });
    return () => { active = false; };
  }, [kb, refresh]);

  function dismiss() {
    if (pending.current) {
      pending.current.abort();
      pending.current = null;
      if (!selection) onError("已取消核验，请重新选择 PDF 或明确切回整库。");
    }
    close();
  }

  async function pick(path: string) {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(path);
    setError("");
    try {
      const next = await selectKbDocument(kb, path, controller);
      if (pending.current === controller) {
        pending.current = null;
        onChange(next);
        close();
      }
    } catch {
      if (pending.current === controller) {
        pending.current = null;
        const message = controller.signal.aborted
          ? "文件核验超时，请刷新后重新选择 PDF。"
          : "无法确认文件版本，请检查索引和访问权限后重新选择 PDF。";
        setError(message);
        onError(message);
        setBusy("");
      }
    }
  }

  const matches = paths?.filter(path => path.toLowerCase().includes(filter.trim().toLowerCase()));
  return (
    <dialog ref={dialog} aria-labelledby={title} onCancel={event => {
      event.preventDefault();
      dismiss();
    }} className="fixed inset-0 m-auto w-[min(92vw,32rem)] overflow-hidden rounded-2xl border border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] shadow-xl backdrop:bg-black/35">
      <div className="flex max-h-[80dvh] flex-col gap-3 p-5">
        <div className="flex items-center justify-between gap-2">
          <h2 id={title} className="font-semibold">{t("选择提问文件")}</h2>
          <button type="button" onClick={dismiss} aria-label={t("关闭文件选择")} className={action}>
            <X size={16} />
          </button>
        </div>
        <div className="flex items-center gap-2">
          <select aria-label={t("已选知识库")} value={kb} disabled={!!busy}
            className="min-w-0 flex-1 truncate rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-sm"
            onChange={event => {
              setPaths(null);
              setError("");
              setFilter("");
              setKb(event.target.value);
            }}>
            {libraries.map(id => <option key={id} value={id}>{names[id] || id}</option>)}
          </select>
          <button type="button" className={action} onClick={() => {
            setPaths(null);
            setError("");
            reload(i => i + 1);
          }}
            disabled={!!busy} aria-label={t("刷新文件列表")} title={t("刷新文件列表")}><RefreshCw size={16} /></button>
        </div>
        <label className="flex items-center gap-2 rounded-lg bg-[var(--muted)] px-3 py-2">
          <Search size={15} aria-hidden="true" />
          <input type="search" aria-label={t("搜索 PDF")} placeholder={t("搜索文件名或文件夹")}
            value={filter} onChange={event => setFilter(event.target.value)} disabled={!!busy}
            className="min-w-0 flex-1 bg-transparent text-sm outline-none" />
        </label>
        {error && <p role="alert" className="text-sm text-[var(--destructive)]">{error}</p>}
        {busy && <p role="status" className="break-all text-sm">{t("正在核验 {{file}}…", { file: busy })}</p>}
        {!paths && !error && <p role="status" className="text-sm">{t("正在读取文件列表…")}</p>}
        {matches?.length === 0 && <p className="py-4 text-center text-sm text-[var(--muted-foreground)]">
          {paths?.length ? t("没有匹配的 PDF，请修改搜索内容。") : t("此知识库中暂无 PDF 文件。")}
        </p>}
        <div className="min-h-0 overflow-y-auto">
          {matches?.map(path =>
            <button key={path} type="button" aria-label={path}
              disabled={!!busy} onClick={() => void pick(path)}
              className="flex w-full items-start gap-2 rounded-lg px-2 py-2.5 text-left text-sm hover:bg-[var(--muted)] disabled:opacity-50">
              <FileText size={16} aria-hidden="true" className="mt-0.5 shrink-0" />
              <span className="min-w-0 flex-1 break-all">{path}</span>
              {selection?.kb_name === kb && selection.source_path === path &&
                <span className="shrink-0 text-xs text-[var(--muted-foreground)]">{t("当前文件")}</span>}
            </button>)}
        </div>
        <p className="text-xs leading-5 text-[var(--muted-foreground)]">
          {t("选择后，知识库检索仅使用这份 PDF。后续追问沿用该范围，直到切回整库。云端授权须另行设置。")}
        </p>
      </div>
    </dialog>
  );
}

export default function ChatDocumentPicker(props: Props) {
  const { libraries, names, selection, invalid, disabled, onChange, draft } = props;
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  if (!libraries.length && !selection && !invalid) return null;
  return (
    <div className={`mx-auto mb-1 w-full px-6 text-xs ${props.hasMessages ? "max-w-[960px]" : "max-w-[768px]"}`}>
      <div className="flex flex-wrap items-center gap-1 text-[var(--muted-foreground)]">
        <FileText size={14} aria-hidden="true" />
        {selection ? (
          <span className="min-w-0 flex-1 basis-40 break-all font-medium text-[var(--foreground)]"
            title={(names[selection.kb_name] || selection.kb_name) + " / " + selection.source_path}>
            {t(draft ? "提问文件 · {{library}} / {{file}}" : "提问范围 · 仅使用整份 PDF · {{library}} / {{file}}",
              { library: names[selection.kb_name] || selection.kb_name, file: selection.source_path })}
          </span>
        ) : <span>{invalid ? t("文件限定待确认") : t("检索范围 · 整库")}</span>}
        {selection && props.onReuseText && !invalid && !draft && (
          <button type="button" className={action + " text-[var(--primary)]"} disabled={disabled} onClick={props.onReuseText}>
            {t("沿用上次选区")}
          </button>
        )}
        {selection && props.onRead && !invalid && (
          <button type="button" className={action + " inline-flex items-center gap-1 text-[var(--primary)]"} onClick={props.onRead}>
            <BookOpen size={13} aria-hidden="true" />{t("阅读原文")}
          </button>
        )}
        {libraries.length > 0 && <button type="button" className={action + " inline-flex items-center gap-1 text-[var(--foreground)]"}
          disabled={disabled} onClick={() => setOpen(true)}>
          {selection ? t("再开课件") : t("选择单份 PDF")}<ChevronDown size={13} aria-hidden="true" />
        </button>}
        {(selection || invalid) && <button type="button" disabled={disabled} className={action}
          onClick={() => onChange(null)}>{libraries.length ? t("切回整库") : t("取消文件限定")}</button>}
      </div>
      {draft && (
        <div className="flex items-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--muted)]/30 px-2 py-1">
          <div className="min-w-0 flex-1" aria-live="polite">
            {draft.status === "invalid" ? <span role="alert">{draft.error}</span> :
              draft.status === "choosing" ? t("请在原页完成选取并确认。") : (
                <>
                  <span className="font-medium">{draft.status === "confirmed" ? t("待提问选区") : t("待确认选区")}</span>
                  {` · PDF ${t("Page {{page}}", { page: draft.selection.page })} · `}
                  {draft.selection.kind === "text"
                    ? t("文字 {{count}} 字", { count: draft.selection.end - draft.selection.start }) : t("图表区域")}
                  <p className="mt-1 leading-5">{t("选区仅用于本次。继续提问默认检索这份 PDF。")}</p>
                  {draft.reused && <p className="leading-5">{t("仅使用这段原文，不包含上次回答。请在问题中写明要追问的内容。")}</p>}
                  {draft.excerpt && <p className="truncate text-[var(--muted-foreground)]">{draft.excerpt}</p>}
                  {draft.status === "confirmed" && draft.selection.kind === "text" && draft.reviewSymbols && (
                    <p className="mt-1 leading-5 text-amber-800 dark:text-amber-300">
                      {t("本页符号或上下标可能有误。若选区含公式，请核对原图或改用框选。")}
                    </p>
                  )}
                  {draft.status === "confirmed" && draft.selection.kind === "region" && (
                    props.textOnly ? (
                      <div className="mt-1 leading-5 text-amber-800 dark:text-amber-300">
                        <p>{t("当前模型无法接收图片。")}{props.visionUnavailable
                          ? t("尚未配置可识图的聊天模型。") : t("可切换识图模型，保留当前选区。")}</p>
                        <p>{t("用文字提问时，请清除选区，划选题干并在问题中补充图表条件。")}</p>
                        {props.onPickVision && (
                          <button type="button" className="font-medium underline underline-offset-2"
                            disabled={disabled} onClick={props.onPickVision}>{t("选择识图模型")}</button>
                        )}
                      </div>
                    ) : <p className="mt-1 leading-5">{t("框选需支持识图的模型，使用云端模型时还需完整处理授权。")}</p>
                  )}
                </>
              )}
          </div>
          <button type="button" className={action} disabled={disabled} onClick={props.clearDraft}>{t("清除选区")}</button>
        </div>
      )}
      {invalid && !open && <p role="alert" className="py-1 text-[var(--destructive)]">{invalid}</p>}
      {open && libraries.length > 0 && !disabled &&
        <PdfChooser {...props} close={() => setOpen(false)} />}
    </div>
  );
}
