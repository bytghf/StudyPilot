import { apiFetch } from '@/shared/api/client'
import { knowledgeBaseFilePath } from './files'

export type PageInfo = {
  page: number
  status: 'text' | 'no_text' | 'suspect' | 'corrected'
  indexed: boolean | null
  chars: number
  revision: string
}
export type Report = {
  source_path: string
  source_hash: string
  page_count: number
  index_status: 'ready' | 'mismatch' | 'unavailable'
  pages: PageInfo[]
}
export type LocalText = { page: number; revision: string; text: string; corrected: boolean }
export type Results = {
  applied_pages?: number[]
  total: number
  matches: { page: number; snippet: string; corrected: boolean }[]
}
export class StalePdf extends Error {}

export function pdfClient(kb: string, path: string) {
  const file = knowledgeBaseFilePath(kb, path)
  async function request<T>(
    endpoint: string,
    params: Record<string, string>,
    signal?: AbortSignal,
    body?: object
  ): Promise<T> {
    // 沿用预览入口的资源库范围，避免同名工作区取错资料。
    const query = new URLSearchParams(file.split('?')[1])
    for (const [name, value] of Object.entries(params)) query.set(name, value)
    const url = '/api/knowledge-bases/' + encodeURIComponent(kb) + '/' + endpoint
    const response = await apiFetch(query.size ? url + '?' + query : url, {
      cache: 'no-store',
      signal,
      skipAuthRedirect: true,
      ...(body
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          }
        : {}),
    })
    if (response.status === 409) throw new StalePdf()
    if (!response.ok) throw Error(String(response.status))
    return response.json()
  }
  function scope(hash: string) {
    return { source_path: path, source_hash: hash }
  }
  return {
    file,
    async report(signal: AbortSignal) {
      const data = await request<Report>('pdf-quality', { source_path: path }, signal)
      if (
        data.source_path !== path ||
        !/^[0-9a-f]{64}$/.test(data.source_hash) ||
        !Number.isSafeInteger(data.page_count) ||
        data.page_count < 1 ||
        !Array.isArray(data.pages) ||
        data.pages.length !== data.page_count ||
        data.pages.some((p, i) => p.page !== i + 1 || typeof p.revision !== 'string')
      )
        throw new StalePdf()
      return data
    },
    async read(hash: string, p: PageInfo, signal: AbortSignal) {
      const data = await request<LocalText>(
        'pdf-local-text',
        { ...scope(hash), page: String(p.page) },
        signal
      )
      if (data.page !== p.page || data.revision !== p.revision || typeof data.text !== 'string')
        throw new StalePdf()
      return data
    },
    save(hash: string, p: PageInfo, text: string | null) {
      return request<LocalText>('pdf-local-text', {}, undefined, {
        ...scope(hash),
        page: p.page,
        revision: p.revision,
        text,
      })
    },
    async search(hash: string, query: string, signal: AbortSignal, pages?: number[]) {
      const result = await request<Results>('pdf-local-search', {}, signal, {
        ...scope(hash),
        query,
        pages,
      })
      if (pages) {
        // 旧版服务会忽略额外字段。核实范围后才显示结果，避免把全文结果当成大纲内资料。
        const allowed = new Set(pages)
        const applied = result.applied_pages
        if (
          !Array.isArray(applied) ||
          applied.length !== pages.length ||
          applied.some((page, i) => page !== pages[i]) ||
          !Number.isSafeInteger(result.total) ||
          result.total < 0 ||
          result.total > pages.length ||
          !Array.isArray(result.matches) ||
          result.matches.length !== Math.min(50, result.total) ||
          result.matches.some(m => !allowed.delete(m.page))
        )
          throw Error('无法核实大纲筛选范围。')
      }
      return result
    },
  }
}
export type PdfClient = ReturnType<typeof pdfClient>
