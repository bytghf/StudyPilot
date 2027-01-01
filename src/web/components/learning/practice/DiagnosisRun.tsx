import { useTranslation } from 'react-i18next'
import { useEffect, useState } from 'react'
import { ArrowRight, CheckCircle2, Lightbulb, RefreshCw, XCircle } from 'lucide-react'
import type { DiagnosisAttempt, DiagnosisQuestion, Lesson, RunDetail } from '@/lib/diagnostic-api'
import {
  Origin,
  SkillCard,
  button,
  input,
  localTime,
  muted,
  panel,
  primary,
  stageNames,
  type DiagnosisControls,
} from './DiagnosisCommon'

type RunProps = Omit<DiagnosisControls, 'data'> & { run: RunDetail }

export function DiagnosisRun({ data, run, busy, send }: DiagnosisControls & { run: RunDetail }) {
  const { t } = useTranslation()
  const lesson = data.lessons.find(item => item.id === run.lesson)!
  const [feedback, setFeedback] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const latest = run.attempts.at(-1)
  const showFeedback = feedback && (run.stage !== 'retest' || latest?.stage === 'retest')
  const pending = run.question && !showFeedback
  const review = showFeedback ? run.attempts.slice(0, -1) : run.attempts
  const waitingUntil = run.stage === 'waiting' && run.due_at
  useEffect(() => {
    if (!waitingUntil) return
    const timer = window.setTimeout(() => void send(), Math.max(1, waitingUntil - data.now) * 1000)
    return () => window.clearTimeout(timer)
  }, [waitingUntil, data.now, send])

  return (
    <>
      <Origin entry={data.entry} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(16rem,2fr)]">
        <div className={panel}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-muted-foreground">
              {lesson.subject} · {lesson.title}
            </p>
            <span className="rounded-full bg-primary/10 px-3 py-1 text-xs font-medium text-primary">
              {t(stageNames[run.stage])} · {t('已答 {{count}} 题', { count: run.attempts.length })}
            </span>
          </div>
          {showFeedback && latest && (
            <div role="status" className="space-y-4">
              <AttemptResult attempt={latest} />
              <SkillCard lesson={lesson} skill={latest.skill} />
              {run.question && (
                <button className={primary} disabled={busy} onClick={() => setFeedback(false)}>
                  {t('继续练习')}
                  <ArrowRight size={15} />
                </button>
              )}
            </div>
          )}
          {pending && run.question && (
            <QuestionForm
              key={run.run_id + '-' + run.attempts.length}
              {...{ run, lesson, busy, send }}
              question={run.question}
              onAnswered={() => setFeedback(true)}
            />
          )}
          {waitingUntil && (
            <div className="space-y-3 rounded-xl bg-primary/5 p-4">
              <h2 className="font-semibold">
                {t('隔日复测 ·')} {localTime(waitingUntil)}
              </h2>
              <p className={muted}>{t('到时会开放一道新题。现在可以离开，之后在学情档案继续。')}</p>
              <button className={button} disabled={busy} onClick={() => void send()}>
                <RefreshCw size={15} />
                {t('刷新复测状态')}
              </button>
            </div>
          )}
          {(run.stage === 'done' || run.stage === 'disputed') && (
            <p className="rounded-xl bg-muted p-4 text-sm">
              {run.stage === 'done'
                ? t('本轮已完成。可在学情档案查看知识点变化。')
                : t('本轮已停止，不计入学情统计。原题和本轮作答记录均已保留。')}
            </p>
          )}
        </div>
        <aside className={panel}>
          <h2 className="font-semibold">{t('本轮诊断')}</h2>
          <p className="text-sm leading-6">{run.summary}</p>
          {run.weak.length > 0 && (
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="text-muted-foreground">{t('待补练')}</span>
              {run.weak.map(skill => (
                <span key={skill} className="rounded-lg bg-amber-500/10 px-2 py-1">
                  {lesson.skills[skill]}
                </span>
              ))}
            </div>
          )}
          {run.reason && (
            <details className="text-sm">
              <summary className="cursor-pointer">{t('开始时的疑问')}</summary>
              <p className="mt-2 whitespace-pre-wrap text-muted-foreground">{run.reason}</p>
            </details>
          )}
          <Note key={run.note} {...{ run, send, busy }} />
          {run.stage !== 'disputed' &&
            (confirming ? (
              <div className="space-y-2 border-t border-border pt-3 text-sm">
                <p>
                  {t(
                    '标记后会结束本轮，并从学情统计中排除本轮所有作答。不会改变原题判定，操作无法撤回。'
                  )}
                </p>
                <div className="flex flex-wrap gap-2">
                  <button className={button} disabled={busy} onClick={() => setConfirming(false)}>
                    {t('取消')}
                  </button>
                  <button
                    className={button + ' text-red-600 dark:text-red-400'}
                    disabled={busy}
                    onClick={() =>
                      void send({ action: 'dispute', run_id: run.run_id, revision: run.revision })
                    }
                  >
                    {t('确认标记争议')}
                  </button>
                </div>
              </div>
            ) : (
              <button
                disabled={busy}
                className="text-sm text-muted-foreground underline underline-offset-4"
                onClick={() => setConfirming(true)}
              >
                {t('对此轮诊断有异议')}
              </button>
            ))}
        </aside>
      </div>
      {!!review.length && (
        <details className={panel} key={run.attempts.length}>
          <summary className="cursor-pointer font-medium">
            {t('回看已提交的作答 · {{count}} 题', { count: review.length })}
          </summary>
          {pending && <p className={muted}>{t('如果参考了之前的解法，请取消勾选“独立完成”。')}</p>}
          {review.map((attempt, i) => (
            <details key={i} className="space-y-3 border-t border-border pt-3">
              <summary className="cursor-pointer text-sm">
                {t('第 {{index}} 题', { index: i + 1 })} · {t(stageNames[attempt.stage])} ·{' '}
                {lesson.skills[attempt.skill]} · {attempt.correct ? t('答对') : t('答错')}
              </summary>
              <AttemptResult attempt={attempt} />
            </details>
          ))}
        </details>
      )}
    </>
  )
}

