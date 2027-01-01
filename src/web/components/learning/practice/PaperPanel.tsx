'use client'

import { useTranslation } from 'react-i18next'
import { useCallback, useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { ArrowLeft, Files, Loader2 } from 'lucide-react'
import SpaceSectionHeader from '@/components/space/SpaceSectionHeader'
import { practiceRoute, questionBankRoute } from '@/lib/learning-routes'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import {
  PaperError,
  downloadPaper,
  composePaper,
  examplePaper,
  publicOutline,
  identity,
  loadPaper,
  loadPapers,
  paperName,
  previewPaper,
  requireOpen,
  samePaper,
  savePaper,
  toggleSeal,
  type PaperDetail as Detail,
  type PaperDraft,
  type PaperIdentity,
  type PaperSubject,
  type PaperSummary,
} from '@/lib/paper-api'
import { LearningShell } from '../LearningShell'
import { button, muted } from './DiagnosisCommon'
import { PaperCatalog } from './PaperCatalog'
import { PaperDetail } from './PaperDetail'
import { PaperEditor } from './PaperEditor'
import { PaperComposer } from './PaperComposer'
import { PaperTools } from './PaperTools'

export function PaperLink({ libraryOnly = false }: { libraryOnly?: boolean }) {
  const { t } = useTranslation()
  const route = libraryOnly ? questionBankRoute : practiceRoute
  return (
    <Link className={button} href={route(new URLSearchParams({ papers: '1' }))}>
      <Files size={16} />
      {t('真题与组卷')}
    </Link>
  )
}

type View =
  { kind: 'catalog' } | { kind: 'edit'; paper: PaperDraft } | { kind: 'detail'; paper: Detail }
const catalog: View = { kind: 'catalog' }

export function PaperPanel({ libraryOnly }: { libraryOnly: boolean }) {
  const { t } = useTranslation()
  const [workspace] = useState(activeWorkspaceId)
  const [papers, setPapers] = useState<PaperSummary[] | null>(null)
  const [publicYears, setPublicYears] = useState<number[]>([])
  const [selected, setSelected] = useState<PaperSubject>(() => {
    const code = typeof window === 'undefined' ? null : new URLSearchParams(window.location.search).get('exam')
    return code === 'math1' || code === 'math2' ? code : '408'
  })
  const [view, setView] = useState<View>(catalog)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const pending = useRef<AbortController | null>(null)
  const background = useRef<AbortController | null>(null)
  const broadcast = useRef<BroadcastChannel | null>(null)
  const dirty = useRef(false)
  const alert = useRef<HTMLDivElement>(null)

  const active = view.kind === 'catalog' ? null : view.paper
  const current = active ? papers?.find(p => samePaper(p, active)) : undefined
  const stale =
    !!active &&
    (current?.id !== active.id || current?.revision !== active.revision || current?.sealed)
  const blocked =
    !!active && (current?.sealed || (!!active.id && !current) || (view.kind === 'detail' && stale))

  // 首次进入、恢复窗口焦点或本机其他标签页封存试卷时，重新核对年度目录。
  const refresh = useCallback(async () => {
    if (pending.current) return
    background.current?.abort()
    const controller = new AbortController()
    background.current = controller
    try {
      const rows = await loadPapers(workspace, controller.signal, setPublicYears)
      if (!controller.signal.aborted && activeWorkspaceId() === workspace) setPapers(rows)
    } catch (cause) {
      if (!controller.signal.aborted)
        setError(cause instanceof PaperError ? cause.message : '读取目录失败，请重试。')
    }
  }, [workspace])

  useEffect(() => {
    void refresh()
    window.addEventListener('focus', refresh)
    const channel =
      typeof window.BroadcastChannel === 'function'
        ? new window.BroadcastChannel('studypilot-papers')
        : null
    broadcast.current = channel
    if (channel) channel.onmessage = () => void refresh()
    function leave(e: BeforeUnloadEvent) {
      if (dirty.current) {
        e.preventDefault()
        e.returnValue = true
      }
    }
    window.addEventListener('beforeunload', leave)
    return () => {
      window.removeEventListener('focus', refresh)
      window.removeEventListener('beforeunload', leave)
      channel?.close()
      broadcast.current = null
      background.current?.abort()
      pending.current?.abort()
      pending.current = null
    }
  }, [refresh])
  useEffect(() => {
    if (error) alert.current?.focus()
  }, [error])

  function back() {
    if (
      !blocked &&
      dirty.current &&
      !window.confirm(
        view.kind === 'detail'
          ? t('离开将放弃尚未保存的得分。确定返回目录？')
          : t('离开将放弃尚未保存的校对内容。确定返回目录？')
      )
    )
      return
    dirty.current = false
    setView(catalog)
    setError('')
    setMessage('')
    void refresh()
  }
  function edit(paper: PaperDraft, changed = false) {
    dirty.current = changed
    setError('')
    setMessage('')
    setView({ kind: 'edit', paper })
  }
  function create(key: PaperIdentity) {
    edit({ ...identity(key), title: '', structure: '', items: [] })
  }
  async function action<T>(
    task: (signal: AbortSignal) => Promise<T>,
    key?: PaperIdentity
  ): Promise<T | null> {
    if (pending.current) return null
    background.current?.abort()
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError('')
    setMessage('')
    const { signal } = controller
    try {
      // 在读取资料、发文件或提交题目前进行轻量预检，阻止过期页面发送封存卷。
      if (key) {
        const rows = await loadPapers(workspace, signal)
        if (signal.aborted || activeWorkspaceId() !== workspace) return null
        setPapers(rows)
        requireOpen(rows, key)
      }
      const result = await task(signal)
      if (signal.aborted || activeWorkspaceId() !== workspace) return null
      return result
    } catch (cause) {
      if (!signal.aborted) {
        setError(cause instanceof PaperError ? cause.message : t('暂时无法连接本地服务，请重试。'))
        if (cause instanceof PaperError && (cause.status === 409 || cause.status === 404)) {
          const rows = await loadPapers(workspace, signal).catch(() => null)
          if (rows && !signal.aborted && activeWorkspaceId() === workspace) setPapers(rows)
        }
      }
      return null
    } finally {
      if (pending.current === controller) {
        pending.current = null
        setBusy(false)
      }
    }
  }
  function changed(row: PaperSummary) {
    setPapers(prev => [row, ...(prev ?? []).filter(p => p.id !== row.id)])
    broadcast.current?.postMessage('changed')
  }
  async function seal(key: PaperIdentity, sealed: boolean) {
    if (
      !window.confirm(
        paperName(key) +
          '\n' +
          (sealed
            ? t('封存后仅在目录显示年份和卷种，不能查看、预览或导出。确认封存？')
            : t('解除封存后，此卷将重新开放查看、校对和使用。确认解除封存？'))
      )
    )
      return
    const result = await action(signal => toggleSeal(workspace, signal, key, sealed))
    if (result) {
      changed(result)
      setMessage(paperName(key) + (sealed ? t(' 已封存') : t(' 已解除封存')))
    }
  }
  async function open(paper: PaperSummary) {
    if (paper.sealed) return
    if (!paper.count) return create(paper)
    const result = await action(signal => loadPaper(workspace, signal, paper), paper)
    if (result) setView({ kind: 'detail', paper: result })
  }
  async function save(draft: PaperDraft, note = '') {
    const result = await action(signal => savePaper(workspace, signal, draft), draft)
    if (result) {
      dirty.current = false
      // 保持目录只含元数据，不在主页面向其他视图传递题干或答案。
      const {
        id,
        subject,
        year,
        mode,
        sealed,
        revision,
        title,
        count,
        total,
        structure,
        updated_at,
      } = result
      changed({
        edition: result.edition,
        id,
        subject,
        year,
        mode,
        sealed,
        revision,
        title,
        count,
        total,
        structure,
        updated_at,
      })
      setView({ kind: 'detail', paper: result })
      setMessage(t('试卷已保存，可核对题目或下载 PDF。') + note)
    }
  }
  const title = t('真题与组卷')
  const subtitle =
    view.kind === 'catalog'
      ? t('按卷种与年份管理试卷。封存的试卷无法预览，也不参与组卷。')
      : view.kind === 'detail'
        ? t('题干与解析分开打印，可先用纸笔完成试卷。')
        : t('导入文件或逐题录入，校对分值与考点后保存。')
  const exit =
    view.kind === 'catalog' ? (
      <Link className={button} href={libraryOnly ? questionBankRoute() : practiceRoute()}>
        <ArrowLeft size={15} />
        {libraryOnly ? t('返回题库') : t('返回练习')}
      </Link>
    ) : (
      <button className={button} disabled={busy} onClick={back}>
        <ArrowLeft size={15} />
        {t('返回试卷目录')}
      </button>
    )
  const content = (
    <div className="mt-5 space-y-4 pb-10 text-foreground [overflow-wrap:anywhere]" aria-busy={busy}>
      {error && (
        <div
          role="alert"
          tabIndex={-1}
          ref={alert}
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-red-500/30 bg-red-500/5 p-3 text-sm"
        >
          <span>{error}</span>
          <button
            className={button}
            disabled={busy}
            onClick={() => {
              setError('')
              void refresh()
            }}
          >
            {t('刷新目录')}
          </button>
        </div>
      )}
      {message && (
        <p role="status" className="rounded-xl bg-emerald-500/10 p-3 text-sm">
          {message}
        </p>
      )}
      {(busy || (!papers && !error)) && (
        <p className={muted + ' flex items-center gap-2'} role="status">
          <Loader2 size={15} className="animate-spin" />
          {t('正在处理，请稍候…')}
        </p>
      )}
      {papers &&
        (blocked ? (
          <p className={muted}>{t('试卷已封存或版本发生变化，请返回目录。')}</p>
        ) : view.kind === 'catalog' ? (
          <>
            <PaperCatalog
              key={selected}
              papers={papers}
              selected={selected}
              onSelect={key => {
                setSelected(key)
                setMessage('')
              }}
              busy={busy}
              onCreate={create}
              onOpen={open}
              onSeal={seal}
              onRefresh={() => {
                setError('')
                void refresh()
              }}
              onExample={async key => {
                const sample = await action(signal => examplePaper(workspace, signal, key), key)
                if (sample) edit(sample, true)
              }}
            >
              {publicYears.length > 0 && !publicYears.includes(2015) && (
                <p role="status" className={muted}>
                  {t(
                    '新版题型、近期查重和新增年份还未加载。保存手头任务，空闲时双击「重启StudyPilot.cmd」即可启用。'
                  )}
                </p>
              )}
              {selected === '408' && (
                <details className="rounded-xl border border-border px-4 py-3">
                  <summary className="cursor-pointer text-sm font-semibold">
                    {t('使用公开 408 真题的结构标注')}
                  </summary>
                  <p className="mt-2 text-sm leading-6 text-muted-foreground">
                    {t(
                      '每年 47 道题，含分值、考点摘要与来源页码。先存 2009 和 2010 年，再逐年冻结计划，随后载入该年标注。标注不含原题全文及参考答案。'
                    )}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {publicYears.map(year => {
                      const key = { subject: '408' as const, mode: 'real' as const, year }
                      const row = papers.find(
                        p => p.year === year && p.mode === 'real' && p.subject === '408'
                      )
                      return (
                        <button
                          key={year}
                          className={button}
                          disabled={busy || row?.sealed || !!row?.count}
                          onClick={async () => {
                            const target = row ?? key
                            const draft = await action(
                              signal => publicOutline(workspace, signal, year),
                              target
                            )
                            if (draft) edit({ ...draft, ...identity(target) }, true)
                          }}
                        >
                          {year} ·{' '}
                          {row?.sealed ? t('已封存') : row?.count ? t('已保存') : t('载入标注')}
                        </button>
                      )
                    })}
                  </div>
                </details>
              )}
              <PaperComposer
                key={selected}
                subject={selected}
                papers={papers}
                busy={busy}
                compose={async (settings, direct) => {
                  const key = {
                    subject: settings.subject,
                    mode: 'sample' as const,
                    year: settings.year,
                    edition: settings.edition,
                  }
                  const draft = await action(
                    signal => composePaper(workspace, signal, settings),
                    key
                  )
                  if (!draft) return
                  const info = draft.comparison
                  let note = info?.count
                    ? ' ' +
                      t('已对比最近 {{count}} 份同结构样卷，题面重复 {{repeat}} 道。', {
                        count: info.count,
                        repeat: info.repeated,
                      })
                    : ''
                  if (draft.coverage) {
                    note +=
                      ' ' +
                      (draft.coverage.considered
                        ? t('本卷覆盖了 {{matched}} / {{considered}} 个相关考点。', draft.coverage)
                        : t('本学科暂无待跟进的疑问，已按常规组卷。'))
                  }
                  if (
                    draft.paper.items.some(
                      item =>
                        item.kind === '选择题' && !/^D\. (?:正确|错误)（/m.test(item.explanation)
                    )
                  ) {
                    note +=
                      ' ' +
                      t(
                        '本卷使用旧版解析。空闲时双击「重启StudyPilot.cmd」，新卷将逐项解释选择题。'
                      )
                  }
                  if (direct) {
                    await save(draft.paper, note)
                  } else {
                    edit(draft.paper, true)
                    setMessage(t('组卷完成，编辑后请重新核对答案和解析。') + note)
                  }
                }}
              />
            </PaperCatalog>
            <PaperTools papers={papers.filter(p => (p.edition ?? 1) === 1)} workspace={workspace} />
          </>
        ) : view.kind === 'detail' ? (
          <PaperDetail
            paper={view.paper}
            publicYears={publicYears}
            busy={busy}
            onDirty={value => {
              dirty.current = value
            }}
            onEdit={() => {
              if (!dirty.current || window.confirm(t('离开将放弃尚未保存的得分。确定编辑试卷？')))
                edit(view.paper)
            }}
            onPrint={solutions =>
              void action(
                signal => downloadPaper(workspace, signal, view.paper, solutions),
                view.paper
              )
            }
          />
        ) : (
          <>
            {stale && (
              <p role="alert" className={muted}>
                {t('目录中的版本有变化，已暂停保存。请复制需要保留的修改后返回目录。')}
              </p>
            )}
            <PaperEditor
              initial={view.paper}
              busy={busy || !!stale}
              onChange={() => {
                dirty.current = true
              }}
              onPreview={file =>
                action(signal => previewPaper(workspace, signal, view.paper, file), view.paper)
              }
              onSave={save}
            />
          </>
        ))}
    </div>
  )
  return libraryOnly ? (
    <>
      <SpaceSectionHeader title={title} description={subtitle} action={exit} />
      {content}
    </>
  ) : (
    <LearningShell title={title} subtitle={subtitle} action={exit}>
      {content}
    </LearningShell>
  )
}
