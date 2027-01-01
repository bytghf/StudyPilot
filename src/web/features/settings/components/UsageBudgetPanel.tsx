'use client'

import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronLeft, ChevronRight, RefreshCw } from 'lucide-react'
import { inputClass } from '@/components/settings/shared'
import { isApiError } from '@/shared/api/errors'
import { fetchBudget, saveBudget, type BudgetRecord, type UsageBudget } from '@/lib/usage-budget'

const views = {
  by_model: '模型',
  by_feature: '功能',
  by_provider: '服务商',
  by_day: '日期',
  records: '请求明细',
} as const
type View = keyof typeof views

const statuses: Record<BudgetRecord['status'], string> = {
  reserved: '已预留',
  success: '已完成',
  estimated: '用量估算',
  failed: '失败',
  uncertain: '待核实',
}

const labels = new Map([
  ['embedding', '向量化'],
  ['vision', '图片识别'],
  ['chat', '对话'],
  ['llm', '文本生成'],
  ['deepseek', 'DeepSeek'],
  ['local', '本地服务'],
])
const label = (name: string) => labels.get(name) ?? (name || '未标注')
const number = new Intl.NumberFormat('zh-CN')
// 与后台账本的十亿分之一元精度一致，避免小额费用被显示为零。
const money = new Intl.NumberFormat('zh-CN', {
  style: 'currency',
  currency: 'CNY',
  minimumFractionDigits: 2,
  maximumFractionDigits: 9,
})
const button =
  'rounded-lg px-2 py-1.5 hover:bg-[var(--muted)] disabled:opacity-40 disabled:cursor-not-allowed'
const cell = 'whitespace-nowrap px-3 py-2.5 text-right'
const start = 'px-3 py-2.5 text-left'
const row = 'border-b border-[var(--border)] last:border-0'

function nextMonth(month: string, step: number) {
  const [year, value] = month.split('-').map(Number)
  return new Date(Date.UTC(year, value - 1 + step, 1)).toISOString().slice(0, 7)
}

