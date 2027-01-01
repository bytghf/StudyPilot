'use client'

import { useTranslation } from 'react-i18next'
import { useCallback, useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import { useRouter, useSearchParams } from 'next/navigation'
import { ArrowLeft, ChartNoAxesColumn, Loader2 } from 'lucide-react'
import SpaceSectionHeader from '@/components/space/SpaceSectionHeader'
import { practiceRoute, questionBankRoute } from '@/lib/learning-routes'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import { randomUuid } from '@/lib/random-uuid'
import {
  diagnosisRequest,
  DiagnosisError,
  type DiagnosisAction,
  type DiagnosisData,
} from '@/lib/diagnostic-api'
import { LearningShell } from '../LearningShell'
import { DiagnosisDashboard } from './DiagnosisDashboard'
import { DiagnosisRun } from './DiagnosisRun'
import { button } from './DiagnosisCommon'

function diagnosisHref(libraryOnly: boolean, runId?: string) {
  const params = new URLSearchParams({ diagnosis: '1' })
  if (runId) params.set('run_id', runId)
  return libraryOnly ? questionBankRoute(params) : practiceRoute(params)
}

export function DiagnosisLink({ libraryOnly = false }: { libraryOnly?: boolean }) {
  const { t } = useTranslation()
  return (
    <Link className={button} href={diagnosisHref(libraryOnly)}>
      <ChartNoAxesColumn size={16} />
      {t('学情档案')}
    </Link>
  )
}

export function DiagnosisPanel({ libraryOnly }: { libraryOnly: boolean }) {
  const { t } = useTranslation()
  const search = useSearchParams()
  const router = useRouter()
  const rawEntry = Number(search.get('entry_id'))
  const entryId = Number.isSafeInteger(rawEntry) && rawEntry > 0 ? rawEntry : undefined
  const runId = search.get('run_id') || undefined
  const [workspace] = useState(activeWorkspaceId)
  const [data, setData] = useState<DiagnosisData>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef<AbortController | null>(null)
  const retry = useRef<{ body: string; id: string } | null>(null)
  const alert = useRef<HTMLDivElement>(null)
  const send = useCallback(
    async (action?: DiagnosisAction) => {
      if (pending.current) return false
      const controller = new AbortController()
      pending.current = controller
      setBusy(true)
      setError('')
      try {
        const body = JSON.stringify(action)
        if (action && retry.current?.body !== body) retry.current = { body, id: randomUuid() }
        const next = await diagnosisRequest(
          workspace,
          { entryId, runId },
          controller.signal,
          action && retry.current ? { ...action, request_id: retry.current.id } : undefined
        )
        if (controller.signal.aborted || workspace !== activeWorkspaceId()) return false
        retry.current = null
        if (action?.action === 'start' && next.current) {
          setData(next)
          router.push(diagnosisHref(libraryOnly, next.current.run_id))
          return true
        }
        setData(previous =>
          action?.action === 'edges' && entryId ? { ...next, entry: previous?.entry ?? null } : next
        )
        return true
      } catch (cause) {
        if (!controller.signal.aborted) {
          setError(
            cause instanceof DiagnosisError ? cause.message : '暂时无法连接本地服务，请重试。'
          )
        }
        return false
      } finally {
        if (pending.current === controller) {
          pending.current = null
          setBusy(false)
        }
      }
    },
    [entryId, runId, workspace, libraryOnly, router]
  )

  useEffect(() => {
    void send()
    return () => {
      pending.current?.abort()
      pending.current = null
    }
  }, [send])
  useEffect(() => {
    if (error) alert.current?.focus()
  }, [error])

  const back = runId || entryId
  const action = (
    <Link
      href={back ? diagnosisHref(libraryOnly) : libraryOnly ? questionBankRoute() : practiceRoute()}
      className={button}
    >
      <ArrowLeft size={15} />
      {back ? t('返回学情档案') : libraryOnly ? t('返回题库') : t('返回练习')}
    </Link>
  )
  const content = (
    <div className="mt-5 space-y-4 pb-10 text-foreground [overflow-wrap:anywhere]" aria-busy={busy}>
      {error && (
        <div
          ref={alert}
          tabIndex={-1}
          role="alert"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-red-500/30 bg-red-500/5 p-3 text-sm"
        >
          <p>{error}</p>
          <button className={button} disabled={busy} onClick={() => void send()}>
            {t('重新载入')}
          </button>
        </div>
      )}
      {!data && !error && (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 size={16} className="animate-spin" />
          {t('正在读取学情档案…')}
        </p>
      )}
      {data &&
        (data.current ? (
          <DiagnosisRun data={data} run={data.current} busy={busy} send={send} />
        ) : (
          <DiagnosisDashboard
            data={data}
            busy={busy}
            send={send}
            href={id => diagnosisHref(libraryOnly, id)}
          />
        ))}
    </div>
  )
  const title = runId ? t('诊断与复测') : t('学情档案')
  const subtitle = runId
    ? t('先独立尝试，再核对解法。每道题都会保留作答记录。')
    : t('根据独立作答定位薄弱点，用专项练习和隔日复测验证进步。')
  return libraryOnly ? (
    <>
      <SpaceSectionHeader title={title} description={subtitle} action={action} />
      {content}
    </>
  ) : (
    <LearningShell title={title} subtitle={subtitle} action={action}>
      {content}
    </LearningShell>
  )
}
