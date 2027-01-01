import { apiFetch, apiUrl } from '@/lib/api'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'

export const PAPER_ROOT = '/api/question-notebook/practice/papers'
export const paperSubjects = { '408': '408', math1: '数学一', math2: '数学二' } as const
export type PaperSubject = keyof typeof paperSubjects
export type PaperMode = 'real' | 'sample'

export interface PaperKey {
  edition?: number
  subject: PaperSubject
  year: number
  mode: PaperMode
}

export interface PaperItem {
  number: string
  kind: string
  points: number
  chapter: string
  topic: string
  question: string
  answer: string
  explanation: string
  page: number
}

export interface PaperSummary extends PaperKey {
  id: string
  sealed: boolean
  revision: number
  title: string
  count: number
  total: number
  structure: string
  updated_at: number
}

export interface PaperDetail extends PaperSummary {
  items: PaperItem[]
}

export interface PaperDraft extends PaperKey {
  id?: string
  revision?: number
  title: string
  structure: string
  items: PaperItem[]
}

export type PaperPreview = { items: PaperItem[]; pages: number; warnings: string[] }

export function samePaper(a: PaperKey, b: PaperKey) {
  return (
    a.subject === b.subject &&
    a.year === b.year &&
    a.mode === b.mode &&
    (a.edition ?? 1) === (b.edition ?? 1)
  )
}

export function paperName(key: PaperKey) {
  return (
    key.year +
    ' 年 · ' +
    paperSubjects[key.subject] +
    (key.mode === 'sample'
      ? ' · 原创样卷' + ((key.edition ?? 1) > 1 ? ' · 第 ' + key.edition + ' 套' : '')
      : ' · 真题')
  )
}

export class PaperError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message)
  }
}

function assertScope(workspace: string, signal: AbortSignal) {
  if (activeWorkspaceId() !== workspace || signal.aborted) {
    throw new PaperError('工作区已切换，请重新打开真题与组卷。', 409)
  }
}

// 请求只发往本机试卷接口。文件、答案不进地址栏与浏览器存储。
async function request(workspace: string, signal: AbortSignal, path: string, body?: object) {
  assertScope(workspace, signal)
  const res = await apiFetch(apiUrl(scopedUrl(PAPER_ROOT + path, workspace)), {
    signal,
    cache: 'no-store',
    ...(body instanceof FormData
      ? { method: 'POST', body }
      : body
        ? {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
          }
        : {}),
  })
  assertScope(workspace, signal)
  if (!res.ok) {
    if (res.status === 404 && !path) {
      throw new PaperError(
        '本机后端尚未加载组卷功能。请保存当前任务，空闲后双击「重启StudyPilot.cmd」，再刷新页面。',
        404
      )
    }
    const error = await res.json().catch(() => null)
    const fallback =
      res.status === 409
        ? '目录有更新，请刷新后重试。'
        : res.status === 404
          ? '试卷已不可用，请返回目录。'
          : res.status === 422
            ? '请检查题号、分值和试卷信息。'
            : res.status === 413
              ? '文件过大，请分开整理。'
              : '读取或保存失败，请稍后重试。'
    throw new PaperError(
      typeof error?.detail === 'string' && /[\u4e00-\u9fff]/.test(error.detail)
        ? error.detail
        : fallback,
      res.status
    )
  }
  return res
}

function malformed(): never {
  throw new PaperError('返回的试卷信息不完整，请刷新目录。', 502)
}

function clean(summary: PaperSummary): PaperSummary {
  if (
    !summary?.id ||
    !Object.hasOwn(paperSubjects, summary.subject) ||
    !['real', 'sample'].includes(summary.mode) ||
    !Number.isInteger(summary.year) ||
    !Number.isInteger(summary.revision) ||
    typeof summary.sealed !== 'boolean'
  )
    malformed()
  const { id, subject, year, mode, sealed, revision, updated_at } = summary
  const key = {
    id,
    subject,
    year,
    mode,
    sealed,
    revision,
    updated_at,
    edition: summary.edition ?? 1,
  }
  // 目录只保留元数据。即使收到意外的多余字段也不展示封存内容。
  if (sealed) return { ...key, title: '', structure: '', count: 0, total: 0 }
  const { title, structure, count, total } = summary
  if (
    typeof title !== 'string' ||
    typeof structure !== 'string' ||
    !Number.isInteger(count) ||
    !Number.isFinite(total)
  )
    malformed()
  return { ...key, title, structure, count, total }
}

