import { useEffect, useRef, useState } from 'react'
import { useRouter } from 'next/navigation'
import { useTranslation } from 'react-i18next'
import { apiFetch, apiUrl } from '@/lib/api'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { questionBankRoute } from '@/lib/learning-routes'
import { randomUuid } from '@/lib/random-uuid'
import { PAPER_ROOT, type PaperDetail } from '@/lib/paper-api'
import { button, input, muted, panel, primary } from './DiagnosisCommon'

import { PaperReview, type RecordItem } from './PaperReview'

function goodScore(value: string | null, max: number) {
  return (
    value === null ||
    (value.trim() !== '' && Number(value) >= 0 && Number(value) <= max && Number(value) % 0.5 === 0)
  )
}

export function PaperResults({
  paper,
  onDirty,
}: {
  paper: PaperDetail
  onDirty: (value: boolean) => void
}) {
  const { t } = useTranslation()
  const [workspace] = useState(activeWorkspaceId)
  const router = useRouter()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [comparison, setComparison] = useState<
    { title: string; attempt_id: string; earned: number; created_at: number }[]
  >([])
  const [records, setRecords] = useState<RecordItem[]>([])
  const [entries, setEntries] = useState<(string | null)[]>(() => paper.items.map(() => ''))
  const [saved, setSaved] = useState(false)
  const [selected, setSelected] = useState<Record<string, string>>({})
  const pending = useRef<AbortController | null>(null)
  const retry = useRef<{ key: string; id: string } | null>(null)
  useEffect(() => () => pending.current?.abort(), [])

  async function request(path: string, body?: object) {
    if (pending.current || paper.sealed) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError('')
    try {
      if (workspace !== activeWorkspaceId()) throw new Error(t('工作区已变更，请重新打开试卷。'))
      const url = scopedUrl(PAPER_ROOT + '/' + paper.id + path, workspace)
      const r = await apiFetch(apiUrl(url), {
        signal: controller.signal,
        cache: 'no-store',
        ...(body
          ? {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ ...body, revision: paper.revision }),
            }
          : {}),
      })
      const data = await r.json()
      if (controller.signal.aborted || workspace !== activeWorkspaceId()) return
      if (!r.ok) {
        setError(
          typeof data?.detail === 'string' && /[\u4e00-\u9fff]/.test(data.detail)
            ? data.detail
            : t('操作未完成，请核对得分和试卷版本。')
        )
        return
      }
      if (path === '/remedy' && data.run_id) {
        router.push(
          questionBankRoute(new URLSearchParams({ diagnosis: '1', run_id: data.run_id }), workspace)
        )
      } else if (!body && Array.isArray(data.records)) {
        setRecords(data.records)
        setComparison(data.comparable ?? [])
      } else if (data.attempt_id && Array.isArray(data.rows)) {
        if (!data.disputed)
          setComparison(rows =>
            [
              { ...data, title: paper.title },
              ...rows.filter(v => v.attempt_id !== data.attempt_id),
            ].slice(0, 8)
          )
        setRecords(rows =>
          [data, ...rows.filter(v => v.attempt_id !== data.attempt_id)].slice(0, 50)
        )
        retry.current = null
        setSaved(true)
        onDirty(false)
        setApplied('')
        setLetters('')
      } else setError(t('未收到有效的成绩记录，请重新打开试卷。'))
    } catch {
      if (!controller.signal.aborted) setError(t('未能连接当前工作区，请重新打开或重试。'))
    } finally {
      pending.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  const choices =
    paper.subject === '408'
      ? [
          ['paging', t('二级页表寻址')],
          ['arq', t('GBN 与 SR')],
        ]
      : [['integral', t('定积分与面积')]]
  const [letters, setLetters] = useState('')
  const [applied, setApplied] = useState('')
  const scoreRefs = useRef<(HTMLInputElement | null)[]>([])
  const incomplete = entries.findIndex((v, i) => !goodScore(v, paper.items[i].points))
  const valid = incomplete === -1
  const total = { done: 0, disputed: 0, earned: 0, possible: 0 }
  entries.forEach((value, i) => {
    if (!goodScore(value, paper.items[i].points)) return
    total.done++
    if (value === null) {
      total.disputed++
      return
    }
    total.earned += Number(value)
    total.possible += paper.items[i].points
  })
  const mc = paper.items.flatMap((row, i) => (row.kind === '选择题' ? [{ i, row }] : []))
  const allowLetters =
    mc.length > 0 &&
    mc.every(
      ({ row }) =>
        /^[A-D]$/.test(row.answer.trim()) &&
        ['A', 'B', 'C', 'D'].every(c => new RegExp('^' + c + '[.．、]', 'm').test(row.question))
    )
  const sequence = letters
    .normalize('NFKC')
    .toUpperCase()
    .replace(/[\s,、，]/g, '')
  const invalidChars = /[^ABCD?-]/.test(sequence)
  const ready =
    !invalidChars && sequence.length === mc.length && mc.some(({ i }) => entries[i] === '')
  const unsaved = !saved && (entries.some(v => v !== '') || !!letters)
  function applyChoices() {
    if (!ready || busy) return
    const next = [...entries]
    let filled = 0
    mc.forEach(({ row, i }, j) => {
      if (next[i] !== '') return
      const c = sequence[j]
      next[i] = c === '?' ? null : c === row.answer.trim() ? String(row.points) : '0'
      filled++
    })
    setEntries(next)
    setApplied(t('已填写 {{count}} 题，保留已有得分和争议标记。', { count: filled }))
    setLetters('')
    setError('')
    onDirty(true)
  }
  function change(index: number, value: string | null) {
    const next = entries.map((v, i) => (i === index ? value : v))
    setEntries(next)
    setApplied('')
    setError('')
    onDirty(next.some(v => v !== '') || !!letters)
  }
  if (paper.sealed || !paper.items.length) return null
  return (
    <details
      className={panel}
      onToggle={event => {
        if (event.currentTarget.open) void request('/scores?revision=' + paper.revision)
      }}
    >
      <summary className="cursor-pointer font-semibold">{t('录入纸笔成绩与回看错题')}</summary>
      <p className={muted}>
        {t('对照解析逐题填写得分，按半分计。争议题暂不计入得分和满分。成绩只保存在本机卷库。')}
      </p>
      {error && (
        <p role="alert" className="text-sm text-red-600">
          {error}
        </p>
      )}
      {saved ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span role="status" className="font-medium">
            {t('本次成绩已保存')}
          </span>
          <button
            className={button}
            onClick={() => {
              setEntries(paper.items.map(() => ''))
              setSaved(false)
            }}
          >
            {t('再录一次')}
          </button>
        </div>
      ) : (
        <form
          className="space-y-3"
          onSubmit={event => {
            event.preventDefault()
            if (!valid || busy || letters) return
            const scores = entries.map(v => (v === null ? null : Number(v)))
            const key = JSON.stringify(scores)
            if (retry.current?.key !== key) retry.current = { key, id: randomUuid() }
            void request('/scores', { attempt_id: retry.current.id, scores })
          }}
        >
          {allowLetters && (
            <section className="space-y-2 rounded-xl bg-muted/50 p-3">
              <label className="block space-y-1 text-sm font-medium">
                <span>{t('选择题批量判分')}</span>
                <input
                  type="text"
                  className={input + ' font-mono tracking-wider'}
                  value={letters}
                  autoComplete="off"
                  spellCheck={false}
                  maxLength={1000}
                  placeholder={t('例如 ABCD A?D-')}
                  disabled={busy}
                  onKeyDown={e => {
                    if (e.key === 'Enter') {
                      e.preventDefault()
                      applyChoices()
                    }
                  }}
                  onChange={e => {
                    setLetters(e.target.value)
                    setApplied('')
                    onDirty(!!e.target.value || entries.some(v => v !== ''))
                  }}
                />
              </label>
              <p className={muted}>
                {t(
                  '按卷面顺序输入全部 {{count}} 个选项，支持空格分组。未答填 - 记零分，争议填 ? 暂不计分。只填空白分数。',
                  { count: mc.length }
                )}
              </p>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  className={button}
                  type="button"
                  disabled={!ready || busy}
                  onClick={applyChoices}
                >
                  {t('核对并填分')}
                </button>
                <span className={muted} role="status">
                  {invalidChars
                    ? t('仅支持 A、B、C、D、- 和 ?')
                    : applied ||
                      t('已输入 {{n}} / {{total}} 个选项', {
                        n: sequence.length,
                        total: mc.length,
                      })}
                </span>
                {!!letters && (
                  <button
                    type="button"
                    className={button}
                    disabled={busy}
                    onClick={() => {
                      setLetters('')
                      onDirty(entries.some(v => v !== ''))
                    }}
                  >
                    {t('清空选项')}
                  </button>
                )}
              </div>
            </section>
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
            <span role="status" className="tabular-nums">
              {t('已录 {{count}} / {{all}} 题 · 争议 {{disputed}} 题', {
                count: total.done,
                all: entries.length,
                disputed: total.disputed,
              })}
              {' · '}
              {total.possible
                ? t('已计 {{score}} / {{possible}} 分', {
                    score: total.earned,
                    possible: total.possible,
                  })
                : t('暂无计分题')}
            </span>
            {!valid && (
              <button
                className={button}
                type="button"
                onClick={() => scoreRefs.current[incomplete]?.focus()}
              >
                {t('定位待填题')}
              </button>
            )}
          </div>
          <div className="grid max-h-80 gap-2 overflow-auto sm:grid-cols-2">
            {paper.items.map((item, i) => (
              <div
                key={item.number}
                className="flex flex-wrap items-center gap-2 rounded-xl border border-border p-3 text-sm"
              >
                <label className="flex flex-1 items-center gap-2">
                  <span>{t('第 {{number}} 题', { number: item.number })}</span>
                  <input
                    ref={node => {
                      scoreRefs.current[i] = node
                    }}
                    type="number"
                    min="0"
                    step="0.5"
                    max={item.points}
                    required
                    className={input + ' max-w-20'}
                    aria-label={t('第 {{number}} 题得分', { number: item.number })}
                    disabled={busy || entries[i] === null}
                    value={entries[i] ?? ''}
                    onChange={e => change(i, e.target.value)}
                  />
                  <span className="whitespace-nowrap text-muted-foreground">/ {item.points}</span>
                </label>
                <label className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    checked={entries[i] === null}
                    disabled={busy}
                    onChange={e => change(i, e.target.checked ? null : '')}
                  />
                  {t('争议')}
                </label>
              </div>
            ))}
          </div>
          <button type="submit" className={primary} disabled={busy || !valid || !!letters}>
            {t('保存成绩')}
          </button>
        </form>
      )}
      {comparison.length > 1 && (
        <section className="space-y-2 rounded-xl border border-border p-4">
          <h3 className="font-semibold">{t('同结构成绩对比')}</h3>
          <p className={muted}>
            {t('仅比较同卷种、同类、同分值的当前版本。按时间由近到远，排除争议成绩。')}
          </p>
          {comparison.map((row, i) => (
            <div key={row.attempt_id} className="grid grid-cols-[1fr_auto] gap-1 text-sm">
              <span>
                {row.title} · {new Date(row.created_at * 1000).toLocaleDateString('zh-CN')}
              </span>
              <span>
                {row.earned} / {paper.total}
                {i === 0 && (
                  <strong className="ml-2">
                    {t('较上次')} {row.earned > comparison[1].earned ? '+' : ''}
                    {row.earned - comparison[1].earned}
                  </strong>
                )}
              </span>
              <div className="col-span-2 h-2 rounded-full bg-muted">
                <div
                  className="h-full rounded-full bg-primary"
                  style={{ width: (100 * row.earned) / paper.total + '%' }}
                />
              </div>
            </div>
          ))}
        </section>
      )}
      {!!records.length && (
        <p className={muted}>{t('最近 50 次记录。专项诊断仅使用所选专题，原题和成绩留在卷库。')}</p>
      )}
      {records.map((item, i) => (
        <PaperReview
          key={item.attempt_id}
          paper={paper}
          record={item}
          initial={saved && i === 0}
          action={(row, index) => {
            const id = item.attempt_id + '-' + index
            const lesson = selected[id] ?? row.recommended ?? ''
            return (
              <>
                {!row.run_id && (
                  <select
                    className={input + ' max-w-44'}
                    aria-label={t('第 {{number}} 题补练专题', { number: row.number })}
                    value={lesson}
                    disabled={busy}
                    onChange={event => setSelected({ ...selected, [id]: event.target.value })}
                  >
                    <option value="">{t('选择相关专题')}</option>
                    {choices.map(([key, title]) => (
                      <option key={key} value={key}>
                        {title}
                      </option>
                    ))}
                  </select>
                )}
                <button
                  className={button}
                  disabled={busy || !lesson}
                  onClick={() =>
                    (!unsaved || window.confirm(t('离开将放弃尚未保存的得分。确定开始诊断？'))) &&
                    void request('/remedy', { attempt_id: item.attempt_id, index, lesson })
                  }
                >
                  {row.run_id ? t('查看关联诊断') : t('开始专项诊断')}
                </button>
              </>
            )
          }}
        />
      ))}
    </details>
  )
}
