'use client'

import { useState, useEffect, useMemo } from 'react'
import { ScanText } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import Modal from '@/components/common/Modal'
import { usePdfOwner, usePdfSyllabus } from './PdfSyllabus'
import { requestVerifiedPage, type PdfResult } from '@/components/chat/VerifiedPdfPage'
import { kbPageTarget } from '@/lib/chat-file-link'
import {
  pdfClient,
  StalePdf,
  type LocalText,
  type PageInfo,
  type Report,
  type Results,
  type PdfClient,
} from '@/features/knowledge/api/pdf-quality'

const button =
  'rounded-md border border-[var(--border)] px-3 py-1.5 hover:bg-[var(--muted)] disabled:opacity-50'
const field = 'min-w-0 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5'
const labels = {
  text: '有文字',
  no_text: '无文字，可能为扫描页',
  suspect: '特殊符号待核对',
  corrected: '已手工校正',
}
const indexLabels = { ready: '版本一致', unavailable: '暂不可用', mismatch: '与原件版本不符' }

export default function KbPdfQuality({
  kbName,
  sourcePath,
  readOnly = false,
}: {
  kbName: string
  sourcePath: string
  readOnly?: boolean
}) {
  const { t } = useTranslation()
  const { owner, workspace } = usePdfOwner()
  const [open, setOpen] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const client = useMemo(() => pdfClient(kbName, sourcePath), [kbName, sourcePath])
  function allowChange() {
    if (saving || (dirty && !window.confirm(t('放弃本页未保存的校正？')))) return false
    setDirty(false)
    return true
  }
  return (
    <>
      <button
        type="button"
        className="flex shrink-0 items-center gap-2 border-b border-[var(--border)] px-3 py-2 text-sm font-medium text-[var(--primary)] hover:bg-[var(--muted)]"
        onClick={() => setOpen(true)}
      >
        <ScanText size={17} />
        {t('PDF 自检与校正')}
      </button>
      <Modal
        isOpen={open}
        onClose={() => {
          if (allowChange()) setOpen(false)
        }}
        width="xl"
        title={t('PDF 自检与校正')}
        closeOnBackdrop={false}
      >
        {open && (
          <Inspect
            key={JSON.stringify([owner, workspace, kbName, sourcePath])}
            owner={owner && JSON.stringify([owner, workspace])}
            client={client}
            setDirty={setDirty}
            saving={saving}
            readOnly={readOnly}
            setSaving={setSaving}
            allowChange={allowChange}
          />
        )}
      </Modal>
    </>
  )
}

