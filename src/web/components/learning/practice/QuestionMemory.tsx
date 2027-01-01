import { useCallback, useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Check, MessageCircle, Pause, Play, RefreshCw, Undo2 } from 'lucide-react'
import {
  questionMemoryRequest,
  QuestionMemoryError,
  type MemoryAction,
  type MemoryTopic,
  type QuestionMemoryData,
} from '@/lib/question-memory'
import Link from 'next/link'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { button, localTime, muted, panel } from './DiagnosisCommon'

const subjectNames = { '408': '408', math: '数学', other: '其他' }
const eventNames = {
  question: '普通提问',
  confused: '表达困惑',
  mistake: '自述错误',
  resolved: '已理解',
}
const statusNames = {
  observed: '普通提问',
  confused: '还有疑问',
  mistake: '自述错误',
  repeated: '多轮提问或困惑',
  resolved: '已弄懂',
  ignored: '已忽略',
}
const groups = ['需要留意', '普通提问', '较早记录', '已处理'] as const
type Group = (typeof groups)[number]
type TopicAction = Extract<MemoryAction, { latest_id: number }>

function groupOf({ status, stale }: MemoryTopic): Group {
  if (status === 'resolved' || status === 'ignored') return '已处理'
  if (stale) return '较早记录'
  return status === 'observed' ? '普通提问' : '需要留意'
}

function priority(item: MemoryTopic) {
  if (item.priority !== undefined) return item.priority
  if (item.status === 'mistake') return 2
  if (item.status === 'repeated') return 1
  return 0
}

function actionFor(
  { subject, topic, latest_id }: MemoryTopic,
  action: TopicAction['action']
): TopicAction {
  return { action, subject, topic, latest_id }
}

function TopicRow({
  item,
  disabled,
  send,
}: {
  item: MemoryTopic
  disabled: boolean
  send: (action: TopicAction) => void
}) {
  const { t } = useTranslation()
  const { status, subject, topic, questions, confused, mistakes, days, recent } = item
  const attention = groupOf(item) === '需要留意'
  const badge = attention
    ? status === 'mistake'
      ? 'bg-red-500/10 text-red-700 dark:text-red-300'
      : 'bg-amber-500/10 text-amber-800 dark:text-amber-300'
    : 'bg-muted text-muted-foreground'
  return (
    <li className="flex flex-wrap items-start justify-between gap-3 py-3">
      <div className="min-w-0 flex-1 basis-64 space-y-1.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-muted-foreground">{t(subjectNames[subject])}</span>
          <h3 className="text-sm font-semibold">{topic}</h3>
          <span className={'rounded-md px-2 py-0.5 text-xs font-medium ' + badge}>
            {t(statusNames[status])}
          </span>
        </div>
        {attention && item.rounds !== undefined && (
          <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs leading-5">
            {item.returned && <span className="font-medium">{t('弄懂后再次遇到困难')}</span>}
            <span>{t('近 30 天未处理的提问共 {{count}} 轮', { count: item.rounds })}</span>
            {!!item.error_rounds && (
              <span>{t('自述错误 {{count}} 轮', { count: item.error_rounds })}</span>
            )}
            {!!item.doubt_rounds && (
              <span>{t('表达困惑 {{count}} 轮', { count: item.doubt_rounds })}</span>
            )}
          </div>
        )}
        <p className="text-xs leading-5 text-muted-foreground">
          {t('累计提及 {{count}} 次 · {{days}} 天有提问', { days, count: questions })}
        </p>
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer leading-6 hover:text-foreground">
            {t('近期依据')} · {localTime(item.updated_at)}
          </summary>
          <p className="my-1">
            {t('历史消息中有 {{mistakes}} 条自述错误、{{confused}} 条表达困惑。', {
              mistakes,
              confused,
            })}
          </p>
          <ol className="mt-1 space-y-1 border-l border-border pl-3">
            {[...recent]
              .sort((a, b) => b.at - a.at)
              .map(({ at, kind }, i) => (
                <li key={[at, kind, i].join('-')} className="flex flex-wrap gap-x-3 leading-5">
                  <time dateTime={new Date(at * 1000).toISOString()}>{localTime(at)}</time>
                  <span className="text-foreground">{t(eventNames[kind])}</span>
                </li>
              ))}
            {!recent.length && <li>{t('暂无近期记录')}</li>}
          </ol>
        </details>
      </div>
      <div
        role="group"
        aria-label={t('整理「{{topic}}」', { topic })}
        className="flex flex-wrap gap-2"
      >
        {item.manual ? (
          <button
            type="button"
            className={button}
            disabled={disabled}
            onClick={() => send(actionFor(item, 'undo'))}
          >
            <Undo2 size={14} aria-hidden />
            {t('撤销标记')}
          </button>
        ) : (
          <>
            {status !== 'resolved' && (
              <button
                type="button"
                className={button}
                disabled={disabled}
                onClick={() => send(actionFor(item, 'resolve'))}
              >
                <Check size={14} aria-hidden />
                {t('已弄懂')}
              </button>
            )}
            {status !== 'ignored' && (
              <button
                type="button"
                className={button + ' text-muted-foreground'}
                disabled={disabled}
                onClick={() => send(actionFor(item, 'ignore'))}
              >
                {t('忽略')}
              </button>
            )}
          </>
        )}
      </div>
    </li>
  )
}