function itemsOf(data: PaperPreview | PaperDraft) {
  if (
    !Array.isArray(data?.items) ||
    data.items.length > 200 ||
    data.items.some(
      item =>
        !item ||
        !['number', 'kind', 'chapter', 'topic', 'question', 'answer', 'explanation'].every(
          field => typeof item[field as keyof PaperItem] === 'string'
        ) ||
        !Number.isFinite(item.points) ||
        !Number.isInteger(item.page)
    )
  )
    malformed()
  return data.items
}

export async function loadPapers(
  workspace: string,
  signal: AbortSignal,
  onYears?: (years: number[]) => void
): Promise<PaperSummary[]> {
  const data = await (await request(workspace, signal, '')).json()
  if (!Array.isArray(data?.papers)) malformed()
  const rows = data.papers.map(clean)
  assertScope(workspace, signal)
  // 旧版服务只公开前五年的标注，重启后由后端告知实际年份。
  const years = data.public_years ?? [2009, 2010, 2011, 2012, 2013]
  if (!Array.isArray(years) || years.some(y => !Number.isInteger(y) || y < 1980 || y > 2100))
    malformed()
  onYears?.(years)
  return rows
}

export type PaperIdentity = PaperKey & Partial<Pick<PaperSummary, 'id' | 'revision'>>

export function identity({
  year,
  subject,
  mode,
  id,
  revision,
  edition,
}: PaperIdentity): PaperIdentity {
  return { year, subject, mode, edition: edition ?? 1, ...(id ? { id, revision } : {}) }
}

export function requireOpen(papers: PaperSummary[], key: PaperIdentity) {
  const found = papers.find(item => samePaper(item, key))
  if (found?.sealed) throw new PaperError('该年份已封存，请返回试卷目录。', 409)
  if (found?.id !== key.id || found?.revision !== key.revision) {
    throw new PaperError('此卷已在另一页面更新，请返回目录查看最新版本。', 409)
  }
}

function detail(data: PaperDetail, key: PaperIdentity): PaperDetail {
  const summary = clean(data)
  if (
    summary.sealed ||
    !samePaper(summary, key) ||
    (key.id && key.id !== summary.id) ||
    itemsOf(data).length !== summary.count
  )
    malformed()
  return { ...summary, items: data.items }
}

export async function loadPaper(workspace: string, signal: AbortSignal, key: PaperSummary) {
  if (key.sealed) throw new PaperError('封存卷无法查看。', 409)
  const res = await request(workspace, signal, '/' + encodeURIComponent(key.id))
  return detail(await res.json(), key)
}

export async function toggleSeal(
  workspace: string,
  signal: AbortSignal,
  key: PaperIdentity,
  sealed: boolean
) {
  const res = await request(workspace, signal, '/seal', { ...identity(key), sealed })
  const changed = clean(await res.json())
  if (!samePaper(changed, key) || changed.sealed !== sealed || (key.id && changed.id !== key.id))
    malformed()
  return changed
}

export async function publicOutline(
  workspace: string,
  signal: AbortSignal,
  year: number
): Promise<PaperDraft> {
  const data = await (await request(workspace, signal, '/public-408?year=' + year)).json()
  assertScope(workspace, signal)
  if (
    !data ||
    data.year !== year ||
    data.mode !== 'real' ||
    data.subject !== '408' ||
    itemsOf(data).length !== 47
  )
    malformed()
  return data
}

export async function examplePaper(
  workspace: string,
  signal: AbortSignal,
  key: PaperKey
): Promise<PaperDraft> {
  const q = new URLSearchParams({ subject: key.subject, year: String(key.year) })
  const data = await (await request(workspace, signal, '/example?' + q)).json()
  if (
    !data ||
    key.mode !== 'sample' ||
    !samePaper(data, key) ||
    typeof data.title !== 'string' ||
    typeof data.structure !== 'string'
  )
    malformed()
  return {
    subject: key.subject,
    year: key.year,
    mode: 'sample',
    title: data.title,
    structure: data.structure,
    items: itemsOf(data),
  }
}

export interface PaperComposition {
  edition: number
  difficulty: string
  prefer_questions?: boolean
  include_sections?: boolean
  subject: PaperSubject
  year: number
  focus: string
  basic: number
  applied: number
}

