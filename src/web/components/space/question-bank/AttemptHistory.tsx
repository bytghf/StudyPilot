"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { getNotebookHistory, type NotebookAttempt, type NotebookHistory } from "@/lib/notebook-api";

const PAGE_SIZE = 20;
const controls = "rounded px-2 py-1 text-[var(--primary)] hover:bg-[var(--muted)] disabled:pointer-events-none disabled:opacity-40";

function Attempt({ item, question }: { item: NotebookAttempt; question: string }) {
  const { t } = useTranslation();
  const time = new Date(item.recorded_at);
  const status = item.result === "correct" ? t("正确")
    : item.result === "incorrect" ? t("错误")
    : item.result === "partial" ? t("部分正确")
    : item.result === "voided" ? t("已作废")
    : t("未评分");
  return (
    <li className="space-y-1.5 py-2.5">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[var(--muted-foreground)]">
        <strong className="font-medium text-[var(--foreground)]">{status}</strong>
        {Number.isFinite(time.valueOf()) ? (
          <time dateTime={item.recorded_at}>{time.toLocaleString("zh-CN", { hour12: false })}</time>
        ) : t("时间未记录")}
        {item.independent != null && <span>{item.independent ? t("独立完成") : t("借助提示")}</span>}
        {item.hints_used != null && <span>{t("提示 {{n}} 次", { n: item.hints_used })}</span>}
        {item.response_time != null && <span>{t("用时 {{seconds}} 秒", { seconds: item.response_time })}</span>}
        {item.legacy && <span>{t("升级前仅保留最后一次记录")}</span>}
      </div>
      {item.question && item.question !== question && (
        <div className="whitespace-pre-wrap break-words text-[var(--muted-foreground)]">
          {t("当时题干")}　{item.question}
        </div>
      )}
      <div className="whitespace-pre-wrap break-words text-[13px] text-[var(--foreground)] [overflow-wrap:anywhere]">
        {item.user_answer || (!item.image_count && t("未记录答案内容"))}
        {item.image_count > 0 && (
          <span className="block text-xs text-[var(--muted-foreground)]">
            {t("图片作答 {{n}} 张", { n: item.image_count })}
          </span>
        )}
      </div>
    </li>
  );
}

type Props = { entryId: number; question: string };

function HistoryPage({ entryId, question }: Props) {
  const { t } = useTranslation();
  const [offset, setOffset] = useState(0);
  const [retry, setRetry] = useState(0);
  const [page, setPage] = useState<NotebookHistory | "error" | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      controller.abort();
      setPage("error");
    }, 15000);
    getNotebookHistory(entryId, offset, PAGE_SIZE, controller.signal)
      .then(data => {
        if (!controller.signal.aborted) setPage(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setPage("error");
      })
      .finally(() => clearTimeout(timer));
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [entryId, offset, retry]);

  if (page === null) return <p role="status">{t("正在读取作答记录…")}</p>;
  if (page === "error") {
    return (
      <div role="alert">
        {t("作答记录读取失败。")}
        <button type="button" className={controls} onClick={() => {
          setPage(null);
          setRetry(n => n + 1);
        }}>{t("重试")}</button>
      </div>
    );
  }
  if (!page.total) return <p role="status">{t("暂无普通作答记录。专项复习单独记录。")}</p>;

  function navigate(next: number) {
    setPage(null);
    setOffset(next);
  }
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1">
        <span role="status">{t("共 {{n}} 条记录，最新在前，不含专项复习", { n: page.total })}</span>
        {(offset > 0 || page.total > PAGE_SIZE) && (
          <div className="flex items-center gap-1">
            <button type="button" className={controls} disabled={!offset}
              onClick={() => navigate(offset - PAGE_SIZE)}>{t("上一页")}</button>
            <span>{offset / PAGE_SIZE + 1} / {Math.ceil(page.total / PAGE_SIZE)}</span>
            <button type="button" className={controls} disabled={offset + PAGE_SIZE >= page.total}
              onClick={() => navigate(offset + PAGE_SIZE)}>{t("下一页")}</button>
          </div>
        )}
      </div>
      {page.items.length ? (
        <ol className="max-h-80 divide-y divide-[var(--border)] overflow-y-auto">
          {page.items.map(item => <Attempt key={item.history_id} item={item} question={question} />)}
        </ol>
      ) : <button type="button" className={controls} onClick={() => navigate(0)}>{t("记录已变化，返回首页")}</button>}
    </>
  );
}

export default function AttemptHistory(props: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <details className="rounded-lg border border-[var(--border)] px-3 py-2 text-xs text-[var(--muted-foreground)]"
      onToggle={event => setOpen(event.currentTarget.open)}>
      <summary className="cursor-pointer font-medium hover:text-[var(--foreground)]">{t("作答记录")}</summary>
      {open && <div className="mt-2"><HistoryPage {...props} /></div>}
    </details>
  );
}
