'use client'

import { useEffect, useRef, useState } from 'react'
import { BookOpenCheck, ChevronDown } from 'lucide-react'
import { questionMemoryRequest, type QuestionMemoryData } from '@/lib/question-memory'

export function SubjectMemory({ workspace, streaming, restricted }: {
  workspace: string
  streaming: boolean
  restricted: boolean
}) {
  const [data, setData] = useState<QuestionMemoryData>()
  const [draft, setDraft] = useState<{ markdown: string; revision: string }>()
  const [saveError, setSaveError] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const pending = useRef<AbortController | null>(null)
  const [revision, refresh] = useState(0)

  useEffect(() => {
    if (streaming || busy) return
    const ctrl = new AbortController()
    pending.current = ctrl
    questionMemoryRequest(workspace, ctrl.signal).then(next => {
      if (ctrl.signal.aborted) return
      if (typeof next.recall_enabled !== 'boolean') throw new Error()
      setData(next)
      setError('')
    }).catch(() => {
      if (!ctrl.signal.aborted) setError('未能确认本专栏记忆状态，请刷新重试。')
    })
    return () => ctrl.abort()
  }, [workspace, streaming, busy, revision])

  async function toggle() {
    if (!data || busy || streaming) return
    pending.current?.abort()
    setBusy(true)
    try {
      const next = await questionMemoryRequest(workspace, new AbortController().signal, {
        action: data.recall_enabled ? 'disable_recall' : 'allow_recall',
      })
      setData(next)
      setError('')
    } catch {
      setError('未能确认更改，请刷新重试。')
    } finally {
      setBusy(false)
    }
  }

  async function save() {
    if (!draft || busy || streaming) return
    pending.current?.abort()
    setBusy(true)
    setSaveError('')
    try {
      const next = await questionMemoryRequest(workspace, new AbortController().signal, {
        action: 'save_memory', markdown: draft.markdown, revision: draft.revision,
      })
      if (!next.study_memory) throw new Error('请先更新后台服务。')
      setData(next)
      setDraft(undefined)
    } catch (e) {
      setSaveError(e instanceof Error ? e.message : '保存失败，草稿仍保留。')
    } finally {
      setBusy(false)
    }
  }

  const memory = data?.study_memory
  const topics = data?.recall_topics ?? []
  const status = busy ? '更新中' : error ? '待确认' : !data ? '读取中' :
    !data.recall_enabled ? '已关闭' : !data.enabled ? '记录已暂停' : restricted ? '本次不使用' :
    memory ? '已开启' : topics.length ? topics.length + ' 项' : '暂无入选项'
  return (
    <details className="my-1 px-1 text-xs text-[var(--muted-foreground)]" onToggle={e => {
      if (e.currentTarget.open) refresh(v => v + 1)
    }}>
      <summary className="flex w-fit cursor-pointer items-center gap-1.5 rounded-md py-1 hover:text-[var(--foreground)]">
        <BookOpenCheck size={14} aria-hidden />专栏记忆 · {status}<ChevronDown size={12} aria-hidden />
      </summary>
      <div className="mt-1 max-h-72 overflow-auto rounded-lg bg-[var(--muted)] p-3 leading-5">
        {memory && <>
          <p>开启后，DeepSeek 会在主对话和课件答疑完成后识别知识点。每科跨对话累计 4 轮，后台整理一次长期记忆。仅发送问答节选和本专栏的记忆，不额外附带课件原文或侧栏对话。以上调用均计入你的 API 用量。</p>
          <p>开启后会向所选模型提供本科目的记忆摘要。请勿在这里填写密钥、私人信息或课件原文。</p>
          {typeof memory.pending === 'number' && memory.batch && data?.enabled && data.recall_enabled && (
            <p className="my-1 flex flex-wrap items-center gap-2">
              <strong>本科目待整理 {memory.pending} / {memory.batch} 轮</strong>
              <button type="button" className="underline" disabled={busy || streaming} onClick={() => refresh(v => v + 1)}>刷新进度</button>
            </p>
          )}
          {memory.status && <p>{memory.status}</p>}
          {draft ? <>
            <textarea aria-label="编辑长期记忆" className="mt-2 w-full rounded-md bg-[var(--background)] p-2 text-[var(--foreground)]"
              rows={7} value={draft.markdown} disabled={busy} onChange={e => setDraft({ ...draft, markdown: e.target.value })} />
            <p>保留三个标题即可清空。保存后丢弃之前尚未整理的批次。{Array.from(draft.markdown).length} / 3000</p>
            <div className="flex gap-3">
              <button type="button" className="underline" disabled={busy || streaming} onClick={save}>保存记忆</button>
              <button type="button" disabled={busy} onClick={() => { setDraft(undefined); setSaveError('') }}>取消</button>
            </div>
            {saveError && <p role="alert">{saveError}</p>}
          </> : <>
            <pre className="my-2 whitespace-pre-wrap break-words text-[var(--foreground)]">{memory.markdown}</pre>
            <button type="button" className="underline" onClick={() => setDraft(memory)}>编辑长期记忆</button>
          </>}
          <hr className="my-2" />
        </>}
        <p>本地提问统计仅供参考，频繁追问不代表做错。暂停记录或关闭记忆后，不再自动整理和提供记忆。</p>
        {error && <p role="alert">{error}</p>}
        {!!topics.length && <ul className="my-2 list-disc pl-4 text-[var(--foreground)]">
          {topics.map(item => <li key={item}>{item}</li>)}
        </ul>}
        <div className="mt-1 flex flex-wrap items-center gap-3">
          {data && <button type="button" disabled={busy || streaming} className="font-medium text-[var(--foreground)] underline disabled:opacity-50" onClick={toggle}>
            {data.recall_enabled ? '关闭本专栏记忆' : '开启本专栏记忆'}
          </button>}
          <span>可在学情里标记已弄懂或忽略。关闭后保留本地记录。</span>
        </div>
      </div>
    </details>
  )
}
