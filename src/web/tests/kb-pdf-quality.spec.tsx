import React from 'react'
import { syllabusPages } from '@/components/knowledge/PdfSyllabus'
import { pdfClient } from '@/features/knowledge/api/pdf-quality'
import { updateRecoveryPrincipal } from '@/lib/recovery-principal'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { vi, describe, it, expect, beforeEach, afterEach } from 'vitest'
import KbPdfQuality from '@/components/knowledge/KbPdfQuality'
import { apiFetch } from '@/shared/api/client'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (s: string) => s }) }))
vi.mock('@/shared/api/client', () => ({ apiFetch: vi.fn(), apiUrl: (s: string) => s }))
vi.mock('@/features/knowledge/api/files', () => ({
  knowledgeBaseFilePath: () => '/api/knowledge-bases/library/files/book.pdf?resource_library=true',
}))
let digest = 'a'.repeat(64)
let stale = false
let wrongImage = false
let correction: string | null = null
let rev = 0
const calls: { url: URL; data: Record<string, unknown> }[] = []
const json = (obj: unknown) => new Response(JSON.stringify(obj))
beforeEach(() => {
  stale = false
  wrongImage = false
  correction = null
  rev = 0
  calls.length = 0
  vi.stubGlobal(
    'confirm',
    vi.fn(() => true)
  )
  Object.defineProperty(URL, 'createObjectURL', {
    value: vi.fn(() => 'blob:page'),
    configurable: true,
  })
  Object.defineProperty(URL, 'revokeObjectURL', { value: vi.fn(), configurable: true })
  vi.mocked(apiFetch).mockImplementation(async (input, init) => {
    const url = new URL(String(input), 'http://localhost')
    const data = JSON.parse(String(init?.body || '{}'))
    calls.push({ url, data })
    const page = Number(url.searchParams.get('page') || data.page)
    const corrected = Boolean(correction)
    if (url.pathname.endsWith('/pdf-quality'))
      return json({
        source_path: 'book.pdf',
        source_hash: digest,
        index_status: 'ready',
        page_count: 2,
        pages: [
          { page: 1, status: 'text', indexed: true, chars: 3, revision: 'orig' },
          {
            page: 2,
            status: corrected ? 'corrected' : 'no_text',
            indexed: false,
            chars: correction?.length ?? 0,
            revision: String(rev),
          },
        ],
      })
    if (url.pathname.endsWith('/source-page'))
      return new Response('image', {
        headers: {
          'content-type': 'image/png',
          'x-source-document-id': wrongImage ? 'b'.repeat(64) : digest,
          'x-source-page-count': '2',
        },
      })
    if (url.pathname.endsWith('/pdf-local-search')) {
      if (data.pages) return json({ applied_pages: data.pages, total: 0, matches: [] })
      return json(
        correction
          ? { total: 1, matches: [{ page: 2, snippet: correction, corrected: true }] }
          : { total: 0, matches: [] }
      )
    }
    if (init?.method === 'POST') {
      if (stale) return new Response(null, { status: 409 })
      correction = data.text
      rev++
    }
    return json({
      page,
      text: page === 1 ? 'ABC' : (correction ?? ''),
      revision: page === 1 ? 'orig' : String(rev),
      corrected: page === 2 && !!correction,
    })
  })
  render(<KbPdfQuality kbName="library" sourcePath="book.pdf" />)
})
afterEach(() => {
  vi.unstubAllGlobals()
  Reflect.deleteProperty(URL, 'createObjectURL')
  Reflect.deleteProperty(URL, 'revokeObjectURL')
})
function click(name: string) {
  fireEvent.click(screen.getByRole('button', { name }))
}
function edit(value: string) {
  fireEvent.change(screen.getByLabelText('本页文字'), { target: { value } })
}
async function open() {
  click('PDF 自检与校正')
  await screen.findByRole('img')
  await waitFor(() => expect(screen.getByLabelText('本页文字')).toBeEnabled())
}
const target = { year: '2028', paper: '408', edition: '演练', inside: '2-4，7', outside: '5' }
function fill(label: string, value: string) {
  fireEvent.change(screen.getByLabelText(label), { target: { value } })
}
async function createProfile() {
  const heading = await screen.findByText(/按大纲筛选/)
  if (!heading.closest('details')?.open) fireEvent.click(heading)
  fill('目标年份', target.year)
  fill('考试科目', target.paper)
  fill('大纲版本', target.edition)
  fill('大纲内', '2')
  fill('大纲外', '1')
  click('应用标注')
  await screen.findByLabelText('本地搜索范围')
}
describe('按大纲筛选', () => {
  it('未标注范围保持待确认，支持全角、重复与乱序页码', () => {
    const classify = syllabusPages({ ...target, inside: '７、2至4，3' }, 7)
    expect(Array.from({ length: 7 }, (_, i) => classify(i + 1))).toEqual([
      'unknown',
      'inside',
      'inside',
      'inside',
      'outside',
      'unknown',
      'inside',
    ])
  })
  it.each(['5', '2至8', '0', '3-2', '两页', '1.5', '2,', '1-3-4'])(
    '不接受冲突或无效标注 %s',
    inside => {
      expect(() => syllabusPages({ ...target, inside }, 7)).toThrow()
    }
  )
  it('只有手动标注可用，不给年份、科目和版本提供猜测值', async () => {
    await open()
    fireEvent.click(await screen.findByText(/按大纲筛选/))
    click('应用标注')
    expect(await screen.findByText(/请填写四位目标年份/)).toBeVisible()
    expect(screen.queryByLabelText('本地搜索范围')).toBeNull()
    expect(calls.some(c => c.data.query)).toBe(false)
  })
  it('筛选本地文字时仅传选中页码，切页、修改与重查仍按同一范围', async () => {
    await open()
    await createProfile()
    fill('搜索本地文字', '演练词')
    fill('本地搜索范围', 'inside')
    click('本地搜索')
    await screen.findByText(/匹配 0 页/)
    const requests = () => calls.filter(c => c.data.query).map(c => c.data)
    expect(requests()).toEqual([
      { source_path: 'book.pdf', source_hash: digest, query: '演练词', pages: [2] },
    ])
    fill('选择原页', '1')
    await screen.findByDisplayValue('ABC')
    expect(screen.getByLabelText('本地搜索范围')).toHaveValue('inside')
    fill('本地搜索范围', 'outside')
    await waitFor(() => expect(requests().at(-1)?.pages).toEqual([1]))
    fill('本地搜索范围', 'unknown')
    await waitFor(() => expect(requests().at(-1)?.pages).toEqual([]))
    fill('本地搜索范围', 'all')
    await waitFor(() => expect(requests().at(-1)).not.toHaveProperty('pages'))
  })
  it('同页不能同时标为大纲内与大纲外，调整后可继续检索', async () => {
    await open()
    await createProfile()
    fill('大纲外', '1-2')
    click('应用标注')
    expect(await screen.findByText(/同一页不能/)).toBeVisible()
    fill('大纲外', '')
    click('应用标注')
    fill('本地搜索范围', 'unknown')
    fill('搜索本地文字', '演练')
    click('本地搜索')
    await screen.findByText(/匹配 0 页/)
    expect(calls.filter(c => c.data.query).at(-1)?.data.pages).toEqual([1])
  })
  it.each([
    { total: 0, matches: [] },
    { applied_pages: [1, 3], total: 0, matches: [] },
    { applied_pages: [3], total: 1, matches: [{ page: 2, snippet: '其他页', corrected: false }] },
    { applied_pages: [3], total: 2, matches: [] },
  ])('旧服务或越界回执不显示为大纲内结果', async response => {
    vi.mocked(apiFetch).mockResolvedValueOnce(json(response))
    await expect(
      pdfClient('library', 'book.pdf').search(digest, '词', new AbortController().signal, [3])
    ).rejects.toThrow('无法核实大纲筛选范围')
  })
  it('同一账号可恢复各版本标记，其他账号和新版 PDF 保持待确认', async () => {
    const user = (uid: string | null) =>
      act(async () => {
        updateRecoveryPrincipal(uid ? { enabled: true, authenticated: true, user_id: uid } : null)
      })
    const { webcrypto } = await import('node:crypto')
    vi.stubGlobal('crypto', webcrypto)
    try {
      await user('sample08')
      await open()
      await createProfile()
      expect(await screen.findByText(/已更新本浏览器中的标注/)).toBeVisible()
      const firstKey = (screen.getByLabelText('选择大纲标注') as HTMLSelectElement).value
      fill('选择大纲标注', '')
      expect(screen.getByLabelText('大纲内')).toHaveValue('')
      fill('目标年份', '2028')
      fill('考试科目', '408')
      fill('大纲版本', '修订')
      fill('大纲内', '1')
      click('应用标注')
      fill('选择大纲标注', firstKey)
      expect(screen.getByLabelText('大纲内')).toHaveValue('2')
      await user('sample09')
      await screen.findByText(/按大纲筛选/)
      expect(screen.queryByLabelText('选择大纲标注')).toBeNull()
      await user('sample08')
      await screen.findByLabelText('选择大纲标注')
      expect(screen.getByLabelText('大纲内')).toHaveValue('1')
      fill('选择大纲标注', firstKey)
      expect(screen.getByLabelText('大纲内')).toHaveValue('2')
      digest = 'c'.repeat(64)
      click('重新自检')
      await screen.findByText(/按大纲筛选/)
      expect(screen.queryByLabelText('选择大纲标注')).toBeNull()
      expect(screen.getByLabelText('大纲内')).toHaveValue('')
    } finally {
      digest = 'a'.repeat(64)
      await user(null)
    }
  })
  it('账号变化时清除上一账号的标注和检索状态', async () => {
    try {
      await open()
      await createProfile()
      act(() => updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: 'scope-b' }))
      await waitFor(() => expect(screen.queryByLabelText('本地搜索范围')).toBeNull())
      await screen.findByText(/按大纲筛选/)
      expect(screen.queryByLabelText('选择大纲标注')).toBeNull()
    } finally {
      await act(async () => {
        updateRecoveryPrincipal(null)
      })
    }
  })
})

