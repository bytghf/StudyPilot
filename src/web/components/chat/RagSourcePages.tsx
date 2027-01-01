"use client";

import { BookOpen, FileSearch } from "lucide-react";
import { useMemo } from "react";
import { useTranslation } from "react-i18next";

import { ChatFileReference } from "@/components/common/InlineFileCard";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { reviewLocator } from "@/features/chat/trace/memory";
import { isPdfSelection, samePdfSelection, type PdfSelection } from "@/features/chat/model/pdf-selection";
import { scopedUrl } from "@/lib/workspace-scope";

type Page = { href: string; kb: string; path: string; page: number; marker?: PdfSelection };

function safePath(value: unknown): value is string {
  if (typeof value !== "string" || !value || /[\\:]/.test(value)) return false;
  return (
    value.split("/").every((part) => part.trim() && part !== "." && part !== "..") &&
    !Array.from(value).some((char) => char.charCodeAt(0) < 32)
  );
}

function pdfPage(kb: string, path: string, digest: string, index: number, review = false): Page {
  const page = index + 1;
  const file = path.split("/").map(encodeURIComponent).join("/");
  const href = "/api/knowledge-bases/" + encodeURIComponent(kb) + "/files/" + file +
    "?source_hash=" + digest + (review ? "&review=1" : "") + "#page=" + page;
  return { href, kb, path, page };
}

/** Never infer a physical page from the question, a printed label or a model-written URL. */
function sourcePages(events: StreamEvent[]) {
  const notices = events.filter((e) => e.metadata?.trace_kind === "insufficient_evidence");
  if (notices.length) {
    // 缺证消息不能将其他事件的检索候选展示成答案引用。
    const event = notices[0];
    if (notices.length !== 1 || event.type !== "content" || event.source !== "chat") return null;
    const review = reviewLocator(event.metadata.review_pages);
    if (!review) return null;
    const pages = review.page_indices.map((index) =>
      pdfPage(review.kb_name, review.document_key, review.source_digest, index, true),
    );
    return { pages, unverified: false, review: true };
  }
  const pages = new Map<string, Page>();
  const versions = new Map<string, string>();
  let unverified = false;
  for (const event of events) {
    if (event.type !== "sources" || !Array.isArray(event.metadata?.sources)) continue;
    for (const row of event.metadata.sources) {
      if (row?.type !== "rag" || row.visual_asset_id || row.presentation) continue;
      const ref = row.source_ref ?? row;
      const path: unknown = ref.document_key;
      const kb: unknown = row.kb_name;
      const digest: unknown = ref.source_digest;
      const index: unknown = ref.page_index;
      if (typeof path !== "string" || !/\.pdf$/i.test(path)) {
        if (!path && [row.title, row.source].some((v) => typeof v === "string" && /\.pdf$/i.test(v)))
          unverified = true;
        continue;
      }
      if (
        !safePath(path) || typeof kb !== "string" || !kb.trim() || /[\\/]/.test(kb) ||
        kb === "." || kb === ".." || (ref.kb_ref && ref.kb_ref !== kb) ||
        typeof digest !== "string" || !/^[a-f0-9]{64}$/.test(digest) ||
        typeof index !== "number" || index < 0 || !Number.isSafeInteger(index + 1) ||
        (ref.page_count != null && (!Number.isSafeInteger(ref.page_count) || index >= ref.page_count)) ||
        row.exercise_incomplete || row.page_status === "needs_ocr"
      ) {
        unverified = true;
        continue;
      }
      const key = JSON.stringify([kb, path]);
      if (versions.has(key) && versions.get(key) !== digest) {
        // A single turn cannot authenticate two versions under one path.
        return { pages: [], unverified: true };
      }
      versions.set(key, digest);
      const page = pdfPage(kb, path, digest, index);
      const prior = pages.get(page.href);
      if (isPdfSelection(row.reader_selection) && row.reader_selection.page === page.page &&
          (!prior || samePdfSelection(prior.marker, row.reader_selection))) {
        page.marker = row.reader_selection;
      }
      pages.set(page.href, page);
    }
  }
  return pages.size || unverified ? { pages: [...pages.values()], unverified } : null;
}

export function RagSourcePages({ events }: { events: StreamEvent[] }) {
  const { t } = useTranslation();
  const result = useMemo(() => sourcePages(events), [events]);
  if (!result) return null;
  const { pages, unverified } = result;
  const review = "review" in result && result.review;
  const sourceLabel = review ? t("Review original page", { defaultValue: "核对原页" }) : "PDF " + t("Sources");
  const Icon = review ? FileSearch : BookOpen;
  const multipleLibraries = new Set(pages.map((p) => p.kb)).size > 1;
  return (
    <section aria-label={sourceLabel} className="mt-3 flex flex-wrap items-center gap-2 text-xs">
      <span className="inline-flex items-center gap-1 text-[var(--muted-foreground)]">
        <Icon size={14} aria-hidden="true" />
        {sourceLabel}
      </span>
      {pages.map(({ href, kb, path, page, marker }) => {
        const label = (multipleLibraries ? kb + " / " : "") + path + " · " + t("Page {{page}}", { page });
        return (
          <span
            key={href}
            className="min-w-0 rounded-md border border-[var(--border)] px-2.5 py-1.5 break-all hover:bg-[var(--muted)]/50"
          >
            <ChatFileReference
              href={href}
              readerSelection={marker}
              label={label}
              fallback={<a href={scopedUrl(href)} target="_blank" rel="noopener noreferrer">{label}</a>}
            />
          </span>
        );
      })}
      {review && (
        <span className="text-[var(--muted-foreground)]">
          {t("Review question only", { defaultValue: "仅供核对题目条件，尚未用于作答。" })}
        </span>
      )}
      {unverified && (
        <span className="text-[var(--muted-foreground)]">
          {pages.length
            ? "部分来源无法核实版本或页码，请重新检索。"
            : "无法核实版本或页码，请重新检索。"}
        </span>
      )}
    </section>
  );
}
