import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { PaperDetail } from '@/lib/paper-api'
import { button, muted } from './DiagnosisCommon'

export interface Mark {
  number: string
  points: number
  score: number | null
  topic: string
  recommended: string | null
  run_id: string | null
}
export interface RecordItem {
  attempt_id: string
  created_at: number
  revision: number
  earned: number
  possible: number
  disputed: number
  rows: Mark[]
}

type Filter = 'lost' | 'disputed' | 'all'
function missed(m: Mark) {
  return m.score !== null && m.score < m.points
}

// 旧成绩只有分数及考点。题号恰好相同也不能用新版题面解释旧成绩。
export function PaperReview({
  paper,
  record,
  initial,
  action,
}: {
  paper: PaperDetail
  record: RecordItem
  initial: boolean
  action: (row: Mark, index: number) => React.ReactNode
}) {
  const { t } = useTranslation()
  const [expanded, setExpanded] = useState(initial)
  const [filter, setFilter] = useState<Filter>(() =>
    record.rows.some(missed) ? 'lost' : record.disputed ? 'disputed' : 'all'
  )
  const current =
    record.revision === paper.revision &&
    record.rows.length === paper.items.length &&
    record.rows.every(
      (r, i) => r.number === paper.items[i].number && r.points === paper.items[i].points
    )
  const groups = new Map<string, { earned: number; possible: number }>()
  if (expanded && current)
    record.rows.forEach((row, i) => {
      if (row.score === null) return
      const name = paper.items[i].chapter
      const group = groups.get(name) ?? { earned: 0, possible: 0 }
      group.earned += row.score
      group.possible += row.points
      groups.set(name, group)
    })
  const breakdown = [...groups].sort(
    ([, a], [, b]) => b.possible - b.earned - (a.possible - a.earned)
  )
  const lost = record.rows.filter(missed).length
  const tabs: [Filter, string, number][] = [
    ['lost', t('失分题'), lost],
    ['disputed', t('争议题'), record.disputed],
    ['all', t('全部题目'), record.rows.length],
  ]
  return (
    <details
      className="rounded-xl border border-border p-3"
      open={expanded}
      onToggle={e => setExpanded(e.currentTarget.open)}
    >
      <summary className="cursor-pointer text-sm">
        {new Date(record.created_at * 1000).toLocaleString('zh-CN')} ·{' '}
        {t('版本 {{version}}', { version: record.revision })} ·{' '}
        {record.possible
          ? t('得分 {{score}} / {{total}}', { score: record.earned, total: record.possible })
          : t('无可计分题目')}{' '}
        · {t('失分 {{lost}} 题 · 争议 {{count}} 题', { lost, count: record.disputed })}
      </summary>
      {expanded && (
        <div className="mt-4 space-y-3">
          {!current && (
            <p className={muted}>{t('试卷已更新。此处保留原成绩和考点，不关联新版题目。')}</p>
          )}
          {!!breakdown.length && (
            <section
              aria-label={t('各章节得分')}
              className="grid gap-3 rounded-xl bg-muted/50 p-3 sm:grid-cols-2"
            >
              {breakdown.map(([name, g]) => (
                <div key={name} className="space-y-1 text-sm">
                  <div className="flex flex-wrap justify-between gap-1">
                    <span>{name}</span>
                    <span className="tabular-nums">
                      {g.earned} / {g.possible} ·{' '}
                      {t('失 {{points}} 分', { points: g.possible - g.earned })}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-border">
                    <div
                      className="h-full rounded-full bg-primary"
                      style={{ width: (100 * g.earned) / g.possible + '%' }}
                    />
                  </div>
                </div>
              ))}
            </section>
          )}
          <div role="group" aria-label={t('筛选本次成绩')} className="flex flex-wrap gap-2">
            {tabs.map(([key, label, count]) => (
              <button
                key={key}
                type="button"
                aria-pressed={key === filter}
                className={
                  button +
                  ' aria-pressed:border-primary aria-pressed:bg-primary/10 aria-pressed:text-primary'
                }
                disabled={!count}
                onClick={() => setFilter(key)}
              >
                {label} · {count}
              </button>
            ))}
          </div>
          {record.rows.map((row, index) => {
            if (
              (filter === 'lost' && !missed(row)) ||
              (filter === 'disputed' && row.score !== null)
            )
              return null
            const item = current ? paper.items[index] : null
            return (
              <div className="space-y-2 border-t border-border pt-3 text-sm" key={row.number}>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="mr-auto">
                    {t('第 {{number}} 题', { number: row.number })} · {row.topic} ·{' '}
                    {row.score === null ? t('争议') : row.score + ' / ' + row.points}
                  </span>
                  {missed(row) && action(row, index)}
                </div>
                {item && (
                  <details className="group rounded-lg bg-muted/40 px-3 py-2">
                    <summary className="cursor-pointer font-medium text-primary">
                      {item.answer || item.explanation
                        ? t('查看第 {{number}} 题与解析', { number: row.number })
                        : t('查看第 {{number}} 题内容', { number: row.number })}
                    </summary>
                    <p className="mt-2 whitespace-pre-wrap leading-6">{item.question}</p>
                    {item.answer && (
                      <p className="mt-2 whitespace-pre-wrap font-medium leading-6">
                        {t('参考答案')}　{item.answer}
                      </p>
                    )}
                    {item.explanation && (
                      <p className="mt-1 whitespace-pre-wrap leading-6">{item.explanation}</p>
                    )}
                  </details>
                )}
              </div>
            )
          })}
        </div>
      )}
    </details>
  )
}
