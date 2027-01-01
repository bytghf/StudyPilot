import { useTranslation } from 'react-i18next'
import type { DiagnosisAction, DiagnosisData, Lesson, Stage } from '@/lib/diagnostic-api'

export type DiagnosisControls = {
  data: DiagnosisData
  busy: boolean
  send: (action?: DiagnosisAction) => Promise<boolean>
}

export const stageNames: Record<Stage, string> = {
  diagnostic: '基础诊断',
  drill: '专项训练',
  variant: '综合变式',
  waiting: '等待复测',
  retest: '到期复测',
  done: '复测通过',
  disputed: '有争议',
}

export const panel = 'min-w-0 space-y-4 rounded-2xl border border-border bg-card p-4 sm:p-5'
export const button =
  'inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm font-medium hover:bg-muted disabled:cursor-not-allowed disabled:opacity-50'
export const primary =
  'inline-flex min-h-10 items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50'
export const input =
  'w-full min-w-0 rounded-lg border border-border bg-background px-3 py-2 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-primary disabled:opacity-60'
export const muted = 'text-sm leading-relaxed text-muted-foreground'

export function localTime(seconds: number) {
  return new Date(seconds * 1000).toLocaleString('zh-CN', {
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export function Origin({ entry }: Pick<DiagnosisData, 'entry'>) {
  const { t } = useTranslation()
  if (!entry) return null
  return (
    <details className="rounded-xl border border-border bg-muted/25 px-4 py-3 text-sm">
      <summary className="cursor-pointer font-medium">
        {t('回看原题与当时作答 · 第 {{id}} 题', { id: entry.id })}
      </summary>
      <div className="mt-3 whitespace-pre-wrap leading-6">{entry.question}</div>
      <div className="mt-3 whitespace-pre-wrap text-muted-foreground">
        {t('当时作答　')}
        {entry.user_answer || t('未作答')}
      </div>
    </details>
  )
}

export function SkillEvidence({ lesson, skill }: { lesson: Lesson; skill: string }) {
  const { t } = useTranslation()
  const stat = lesson.stats[skill]
  if (!stat || (!stat.independent && !stat.assisted))
    return <p className={muted}>{t('未评估 · 尚无作答记录')}</p>
  return (
    <p className="text-sm leading-6 text-muted-foreground">
      {stat.status} ·{' '}
      {stat.independent
        ? t('独立答对 {{correct}} / {{attempts}}', {
            correct: stat.correct,
            attempts: stat.independent,
          })
        : t('暂无独立作答')}
      {' · '}
      {t('借助提示或资料 {{count}} 次', { count: stat.assisted })}
    </p>
  )
}

export function SkillCard({ lesson, skill }: { lesson: Lesson; skill: string }) {
  const { t } = useTranslation()
  const card = lesson.cards[skill]
  if (!card) return null
  return (
    <details className="rounded-xl border border-border bg-background px-4 py-3 text-sm">
      <summary className="cursor-pointer font-medium">
        {t('方法卡 ·')} {card.title}
      </summary>
      <div className="mt-3 space-y-3 whitespace-pre-wrap leading-6">
        <SkillEvidence lesson={lesson} skill={skill} />
        <div>
          <b>{t('怎样识别　')}</b>
          {card.recognize}
        </div>
        <div>
          <b>{t('适用条件　')}</b>
          {card.condition}
        </div>
        <div>
          <b>{t('为什么　')}</b>
          {card.reason}
        </div>
        <ol className="list-decimal space-y-1 rounded-lg bg-muted/50 py-3 pr-3 pl-8">
          {card.steps.map((step, index) => (
            <li key={index}>{step}</li>
          ))}
        </ol>
        <div>
          <b>{t('易错点　')}</b>
          {card.pitfall}
        </div>
        <details>
          <summary className="cursor-pointer font-medium text-primary">{t('查看例题')}</summary>
          <p className="mt-2">{card.example}</p>
        </details>
        <p className="text-xs text-muted-foreground">
          {t('来源　')}
          {card.source}
        </p>
      </div>
    </details>
  )
}