export async function composePaper(
  workspace: string,
  signal: AbortSignal,
  settings: PaperComposition
) {
  const res = await request(workspace, signal, '/compose', settings).catch(error => {
    if (
      settings.prefer_questions &&
      error instanceof PaperError &&
      error.status === 422 &&
      error.message === '请检查题号、分值和试卷信息。'
    ) {
      throw new PaperError(
        '暂时不能按疑问组卷，请核对年份。若服务尚未更新，可在空闲时双击「重启StudyPilot.cmd」。',
        422
      )
    }
    throw error
  })
  const data = await res.json()
  assertScope(workspace, signal)
  const draft: PaperDraft = data?.draft
  if (
    !draft ||
    draft.id !== undefined ||
    draft.revision !== undefined ||
    draft.mode !== 'sample' ||
    (draft.edition ?? 1) !== settings.edition ||
    draft.year !== settings.year ||
    draft.subject !== settings.subject ||
    !Array.isArray(draft.items)
  )
    malformed()
  if (
    !data.complete ||
    draft.items.length !== settings.basic + settings.applied ||
    data.verified !== draft.items.length
  ) {
    throw new PaperError('已核对的不同题目不足，未发布试卷。请减少题量或选用更多专题。', 422)
  }
  const items = itemsOf(draft)
  if (
    (settings.focus === 'full408' || settings.focus === 'fullmath') &&
    (items.reduce((sum, item) => sum + item.points, 0) !== 150 ||
      items.some(item => !item.question.trim() || !item.answer.trim() || !item.explanation.trim()))
  ) {
    throw new PaperError('整卷分值或解析不完整，未保存。请重新组卷。', 422)
  }
  const comparison = data.comparison as { count: number; repeated: number } | undefined
  if (comparison && (!Number.isInteger(comparison.count) || !Number.isInteger(comparison.repeated)))
    malformed()
  const coverage = data.coverage as { considered: number; matched: number } | undefined
  if (
    settings.prefer_questions &&
    (!coverage ||
      !Number.isInteger(coverage.considered) ||
      !Number.isInteger(coverage.matched) ||
      coverage.matched < 0 ||
      coverage.matched > coverage.considered ||
      coverage.considered > 8)
  )
    malformed()
  return { paper: draft, comparison, coverage }
}

export async function previewPaper(
  workspace: string,
  signal: AbortSignal,
  key: PaperKey,
  file: File
): Promise<PaperPreview> {
  if (!file.size || file.size > 10 * 1024 * 1024 || !/\.(pdf|txt|csv)$/i.test(file.name))
    throw new PaperError('请选择非空且不超过 10 MB 的 PDF、TXT 或 CSV 文件。', 422)
  const form = new FormData()
  form.append('file', file)
  const query = new URLSearchParams({
    subject: key.subject,
    year: String(key.year),
    mode: key.mode,
    edition: String(key.edition ?? 1),
  })
  const data = await (await request(workspace, signal, '/preview?' + query, form)).json()
  if (!Array.isArray(data?.warnings) || !Number.isInteger(data.pages)) malformed()
  return { items: itemsOf(data), warnings: data.warnings, pages: data.pages }
}

export async function savePaper(workspace: string, signal: AbortSignal, draft: PaperDraft) {
  const { title, structure, items } = draft
  const res = await request(workspace, signal, '/save', {
    ...identity(draft),
    title,
    structure,
    items,
  })
  return detail(await res.json(), draft)
}

export async function downloadPaper(
  workspace: string,
  signal: AbortSignal,
  paper: PaperSummary,
  solutions: boolean
) {
  if (paper.sealed || !paper.count) throw new PaperError('该卷暂时无法导出。', 409)
  const res = await request(
    workspace,
    signal,
    '/' + encodeURIComponent(paper.id) + '/print?solutions=' + solutions
  )
  const blob = await res.blob()
  assertScope(workspace, signal)
  if (!blob.size || !blob.type.includes('application/pdf'))
    throw new PaperError('未生成有效的 PDF，请重试。', 502)
  const link = document.createElement('a')
  link.href = URL.createObjectURL(blob)
  link.download = paperName(paper) + (solutions ? ' · 解析' : ' · 试卷') + '.pdf'
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(link.href), 60000)
}
