import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { LockKeyhole, RefreshCw } from 'lucide-react'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import {
  paperSubjects,
  paperName,
  PaperError,
  samePaper,
  type PaperSummary,
  type PaperSubject,
  type PaperMode,
} from '@/lib/paper-api'
import {
  backtestRequest,
  visiblePlan,
  type BacktestKey,
  type BacktestPlan,
} from '@/lib/paper-backtest'
import { button, input, muted, primary, localTime } from './DiagnosisCommon'

type Props = { papers: PaperSummary[]; workspace: string }
type Command = Parameters<typeof backtestRequest>[2]
const table =
  'w-full min-w-[28rem] text-left text-sm tabular-nums [&_th]:p-2 [&_th]:font-medium [&_td]:p-2 [&_tr]:border-b [&_tr]:border-border [&_thead]:bg-muted/50'

function num(n: number) {
  return Number(n.toFixed(2)).toLocaleString('zh-CN')
}
function signed(n: number) {
  return (n > 0 ? '+' : '') + num(n)
}
function pct(n: number) {
  return num(100 * n) + '%'
}
function history(papers: PaperSummary[], key: BacktestKey) {
  return papers
    .filter(
      p =>
        !p.sealed &&
        p.count > 0 &&
        p.subject === key.subject &&
        p.mode === key.mode &&
        p.structure === key.structure &&
        p.year < key.year
    )
    .sort((a, b) => a.year - b.year)
}

export function PaperBacktest({ papers, workspace }: Props) {
  const { t } = useTranslation()
  const [catalog] = useState(papers)
  const [plans, setPlans] = useState<BacktestPlan[] | null>(null)
  const [selected, setSelected] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const request = useRef<AbortController | null>(null)
  const alert = useRef<HTMLDivElement>(null)

  const execute = useCallback(
    async (command: Command) => {
      if (request.current) return
      const controller = new AbortController()
      request.current = controller
      setBusy(true)
      setError('')
      try {
        const rows = await backtestRequest(workspace, controller.signal, command)
        if (controller.signal.aborted || activeWorkspaceId() !== workspace) return
        const visible = rows.filter(plan => visiblePlan(plan, catalog))
        if (command.kind === 'list') {
          setPlans(visible)
        } else if (visible.length) {
          setPlans(previous => [
            visible[0],
            ...(previous ?? []).filter(p => p.id !== visible[0].id),
          ])
          setSelected(visible[0].id)
        } else {
          setSelected('')
          setError('关联年份已封存，请刷新试卷目录。')
        }
      } catch (cause) {
        if (!controller.signal.aborted) {
          if (cause instanceof PaperError && [403, 404, 409].includes(cause.status)) {
            setPlans(null)
            setSelected('')
          }
          setError(
            cause instanceof PaperError ? cause.message : '暂时无法连接本地回测服务，请重试。'
          )
        }
      } finally {
        if (request.current === controller) {
          request.current = null
          setBusy(false)
        }
      }
    },
    [workspace, catalog]
  )

  useEffect(() => {
    void execute({ kind: 'list' })
    return () => {
      request.current?.abort()
      request.current = null
    }
  }, [execute])
  useEffect(() => {
    if (error) alert.current?.focus()
  }, [error])
  const active = plans?.find(p => p.id === selected)
  const refresh = () => void execute({ kind: 'list' })
  return (
    <div className="space-y-5">
      <p className={muted}>
        {t(
          '只比较同卷种、同结构的开放试卷。先用历史年份固定组卷计划，再单独读取目标年标签。真题和原创样卷分开回测。'
        )}
      </p>
      {error && (
        <div
          role="alert"
          tabIndex={-1}
          ref={alert}
          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-red-500/30 bg-red-500/5 p-3 text-sm"
        >
          <p>{error}</p>
          <button disabled={busy} className={button} onClick={refresh}>
            {t('刷新回测记录')}
          </button>
        </div>
      )}
      {busy && (
        <p role="status" className={muted}>
          {t('正在处理回测记录…')}
        </p>
      )}
      {plans && (
        <>
          <BacktestForm
            papers={papers}
            plans={plans}
            busy={busy}
            choose={setSelected}
            freeze={params => void execute({ kind: 'freeze', params })}
          />
          <div className="flex flex-wrap items-end gap-2">
            <label className="min-w-40 flex-1 text-sm font-medium">
              {t('已冻结计划')}
              <select
                className={input + ' mt-1 font-normal'}
                disabled={busy || !plans.length}
                value={active?.id ?? ''}
                onChange={e => setSelected(e.target.value)}
              >
                <option value="">{plans.length ? t('选择计划查看详情') : t('暂无可见计划')}</option>
                {plans.map(p => (
                  <option key={p.id} value={p.id}>
                    {paperName(p)} · {p.structure} · {p.result ? t('已对照') : t('待对照')}
                  </option>
                ))}
              </select>
            </label>
            <button className={button} disabled={busy} onClick={refresh}>
              <RefreshCw size={15} />
              {t('刷新回测记录')}
            </button>
          </div>
          {active && (
            <PlanView
              key={active.id}
              plan={active}
              papers={papers}
              busy={busy}
              evaluate={() => void execute({ kind: 'evaluate', id: active.id })}
            />
          )}
          {plans.some(p => p.result) && <Comparison plans={plans} />}
        </>
      )}
    </div>
  )
}

