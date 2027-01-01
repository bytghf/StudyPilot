'use client'

import { useEffect, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { apiFetch } from '@/shared/api/client'
import { activeWorkspaceId, scopedUrl } from '@/lib/workspace-scope'
import { validateFiles } from '@/lib/knowledge-helpers'
import type { KnowledgeUploadPolicy } from '@/features/knowledge/model/types'

const maxWordBytes = 25 * 1024 * 1024
const maxPdfBytes = 60 * 1024 * 1024
const wordSuffix = /\.docx?$/i
const action =
  'rounded-md border border-[var(--border)] px-2 py-1 font-medium hover:bg-[var(--muted)] disabled:opacity-50'

type Props = {
  file: File
  files: File[]
  onChange: (next: File[]) => void
  uploadPolicy: KnowledgeUploadPolicy
  disabled?: boolean
}

type Preview =
  | { source: File; status: 'loading' }
  | { source: File; status: 'failed'; message: string }
  | {
      source: File
      status: 'ready'
      pdf: File
      url: string
      workspace: string
      summary?: Summary
      legacyEquations: boolean
    }

type Summary = { pages: number; checked: number; review: number[] }

function pageSummary(headers: Headers): Summary | undefined {
  const pages = Number(headers.get('x-reading-pages'))
  const checked = Number(headers.get('x-reading-checked'))
  const raw = headers.get('x-reading-review')
  if (
    !Number.isSafeInteger(pages) ||
    pages < 1 ||
    !Number.isSafeInteger(checked) ||
    checked < 1 ||
    checked > Math.min(pages, 100) ||
    raw === null
  )
    return
  const review = raw ? raw.split(',').map(Number) : []
  if (review.length > checked || review.some(n => !Number.isSafeInteger(n) || n < 1 || n > checked))
    return
  return { pages, checked, review }
}

function pathKey(file: File) {
  return (file.webkitRelativePath || file.name).replaceAll('\\', '/').normalize('NFC').toLowerCase()
}

function readingCopy(source: File, bytes: ArrayBuffer) {
  const name = source.name.replace(wordSuffix, '.pdf')
  const copy = new File([bytes], name, { type: 'application/pdf' })
  // 浏览器创建 File 时不会复制文件夹上传的相对路径。
  if (source.webkitRelativePath) {
    if (!source.webkitRelativePath.endsWith('/' + source.name)) throw Error()
    Object.defineProperty(copy, 'webkitRelativePath', {
      value: source.webkitRelativePath.replace(wordSuffix, '.pdf'),
    })
  }
  return copy
}

export default function WordReadingCopy({ file, files, onChange, uploadPolicy, disabled }: Props) {
  const { t } = useTranslation()
  const [state, setState] = useState<Preview>()
  if (state && state.source !== file) setState(undefined)
  const current = state?.source === file ? state : undefined
  const pending = useRef<AbortController | null>(null)
  const link = useRef<string | null>(null)

  useEffect(() => {
    function release() {
      pending.current?.abort()
      pending.current = null
      if (link.current) URL.revokeObjectURL(link.current)
      link.current = null
    }
    function changingWorkspace() {
      release()
      setState(undefined)
    }
    window.addEventListener('deeptutor:before-workspace-switch', changingWorkspace)
    return () => {
      window.removeEventListener('deeptutor:before-workspace-switch', changingWorkspace)
      release()
    }
  }, [file])

  if (!wordSuffix.test(file.name)) return null
  if (!file.size || file.size > maxWordBytes) {
    return <p className="mt-2 text-xs">{t('仅可转换非空且不超过 25 MB 的 Word 文件。')}</p>
  }

  function fail(message: string) {
    setState({ source: file, status: 'failed', message })
  }

  async function convert() {
    if (disabled || pending.current || !files.includes(file)) return
    const controller = new AbortController()
    pending.current = controller
    const workspace = activeWorkspaceId()
    setState({ source: file, status: 'loading' })
    const timeout = window.setTimeout(() => {
      if (pending.current !== controller) return
      controller.abort()
      pending.current = null
      fail('转换超时，请重试或在 Word 中另存为 PDF。')
    }, 150000)
    try {
      const form = new FormData()
      form.append('file', file, file.name)
      const res = await apiFetch(scopedUrl('/api/file-preview/pdf', workspace), {
        method: 'POST',
        body: form,
        signal: controller.signal,
        cache: 'no-store',
      })
      if (controller.signal.aborted) return
      if (res.status === 503) return fail('当前服务未配置文档转换工具，请在 Word 中另存为 PDF。')
      if (res.status === 504)
        return fail('文档排版超时。可分卷转换或在 Word 中另存为 PDF，原件保留。')
      if (res.status === 401 || res.status === 403)
        return fail('没有转换权限，请检查登录状态及工作区。')
      if (
        !res.ok ||
        !/^application\/pdf(?:;|$)/i.test(res.headers.get('content-type') ?? '') ||
        Number(res.headers.get('content-length')) > maxPdfBytes
      )
        throw Error()
      const bytes = await res.arrayBuffer()
      if (controller.signal.aborted) return
      if (activeWorkspaceId() !== workspace) return fail('工作区已切换，请重新生成阅读版。')
      if (
        bytes.byteLength < 5 ||
        bytes.byteLength > maxPdfBytes ||
        String.fromCharCode(...new Uint8Array(bytes, 0, 5)) !== '%PDF-'
      )
        throw Error()
      const pdf = readingCopy(file, bytes)
      link.current = URL.createObjectURL(pdf)
      setState({
        source: file,
        status: 'ready',
        pdf,
        url: link.current,
        workspace,
        summary: pageSummary(res.headers),
        legacyEquations: res.headers.get('x-reading-legacy-equations') === '1',
      })
    } catch {
      if (!controller.signal.aborted)
        fail('未能生成阅读版，待导入文件未变。请检查文件或在 Word 中另存为 PDF。')
    } finally {
      window.clearTimeout(timeout)
      if (pending.current === controller) pending.current = null
    }
  }

  if (current?.status === 'ready') {
    const { pdf, url, workspace, summary, legacyEquations } = current
    const conflict = files.some(other => other !== file && pathKey(other) === pathKey(pdf))
    const invalid = validateFiles([pdf], uploadPolicy, t).invalidFiles.length > 0
    function replace() {
      if (disabled || conflict || invalid || !files.includes(file)) return
      if (workspace !== activeWorkspaceId()) {
        URL.revokeObjectURL(url)
        link.current = null
        return fail('工作区已切换，请重新生成阅读版。')
      }
      onChange(files.map(item => (item === file ? pdf : item)))
    }
    return (
      <div className="mt-2 space-y-1 text-xs">
        <p role="status" className="break-all">
          {pdf.name}{' '}
          {summary && (
            <span>
              · {summary.pages} {t('页')}{' '}
            </span>
          )}
          · {t('请先核对分页与公式。替换仅影响本次待导入列表，原件保留。')}
          {legacyEquations && (
            <span className="mt-1 block text-amber-800 dark:text-amber-300">
              {t('原件含旧版公式，阅读版可能只保留公式图片。划选文字可能漏掉公式，请框选原图核对。')}
            </span>
          )}
        </p>
        {summary && summary.checked < summary.pages && (
          <p>
            {t('仅初筛前')} {summary.checked} {t('页，后续页请对照原件。')}
          </p>
        )}
        {summary && summary.review.length > 0 && (
          <p className="text-amber-800 dark:text-amber-300">
            {t('第')} {summary.review.slice(0, 8).join('、')}
            {summary.review.length > 8 ? '…' : ''}{' '}
            {t('页可能缺少文字或存在乱码。导入后可框选放大核对。')}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <a className={action} href={url} download={pdf.name}>
            {t('下载 PDF')}
          </a>
          <button
            className={action}
            type="button"
            disabled={disabled || conflict || invalid}
            onClick={replace}
          >
            {t('改用 PDF 导入')}
          </button>
        </div>
        {conflict && <p role="alert">{t('同一目录中已有同名 PDF，请先移除重复项。')}</p>}
        {invalid && <p role="alert">{t('此 PDF 不符合当前导入限制，仍可下载。')}</p>}
      </div>
    )
  }

  return (
    <div className="mt-2 space-y-1 text-xs">
      <p className="text-[var(--muted-foreground)]">
        {t('点击后将此 Word 文件提交到当前 StudyPilot 服务转换。保留原件，不自动入库。')}
      </p>
      {current?.status === 'loading' ? (
        <p role="status">{t('正在生成阅读版 PDF…')}</p>
      ) : (
        <button type="button" className={action} disabled={disabled} onClick={convert}>
          {t('生成阅读版 PDF')}
        </button>
      )}
      {current?.status === 'failed' && <p role="alert">{t(current.message)}</p>}
    </div>
  )
}