function QuestionForm({
  question,
  lesson,
  run,
  busy,
  send,
  onAnswered,
}: RunProps & {
  lesson: Lesson
  question: DiagnosisQuestion
  onAnswered: () => void
}) {
  const { t } = useTranslation()
  const [value, setValue] = useState('')
  const [solo, setSolo] = useState(true)
  const assisted = question.hint !== null
  return (
    <form
      className="space-y-4"
      onSubmit={async event => {
        event.preventDefault()
        if (!value.trim() || busy) return
        const ok = await send({
          action: 'answer',
          run_id: run.run_id,
          revision: run.revision,
          answer: value.trim(),
          independent: solo && !assisted,
        })
        if (ok) onAnswered()
      }}
    >
      <h2 className="font-medium">
        {t(stageNames[question.stage])}
        {question.stage === 'diagnostic'
          ? ' ' + (run.attempts.length + 1) + ' / 3'
          : ' · ' + lesson.skills[question.skill]}
      </h2>
      <p className="whitespace-pre-wrap text-base leading-7">{question.prompt}</p>
      <label className="block text-sm font-medium">
        {t('本题答案')}
        <input
          className={input + ' mt-2'}
          value={value}
          required
          autoComplete="off"
          maxLength={180}
          aria-describedby="diagnosis-format"
          disabled={busy}
          onChange={event => setValue(event.target.value)}
        />
      </label>
      <p id="diagnosis-format" className={muted}>
        {t('作答格式　')}
        {question.format}
      </p>
      {assisted && (
        <>
          <div className="space-y-2 rounded-lg bg-amber-500/10 p-3 text-sm leading-6">
            <p className="font-medium">{t('本题提示')}</p>
            <p>{question.hint}</p>
          </div>
          <SkillCard lesson={lesson} skill={question.skill} />
        </>
      )}
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={solo && !assisted}
          disabled={busy || assisted}
          onChange={event => setSolo(event.target.checked)}
        />
        {t('独立完成')}
      </label>
      <p className={muted}>
        {assisted
          ? t('本题已使用提示，不计入独立作答。')
          : t('如果查过资料或参考过讲解，请取消勾选。查看提示将解锁方法卡，并取消独立作答。')}
      </p>
      <div className="flex flex-wrap gap-2">
        <button type="submit" className={primary} disabled={busy || !value.trim()}>
          {t('提交答案')}
        </button>
        {!assisted && (
          <button
            type="button"
            className={button}
            disabled={busy}
            onClick={() =>
              void send({ action: 'hint', run_id: run.run_id, revision: run.revision })
            }
          >
            <Lightbulb size={15} />
            {t('查看提示')}
          </button>
        )}
      </div>
    </form>
  )
}

function AttemptResult({ attempt }: { attempt: DiagnosisAttempt }) {
  const { t } = useTranslation()
  return (
    <div className="space-y-3 text-sm leading-6">
      <h3 className="flex flex-wrap items-center gap-2 font-medium">
        {attempt.correct ? (
          <>
            <CheckCircle2 className="text-emerald-600" size={17} />
            {t('回答正确')}
          </>
        ) : (
          <>
            <XCircle className="text-amber-600" size={17} />
            {t('回答有误')}
          </>
        )}
        <span className="font-normal text-muted-foreground">
          {attempt.independent ? t('独立完成') : attempt.hints_used ? t('使用提示') : t('参考资料')}{' '}
          · {t('用时 {{seconds}} 秒', { seconds: Math.round(attempt.response_time) })}
        </span>
      </h3>
      <p className="whitespace-pre-wrap">{attempt.prompt}</p>
      <div className="space-y-2 rounded-xl bg-muted/50 p-3">
        <p>
          {t('我的答案　')}
          {attempt.user_answer}
        </p>
        <p>
          {t('参考答案　')}
          {attempt.answer}
        </p>
        <p className="whitespace-pre-wrap">{attempt.explanation}</p>
      </div>
      <p className="text-xs text-muted-foreground">{localTime(attempt.recorded_at)}</p>
    </div>
  )
}

function Note({ run, busy, send }: RunProps) {
  const { t } = useTranslation()
  const [draft, setDraft] = useState(run.note)
  return (
    <form
      className="space-y-2 border-t border-border pt-3"
      onSubmit={event => {
        event.preventDefault()
        void send({
          action: 'note',
          run_id: run.run_id,
          revision: run.revision,
          note: draft.trim(),
        })
      }}
    >
      <label className="block text-sm font-medium">
        {t('个人错因笔记')}
        <textarea
          rows={4}
          maxLength={2000}
          className={input + ' mt-2'}
          value={draft}
          disabled={busy}
          placeholder={t('这一步为什么错？下一次怎么检查？')}
          onChange={event => setDraft(event.target.value)}
        />
      </label>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-muted-foreground">
          {draft.trim() === run.note && run.note ? t('已保存 · ') : ''}
          {draft.length} / 2000
        </span>
        <button className={button} disabled={busy || draft.trim() === run.note}>
          {t('保存笔记')}
        </button>
      </div>
    </form>
  )
}