describe('PDF 自检', () => {
  it('仅主动打开时加载，选中异常页，校正后重查，撤回后再次重查', async () => {
    expect(calls).toHaveLength(0)
    await open()
    expect(screen.getByLabelText('选择原页')).toHaveValue('2')
    fireEvent.change(screen.getByLabelText('搜索本地文字'), { target: { value: '例题' } })
    click('本地搜索')
    await screen.findByText(/匹配 0 页/)
    edit('例题一')
    click('保存本页校正')
    await screen.findByText(/匹配 1 页/)
    await screen.findByRole('button', { name: '撤回校正' })
    click('撤回校正')
    await screen.findByText(/匹配 0 页/)
    expect(calls.filter(c => c.data.revision).map(c => c.data)).toEqual(
      ['例题一', null].map((text, i) => ({
        source_path: 'book.pdf',
        source_hash: digest,
        page: 2,
        revision: String(i),
        text,
      }))
    )
    expect(calls.every(c => c.url.searchParams.get('resource_library') === 'true')).toBe(true)
    expect(calls.filter(c => c.data.query)).toHaveLength(3)
  })
  it('错误版本的图片禁止保存', async () => {
    wrongImage = true
    click('PDF 自检与校正')
    await screen.findByText(/无法核实待核对/)
    edit('文字')
    expect(screen.getByRole('button', { name: '保存本页校正' })).toBeDisabled()
  })
  it('校正版本过期保留草稿并要求重载', async () => {
    stale = true
    await open()
    edit('草稿')
    click('保存本页校正')
    await screen.findByText(/资料或校正已更新/)
    expect(screen.getByLabelText('本页文字')).toHaveValue('草稿')
    expect(screen.getByRole('button', { name: '保存本页校正' })).toBeDisabled()
    click('重新自检')
    await waitFor(() => expect(screen.getByLabelText('本页文字')).toHaveValue(''))
  })
  it('阻止空白校正，放弃草稿后再切页', async () => {
    await open()
    edit('  ')
    expect(screen.getByRole('button', { name: '保存本页校正' })).toBeDisabled()
    edit('草稿')
    vi.mocked(window.confirm).mockReturnValueOnce(false)
    const choose = () =>
      fireEvent.change(screen.getByLabelText('选择原页'), { target: { value: '1' } })
    choose()
    expect(screen.getByLabelText('本页文字')).toHaveValue('草稿')
    choose()
    await screen.findByDisplayValue('ABC')
  })
})
