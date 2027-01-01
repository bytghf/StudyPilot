import { apiFetch, apiUrl } from '@/lib/api'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'

const ROOT = '/api/question-notebook/practice/diagnosis'

export type Stage = 'diagnostic' | 'drill' | 'variant' | 'waiting' | 'retest' | 'done' | 'disputed'
export type Edge = [string, string]
export interface MethodCard {
  title: string
  recognize: string
  condition: string
  reason: string
  steps: string[]
  pitfall: string
  example: string
  source: string
}
export interface SkillStat {
  independent: number
  correct: number
  assisted: number
  status: string
}
export interface Lesson {
  id: string
  title: string
  subject: string
  skills: Record<string, string>
  edges: Edge[]
  cards: Record<string, MethodCard>
  stats: Record<string, SkillStat>
}
export interface RunSummary {
  run_id: string
  entry_id: number | null
  source: string
  lesson: string
  stage: Stage
  revision: number
  created_at: number
  updated_at: number
  due_at: number | null
  summary: string
  weak: string[]
  count: number
}
export interface DiagnosisQuestion {
  prompt: string
  format: string
  hint: string | null
  stage: Stage
  skill: string
}
export interface DiagnosisAttempt {
  prompt: string
  skill: string
  stage: Stage
  answer: string
  user_answer: string
  explanation: string
  correct: boolean
  independent: boolean
  hints_used: number
  response_time: number
  recorded_at: number
}
export interface RunDetail extends RunSummary {
  reason: string
  note: string
  attempts: DiagnosisAttempt[]
  question: DiagnosisQuestion | null
}
export interface DiagnosisData {
  now: number
  entry: {
    id: number
    question: string
    user_answer: string
    result: string
    recommended: string | null
  } | null
  lessons: Lesson[]
  runs: RunSummary[]
  current: RunDetail | null
}
type Current = Pick<RunSummary, 'run_id' | 'revision'>
export type DiagnosisAction =
  | { action: 'start'; entry_id?: number; lesson: string; reason: string }
  | { action: 'edges'; lesson: string; edges: Edge[]; previous_edges: Edge[] }
  | (Current &
      (
        | { action: 'hint' | 'dispute' }
        | { action: 'note'; note: string }
        | { action: 'answer'; answer: string; independent: boolean }
      ))

export class DiagnosisError extends Error {
  constructor(
    message: string,
    readonly status: number
  ) {
    super(message)
  }
}

export async function diagnosisRequest(
  workspace: string,
  target: { entryId?: number; runId?: string },
  signal: AbortSignal,
  mutation?: DiagnosisAction & { request_id: string }
): Promise<DiagnosisData> {
  const query = new URLSearchParams()
  if (!mutation) {
    if (target.runId) query.set('run_id', target.runId)
    else if (target.entryId) query.set('entry_id', String(target.entryId))
  }
  if (activeWorkspaceId() !== workspace) {
    throw new DiagnosisError('工作区已切换，请重新打开学情档案。', 409)
  }
  const path = scopedUrl(query.size ? ROOT + '?' + query.toString() : ROOT, workspace)
  const response = await apiFetch(apiUrl(path), {
    cache: 'no-store',
    signal,
    ...(mutation
      ? {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(mutation),
        }
      : {}),
  })
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const fallback =
      response.status === 409
        ? '记录已更新，请重新载入。'
        : response.status === 422
          ? '请检查作答内容与格式。'
          : response.status === 404
            ? '找不到该题或诊断记录，请返回学情档案。'
            : '暂时无法保存或读取记录，请重试。'
    throw new DiagnosisError(
      typeof data?.detail === 'string' && /[\u4e00-\u9fff]/.test(data.detail)
        ? data.detail
        : fallback,
      response.status
    )
  }
  if (
    !Array.isArray(data?.lessons) ||
    !data.lessons.length ||
    !Array.isArray(data.runs) ||
    !Number.isFinite(data.now) ||
    (mutation?.action !== 'edges' && target.runId && data.current?.run_id !== target.runId) ||
    (!mutation && !target.runId && target.entryId && data.entry?.id !== target.entryId) ||
    (mutation && mutation.action !== 'edges' && !data.current?.run_id) ||
    (data.current && !data.lessons.some((item: Lesson) => item.id === data.current.lesson))
  ) {
    throw new DiagnosisError('返回的记录不完整，请重新载入。', 502)
  }
  return data
}
