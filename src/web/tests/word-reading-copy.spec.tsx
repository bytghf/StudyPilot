import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import FileDropZone from '@/components/knowledge/FileDropZone'
import { apiFetch } from '@/shared/api/client'
import { mergeSelectedFiles } from '@/lib/knowledge-helpers'

vi.mock('@/shared/api/client', () => ({ apiFetch: vi.fn() }))
vi.mock('@/shared/ui/Tooltip', () => ({
  default: ({ children }: { children: ReactNode }) => children,
}))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (s: string) => s }) }))

const policy = { extensions: ['.pdf'], accept: '.pdf', max_file_size_bytes: 1024 }
const listChanged = vi.fn()
const createUrl = vi.fn(() => 'blob:preview')
const revokeUrl = vi.fn()
const fetchPdf = vi.mocked(apiFetch)
const mockPdf = (bytes = '%PDF-1.5', mime = 'application/pdf') =>
  new Response(bytes, { headers: { 'Content-Type': mime } })
const file = (name = '例题.docx', dir = '') => {
  const f = new File(['body'], name, { lastModified: 123 })
  if (dir) Object.defineProperty(f, 'webkitRelativePath', { value: dir + '/' + name })
  return f
}
function pane(files: File[], max = 1024, disabled = false) {
  return (
    <FileDropZone
      files={files}
      onChange={listChanged}
      disabled={disabled}
      uploadPolicy={{ ...policy, max_file_size_bytes: max }}
    />
  )
}
const generate = () => screen.getByRole('button', { name: '生成阅读版 PDF' })
const usePdf = () => screen.getByRole('button', { name: '改用 PDF 导入' })
const ready = () => screen.findByRole('link', { name: '下载 PDF' })
it('只展示有效的待核对页码，提示未初筛范围', async () => {
  const result = mockPdf()
  result.headers.set('x-reading-pages', '130')
  result.headers.set('x-reading-checked', '100')
  result.headers.set('x-reading-review', '2,4,9')
  fetchPdf.mockResolvedValueOnce(result)
  render(pane([file()]))
  fireEvent.click(generate())
  await ready()
  expect(screen.getByText(/2、4、9/)).toBeVisible()
  expect(screen.getByText(/仅初筛前/)).toHaveTextContent('100')
  expect(listChanged).not.toHaveBeenCalled()
})

it.each([true, false])('文字无乱码或缺少初筛结果也要提示旧版公式（有页数 %s）', async withPages => {
  const result = mockPdf()
  if (withPages) {
    result.headers.set('x-reading-pages', '2')
    result.headers.set('x-reading-checked', '2')
    result.headers.set('x-reading-review', '')
  }
  result.headers.set('x-reading-legacy-equations', '1')
  fetchPdf.mockResolvedValueOnce(result)
  render(pane([file()]))
  fireEvent.click(generate())
  expect(await ready()).toBeVisible()
  expect(screen.getByRole('status')).toHaveTextContent('划选文字可能漏掉公式，请框选原图核对')
  expect(screen.queryByText(/存在乱码/)).toBeNull()
  expect(usePdf()).toBeEnabled()
  expect(listChanged).not.toHaveBeenCalled()
})

it('超时后保留原始队列', async () => {
  fetchPdf.mockResolvedValueOnce(new Response(null, { status: 504 }))
  render(pane([file()]))
  fireEvent.click(generate())
  expect(await screen.findByRole('alert')).toHaveTextContent('文档排版超时')
  expect(listChanged).not.toHaveBeenCalled()
})

const prev = window.location.href
beforeEach(() => {
  window.history.replaceState({}, '', '/knowledge?dt_workspace=course')
  vi.clearAllMocks()
  fetchPdf.mockReset()
  vi.stubGlobal(
    'URL',
    class extends URL {
      static createObjectURL = createUrl
      static revokeObjectURL = revokeUrl
    }
  )
})
afterEach(() => {
  window.history.replaceState({}, '', prev)
  vi.unstubAllGlobals()
})

