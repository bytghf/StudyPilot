import { useTranslation } from 'react-i18next'
import { useState } from 'react'
import Link from 'next/link'
import { ArrowRight, CalendarClock, Plus, Trash2 } from 'lucide-react'
import type { Edge, Lesson, RunSummary } from '@/lib/diagnostic-api'
import { QuestionMemory } from './QuestionMemory'
import {
  Origin,
  SkillCard,
  SkillEvidence,
  button,
  input,
  localTime,
  muted,
  panel,
  primary,
  stageNames,
  type DiagnosisControls,
} from './DiagnosisCommon'

type DashboardProps = DiagnosisControls & { href: (runId: string) => string }

export function DiagnosisDashboard({ data, busy, send, href }: DashboardProps) {
  const { t } = useTranslation()
  const { entry, lessons, runs } = data
  const [selection, setSelection] = useState(entry?.recommended)
  const [reason, setReason] = useState('')
  const [section, setSection] = useState('学情概览')
  const lesson = lessons.find(item => item.id === selection) ?? lessons[0]
  const due = runs.filter(run => run.stage === 'retest')
  const open = runs.filter(run => ['diagnostic', 'drill', 'variant'].includes(run.stage))
  const waiting = runs
    .filter(run => run.stage === 'waiting')
    .sort((a, b) => (a.due_at ?? 0) - (b.due_at ?? 0))
  const next =
    (entry && [...due, ...open, ...waiting].find(item => item.entry_id === entry.id)) ||
    due[0] ||
    open[0] ||
    waiting[0]

  return (
    <>
      {!entry && section === '学情概览' && <QuestionMemory />}
      <Origin entry={entry} />
      {entry && !entry.recommended && (
        <p className={muted}>
          {t('原题暂未匹配到专题，请选择最接近的知识点。本轮将使用原创诊断题，保留原题记录。')}
        </p>
      )}
      {next && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-primary/25 bg-primary/5 p-4">
          <div>
            <p className="flex items-center gap-2 text-sm font-medium">
              <CalendarClock size={16} />
              {t('到期复测 {{due}} 轮 · 进行中 {{open}} 轮 · 等待复测 {{waiting}} 轮', {
                due: due.length,
                open: open.length,
                waiting: waiting.length,
              })}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              {entry && next.entry_id === entry.id && t('这道题已有记录 · ')}
              {lessons.find(item => item.id === next.lesson)?.title} · {t(stageNames[next.stage])}
              {next.stage === 'waiting' && next.due_at && ' · ' + localTime(next.due_at)}
            </p>
          </div>
          <Link href={href(next.run_id)} className={button}>
            {next.stage === 'retest'
              ? t('开始复测')
              : next.stage === 'waiting'
                ? t('查看安排')
                : t('继续练习')}
            <ArrowRight size={14} />
          </Link>
        </div>
      )}
      <nav aria-label={t('学情档案')} className="flex flex-wrap gap-1 border-b border-border">
        {['学情概览', '方法卡', '练习记录'].map(name => (
          <button
            key={name}
            type="button"
            aria-pressed={section === name}
            disabled={busy}
            className="border-b-2 border-transparent px-3 py-2 text-sm text-muted-foreground hover:text-foreground aria-pressed:border-primary aria-pressed:font-medium aria-pressed:text-primary"
            onClick={() => setSection(name)}
          >
            {t(name)}
            {name === '练习记录' && ' · ' + runs.length}
          </button>
        ))}
      </nav>
      {section === '练习记录' ? (
        <RunList {...{ runs, href, lessons }} />
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(15rem,2fr)_minmax(0,3fr)]">
          <div className={panel}>
            <h2 className="text-base font-semibold">{t('选择专题')}</h2>
            <div className="grid gap-2">
              {lessons.map(item => (
                <button
                  type="button"
                  key={item.id}
                  aria-pressed={item.id === lesson.id}
                  disabled={busy}
                  onClick={() => setSelection(item.id)}
                  className="rounded-xl border border-border px-3 py-2.5 text-left text-sm hover:bg-muted aria-pressed:border-primary aria-pressed:bg-primary/5"
                >
                  <span className="block text-xs text-muted-foreground">
                    {item.subject}
                    {item.id === entry?.recommended && t(' · 根据原题推荐')}
                  </span>
                  <span className="mt-1 block font-medium">{item.title}</span>
                </button>
              ))}
            </div>
            {section === '学情概览' && (
              <form
                className="space-y-3"
                onSubmit={event => {
                  event.preventDefault()
                  void send({
                    action: 'start',
                    lesson: lesson.id,
                    reason: reason.trim(),
                    entry_id: entry?.id,
                  })
                }}
              >
                <label className="block text-sm font-medium">
                  {t('卡在哪里？（选填）')}
                  <textarea
                    className={input + ' mt-2'}
                    rows={3}
                    maxLength={500}
                    disabled={busy}
                    value={reason}
                    onChange={event => setReason(event.target.value)}
                    placeholder={t('写下疑问或自己猜测的错因')}
                  />
                </label>
                <p className={muted}>
                  {t('先做 3 道诊断题，再针对薄弱点练习。独立通过综合变式后，隔 24 小时复测。')}
                </p>
                <button type="submit" disabled={busy} className={primary + ' w-full'}>
                  {t('开始诊断')}
                  <ArrowRight size={15} />
                </button>
              </form>
            )}
          </div>
          <div className={panel}>
            <h2 className="font-semibold">{lesson.title}</h2>
            {section === '学情概览' ? (
              <>
                <p className={muted}>
                  {t(
                    '按知识点汇总本专题的作答。有提示和查阅资料的练习单独记录，有争议的轮次不计入。'
                  )}
                </p>
                {Object.entries(lesson.skills).map(([skill, name]) => {
                  const prerequisites = lesson.edges
                    .filter(([, to]) => to === skill)
                    .map(([from]) => lesson.skills[from])
                  return (
                    <div key={skill} className="space-y-1 border-t border-border pt-3">
                      <h3 className="text-sm font-medium">{name}</h3>
                      <SkillEvidence lesson={lesson} skill={skill} />
                      {!!prerequisites.length && (
                        <p className="text-xs text-muted-foreground">
                          {t('建议先练　')}
                          {prerequisites.join('、')}
                        </p>
                      )}
                    </div>
                  )
                })}
                <button className={button} disabled={busy} onClick={() => setSection('方法卡')}>
                  {t('查看方法卡与先修关系')}
                </button>
              </>
            ) : (
              <>
                <p className={muted}>
                  {t('如果参考方法卡后继续做未完成的题，请取消勾选“独立完成”。')}
                </p>
                {Object.keys(lesson.skills).map(skill => (
                  <SkillCard key={skill} lesson={lesson} skill={skill} />
                ))}
                <EditEdges
                  key={lesson.id + JSON.stringify(lesson.edges)}
                  {...{ lesson, busy, send }}
                />
              </>
            )}
          </div>
        </div>
      )}
    </>
  )
}