type EditorProps = {
  client: PdfClient
  setDirty: (dirty: boolean) => void
  saving: boolean
  readOnly: boolean
  setSaving: (busy: boolean) => void
}
function Inspect({
  owner,
  allowChange,
  ...editor
}: EditorProps & { owner: string | null; allowChange: () => boolean }) {
  const { t } = useTranslation()
  const { client, saving } = editor
  const [inspection, setInspection] = useState<{ report: Report; page: number }>()
  const [cycle, setCycle] = useState({ id: 0, page: 0 })
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [query, setQuery] = useState('')
  const [search, setSearch] = useState({ id: 0, query: '', hash: '' })
  const [answer, setAnswer] = useState<{ pages?: number[]; data?: Results; failure?: boolean }>()
  const report = inspection?.report
  const { panel, included, rangeLabel } = usePdfSyllabus(owner, client.file, report)
  const results = answer?.pages === included ? answer?.data : undefined
  const searchFailed = answer?.pages === included && answer?.failure
  const page = inspection?.page
  const selected = page && report ? report.pages[page - 1] : undefined
  useEffect(() => {
    const c = new AbortController()
    void client
      .report(c.signal)
      .then(data => {
        if (c.signal.aborted) return
        const first = data.pages.find(p => p.status === 'no_text' || p.status === 'suspect')
        setInspection({ report: data, page: data.pages[cycle.page - 1]?.page ?? first?.page ?? 1 })
      })
      .catch(() => {
        if (!c.signal.aborted) setError('无法核实原件，请检查文件和资料访问权限。')
      })
    return () => c.abort()
  }, [client, cycle])
  const hash = report?.source_hash
  useEffect(() => {
    if (!search.query || !hash || search.hash !== hash || (included && included.length > 10000))
      return
    const c = new AbortController()
    void client
      .search(hash, search.query, c.signal, included)
      .then(data => {
        if (!c.signal.aborted) setAnswer({ pages: included, data })
      })
      .catch(err => {
        if (c.signal.aborted) return
        if (err instanceof StalePdf) setError('资料已更新，请重新自检。')
        else setAnswer({ pages: included, failure: true })
      })
    return () => c.abort()
  }, [client, hash, search, included])
  function reload(next: number, notice: string) {
    setInspection(undefined)
    setError('')
    setAnswer(undefined)
    setMessage(notice)
    setCycle({ id: cycle.id + 1, page: next })
  }
  function go(next: number) {
    if (report?.pages[next - 1] && next !== page && allowChange()) {
      setMessage('')
      setInspection({ report, page: next })
    }
  }
  if (!report || !selected)
    return (
      <div className="p-5 text-sm">
        {error ? (
          <p role="alert">
            {t(error)}{' '}
            <button type="button" className={button} onClick={() => reload(0, '')}>
              {t('重新自检')}
            </button>
          </p>
        ) : (
          <p role="status">{t('正在核对原件与索引…')}</p>
        )}
      </div>
    )
  const issues = report.pages.filter(p => p.status === 'no_text' || p.status === 'suspect')
  return (
    <div className="space-y-3 p-4 text-sm">
      <div className="flex items-center justify-between gap-3">
        <strong className="break-all">{report.source_path}</strong>
        <button
          type="button"
          className={button + ' shrink-0'}
          onClick={() => {
            if (allowChange()) reload(page ?? 1, '')
          }}
          disabled={saving}
        >
          {t('重新自检')}
        </button>
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-1 rounded-xl bg-[var(--muted)] p-3">
        <span>
          {t('原件')} · {report.page_count} {t('页')}
        </span>
        <span>
          {t('文字解析')} · {issues.length} {t('页待核对')}
        </span>
        <span>
          {t('索引')} · {t(indexLabels[report.index_status])}
        </span>
      </div>
      {issues.length > 0 && (
        <div className="flex max-h-24 flex-wrap gap-1 overflow-y-auto">
          {issues.map(p => (
            <button key={p.page} type="button" className={button} onClick={() => go(p.page)}>
              {t('第')}
              {p.page}
              {t('页')} · {t(labels[p.status])}
            </button>
          ))}
        </div>
      )}
      <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
        {t(
          '项目符号也可能触发提示，请对照原图核实公式和表格。手工校正仅用于此版本的本地文字搜索，不改动原件，不更新向量索引，不发送给模型。'
        )}
      </p>
      {panel}
      <form
        className="flex gap-2"
        onSubmit={e => {
          e.preventDefault()
          if (!query.trim() || Array.from(query.trim()).length > 128) return
          setAnswer(undefined)
          setSearch({ id: search.id + 1, query: query.trim(), hash: report.source_hash })
        }}
      >
        <input
          className={field + ' flex-1'}
          aria-label={t('搜索本地文字')}
          placeholder={t('输入关键词，最多 128 字')}
          value={query}
          onChange={e => setQuery(e.target.value)}
        />
        <button
          type="submit"
          className={button}
          disabled={saving || !query.trim() || Array.from(query.trim()).length > 128}
        >
          {t('本地搜索')}
        </button>
      </form>
      {search.query && search.hash === hash && (
        <div className="max-h-32 overflow-y-auto rounded-md bg-[var(--muted)] p-2">
          <p role="status" className="break-all">
            {search.query} ·{' '}
            {included && included.length > 10000 ? (
              t('筛选超过 10000 页，请缩小范围或改查全部页面。')
            ) : searchFailed ? (
              t(included ? '未能核实筛选结果，请检查服务版本并重试。' : '检索失败，请重试。')
            ) : results ? (
              <>
                {t('匹配')} {results.total} {t('页')}
                {results.total > results.matches.length && t('（仅显示前 50 页）')}
              </>
            ) : (
              t('检索中…')
            )}
          </p>
          {results?.matches.map(m => (
            <button
              key={m.page}
              type="button"
              className="block w-full break-all p-1 text-left text-[var(--primary)] hover:underline"
              onClick={() => go(m.page)}
            >
              {t('第')}
              {m.page}
              {t('页')} {m.corrected && t('（已校正）')} · {rangeLabel(m.page)} · {m.snippet}
            </button>
          ))}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label={t('选择原页')}
          className={field}
          value={selected.page}
          disabled={saving}
          onChange={e => go(Number(e.target.value))}
        >
          {report.pages.map(p => (
            <option key={p.page} value={p.page}>
              {t('第')}
              {p.page}
              {t('页')} · {t(labels[p.status])}
            </option>
          ))}
        </select>
        <span>
          {rangeLabel(selected.page)} · {selected.chars} {t('字')} ·{' '}
          {t(
            selected.indexed === true
              ? '本页有索引记录'
              : selected.indexed === false
                ? '本页未索引'
                : '本页索引未核实'
          )}
        </span>
      </div>
      {message && (
        <p role="status" className="text-[var(--primary)]">
          {t(message)}
        </p>
      )}
      {error && <p role="alert">{t(error)}</p>}
      <PageEditor
        {...editor}
        key={selected.page}
        info={selected}
        report={report}
        stale={!!error}
        saved={notice => reload(selected.page, notice)}
      />
    </div>
  )
}

function PageEditor({
  client,
  info,
  report,
  stale,
  setDirty,
  saving,
  setSaving,
  readOnly,
  saved,
}: EditorProps & {
  info: PageInfo
  report: Report
  stale: boolean
  saved: (notice: string) => void
}) {
  const { t } = useTranslation()
  const [preview, setPreview] = useState<PdfResult>()
  const [original, setOriginal] = useState<LocalText>()
  const [draft, setDraft] = useState('')
  const [failure, setFailure] = useState('')
  const hash = report.source_hash
  useEffect(() => {
    const c = new AbortController()
    const target = kbPageTarget(
      client.file +
        (client.file.includes('?') ? '&' : '?') +
        'source_hash=' +
        hash +
        '#page=' +
        info.page
    )
    const release = requestVerifiedPage(
      target,
      { page: info.page, total: report.page_count },
      true,
      setPreview,
      () => {}
    )
    void client
      .read(hash, info, c.signal)
      .then(data => {
        if (!c.signal.aborted) {
          setOriginal(data)
          setDraft(data.text)
        }
      })
      .catch(() => {
        if (!c.signal.aborted) setFailure('本页文字或版本无法核实，请重新自检。')
      })
    return () => {
      c.abort()
      release()
    }
  }, [client, hash, info, report.page_count])
  const enabled = !readOnly && !!original && preview?.available && !saving && !failure && !stale
  async function submit(text: string | null) {
    if (!enabled || (text === null && !window.confirm(t('撤回本页校正，恢复原始提取文字？'))))
      return
    setSaving(true)
    try {
      const response = await client.save(hash, info, text)
      if (response.page !== info.page || response.corrected !== (text !== null))
        throw new StalePdf()
      setDirty(false)
      saved(text === null ? '已撤回本页校正。' : '已保存本页校正。')
    } catch (err) {
      setFailure(
        err instanceof StalePdf
          ? '资料或校正已更新，请复制草稿后重新自检。'
          : '未能确认保存结果，请复制草稿后重新自检。'
      )
    } finally {
      setSaving(false)
    }
  }
  const count = Array.from(draft).length
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <div className="max-h-96 overflow-auto rounded-lg border border-[var(--border)]">
        {preview?.available ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img alt={t('已核验的原页')} src={preview.pagePreview.image} className="w-full" />
        ) : (
          <p className="p-3">{t(preview ? preview.failure : '正在读取原页…')}</p>
        )}
      </div>
      <div className="flex flex-col gap-2">
        <textarea
          className={field + ' min-h-44 flex-1 resize-y'}
          aria-label={t('本页文字')}
          placeholder={t('对照原图输入本页文字')}
          readOnly={readOnly}
          disabled={!original || saving}
          value={draft}
          onChange={e => {
            setDraft(e.target.value)
            setDirty(e.target.value !== original?.text)
          }}
        />
        <span className="text-xs">{readOnly ? t('当前资料库只读') : count + ' / 20000'}</span>
        {failure && <p role="alert">{t(failure)}</p>}
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className={button + ' text-[var(--primary)]'}
            onClick={() => void submit(draft)}
            disabled={!enabled || !draft.trim() || draft === original?.text || count > 20000}
          >
            {t(saving ? '正在保存…' : '保存本页校正')}
          </button>
          {original?.corrected && (
            <button
              type="button"
              className={button}
              onClick={() => void submit(null)}
              disabled={!enabled}
            >
              {t('撤回校正')}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}
