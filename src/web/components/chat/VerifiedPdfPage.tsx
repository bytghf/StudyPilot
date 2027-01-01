"use client";

import { useTranslation } from "react-i18next";
import { apiFetch } from "@/lib/api";
import type { kbPageTarget } from "@/lib/chat-file-link";

export type PdfPosition = { page: number; total?: number };
export type PdfResult =
  | { available: true; pagePreview: PdfPosition & { image: string } }
  | { available: false; failure: string };

// 聊天引用和选卷直读共用同一核验路径。每次换页、关页都释放上一张图。
export function requestVerifiedPage(
  target: ReturnType<typeof kbPageTarget>,
  reading: PdfPosition | undefined,
  review: boolean,
  onResult: (result: PdfResult) => void,
  onEnd: (lastPage: number) => void,
) {
  const controller = new AbortController();
  // HEAD 无法确认 PDF 页序。服务端在渲染前后校验原件，浏览器只展示同版整页。
  let image: string | undefined;
  const fail = (failure: string) => {
    if (!controller.signal.aborted) onResult({ available: false, failure });
  };
  const timeout = setTimeout(() => {
    fail("读取原页超时，请重新打开。");
    controller.abort();
  }, 30000);
  const loadPage = async () => {
    if (!target) return fail("缺少有效的版本或页码，请重新检索资料。");
    // 完整阅读只替换已核验入口的页码，保留原始引用、版本和工作区。
    const page = reading?.page ?? target.page;
    if (reading?.total !== undefined && page > reading.total) {
      return fail("页码超出 PDF 范围，请重新检索资料。");
    }
    const endpoint = new URL(target.url, window.location.origin);
    endpoint.searchParams.set("page", String(page));
    const response = await apiFetch(endpoint.pathname + endpoint.search, {
      cache: "no-store",
      signal: controller.signal,
      skipAuthRedirect: true,
    });
    if (response.status === 401 || response.status === 403) {
      return fail("当前账号无法查看这份资料，请检查登录状态与访问权限。");
    }
    if (response.status === 422) {
      const detail = (await response.json().catch(() => null))?.detail;
      if (typeof detail === "string" && detail.startsWith("Page must be between")) {
        // 仅主动翻页时允许回到末页，原始引用越界不能改指其他页。
        const total = Number(/^Page must be between 1 and ([1-9]\d*)\.$/.exec(detail)?.[1]);
        if (reading && reading.total === undefined && Number.isSafeInteger(total) && page > total && !controller.signal.aborted) {
          onEnd(total);
          return;
        }
        return fail("页码超出 PDF 范围，请重新检索资料。");
      }
      if (typeof detail !== "string" || !/changed|unavailable/i.test(detail)) {
        return fail("无法核对这份 PDF 的原页，请检查文件和页码。");
      }
    }
    if ([404, 409, 422].includes(response.status)) {
      return fail("原件已更换或移除，请重新检索当前资料。");
    }
    if (!response.ok || !/^image\/(png|jpeg)(?:;|$)/i.test(response.headers.get("content-type") ?? "")) {
      return fail("无法读取原页，请稍后重新打开。");
    }
    if (response.headers.get("x-source-document-id") !== target.digest) {
      return fail(review
        ? "无法核实待核对的资料版本，请重新检索当前资料。"
        : "无法核实引用的资料版本，请重新检索当前资料。");
    }
    const count = response.headers.get("x-source-page-count");
    const total = count === null ? reading?.total : Number(count);
    if ((count !== null && !/^[1-9]\d*$/.test(count)) ||
        (total !== undefined && (!Number.isSafeInteger(total) || total < page)) ||
        (reading?.total !== undefined && total !== reading.total)) {
      return fail("页码与资料不符，请重新选择 PDF。");
    }
    const blob = await response.blob();
    if (controller.signal.aborted) return;
    if (!blob.size) return fail("未取得原页，请重新检索资料。");
    image = URL.createObjectURL(blob);
    onResult({ available: true, pagePreview: { page, total, image } });
  };
  void loadPage()
    .catch(() => fail("读取原页失败，请检查连接后重新打开。"))
    .finally(() => clearTimeout(timeout));
  return () => {
    controller.abort();
    clearTimeout(timeout);
    if (image) URL.revokeObjectURL(image);
  };
}

export function PdfPageControls({ reading, onReadPage }: {
  reading: PdfPosition;
  onReadPage: (page: number) => void;
}) {
  const { t } = useTranslation();
  const pageButton = "shrink-0 rounded px-2 py-1.5 text-[var(--primary)] hover:bg-[var(--muted)]/50 disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-[var(--ring)]";
  return (
    <form
      key={reading.page}
      className="flex shrink-0 flex-wrap items-center justify-center gap-1 border-b border-[var(--border)]/60 px-2 py-1 text-xs"
      onSubmit={(event) => {
        event.preventDefault();
        const page = Number(new FormData(event.currentTarget).get("page"));
        if (Number.isSafeInteger(page) && page > 0 && page !== reading.page) onReadPage(page);
      }}
    >
      <button type="button" className={pageButton} disabled={reading.page <= 1} onClick={() => onReadPage(reading.page - 1)}>
        {t("Previous page")}
      </button>
      <input
        type="number" name="page" aria-label={t("PDF page number", { defaultValue: "PDF 页码" })}
        min={1} max={reading.total ?? Number.MAX_SAFE_INTEGER}
        required defaultValue={reading.page}
        className={`w-16 rounded border border-[var(--border)] bg-transparent px-1 py-1 text-center focus-visible:outline-2 focus-visible:outline-[var(--ring)]`}
      />
      <button type="submit" className={pageButton}>{t("Jump to page", { defaultValue: "跳转" })}</button>
      <button type="button" className={pageButton} disabled={reading.page === reading.total} onClick={() => onReadPage(reading.page + 1)}>
        {t("Next page")}
      </button>
    </form>
  );
}
