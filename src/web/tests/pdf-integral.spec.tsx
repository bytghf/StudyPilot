import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { vi, expect, beforeEach, it } from 'vitest'
import PdfIntegral from '@/features/chat/components/PdfIntegral'
import { apiFetch } from '@/lib/api'

vi.mock('@/lib/api', () => ({ apiFetch: vi.fn() }))
vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (s: string) => s }) }))
const hash = 'd'.repeat(64)
const file =
  '/api/knowledge-bases/account%3Amath/files/course/%E4%B9%A6.pdf?resource_library=true&source_hash=' +
  hash
const sample = {
  page: 3,
  source_hash: hash,
  origin: 'pdf',
  parameters: { lower: '-1', upper: '1', power: 3 },
  integral: '0',
  area: '1/2',
  png_base64:
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zr1QAAAAASUVORK5CYII=',
}
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const type = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } })
const span = { kind: 'text', page: 3, start: 16, end: 25 } as const
const panel = (selection?: { kind: 'text'; page: number; start: number; end: number }) => (
  <PdfIntegral file={file} page={3} className="" image="blob:page3" selection={selection} />
)
let view: ReturnType<typeof render>
beforeEach(() => {
  vi.mocked(apiFetch).mockReset()
  view = render(panel())
  click('积分区域')
})
it('按需读取原页，不上传图片，下载已核验的图，可对照原页和两个数值', async () => {
  expect(apiFetch).not.toHaveBeenCalled()
  expect(screen.getByAltText('本页原图')).toHaveAttribute('src', 'blob:page3')
  vi.mocked(apiFetch).mockResolvedValue(Response.json(sample))
  click('从本页读取')
  const link = await screen.findByRole('link', { name: '下载 PNG' })
  const [url, options] = vi.mocked(apiFetch).mock.calls[0]
  expect(url).toBe('/api/knowledge-bases/account%3Amath/pdf-integral?resource_library=true')
  expect(options?.method).toBe('POST')
  expect(JSON.parse(String(options?.body))).toEqual({
    source_path: 'course/书.pdf',
    source_hash: hash,
    page: 3,
  })
  expect(link).toHaveAttribute('href', 'data:image/png;base64,' + sample.png_base64)
  expect(screen.getByText('0')).toBeVisible()
  expect(screen.getByText('1/2')).toBeVisible()
  click('查看原图')
  expect(screen.getByAltText('本页原图')).toBeVisible()
  type('积分上限', '2')
  expect(screen.queryByRole('link')).toBeNull()
})
it('公式不可靠允许手工填写，保留十进制字符串', async () => {
  vi.mocked(apiFetch)
    .mockResolvedValueOnce(new Response(null, { status: 422 }))
    .mockResolvedValueOnce(Response.json({ ...sample, origin: 'manual' }))
  click('从本页读取')
  await screen.findByText(/请对照原图手动填写/)
  type('积分下限', '-1')
  type('积分上限', '+1.')
  type('幂次 n', '3')
  click('按参数绘图')
  await screen.findByText(/手动参数/)
  expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[1][1]?.body)).parameters).toEqual({
    lower: '-1',
    upper: '+1.',
    power: 3,
  })
})
it.each([
  ['-101', '1'],
  ['2', '1'],
  ['0.00001', '1'],
  ['1', '1'],
  ['1e1', '20'],
  ['', '1'],
])('非法参数 %s 到 %s 在请求前阻止', (a, b) => {
  type('积分下限', a)
  type('积分上限', b)
  click('按参数绘图')
  expect(screen.getByRole('alert')).toBeVisible()
  expect(apiFetch).not.toHaveBeenCalled()
})
it.each([
  { source_hash: 'e'.repeat(64) },
  { page: 4 },
  { area: '-1' },
  { png_base64: 'bad' },
  { origin: 'manual' },
])('拒绝不匹配的返回值 %o', async patch => {
  vi.mocked(apiFetch).mockResolvedValueOnce(Response.json({ ...sample, ...patch }))
  click('从本页读取')
  await screen.findByText(/图形与本页或参数不符/)
  expect(screen.queryByRole('link')).toBeNull()
})
it('仅当前页的文字选区能单独读取，选区改变会清除已绘制的结果', async () => {
  expect(screen.queryByRole('button', { name: '从选区读取' })).toBeNull()
  view.rerender(panel({ ...span, page: 4 }))
  expect(screen.queryByRole('button', { name: '从选区读取' })).toBeNull()
  view.rerender(panel(span))
  vi.mocked(apiFetch).mockResolvedValueOnce(
    Response.json({ ...sample, origin: 'selection', selection: span })
  )
  click('从选区读取')
  await screen.findByText(/选区提取/)
  expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body))).toEqual({
    source_path: 'course/书.pdf',
    source_hash: hash,
    page: 3,
    selection: span,
  })
  view.rerender(panel({ ...span, end: 28 }))
  expect(screen.queryByRole('link')).toBeNull()
})
it('拒绝同一页另一个选区的图像', async () => {
  view.rerender(panel(span))
  vi.mocked(apiFetch).mockResolvedValueOnce(
    Response.json({ ...sample, origin: 'selection', selection: { ...span, start: 13 } })
  )
  click('从选区读取')
  await screen.findByText(/图形与本页或参数不符/)
  expect(screen.queryByRole('link')).toBeNull()
})
it('选区读取失败时不自动回退到整页', async () => {
  view.rerender(panel(span))
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(null, { status: 422 }))
  click('从选区读取')
  await screen.findByText(/请重新划选完整的公式行/)
  expect(vi.mocked(apiFetch)).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('link')).toBeNull()
})
it.each(['从本页读取', '从选区读取'])('幂次不明确时%s只提示核对原页', async action => {
  view.rerender(panel(span))
  vi.mocked(apiFetch).mockResolvedValueOnce(
    Response.json({ detail: { code: 'verify_power', message: 'untrusted' } }, { status: 422 })
  )
  click(action)
  expect(await screen.findByText(/上下标可能与公式分行/)).toBeVisible()
  expect(screen.getByAltText('本页原图')).toBeVisible()
  expect(screen.queryByText(/untrusted/)).toBeNull()
  expect(screen.queryByRole('link')).toBeNull()
  expect(apiFetch).toHaveBeenCalledTimes(1)
})

it('关闭时中止绘图请求', async () => {
  vi.mocked(apiFetch).mockImplementationOnce(() => new Promise(() => {}))
  click('从本页读取')
  click('Close')
  await waitFor(() => expect(vi.mocked(apiFetch).mock.calls[0][1]?.signal?.aborted).toBe(true))
})

it.each([
  ['-1', '1', 3, '0', '1/2', 'S = [(-1)⁴ + 1⁴] / 4 = 1/2'],
  ['-2', '0', 1, '-2', '2', 'S = −(-2) = 2'],
  ['-1', '1', 2, '2/3', '2/3', '区间内函数值非负'],
  ['0', '3', 1, '9/2', '9/2', 'F(3) − F(0) = [3² − 0²] / 2 = 9/2'],
] as const)(
  '显示积分推导并在改参后清除 %s 至 %s 的 %s 次幂',
  async (lower, upper, power, integral, area, note) => {
    vi.mocked(apiFetch).mockResolvedValueOnce(
      Response.json({ ...sample, parameters: { lower, upper, power }, integral, area })
    )
    click('从本页读取')
    const explanation = await screen.findByRole('region', { name: '计算过程' })
    expect(explanation).toHaveTextContent(note)
    type('积分上限', '4')
    expect(screen.queryByRole('region', { name: '计算过程' })).toBeNull()
  }
)