export function QuestionMemory() {
  const { t } = useTranslation()
  const [workspace] = useState(activeWorkspaceId)
  const [data, setData] = useState<QuestionMemoryData>()
  const [group, setGroup] = useState<Group>()
  const [expanded, setExpanded] = useState(false)
  const [changed, setChanged] = useState<TopicAction>()
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  const pending = useRef<AbortController | null>(null)
  const send = useCallback(
    async (action?: MemoryAction) => {
      if (pending.current) return
      const request = new AbortController()
      pending.current = request
      setBusy(true)
      setError('')
      setChanged(undefined)
      try {
        const next = await questionMemoryRequest(workspace, request.signal, action)
        if (request.signal.aborted || activeWorkspaceId() !== workspace) return
        setData(next)
        if (action && 'latest_id' in action) setChanged(action)
      } catch (cause) {
        if (request.signal.aborted) return
        setError(
          cause instanceof QuestionMemoryError
            ? cause.message
            : '暂时无法连接本地服务，请刷新重试。'
        )
      } finally {
        if (pending.current === request) {
          pending.current = null
          setBusy(false)
          if (activeWorkspaceId() !== workspace) {
            setData(undefined)
            setError('工作区已切换，请重新打开学情档案。')
          }
        }
      }
    },
    [workspace]
  )

  useEffect(() => {
    void send()
    return () => {
      pending.current?.abort()
      pending.current = null
    }
  }, [send])

  const topics = data?.topics ?? []
  const selected = group ?? groups.find(name => topics.some(item => groupOf(item) === name))
  const shown = topics
    .filter(item => groupOf(item) === selected)
    .sort(
      (a, b) =>
        (selected === '需要留意' && priority(b) - priority(a)) || b.updated_at - a.updated_at
    )
  const justMarked =
    changed &&
    topics.find(
      item => item.manual && item.subject === changed.subject && item.topic === changed.topic
    )
  const visible = expanded ? shown : shown.slice(0, 3)
  const disabled = busy || !!error
  return (
    <section className={panel} aria-label={t('提问记录')} aria-busy={busy}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <MessageCircle size={18} aria-hidden className="text-primary" />
          {t('提问记录')}
          {data && (
            <span role="status" className="text-xs font-normal text-muted-foreground">
              {data.enabled ? t('自动记录中') : t('记录已暂停')}
            </span>
          )}
        </h2>
        <div className="flex flex-wrap gap-2">
          <Link href={scopedUrl('/chat', workspace)} prefetch={false} className={button}>{t('向 DeepSeek 提问')}</Link>
          <button type="button" className={button} disabled={busy} onClick={() => void send()}>
            <RefreshCw size={14} aria-hidden className={busy ? 'animate-spin' : ''} />
            {t('刷新')}
          </button>
          {data && (
            <button
              type="button"
              className={button}
              disabled={disabled}
              onClick={() => void send({ action: data.enabled ? 'pause' : 'resume' })}
            >
              {data.enabled ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}
              {data.enabled ? t('暂停记录') : t('开启记录')}
            </button>
          )}
        </div>
      </div>
      <p className={muted}>
        {t(
          '提问时自动整理疑问，无需先做练习。普通提问和反复追问都不算答错，自述错误与练习成绩分开记录。'
        )}
      </p>
      {error && (
        <p
          role="alert"
          className="rounded-lg bg-red-500/10 p-3 text-sm text-red-700 dark:text-red-300"
        >
          {error}
        </p>
      )}
      {!data && busy && (
        <p role="status" className={muted}>
          {t('正在读取提问记录…')}
        </p>
      )}
      {data && !data.enabled && (
        <p className={muted}>{t('已暂停新增记录，仍可查看和整理已有主题。')}</p>
      )}
      {data?.enabled && !topics.length && (
        <p className="rounded-xl bg-muted/50 p-3 text-sm">
          {t('还没有提问记录。阅读时直接提问，之后可在这里查看相关主题。')}
        </p>
      )}
      {!!topics.length && (
        <>
          <div role="group" aria-label={t('按提问类型筛选')} className="flex flex-wrap gap-1.5">
            {groups.map(name => (
              <button
                type="button"
                key={name}
                aria-pressed={name === selected}
                className="rounded-lg px-2.5 py-2 text-sm text-muted-foreground hover:bg-muted aria-pressed:bg-primary/10 aria-pressed:font-medium aria-pressed:text-primary"
                onClick={() => {
                  setGroup(name)
                  setExpanded(false)
                }}
              >
                {t(name)} · {topics.filter(item => groupOf(item) === name).length}
              </button>
            ))}
          </div>
          {selected === '较早记录' && (
            <p className={muted}>
              {t('这些主题已超过 30 天没有提问，保留上次状态，不再优先组卷。')}
            </p>
          )}
          {selected === '需要留意' && shown.some(item => item.rounds !== undefined) && (
            <p className={muted}>{t('连续追问合并为一轮。已弄懂或忽略后，下一次提问重新统计。')}</p>
          )}
          {changed && (
            <div
              role="status"
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-muted/50 px-3 py-2 text-sm"
            >
              <span>
                {changed.action === 'undo'
                  ? t('已撤销「{{topic}}」的标记', { topic: changed.topic })
                  : t('「{{topic}}」已标为{{status}}', {
                      topic: changed.topic,
                      status: changed.action === 'ignore' ? t('已忽略') : t('已弄懂'),
                    })}
              </span>
              {justMarked && !visible.includes(justMarked) && (
                <button
                  type="button"
                  className={button}
                  disabled={disabled}
                  onClick={() => void send(actionFor(justMarked, 'undo'))}
                >
                  <Undo2 size={14} aria-hidden />
                  {t('撤销标记')}
                </button>
              )}
            </div>
          )}
          {!shown.length && <p className={muted}>{t('这一栏还没有记录。')}</p>}
          <ul className="divide-y divide-border border-t border-border">
            {visible.map(item => (
              <TopicRow
                key={[item.subject, item.topic].join(':')}
                item={item}
                disabled={disabled}
                send={send}
              />
            ))}
          </ul>
          {shown.length > 3 && (
            <button
              type="button"
              className={button}
              aria-expanded={expanded}
              onClick={() => setExpanded(!expanded)}
            >
              {expanded ? t('收起') : t('再看 {{count}} 个主题', { count: shown.length - 3 })}
            </button>
          )}
        </>
      )}
    </section>
  )
}
