"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import { useTranslation } from "react-i18next";
import { Check, Scan, TextSelect } from "lucide-react";
import PdfIntegral from "./PdfIntegral";
import PdfRegionPreview from "./PdfRegionPreview";
import { apiFetch } from "@/lib/api";
import { kbPageTarget } from "@/lib/chat-file-link";
import {
  isPdfRect, reviewTextRegion, textLineRanges,
  type PdfRect, type PdfSelection, type PdfTextLine, type SelectionDraft,
} from "../model/pdf-selection";

type Props = {
  file: string;
  page: number;
  total?: number;
  image: string;
  alt: string;
  textOnly?: boolean;
  draft: SelectionDraft | null;
  marker?: PdfSelection;
  change: (draft: SelectionDraft | null) => void;
  invalidate: () => void;
  onImageError: () => void;
  onClose: () => void;
};

const action = "inline-flex shrink-0 items-center gap-1 rounded-md px-2 py-1.5 text-xs hover:bg-[var(--muted)] aria-pressed:bg-[var(--muted)] aria-pressed:text-[var(--primary)] focus-visible:outline-2";

// 与 PDF 自检一致，私用区字形和替换字符不能可靠地传达原公式。
const unreliable = /[\uFFFD\p{Co}]/u;

function textDraft(page: number, start: number, value: string, lines: ReturnType<typeof textLineRanges>,
  reviewSymbols: boolean, reused = false): SelectionDraft {
  const chars = Array.from(value);
  if (!value.trim() || chars.length > 3000 || /^[\uDC00-\uDFFF]|[\uD800-\uDBFF]$/.test(value)) {
    return { status: "choosing", page, kind: "text", error: "请选择 1 至 3000 个完整字符。" };
  }
  const end = start + chars.length;
  const reviewRect = reviewTextRegion(lines, start, end);
  if (unreliable.test(value)) {
    return { status: "choosing", page, kind: "text", reviewRect, error: "选区含无法核实的符号，请改用框选区域。" };
  }
  return { status: "pending", reviewRect, reviewSymbols: reviewSymbols || reviewRect !== undefined, reused,
    selection: { kind: "text", page, start, end },
    excerpt: chars.slice(0, 80).join("") + (chars.length > 80 ? "…" : "") };
}