function RunList({
  runs,
  lessons,
  href,
}: Pick<DashboardProps, 'href'> & { runs: RunSummary[]; lessons: Lesson[] }) {
  const { t } = useTranslation()
  const [filter, setFilter] = useState('')
  const visible = runs.filter(run => !filter || run.lesson === filter)
  return (
    <div className={panel}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-medium">{t('练习记录 · {{count}} 轮', { count: visible.length })}</h2>
        <select
          className={input + ' sm:w-auto'}
          aria-label={t('按专题筛选')}
          value={filter}
          onChange={event => setFilter(event.target.value)}
        >
          <option value="">{t('全部专题')}</option>
          {lessons.map(item => (
            <option key={item.id} value={item.id}>
              {item.title}
            </option>
          ))}
        </select>
      </div>
      {!visible.length && (
        <p className={muted}>{t('还没有练习记录。可在学情概览选择专题，开始第一次诊断。')}</p>
      )}
      {visible.map(run => (
        <Link
          key={run.run_id}
          href={href(run.run_id)}
          className="flex items-center justify-between gap-3 rounded-xl border border-border p-3 hover:bg-muted"
        >
          <div className="min-w-0 space-y-1">
            <p className="text-sm font-medium">
              {lessons.find(item => item.id === run.lesson)?.title} · {t(stageNames[run.stage])}
            </p>
            <p className={muted}>
              {run.entry_id ? t('原题 #{{id}}', { id: run.entry_id }) : t('自主诊断')} ·{' '}
              {t('已答 {{count}} 题', { count: run.count })} · {localTime(run.updated_at)}
            </p>
            {run.stage === 'waiting' && run.due_at && (
              <p className="text-sm text-primary">
                {t('复测时间　')}
                {localTime(run.due_at)}
              </p>
            )}
          </div>
          <ArrowRight className="shrink-0" size={16} />
        </Link>
      ))}
    </div>
  )
}