function BacktestForm({
  papers,
  plans,
  busy,
  choose,
  freeze,
}: {
  papers: PaperSummary[]
  plans: BacktestPlan[]
  busy: boolean
  choose: (id: string) => void
  freeze: (params: BacktestKey) => void
}) {
  const { t } = useTranslation()
  const available = papers.filter(p => !p.sealed && p.count > 0 && p.structure)
  const first = available.find(p => p.mode === 'real') ?? available[0]
  const [subject, setSubject] = useState<PaperSubject>(first?.subject ?? '408')
  const [mode, setMode] = useState<PaperMode>(first?.mode ?? 'real')
  const [version, setVersion] = useState('')
  const [year, setYear] = useState('')
  const [k, setK] = useState('3')
  const structures = [
    ...new Set(
      available.filter(p => p.subject === subject && p.mode === mode).map(p => p.structure)
    ),
  ]
  const structure = structures.includes(version) ? version : (structures[0] ?? '')
  const selected = { subject, mode, structure, year: Number(year), k: Number(k) }
  const validYear = /^\d{4}$/.test(year) && selected.year >= 1980 && selected.year <= 2100
  const before = validYear ? history(papers, selected) : []
  const years = before.filter(p => mode === 'sample' || p.total === 150)
  const duplicate = plans.find(p => samePaper(p, selected) && p.structure === structure)
  const sealed = papers.some(p => samePaper(p, selected) && p.sealed)
  const equal = years.every(p => p.count === years[0].count && p.total === years[0].total)
  const validK = Number.isInteger(selected.k) && selected.k > 0 && selected.k <= 30
  const ready = !!structure && validYear && !sealed && validK && equal && years.length >= 2
  function reset() {
    setVersion('')
    setYear('')
  }
  return (
    <fieldset disabled={busy} className="min-w-0 space-y-3">
      <legend className="font-medium">{t('第一步 · 冻结历史计划')}</legend>
      <div className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
        <label>
          {t('回测卷种')}
          <select
            className={input + ' mt-1'}
            value={subject}
            onChange={e => {
              setSubject(e.target.value as PaperSubject)
              reset()
            }}
          >
            {(Object.keys(paperSubjects) as PaperSubject[]).map(code => (
              <option key={code} value={code}>
                {t(paperSubjects[code])}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('回测资料类型')}
          <select
            className={input + ' mt-1'}
            value={mode}
            onChange={e => {
              setMode(e.target.value as PaperMode)
              reset()
            }}
          >
            <option value="real">{t('历年真题')}</option>
            <option value="sample">{t('原创样卷')}</option>
          </select>
        </label>
        <label>
          {t('结构版本')}
          <select
            className={input + ' mt-1'}
            value={structure}
            onChange={e => setVersion(e.target.value)}
          >
            {!structures.length && <option value="">{t('尚无已录入的试卷')}</option>}
            {structures.map(v => (
              <option key={v} value={v}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          {t('目标年份')}
          <input
            type="number"
            className={input + ' mt-1'}
            placeholder={t('可先冻结再录入目标卷')}
            min={1980}
            max={2100}
            value={year}
            onChange={e => setYear(e.target.value)}
          />
        </label>
        <label>
          {t('考点名额 K')}
          <input
            className={input + ' mt-1'}
            type="number"
            value={k}
            min={1}
            max={30}
            step={1}
            onChange={e => setK(e.target.value)}
          />
        </label>
      </div>
      <div className="space-y-1 rounded-lg bg-muted/40 p-3 text-sm" role="status">
        {validYear && !sealed && (
          <p>
            {t('可比历史年份')}　{years.map(p => p.year).join('、') || t('暂无')}
          </p>
        )}
        {!sealed && before.length > years.length && (
          <p>
            {t('已排除 {{count}} 份未满 150 分的真题。', { count: before.length - years.length })}
          </p>
        )}
        {sealed ? (
          <p>{t('目标年已封存，请选择其他年份。')}</p>
        ) : duplicate ? (
          <p>{t('该目标年已有冻结计划，可直接查看，不能更改已选年份和考点名额。')}</p>
        ) : !structure ? (
          <p>{t('请先在目录中录入同卷种、同结构的试卷。')}</p>
        ) : !validYear ? (
          <p>{t('输入 1980 至 2100 之间的目标年，只会使用在此之前的历史卷。')}</p>
        ) : years.length < 2 ? (
          <p>{t('至少需要两份更早的同结构试卷。')}</p>
        ) : !equal ? (
          <p>{t('历史卷题量或总分不一致，请分别设置结构版本。')}</p>
        ) : !validK ? (
          <p>{t('考点名额须为 1 到 30 之间的整数。')}</p>
        ) : (
          <p>
            {t(
              '近期加权方案和等权基线使用相同题量、分值和考点名额。冻结后不可修改，名额不能超过历史考点数。'
            )}
          </p>
        )}
      </div>
      {duplicate && !sealed ? (
        <button className={button} onClick={() => choose(duplicate.id)}>
          {t('查看已冻结计划')}
        </button>
      ) : (
        <button className={primary} disabled={!ready} onClick={() => freeze(selected)}>
          <LockKeyhole size={15} />
          {t('冻结计划')}
        </button>
      )}
    </fieldset>
  )
}
function PlanView({
  plan,
  papers,
  busy,
  evaluate,
}: {
  plan: BacktestPlan
  papers: PaperSummary[]
  busy: boolean
  evaluate: () => void
}) {
  const { t } = useTranslation()
  const { baseline, candidate, result } = plan
  const target = papers.find(p => samePaper(p, plan) && !p.sealed && p.count > 0)
  const chapters = Array.from(
    new Set([
      ...Object.keys(baseline.chapters),
      ...Object.keys(candidate.chapters),
      ...Object.keys(result?.actual ?? {}),
    ])
  )
  const kinds = Array.from(
    new Set([
      ...Object.keys(baseline.types),
      ...Object.keys(candidate.types),
      ...Object.keys(result?.actual_types ?? {}),
    ])
  )
  const canEvaluate =
    target &&
    target.structure === plan.structure &&
    target.count === plan.count &&
    target.total === plan.total
  return (
    <section className="space-y-4 border-t border-border pt-4">
      <div>
        <h3 className="font-semibold">
          {paperName(plan)} · {plan.structure}
        </h3>
        <p className={muted}>
          {t('冻结于')} {localTime(plan.frozen_at)}
        </p>
        <p className="mt-2 text-sm">
          {t('输入年份')}　{plan.years.join('、')}
        </p>
        <p className={muted}>
          {t('样本 {{n}} 套 · 每套 {{count}} 题 · {{total}} 分 · 考点名额 {{k}} 个', {
            n: plan.years.length,
            count: plan.count,
            total: plan.total,
            k: plan.k,
          })}
        </p>
      </div>
      {plan.annual?.length > 0 && (
        <details className="space-y-2 text-sm">
          <summary className="cursor-pointer font-medium text-primary">
            {t('查看各历史年份的章节、考点与题型')}
          </summary>
          {plan.label_version && (
            <p>
              {t('标签版本　')}
              {plan.label_version}
            </p>
          )}
          {plan.method && (
            <p>
              {t('统计方法　')}
              {plan.method}
            </p>
          )}
          {plan.annual.map((row, i) => (
            <details key={row.year} className="space-y-2 rounded-lg bg-muted/40 p-3">
              <summary className="cursor-pointer">
                {row.year} {t('年')}
                {plan.input_revisions?.[i] &&
                  ' · ' + t('输入版本 {{n}}', { n: plan.input_revisions[i] })}
              </summary>
              <p>
                <b>{t('章节分值　')}</b>
                {Object.entries(row.chapters)
                  .map(([k, v]) => k + ' ' + num(v))
                  .join('、')}
              </p>
              <p>
                <b>{t('考点分值　')}</b>
                {Object.entries(row.topics)
                  .map(([k, v]) => k + ' ' + num(v))
                  .join('、')}
              </p>
              <p>
                <b>{t('题型题量　')}</b>
                {Object.entries(row.types)
                  .map(([k, v]) => k + ' ' + v)
                  .join('、')}
              </p>
            </details>
          ))}
        </details>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {[candidate, baseline].map((b, i) => (
          <div key={i} className="space-y-2 rounded-xl border border-border p-3 text-sm">
            <h4 className="font-semibold">{i ? t('均值基线') : t('近期加权方案')}</h4>
            <p className={muted}>
              {i ? t('各年等权，按历史频率选取考点。') : t('近期试卷权重更高。')}
            </p>
            <ol className="list-decimal space-y-1 pl-5">
              {b.topics.map((topic, index) => (
                <li key={index}>{topic}</li>
              ))}
            </ol>
          </div>
        ))}
      </div>
      {result && (
        <div className="space-y-2">
          <h4 className="font-semibold">{t('目标年对照结果')}</h4>
          <p className={muted}>
            {t('对照于')} {localTime(result.evaluated_at)}
            {target &&
              result.target_revision !== undefined &&
              target.revision !== result.target_revision &&
              t(' · 目标卷后来有更新，仍展示首次对照结果。')}
          </p>
          <div className="overflow-x-auto">
            <table className={table}>
              <thead>
                <tr>
                  <th>{t('指标')}</th>
                  <th>{t('近期加权方案')}</th>
                  <th>{t('均值基线')}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>{t('章节平均绝对误差（分）')}</td>
                  <td>{num(result.candidate.mae)}</td>
                  <td>{num(result.baseline.mae)}</td>
                </tr>
                <tr>
                  <td>{t('考点覆盖率')}</td>
                  <td>{pct(result.candidate.coverage)}</td>
                  <td>{pct(result.baseline.coverage)}</td>
                </tr>
              </tbody>
            </table>
          </div>
          <p className={muted}>
            {t(
              '章节误差越小越好。覆盖率按预先选择的考点在目标卷中的分值占比计算。若多年的表现未稳定改善，优先沿用均值基线。'
            )}
          </p>
        </div>
      )}
      <div className="overflow-x-auto">
        <table className={table}>
          <caption className="pb-2 text-left font-medium">{t('章节分值（分）')}</caption>
          <thead>
            <tr>
              <th>{t('章节')}</th>
              <th>{t('近期加权')}</th>
              <th>{t('均值基线')}</th>
              {result && <th>{t('目标年')}</th>}
            </tr>
          </thead>
          <tbody>
            {chapters.map(k => (
              <tr key={k}>
                <th scope="row">{k}</th>
                <td>{num(candidate.chapters[k] ?? 0)}</td>
                <td>{num(baseline.chapters[k] ?? 0)}</td>
                {result && <td>{num(result.actual[k] ?? 0)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="overflow-x-auto">
        <table className={table}>
          <caption className="pb-2 text-left font-medium">
            {t('题型题量（题）')}
            {result && t(' · 括号内为计划减实际')}
          </caption>
          <thead>
            <tr>
              <th>{t('题型')}</th>
              <th>{t('近期加权')}</th>
              <th>{t('均值基线')}</th>
              {result && <th>{t('目标年')}</th>}
            </tr>
          </thead>
          <tbody>
            {kinds.map(k => (
              <tr key={k}>
                <th scope="row">{k}</th>
                <td>
                  {candidate.types[k] ?? 0}
                  {result && ' (' + signed(result.candidate.type_delta[k] ?? 0) + ')'}
                </td>
                <td>
                  {baseline.types[k] ?? 0}
                  {result && ' (' + signed(result.baseline.type_delta[k] ?? 0) + ')'}
                </td>
                {result && <td>{result.actual_types[k] ?? 0}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!result && (
        <div className="space-y-2">
          <h4 className="font-medium">{t('第二步 · 对照目标卷')}</h4>
          <p className={muted}>
            {!target
              ? t('计划已保存。录入同卷种、同结构的目标卷后可回来对照。')
              : !canEvaluate
                ? t('目标卷的结构、题量或总分与冻结计划不一致。请先核对目录。')
                : t('点击后读取目标年标签并保存首次对照结果。请先确认目标卷已校对完毕。')}
          </p>
          <button className={primary} disabled={busy || !canEvaluate} onClick={evaluate}>
            {t('读取目标年并对照')}
          </button>
        </div>
      )}
    </section>
  )
}

function Comparison({ plans }: { plans: BacktestPlan[] }) {
  const { t } = useTranslation()
  const completed = plans.filter(p => p.result).sort((a, b) => b.year - a.year)
  return (
    <section className="space-y-2 border-t border-border pt-4">
      <h3 className="font-medium">{t('逐年对照')}</h3>
      <p className={muted}>
        {t(
          '每行先列近期加权方案，再列均值基线。请按相同卷种、资料类型和结构比较。历史分布供复习参考，不能预测未来考题。'
        )}
      </p>
      <div className="overflow-x-auto">
        <table className={table}>
          <thead>
            <tr>
              <th>{t('目标卷')}</th>
              <th>{t('历史样本')}</th>
              <th>{t('章节误差（分）')}</th>
              <th>{t('覆盖率')}</th>
            </tr>
          </thead>
          <tbody>
            {completed.map(
              p =>
                p.result && (
                  <tr key={p.id}>
                    <th scope="row">
                      {paperName(p)} · {p.structure} · {t('考点名额 {{k}}', { k: p.k })}
                    </th>
                    <td>{p.years.length}</td>
                    <td>
                      {num(p.result.candidate.mae)} / {num(p.result.baseline.mae)}
                    </td>
                    <td>
                      {pct(p.result.candidate.coverage)} / {pct(p.result.baseline.coverage)}
                    </td>
                  </tr>
                )
            )}
          </tbody>
        </table>
      </div>
    </section>
  )
}