function CostTable({ data, view }: { data: UsageBudget; view: View }) {
  if (!data.total_calls) {
    return (
      <p className="py-5 text-center text-xs text-[var(--muted-foreground)]">
        所选月份暂无请求记录
      </p>
    )
  }
  const columns =
    view === 'records'
      ? ['北京时间', '模型与服务商', '功能', '状态', '输入', '输出', '缓存命中', '估算费用', '预留']
      : [views[view], '请求数', '输入', '输出', '估算费用', '预留']
  return (
    <div className="max-h-80 overflow-auto rounded-lg border border-[var(--border)]">
      <table className="w-full text-xs tabular-nums" aria-label={views[view] + '费用统计'}>
        <thead className="sticky top-0 bg-[var(--muted)] text-[var(--muted-foreground)]">
          <tr>
            {columns.map((title, i) => (
              <th
                scope="col"
                key={title}
                className={i === 0 || (view === 'records' && i === 1) ? start : cell}
              >
                {title}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view === 'records'
            ? data.records.map((r, index) => (
                <tr key={index} className={row}>
                  <td className={start}>
                    <time dateTime={r.started_at} className="whitespace-nowrap">
                      {r.started_at.slice(5, 19).replace('T', ' ')}
                    </time>
                  </td>
                  <td className={start}>
                    {r.model}
                    <div className="text-[var(--muted-foreground)]">{label(r.provider)}</div>
                  </td>
                  <td className={cell}>{label(r.feature)}</td>
                  <td className={cell}>{statuses[r.status]}</td>
                  <td className={cell}>{number.format(r.input_tokens)}</td>
                  <td className={cell}>{number.format(r.output_tokens)}</td>
                  <td className={cell}>{number.format(r.cached_tokens)}</td>
                  <td className={cell}>{money.format(r.spent_cny)}</td>
                  <td className={cell}>{money.format(r.reserved_cny)}</td>
                </tr>
              ))
            : data[view].map(g => (
                <tr key={g.name} className={row}>
                  <th scope="row" className={start + ' font-medium'}>
                    {label(g.name)}
                  </th>
                  <td className={cell}>{number.format(g.calls)}</td>
                  <td className={cell}>{number.format(g.input_tokens)}</td>
                  <td className={cell}>{number.format(g.output_tokens)}</td>
                  <td className={cell}>{money.format(g.spent_cny)}</td>
                  <td className={cell}>{money.format(g.reserved_cny)}</td>
                </tr>
              ))}
        </tbody>
      </table>
    </div>
  )
}

type Query = { month: string; page: number }
type Snapshot = { query: Query; data?: UsageBudget; forbidden?: boolean }

export default function UsageBudgetPanel() {
  const { t } = useTranslation()
  const [query, setQuery] = useState<Query>({ month: '', page: 1 })
  const [snapshot, setSnapshot] = useState<Snapshot>()
  const [view, setView] = useState<View>('by_model')
  const [draft, setDraft] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    fetchBudget(query.month, query.page, signal)
      .then(data => {
        if (!signal.aborted) setSnapshot({ query, data })
      })
      .catch(error => {
        if (!signal.aborted)
          setSnapshot({ query, forbidden: isApiError(error) && error.status === 403 })
      })
    return () => controller.abort()
  }, [query])

  if (snapshot?.forbidden) return null
  if (snapshot?.query !== query) {
    return (
      <p role="status" className="mb-6 text-sm text-[var(--muted-foreground)]">
        正在读取月度费用…
      </p>
    )
  }
  const data = snapshot.data
  if (!data) {
    return (
      <div role="alert" className="mb-6 flex items-center gap-3 text-sm text-[var(--destructive)]">
        读取月度费用失败。
        <button type="button" className={button} onClick={() => setQuery({ ...query })}>
          重新读取
        </button>
      </div>
    )
  }

  const current = data.month === data.current_month
  const usage = data.spent_cny + data.reserved_cny
  const percentage = (usage / data.limit_cny) * 100
  const valid =
    draft !== null &&
    /^\d{3}(\.\d{1,2})?$/.test(draft) &&
    Number(draft) >= 100 &&
    Number(draft) <= 200
  const pages = Math.ceil(data.total_calls / 30)
  const showUncertain = view === 'records' && data.records.some(r => r.status === 'uncertain')
  const load = (month: string, page = 1) => {
    setNotice('')
    setDraft(null)
    setQuery({ month, page })
  }
  async function save() {
    if (!valid || saving || !current) return
    setSaving(true)
    setNotice('')
    try {
      const updated = await saveBudget(Number(draft))
      setSnapshot({ query, data: updated })
      setDraft(null)
      setNotice('月度预算已保存。')
    } catch (error) {
      if (isApiError(error) && error.status === 403) setSnapshot({ query, forbidden: true })
      else setNotice('预算保存失败，请刷新核对后重试。')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section
      aria-label="月度费用与预算"
      className="mb-8 space-y-4 border-b border-[var(--border)] pb-6 text-sm"
    >
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="mr-auto font-medium">月度费用与预算</h2>
        <div className="flex items-center gap-1 text-xs">
          <button
            type="button"
            className={button}
            aria-label="上个月"
            disabled={saving || data.month <= '1970-01'}
            onClick={() => load(nextMonth(data.month, -1))}
          >
            <ChevronLeft size={15} />
          </button>
          <span className="tabular-nums">{data.month}</span>
          <button
            type="button"
            className={button}
            aria-label="下个月"
            disabled={saving || current}
            onClick={() => load(nextMonth(data.month, 1))}
          >
            <ChevronRight size={15} />
          </button>
          {!current && (
            <button type="button" className={button} onClick={() => load('')}>
              本月
            </button>
          )}
          <button
            type="button"
            className={button}
            aria-label="刷新费用"
            disabled={saving}
            onClick={() => load(current ? '' : data.month, current ? 1 : data.page)}
          >
            <RefreshCw size={14} />
          </button>
        </div>
      </div>
      <div className="space-y-3 rounded-xl border border-[var(--border)] p-4 tabular-nums">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <span className="text-xs text-[var(--muted-foreground)]">可用预算</span>
          <strong className="mr-auto break-all text-xl font-semibold">
            {money.format(data.remaining_cny)}
          </strong>
          <span className="text-xs">上限 {money.format(data.limit_cny)}</span>
          {current && draft === null && (
            <button
              type="button"
              className={button + ' text-xs text-[var(--primary)]'}
              onClick={() => {
                setNotice('')
                setDraft(String(data.limit_cny))
              }}
            >
              调整预算
            </button>
          )}
        </div>
        {current && draft !== null && (
          <form
            className="space-y-1"
            onSubmit={event => {
              event.preventDefault()
              void save()
            }}
          >
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <label className="flex items-center gap-2">
                每月上限（元）
                <span className="w-28">
                  <input
                    className={inputClass}
                    inputMode="decimal"
                    value={draft}
                    disabled={saving}
                    aria-invalid={!valid}
                    onChange={event => setDraft(event.target.value)}
                  />
                </span>
              </label>
              <button
                type="submit"
                disabled={!valid || saving || Number(draft) === data.limit_cny}
                className="rounded-lg bg-[var(--primary)] px-3 py-2 text-[var(--primary-foreground)] disabled:opacity-40"
              >
                {saving ? '保存中…' : '保存'}
              </button>
              <button
                type="button"
                disabled={saving}
                className={button}
                onClick={() => {
                  setDraft(null)
                  setNotice('')
                }}
              >
                取消
              </button>
            </div>
            <p
              className={
                valid
                  ? 'text-xs text-[var(--muted-foreground)]'
                  : 'text-xs text-[var(--destructive)]'
              }
            >
              可设为 100 至 200 元，最多两位小数。保存后本月生效，后续月份沿用。
            </p>
            {valid && Number(draft) <= usage && (
              <p className="text-xs text-[var(--warning)]">保存后将暂停新付费请求。</p>
            )}
          </form>
        )}
        {notice && (
          <p role="status" className="text-xs">
            {notice}
          </p>
        )}
        <div
          role="progressbar"
          aria-label="预算占用比例"
          aria-valuenow={Math.min(100, percentage)}
          className="h-2 overflow-hidden rounded-full bg-[var(--muted)]"
        >
          <div
            style={{ width: Math.min(100, percentage) + '%' }}
            className={
              'h-full rounded-full ' +
              (data.exhausted
                ? 'bg-[var(--destructive)]'
                : data.warning
                  ? 'bg-[var(--warning)]'
                  : 'bg-[var(--primary)]')
            }
          />
        </div>
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs">
          <span>估算费用 {money.format(data.spent_cny)}</span>
          <span>已预留 {money.format(data.reserved_cny)}</span>
          <span className="ml-auto">{number.format(data.total_calls)} 次请求</span>
        </div>
        {current && (data.warning || data.exhausted) && (
          <p
            role="alert"
            className={
              'text-xs ' + (data.exhausted ? 'text-[var(--destructive)]' : 'text-[var(--warning)]')
            }
          >
            {data.exhausted
              ? '本月可用预算已用尽，已暂停新付费请求。'
              : '估算费用和预留金额已占预算的 80% 或以上。'}
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-1 text-xs" role="group" aria-label="费用分组">
        {(Object.keys(views) as View[]).map(key => (
          <button
            type="button"
            key={key}
            aria-pressed={view === key}
            onClick={() => setView(key)}
            className={
              button +
              (key === view ? ' bg-[var(--muted)] font-medium' : ' text-[var(--muted-foreground)]')
            }
          >
            {views[key]}
          </button>
        ))}
      </div>
      {showUncertain && (
        <p role="status" className="text-xs leading-relaxed text-[var(--warning)]">
          {t('本页“待核实”请求的用量为预估值，暂按原预留金额占用预算。请核对服务商账单，确认实际扣费。')}
        </p>
      )}
      <CostTable view={view} data={data} />
      {view === 'records' && pages > 1 && (
        <div className="flex items-center justify-end gap-2 text-xs">
          <button
            type="button"
            className={button}
            disabled={saving || data.page <= 1}
            onClick={() => load(data.month, data.page - 1)}
          >
            上一页
          </button>
          第 {data.page} / {pages} 页
          <button
            type="button"
            className={button}
            disabled={saving || data.page >= pages}
            onClick={() => load(data.month, data.page + 1)}
          >
            下一页
          </button>
        </div>
      )}
      <div className="space-y-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
        <p>
          {t('所有账户共享月度预算。按北京时间统计启用后接入预算管理的请求。')}
          {!showUncertain && t('实际费用以服务商账单为准。')}
        </p>
        <details>
          <summary className="cursor-pointer">费用和词元如何计算？</summary>
          <p>
            输入、输出和缓存命中以词元计，缓存命中已包含在输入中。预留中的请求暂列预计输入和最大输出。
          </p>
          <p>请求发出前预留预算。用量回执缺失或数据异常时，按预留额估算。确认未计费的失败请求记为零。</p>
          <p>
            按内置价格表估算。DeepSeek 周一至周五 09:00–12:00 和 14:00–18:00
            使用高峰价，未扣除节假日。
          </p>
        </details>
      </div>
    </section>
  )
}
