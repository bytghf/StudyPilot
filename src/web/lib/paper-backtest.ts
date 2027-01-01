import { apiFetch, apiUrl } from '@/lib/api'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { PAPER_ROOT, PaperError, type PaperKey, type PaperSummary } from '@/lib/paper-api'

type Breakdown = Record<string, number>
export interface Blueprint {
  chapters: Breakdown
  topics: string[]
  types: Breakdown
}

export interface BacktestMetrics {
  mae: number
  coverage: number
  type_delta: Breakdown
}

export interface BacktestResult {
  actual: Breakdown
  actual_types: Breakdown
  baseline: BacktestMetrics
  candidate: BacktestMetrics
  evaluated_at: number
  target_revision?: number
}

export interface BacktestKey extends PaperKey {
  structure: string
  k: number
}

export interface BacktestPlan extends BacktestKey {
  id: string
  years: number[]
  annual: { year: number; chapters: Breakdown; topics: Breakdown; types: Breakdown }[]
  count: number
  total: number
  label_version?: string
  method?: string
  input_revisions?: number[]
  frozen_at: number
  baseline: Blueprint
  candidate: Blueprint
  result: BacktestResult | null
}

export function visiblePlan(plan: BacktestPlan, papers: PaperSummary[]) {
  return !papers.some(
    p =>
      p.sealed &&
      p.subject === plan.subject &&
      p.mode === plan.mode &&
      (p.year === plan.year || plan.years.includes(p.year))
  )
}

function isBreakdown(value: unknown) {
  return (
    !!value &&
    typeof value === 'object' &&
    !Array.isArray(value) &&
    Object.values(value).every(n => Number.isFinite(n))
  )
}

function validBlueprint(b: Blueprint) {
  return (
    isBreakdown(b?.chapters) &&
    isBreakdown(b.types) &&
    Array.isArray(b.topics) &&
    b.topics.every(topic => typeof topic === 'string')
  )
}

function validMetrics(m: BacktestMetrics) {
  return Number.isFinite(m?.mae) && Number.isFinite(m?.coverage) && isBreakdown(m?.type_delta)
}

function validate(plan: BacktestPlan) {
  const r = plan?.result
  if (
    !plan?.id ||
    !['408', 'math1', 'math2'].includes(plan.subject) ||
    !['real', 'sample'].includes(plan.mode) ||
    !plan.structure ||
    !Number.isInteger(plan.year) ||
    !Array.isArray(plan.years) ||
    !plan.years.every(y => Number.isInteger(y) && y < plan.year) ||
    (plan.annual != null &&
      (!Array.isArray(plan.annual) ||
        !plan.annual.every(
          row =>
            plan.years.includes(row?.year) &&
            isBreakdown(row.chapters) &&
            isBreakdown(row.topics) &&
            isBreakdown(row.types)
        ))) ||
    !validBlueprint(plan.candidate) ||
    !validBlueprint(plan.baseline) ||
    (r !== null &&
      (!isBreakdown(r?.actual) ||
        !isBreakdown(r.actual_types) ||
        !validMetrics(r.baseline) ||
        !validMetrics(r.candidate)))
  ) {
    throw new PaperError('回测记录不完整，请重新读取。', 502)
  }
  return plan
}

type Request =
  { kind: 'list' } | { kind: 'freeze'; params: BacktestKey } | { kind: 'evaluate'; id: string }

export async function backtestRequest(
  workspace: string,
  signal: AbortSignal,
  action: Request
): Promise<BacktestPlan[]> {
  if (workspace !== activeWorkspaceId() || signal.aborted)
    throw new PaperError('工作区已切换，请重新打开回测。', 409)
  const path =
    PAPER_ROOT +
    '/backtests' +
    (action.kind === 'list'
      ? ''
      : action.kind === 'freeze'
        ? '/freeze'
        : '/' + encodeURIComponent(action.id) + '/evaluate')
  const res = await apiFetch(apiUrl(scopedUrl(path, workspace)), {
    cache: 'no-store',
    signal,
    ...(action.kind === 'list'
      ? {}
      : {
          method: 'POST',
          ...(action.kind === 'freeze'
            ? {
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(action.params),
              }
            : {}),
        }),
  })
  const data = await res.json().catch(() => null)
  if (workspace !== activeWorkspaceId() || signal.aborted)
    throw new PaperError('工作区已切换，请重新打开回测。', 409)
  if (!res.ok) {
    const fallback =
      res.status === 409
        ? '计划或试卷有更新，请刷新目录后重试。'
        : res.status === 422
          ? '请核对卷种、结构版本、输入年份和考点名额。'
          : '回测暂时不可用，请重试。'
    throw new PaperError(
      typeof data?.detail === 'string' && /[\u4e00-\u9fff]/.test(data.detail)
        ? data.detail
        : fallback,
      res.status
    )
  }
  if (action.kind === 'list') {
    if (!Array.isArray(data?.plans)) throw new PaperError('回测列表不完整，请刷新重试。', 502)
    return data.plans.map(validate)
  }
  const plan = validate(data)
  if (
    action.kind === 'evaluate'
      ? plan.id !== action.id || !plan.result
      : plan.subject !== action.params.subject ||
        plan.mode !== action.params.mode ||
        plan.year !== action.params.year ||
        plan.structure !== action.params.structure ||
        plan.k !== action.params.k
  )
    throw new PaperError('返回的计划与当前选择不匹配，请刷新后核对。', 409)
  return [plan]
}
