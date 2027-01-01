import type { KbDocumentScope, PdfTextSelection, Rect, Selection } from "@/contracts/generated/turn-protocol";

export type PdfRect = Rect;
export type PdfSelection = Selection;

// 仅在当前会话内暂存预览。发送时只取 selection，禁止携带摘录或图像。
export type SelectionDraft =
  | { status: "choosing"; page: number; kind: PdfSelection["kind"]; reuse?: PdfTextSelection; error?: string; reviewRect?: PdfRect | null }
  | { status: "pending" | "confirmed"; selection: PdfSelection; excerpt?: string; reviewSymbols?: boolean;
      reviewRect?: PdfRect | null; fromText?: boolean; reused?: boolean }
  | { status: "invalid"; error: string };

export function isPdfRect(value: unknown): value is PdfRect {
  return Array.isArray(value) && value.length === 4 &&
    value.every(v => typeof v === "number" && v >= 0 && v <= 1) &&
    value[0] < value[2] && value[1] < value[3];
}

export type PdfTextLine = { text: string; rect: PdfRect; review_rect?: unknown };

// 按原文码点记录各行非空白部分，行间只加一个换行。原文及发送偏移保持不变。
export function textLineRanges(lines: PdfTextLine[]) {
  let offset = 0;
  return lines.map(line => {
    const length = Array.from(line.text).length;
    const start = offset + length - Array.from(line.text.trimStart()).length;
    const end = offset + Array.from(line.text.trimEnd()).length;
    offset += length + 1;
    return { ...line, start, end };
  });
}

// 坐标已按原页旋转归一化。按两行中轮廓较长的一行判断行向，
// 行向投影至少重合较短者的一半，防止窄栏缝被当成普通行距。
function inSameColumn(a: PdfRect, b: PdfRect): boolean {
  const horizontal = Math.max(a[2] - a[0], b[2] - b[0]);
  const vertical = Math.max(a[3] - a[1], b[3] - b[1]);
  const axis = horizontal > vertical ? 0 : 1;
  const overlap = Math.min(a[axis + 2], b[axis + 2]) - Math.max(a[axis], b[axis]);
  const shorter = Math.min(a[axis + 2] - a[axis], b[axis + 2] - b[axis]);
  return overlap >= shorter / 2;
}

// 保留字体边界少量相叠的正常排版。若已经切到另一行的中部，提示手动框选。
function crossesText(box: PdfRect, other: PdfRect): boolean {
  const width = Math.min(box[2], other[2]) - Math.max(box[0], other[0]);
  const height = Math.min(box[3], other[3]) - Math.max(box[1], other[1]);
  if (width <= 0 || height <= 0) return false;
  const textWidth = other[2] - other[0];
  const textHeight = other[3] - other[1];
  return textWidth > textHeight ? height >= textHeight / 2 : width >= textWidth / 2;
}

// undefined 表示所选行未标记风险，null 表示有风险但无法可靠给出局部候选框。
export function reviewTextRegion(
  lines: ReturnType<typeof textLineRanges>, start: number, end: number,
): PdfRect | null | undefined {
  const picked = lines.filter(line => line.start < line.end && line.start < end && line.end > start);
  if (!picked.some(line => line.review_rect !== undefined)) return undefined;
  if (picked.length > 4) return null;
  let result: PdfRect | undefined;
  let previous: PdfRect | undefined;
  for (const line of picked) {
    const box = line.review_rect === undefined ? line.rect : line.review_rect;
    const [x0, y0, x1, y1] = line.rect;
    if (!isPdfRect(box) || box[0] > x0 || box[1] > y0 || box[2] < x1 || box[3] < y1) return null;
    if (previous && !inSameColumn(previous, box)) return null;
    previous = box;
    if (!result) {
      result = box;
    } else {
      // 跨栏或跨段时宁可手工框选。旋转页的行间距也可能在水平方向。
      if (Math.max(box[0] - result[2], box[1] - result[3], result[0] - box[2], result[1] - box[3]) > 0.035) {
        return null;
      }
      result = [
        Math.min(result[0], box[0]), Math.min(result[1], box[1]),
        Math.max(result[2], box[2]), Math.max(result[3], box[3]),
      ];
    }
    if ((result[2] - result[0]) * (result[3] - result[1]) > 0.15) return null;
  }
  if (!result) return null;
  for (const line of lines) {
    if (line.start >= line.end || picked.includes(line) || !crossesText(result, line.rect)) continue;
    // 拆行的上下标与基底共用同一核对框，即使只选中基底也要保留配对数字。
    const other = line.review_rect;
    if (isPdfRect(other) && picked.some(({ review_rect: box }) =>
      isPdfRect(box) && box.every((value, index) => value === other[index]),
    )) continue;
    return null;
  }
  return result;
}

export function isPdfSelection(value: unknown): value is PdfSelection {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  const row = value as Record<string, unknown>;
  if (!Number.isSafeInteger(row.page) || Number(row.page) < 1) return false;
  if (row.kind === "region") {
    return Object.keys(row).length === 3 && isPdfRect(row.rect);
  }
  return row.kind === "text" && Object.keys(row).length === 4 &&
    Number.isSafeInteger(row.start) && Number.isSafeInteger(row.end) &&
    Number(row.start) >= 0 && Number(row.end) <= 100_000 &&
    Number(row.start) < Number(row.end) && Number(row.end) - Number(row.start) <= 3000;
}

export function validPdfScope(scope: object): boolean {
  return Object.keys(scope).every(key => ["kb_name", "source_hash", "source_path", "selection"].includes(key)) &&
    (!("selection" in scope) || isPdfSelection(scope.selection));
}

export function samePdfSelection(a: unknown, b: unknown): boolean {
  if (a === undefined && b === undefined) return true;
  if (!isPdfSelection(a) || !isPdfSelection(b) || a.page !== b.page) return false;
  if (a.kind === "text") return b.kind === "text" && a.start === b.start && a.end === b.end;
  return b.kind === "region" && a.rect.every((v, i) => v === b.rect[i]);
}

// 恢复会话或编辑旧问题时，仅保留文件身份。原选区只属于已发出的那一问。
export function documentOnly(scope?: KbDocumentScope | null): KbDocumentScope | null {
  if (!scope) return null;
  return { kb_name: scope.kb_name, source_path: scope.source_path, source_hash: scope.source_hash };
}