it.each(['doc', 'DOCX'])(
  '显式转换 %s，下载不会触发入库，点选后只替换同批 Word 一项',
  async extension => {
    const original = file('试题.' + extension, '课程/数学')
    const sibling = file('讲义.pdf')
    const files = [sibling, original]
    fetchPdf.mockResolvedValueOnce(mockPdf())
    const view = render(pane(files))
    expect(fetchPdf).not.toHaveBeenCalled()
    expect(view.container.querySelector('input[type=file]')?.getAttribute('accept')).toContain(
      '.doc'
    )
    fireEvent.click(generate())
    const link = await ready()
    expect(screen.queryByText(/旧版公式/)).toBeNull()
    const [url, init] = fetchPdf.mock.calls[0]
    expect(String(url)).toBe('/api/file-preview/pdf?dt_workspace=course')
    expect(init?.method).toBe('POST')
    expect((init?.body as FormData).get('file')).toMatchObject({
      name: original.name,
      size: original.size,
    })
    expect(link).toHaveAttribute('download', '试题.pdf')
    expect(link).toHaveAttribute('href', 'blob:preview')
    expect(listChanged).not.toHaveBeenCalled()
    const extra = file('复习.pdf')
    view.rerender(pane([...files, extra]))
    fireEvent.click(usePdf())
    expect(fetchPdf).toHaveBeenCalledTimes(1)
    expect(listChanged).toHaveBeenCalledTimes(1)
    const next: File[] = listChanged.mock.calls[0][0]
    expect(next[0]).toBe(sibling)
    expect(next[1]).toMatchObject({
      name: '试题.pdf',
      type: 'application/pdf',
      webkitRelativePath: '课程/数学/试题.pdf',
    })
    expect(next[2]).toBe(extra)
    expect(files[1].name).toBe('试题.' + extension)
    view.rerender(pane(next))
    expect(revokeUrl).toHaveBeenCalledWith('blob:preview')
  }
)

it('同目录同名禁止覆盖，其他目录的同名资料仍独立保留', async () => {
  const original = file('试题.doc', '数学')
  const pdf = file('试题.PDF', '数学')
  const other = file('试题.PDF', '计算机')
  expect(mergeSelectedFiles([pdf], [other])).toEqual([pdf, other])
  fetchPdf.mockResolvedValueOnce(mockPdf())
  const view = render(pane([original, pdf, other]))
  fireEvent.click(generate())
  await ready()
  expect(usePdf()).toBeDisabled()
  expect(screen.getByRole('alert')).toHaveTextContent('同名 PDF')
  view.rerender(pane([original, other]))
  expect(usePdf()).toBeEnabled()
})

it('转换中移除或替换同名同元数据文件，不接纳过期响应', async () => {
  let finish!: (r: Response) => void
  fetchPdf.mockReturnValueOnce(
    new Promise(resolve => {
      finish = resolve
    })
  )
  const view = render(pane([file()]))
  fireEvent.click(generate())
  const signal = fetchPdf.mock.calls[0][1]?.signal
  view.rerender(pane([file()]))
  expect(signal?.aborted).toBe(true)
  await act(async () => finish(mockPdf()))
  expect(createUrl).not.toHaveBeenCalled()
  expect(listChanged).not.toHaveBeenCalled()
  expect(generate()).toBeEnabled()
})

it('切换工作区时撤销已生成的链接，不允许将旧文件加入新工作区', async () => {
  fetchPdf.mockResolvedValueOnce(mockPdf())
  render(pane([file()]))
  fireEvent.click(generate())
  await ready()
  act(() => {
    window.dispatchEvent(new CustomEvent('deeptutor:before-workspace-switch'))
  })
  expect(screen.queryByRole('link')).toBeNull()
  expect(revokeUrl).toHaveBeenCalledWith('blob:preview')
  expect(listChanged).not.toHaveBeenCalled()
})

it('超过导入限制的转换结果仅可下载', async () => {
  fetchPdf.mockResolvedValueOnce(mockPdf())
  render(pane([file()], 5))
  fireEvent.click(generate())
  expect(await ready()).toBeVisible()
  expect(usePdf()).toBeDisabled()
  expect(screen.getByRole('alert')).toHaveTextContent('仍可下载')
})
it.each([
  ['not a PDF', 'application/pdf'],
  ['%PDF-1.5', 'text/html'],
])('拒绝不匹配的响应 %s %s', async (body, mime) => {
  fetchPdf.mockResolvedValueOnce(mockPdf(body, mime))
  render(pane([file()]))
  fireEvent.click(generate())
  expect(await screen.findByRole('alert')).toHaveTextContent('待导入文件未变')
  expect(screen.queryByRole('link')).toBeNull()
  expect(listChanged).not.toHaveBeenCalled()
})
it('跳过宏文件、零字节及超过转换限制的文件，提交期间禁止转换', () => {
  const large = file('大文件.doc')
  Object.defineProperty(large, 'size', { value: 25 * 1024 * 1024 + 1 })
  const view = render(pane([file('宏.docm'), new File([], '空.doc'), large]))
  expect(screen.queryByRole('button', { name: '生成阅读版 PDF' })).toBeNull()
  view.rerender(pane([file()], 1024, true))
  expect(generate()).toBeDisabled()
  expect(fetchPdf).not.toHaveBeenCalled()
})