function PageText({ file, page, total, change, invalidate, marker, draft }: Pick<Props, "file" | "page" | "total" | "change" | "invalidate" | "marker" | "draft">) {
  const { t } = useTranslation();
  const [layer, setLayer] = useState<{ text: string; lines: ReturnType<typeof textLineRanges> }>();
  const [error, setError] = useState("");
  useEffect(() => {
    const target = kbPageTarget(file + "#page=" + page);
    if (!target) return invalidate();
    const controller = new AbortController();
    const timeout = setTimeout(() => {
      controller.abort();
      setError("读取文字超时，请重新划选或改用框选。");
    }, 20000);
    const load = async () => {
      const response = await apiFetch(target.url.replace("/source-page?", "/source-text?"), {
        cache: "no-store", signal: controller.signal, skipAuthRedirect: true,
      });
      const data = await response.json().catch(() => null);
      if (controller.signal.aborted) return;
      if (!response.ok) {
        if ([401, 403, 404, 409].includes(response.status) ||
            (response.status === 422 && !/文字过多/.test(data?.detail ?? ""))) return invalidate();
        return setError("无法读取本页文字，请改用框选或重新打开原页。");
      }
      if (response.headers.get("x-source-document-id") !== target.digest ||
          data?.source_hash !== target.digest || data.page !== page ||
          !Number.isSafeInteger(data.page_count) || data.page_count < page ||
          response.headers.get("x-source-page-count") !== String(data.page_count) ||
          (total !== undefined && data.page_count !== total)) return invalidate();
      const lines: unknown[] = data.lines;
      if (!Array.isArray(lines) || lines.length > 3000 || !lines.every(
        (line): line is PdfTextLine => !!line && typeof line === "object" &&
          "text" in line && typeof line.text === "string" && !/[\r\n]/.test(line.text) &&
          "rect" in line && isPdfRect(line.rect),
      )) return setError("本页文字无法可靠定位，请改用框选。");
      const value = lines.map(line => line.text).join("\n");
      if (!value.trim()) return setError("本页没有可划选的文字，请改用框选。");
      if (Array.from(value).length > 100000) return setError("本页文字过多，请改用框选。");
      setLayer({ text: value, lines: textLineRanges(lines) });
    };
    void load().catch(() => {
      if (!controller.signal.aborted) setError("读取文字失败，请重试或改用框选。");
    }).finally(() => clearTimeout(timeout));
    return () => { controller.abort(); clearTimeout(timeout); };
  }, [file, page, total, invalidate]);

  const reuse = draft?.status === "choosing" ? draft.reuse : undefined;
  useEffect(() => {
    if (!layer || !reuse || reuse.page !== page) return;
    const chars = Array.from(layer.text);
    if (reuse.end > chars.length) return invalidate();
    change(textDraft(page, reuse.start, chars.slice(reuse.start, reuse.end).join(""),
      layer.lines, unreliable.test(layer.text), true));
  }, [reuse, layer, page, change, invalidate]);

  if (!layer) return <p role="status" className="p-3 text-sm">{error || t("正在核对本页文字…")}</p>;
  const { text, lines } = layer;
  // 选中的文字本身可能正常，但同页的上下标可能已经与基底分行。
  const reviewSymbols = unreliable.test(text);
  const reused = draft?.status === "pending" && draft.reused;
  if (reused) marker = draft.selection;
  if (marker?.kind === "text") {
    const chars = Array.from(text);
    const fragment = marker.end <= chars.length ? chars.slice(marker.start, marker.end).join("") : "";
    return (
      <p className="max-h-32 overflow-auto whitespace-pre-wrap break-words border-t border-[var(--border)] p-3 text-sm">
        {(reviewSymbols || reviewTextRegion(lines, marker.start, marker.end) !== undefined) &&
          <span role="status" className="block text-amber-800 dark:text-amber-300">
          {t("本页符号或上下标可能有误，请对照原图核对。")}
        </span>}
        {fragment.trim() ? <>{reused ? t("上次选区 · ") : t("引用文字 · ")}<mark>{fragment}</mark></> : t("无法核对文字位置，请查看整页。")}
      </p>
    );
  }
  return (
    <label className="flex min-h-0 h-[38%] shrink-0 flex-col gap-1 border-t border-[var(--border)] p-2 text-xs">
      {reviewSymbols
        ? <span role="status" className="leading-5 text-amber-800 dark:text-amber-300">{t("本页部分符号可能显示错误，上下标可能分行。公式建议用“框选区域”。")}</span>
        : <span>{t("在下方划选原文，可跨行，最多 3000 字。")}</span>}
      <textarea
        readOnly value={text} aria-label={t("原页文字")} spellCheck={false}
        className="min-h-0 flex-1 resize-none select-text rounded-md border border-[var(--border)] bg-[var(--background)] p-3 text-base leading-relaxed selection:bg-sky-200 selection:text-black"
        onSelect={({ currentTarget: input }) => {
          const from = input.selectionStart;
          const to = input.selectionEnd;
          if (to <= from) return;
          const value = text.slice(from, to);
          // DOM 的偏移是 UTF-16 码元，服务端按 Unicode 码点计数，包括行间的换行。
          const start = Array.from(text.slice(0, from)).length;
          change(textDraft(page, start, value, lines, reviewSymbols));
        }}
      />
    </label>
  );
}

type Point = [number, number];
function locationOnImage(event: PointerEvent<HTMLDivElement>): Point | null {
  const bounds = event.currentTarget.getBoundingClientRect();
  if (!bounds.width || !bounds.height) return null;
  const clamp = (value: number) => Number(Math.min(1, Math.max(0, value)).toFixed(6));
  return [clamp((event.clientX - bounds.left) / bounds.width), clamp((event.clientY - bounds.top) / bounds.height)];
}