function EditEdges({
  lesson,
  busy,
  send,
}: Pick<DiagnosisControls, 'send' | 'busy'> & { lesson: Lesson }) {
  const { t } = useTranslation()
  const [edges, setEdges] = useState<Edge[]>(lesson.edges)
  const skills = Object.entries(lesson.skills)
  const [from, setFrom] = useState(skills[0][0])
  const [to, setTo] = useState(skills[1][0])
  const changed = JSON.stringify(edges) !== JSON.stringify(lesson.edges)
  const duplicate = edges.some(([a, b]) => a === from && b === to)
  const options = skills.map(([id, name]) => (
    <option key={id} value={id}>
      {name}
    </option>
  ))
  return (
    <details className="border-t border-border pt-4">
      <summary className="cursor-pointer text-sm font-medium">{t('编辑先修关系')}</summary>
      <div className="mt-3 space-y-3">
        <p className={muted}>{t('箭头从先修知识点指向后续知识点。保存时会检查是否存在循环。')}</p>
        {edges.map(([a, b], index) => (
          <div className="flex items-center justify-between gap-2 text-sm" key={a + '/' + b}>
            <span>
              {lesson.skills[a]} → {lesson.skills[b]}
            </span>
            <button
              disabled={busy}
              className={button}
              aria-label={'移除 ' + lesson.skills[a] + ' 到 ' + lesson.skills[b]}
              onClick={() => setEdges(edges.filter((_, i) => index !== i))}
            >
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        {!edges.length && <p className={muted}>{t('暂未设置先修关系。')}</p>}
        <div className="grid gap-2 sm:grid-cols-2">
          <label className="text-sm">
            {t('先修知识点')}
            <select
              className={input}
              value={from}
              disabled={busy}
              onChange={event => setFrom(event.target.value)}
            >
              {options}
            </select>
          </label>
          <label className="text-sm">
            {t('后续知识点')}
            <select
              className={input}
              value={to}
              disabled={busy}
              onChange={event => setTo(event.target.value)}
            >
              {options}
            </select>
          </label>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            className={button}
            disabled={busy || from === to || duplicate}
            onClick={() => setEdges([...edges, [from, to]])}
          >
            <Plus size={14} />
            {t('添加关系')}
          </button>
          <button
            className={primary}
            disabled={busy || !changed}
            onClick={() =>
              void send({ action: 'edges', lesson: lesson.id, edges, previous_edges: lesson.edges })
            }
          >
            {t('保存关系')}
          </button>
          {changed && (
            <button className={button} disabled={busy} onClick={() => setEdges(lesson.edges)}>
              {t('撤销更改')}
            </button>
          )}
        </div>
      </div>
    </details>
  )
}
