import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { apiFetch } from '@/shared/api/client'

const ROOT = '/api/question-notebook/practice/question-memory'
const subjects = ['408', 'math', 'other'] as const
const statuses = ['observed', 'confused', 'mistake', 'repeated', 'resolved', 'ignored'] as const
const kinds = ['question', 'confused', 'mistake', 'resolved'] as const

export interface MemoryTopic {
  subject: (typeof subjects)[number]
  topic: string
  status: (typeof statuses)[number]
  manual: boolean
  latest_id: number
  updated_at: number
  questions: number
  confused: number
  mistakes: number
  days: number
  rounds?: number
  error_rounds?: number
  doubt_rounds?: number
  returned?: boolean
  stale?: boolean
  priority?: number
  recent: { at: number; kind: (typeof kinds)[number] }[]
}

export interface QuestionMemoryData {
  enabled: boolean
  recall_enabled?: boolean
  recall_topics?: string[]
  study_memory?: { markdown: string; revision: string; status: string; pending?: number; batch?: number } | null
  topics: MemoryTopic[]
}

export type MemoryAction =
  | { action: 'save_memory'; markdown: string; revision: string }
  | { action: 'pause' | 'resume' | 'allow_recall' | 'disable_recall' }
  | ({ action: 'resolve' | 'ignore' | 'undo' } & Pick<
      MemoryTopic,
      'subject' | 'topic' | 'latest_id'
    >)

export class QuestionMemoryError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message)
  }
}

function validTime(seconds: number) {
  return Number.isFinite(seconds) && Number.isFinite(new Date(seconds * 1000).getTime())
}

function validTopic(item: MemoryTopic) {
  return (
    item &&
    subjects.includes(item.subject) &&
    typeof item.topic === 'string' &&
    item.topic.trim().length > 0 &&
    statuses.includes(item.status) &&
    typeof item.manual === 'boolean' &&
    Number.isSafeInteger(item.latest_id) &&
    validTime(item.updated_at) &&
    [item.questions, item.confused, item.mistakes, item.days].every(
      n => Number.isSafeInteger(n) && n >= 0
    ) &&
    (item.rounds === undefined ||
      (typeof item.returned === 'boolean' &&
        typeof item.stale === 'boolean' &&
        [item.rounds, item.error_rounds, item.doubt_rounds, item.priority].every(
          n => typeof n === 'number' && Number.isSafeInteger(n) && n >= 0
        ))) &&
    Array.isArray(item.recent) &&
    item.recent.every(event => event && kinds.includes(event.kind) && validTime(event.at))
  )
}

export async function questionMemoryRequest(
  workspace: string,
  signal: AbortSignal,
  mutation?: MemoryAction
): Promise<QuestionMemoryData> {
  if (activeWorkspaceId() !== workspace) {
    throw new QuestionMemoryError('工作区已切换，请重新打开学情档案。', 409)
  }
  const response = await apiFetch(scopedUrl(ROOT, workspace), {
    cache: 'no-store',
    signal,
    ...(mutation && {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(mutation),
    }),
  })
  if (!response.ok) {
    if (mutation?.action === 'save_memory') {
      const detail = (await response.json().catch(() => null))?.detail
      throw new QuestionMemoryError(typeof detail === 'string' ? detail : '未能保存。请保留原有三个标题，全文不超过 3000 字。', response.status)
    }
    const messages: Record<number, string> = {
      404: '本地服务尚未支持提问记录。请在空闲时重启 StudyPilot，再刷新此处。',
      409: '该主题已有新记录，请刷新后再操作。',
      422: '未能确认这条记录，请刷新后重试。',
    }
    throw new QuestionMemoryError(
      messages[response.status] ?? '暂时无法读取或更新提问记录，请刷新重试。',
      response.status
    )
  }
  const data = await response.json().catch(() => null)
  if (
    typeof data?.enabled !== 'boolean' ||
    !Array.isArray(data.topics) ||
    !data.topics.every(validTopic)
  ) {
    throw new QuestionMemoryError('提问记录返回不完整，请刷新重试。', 502)
  }
  return data
}