function rectangle(a: Point, b: Point): PdfRect {
  return [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
}

export default function PdfSelectionArea(props: Props) {
  const { t } = useTranslation();
  const { page, draft, change, image, alt, onImageError, onClose } = props;
  const start = useRef<{ id: number; point: Point } | null>(null);
  const [drag, setDrag] = useState<PdfRect>();
  const selection = draft && "selection" in draft && draft.selection.page === page ? draft.selection : null;
  const choosing = draft?.status === "choosing" && draft.page === page ? draft : null;
  const mode = choosing?.kind ?? (draft?.status === "pending" ? selection?.kind : null);
  const marker = !draft && props.marker?.page === page ? props.marker : undefined;
  const rect = drag ?? (selection?.kind === "region" ? selection.rect : marker?.kind === "region" ? marker.rect : null);
  const reviewRect = mode === "text" && draft && "reviewRect" in draft ? draft.reviewRect : undefined;
  const suggested = selection?.kind === "region" && draft?.status === "pending" && draft.fromText;
  const frame = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (suggested) frame.current?.scrollIntoView?.({ block: "center", inline: "nearest" });
  }, [suggested, rect]);
  const choose = (kind: "text" | "region") => change({ status: "choosing", page, kind });
  const confirm = () => {
    if (draft?.status !== "pending" || !selection) return;
    change({ ...draft, status: "confirmed" });
    if (window.matchMedia?.("(max-width: 767px)").matches) onClose();
  };

  return (
    <>
      <div className="flex shrink-0 flex-wrap items-center justify-center gap-1 border-b border-[var(--border)] px-2 py-1">
        <button type="button" className={action} aria-pressed={mode === "text"} onClick={() => choose("text")}>
          <TextSelect size={14} aria-hidden="true" />{t("划选文字")}
        </button>
        <button type="button" className={action} aria-pressed={mode === "region"} onClick={() => choose("region")}>
          <Scan size={14} aria-hidden="true" />{t("框选区域")}
        </button>
        <PdfIntegral file={props.file} page={page} image={image} className={action}
          selection={draft?.status === "confirmed" && selection?.kind === "text" ? selection : undefined} />
        {rect && !drag && (
          <PdfRegionPreview key={JSON.stringify([props.file, page, props.total, rect])}
            file={props.file} page={page} total={props.total} rect={rect} className={action} />
        )}
        {draft?.status === "pending" && selection && (
          <button type="button" className={action + " text-[var(--primary)]"} onClick={confirm}>
            <Check size={14} aria-hidden="true" />{t("确认选区")}
          </button>
        )}
        {draft && <button type="button" className={action} onClick={() => change(null)}>{t("取消选择")}</button>}
      </div>
      {marker?.kind === "region" && <p className="px-3 py-1 text-xs">{t("引用区域 · 仅供核对")}</p>}
      {reviewRect !== undefined && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-2 bg-amber-500/10 px-3 py-1 text-xs text-amber-900 dark:text-amber-200">
          <span role="status">{reviewRect
            ? t("这段文字可能漏掉上下标。")
            : t("这段文字可能漏掉上下标，建议在原图上手动框选。")}</span>
          {reviewRect && (
            <button type="button" className={action + " font-medium underline underline-offset-2"}
              onClick={() => change({ status: "pending", fromText: true, selection: { kind: "region", page, rect: reviewRect } })}>
              <Scan size={14} aria-hidden="true" />{t("改用原图框选")}
            </button>
          )}
        </div>
      )}
      {mode === "region" && (
        <p className="shrink-0 px-3 pt-2 text-xs leading-5 text-[var(--foreground)]">
          {props.textOnly ? t("使用当前模型时，只能在本机核对原图。确认选区后，请切换识图模型再提问。")
            : t("框选需支持识图的模型，使用云端模型时还需完整处理授权。")}
        </p>
      )}
      {(choosing?.error || mode === "region" || selection) && (
        <p role="status" className="shrink-0 px-3 py-1 text-xs text-[var(--muted-foreground)]">
          {suggested ? t("提问将包含框内的其他文字和图像。请先核对，范围不合适可重新拖动。") : choosing?.error || (selection
            ? (draft?.status === "confirmed" ? (selection.kind === "region" && props.textOnly
              ? t("已保留选区，请切换识图模型或改用文字提问。") : t("已确认，输入问题后发送。")) : t("请核对选区，确认后再提问。"))
            : t("在原页上拖动框选图表，框内内容将用于本次提问。"))}
        </p>
      )}
      <div className="min-h-0 flex-1 overflow-auto bg-[var(--muted)]/40 p-2">
        <div className="relative w-full">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={image} alt={alt} className="block h-auto w-full bg-white shadow-sm" onError={onImageError} />
          {mode === "region" && <div
            data-pdf-region="" className="absolute inset-0 cursor-crosshair touch-none select-none"
            onPointerDown={event => {
              if (event.button !== 0 || start.current) return;
              const point = locationOnImage(event);
              if (!point) return;
              event.currentTarget.setPointerCapture?.(event.pointerId);
              start.current = { id: event.pointerId, point };
              choose("region");
            }}
            onPointerMove={event => {
              const point = locationOnImage(event);
              if (point && start.current && start.current.id === event.pointerId) setDrag(rectangle(start.current.point, point));
            }}
            onPointerUp={event => {
              if (!start.current || start.current.id !== event.pointerId) return;
              const point = locationOnImage(event);
              const region = point && rectangle(start.current.point, point);
              start.current = null;
              setDrag(undefined);
              if (!isPdfRect(region)) {
                return change({ status: "choosing", page, kind: "region", error: "请拖动框出一个区域。" });
              }
              change({ status: "pending", selection: { kind: "region", page, rect: region } });
            }}
            onLostPointerCapture={() => { start.current = null; setDrag(undefined); }}
            onPointerCancel={() => { start.current = null; setDrag(undefined); }}
          />}
          {rect && <div
            ref={frame}
            className="pointer-events-none absolute border-2 border-sky-600 bg-sky-400/15"
            style={{ left: rect[0] * 100 + "%", top: rect[1] * 100 + "%",
              width: (rect[2] - rect[0]) * 100 + "%", height: (rect[3] - rect[1]) * 100 + "%" }}
          />}
        </div>
      </div>
      {(mode === "text" || marker?.kind === "text") && <PageText {...props} marker={marker} />}
    </>
  );
}
