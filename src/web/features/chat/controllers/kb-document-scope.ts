import type { KbDocumentScope } from "@/contracts/generated/turn-protocol";
import { getKnowledgeBaseDocumentScope } from "@/features/knowledge/api/client";
import { validPdfScope } from "../model/pdf-selection";

const invalidVersion = "文件版本或访问权限已变化，请重新选择 PDF。";
const invalidLibrary = "所选知识库已变化，请重新选择 PDF，或明确切回整库。";

export function isPdfPath(path: string): boolean {
  return typeof path === "string" && /\.pdf$/i.test(path) &&
    !/[\x00-\x1f\\:]/.test(path) && path.split("/").every(part =>
      part.trim() !== "" && part !== "." && part !== "..");
}

export async function selectKbDocument(
  kb: string, path: string, controller = new AbortController(),
): Promise<KbDocumentScope> {
  if (!kb || !isPdfPath(path)) throw new Error(invalidVersion);
  // Both selection and dispatch use an uncached, cancellable lookup. The API
  // client checks the exact library, path and SHA-256 before returning.
  const timeout = setTimeout(() => controller.abort(), 20_000);
  try {
    const result = await getKnowledgeBaseDocumentScope(kb, path, controller.signal);
    if (controller.signal.aborted) throw new Error(invalidVersion);
    return result;
  } finally {
    clearTimeout(timeout);
  }
}

/** A changed digest must never silently retarget a question to the replacement file. */
export async function verifyKbDocumentScope(
  scope: KbDocumentScope,
  libraries: readonly string[],
): Promise<KbDocumentScope> {
  if (!scope || !libraries.includes(scope.kb_name) || !validPdfScope(scope)) throw new Error(invalidLibrary);
  const verified = await selectKbDocument(scope.kb_name, scope.source_path);
  if (verified.source_hash !== scope.source_hash) throw new Error(invalidVersion);
  return scope.selection ? { ...verified, selection: scope.selection } : verified;
}
