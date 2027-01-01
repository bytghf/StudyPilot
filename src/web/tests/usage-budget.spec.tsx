import React from 'react'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import UsageBudgetPanel from '@/features/settings/components/UsageBudgetPanel'
import UsageSettingsSection from '@/features/settings/sections/UsageSettingsSection'
import { ensureLanguage, initI18n } from '@/i18n/init'
import type { BudgetRecord, UsageBudget } from '@/lib/usage-budget'

vi.mock('@/components/settings/shared', () => ({
  inputClass: 'input',
  SettingsPageHeader: ({ title }: { title: string }) => <h1>{title}</h1>,
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams('year=2024'),
}))

const counts = { input_tokens: 501, output_tokens: 13, spent_cny: 0.00001234, reserved_cny: 0 }
const group = { ...counts, calls: 1 }
const budget: UsageBudget = {
  current_month: '2027-01',
  month: '2027-01',
  page: 1,
  limit_cny: 100,
  spent_cny: 0.00001234,
  reserved_cny: 0,
  remaining_cny: 99.99998766,
  warning: false,
  exhausted: false,
  total_calls: 1,
  by_model: [{ ...group, name: 'deepseek-flash' }],
  by_provider: [{ ...group, name: 'deepseek' }],
  by_feature: [{ ...group, name: '文本生成' }],
  by_day: [{ ...group, name: '2027-01-03' }],
  records: [
    {
      ...counts,
      cached_tokens: 385,
      status: 'success',
      feature: '文本生成',
      started_at: '2027-01-03T00:05:30+08:00',
      provider: 'deepseek',
      model: 'deepseek-flash',
    },
  ],
}

const reply = (changes: Partial<UsageBudget> = {}) => Response.json({ ...budget, ...changes })
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
afterEach(() => vi.unstubAllGlobals())

it('简体中文用量页同时呈现年度空状态与月度账本，零元待核实请求不会显示为已完成', async () => {
  const i18n = initI18n('zh')
  await ensureLanguage('zh')
  await i18n.changeLanguage('zh')
  const http = vi.fn(async (url: string) => {
    const { pathname } = new URL(url, 'http://localhost')
    if (pathname === '/api/settings/usage') {
      return Response.json({ year: 2024, totals: {}, models: [], days: [], active_days: 0, turns: 0, sessions: 0 })
    }
    if (pathname === '/api/settings/budget') {
      const record: BudgetRecord = {
        ...budget.records[0],
        feature: '图片生成',
        model: 'test-image',
        provider: 'mock',
        input_tokens: 0,
        output_tokens: 0,
        cached_tokens: 0,
        spent_cny: 0,
        status: 'uncertain',
      }
      return reply({
        spent_cny: 0,
        remaining_cny: 100,
        by_model: [{ ...record, name: record.model, calls: 1 }],
        by_provider: [{ ...record, name: record.provider, calls: 1 }],
        by_feature: [{ ...record, name: record.feature, calls: 1 }],
        by_day: [{ ...record, name: '2027-01-03', calls: 1 }],
        records: [record],
      })
    }
    throw new Error('未预期的接口')
  })
  vi.stubGlobal('fetch', http)
  render(<UsageSettingsSection />)
  expect(screen.getByRole('heading', { name: '用量统计' })).toBeVisible()
  expect(await screen.findByText('这一年还没有记录到模型用量。')).toBeVisible()
  expect(screen.getByRole('heading', { name: '月度费用与预算' })).toBeVisible()
  expect(await screen.findByText('test-image')).toBeVisible()
  click('请求明细')
  expect(screen.getByText('待核实')).toBeVisible()
  expect(screen.getByText(/本页“待核实”/)).toBeVisible()
  expect(screen.queryByText('已完成')).toBeNull()
  expect(http).toHaveBeenCalledTimes(2)
})

it('仅在当前明细页存在待核实请求时解释用量和预算占用，切换分组不发请求', async () => {
  const record: BudgetRecord = {
    ...budget.records[0],
    status: 'uncertain',
    cached_tokens: 0,
    spent_cny: 0.00742,
  }
  const http = vi.fn()
    .mockResolvedValueOnce(reply({ total_calls: 31, records: [record] }))
    .mockResolvedValueOnce(reply({ total_calls: 31, page: 2 }))
  vi.stubGlobal('fetch', http)
  render(<UsageBudgetPanel />)
  await screen.findByText('deepseek-flash')
  const message = /本页“待核实”/
  expect(screen.queryByText(message)).toBeNull()
  click('请求明细')
  expect(screen.getByText(message)).toHaveTextContent(/用量为预估值.*原预留金额占用预算.*核对服务商账单/)
  expect(screen.getByText(/0\.00742/)).toBeVisible()
  click('功能')
  expect(screen.queryByText(message)).toBeNull()
  click('请求明细')
  expect(http).toHaveBeenCalledTimes(1)
  click('下一页')
  expect(await screen.findByText(/第 2 \/ 2 页/)).toBeVisible()
  expect(screen.queryByText(message)).toBeNull()
  expect(screen.getByText(/实际费用以服务商账单为准/)).toBeVisible()
  expect(http).toHaveBeenCalledTimes(2)
})

it('按模型、功能、服务商和北京时间汇总，保留小额费用及缓存命中数', async () => {
  const http = vi.fn().mockResolvedValue(reply())
  vi.stubGlobal('fetch', http)
  render(<UsageBudgetPanel />)
  expect(await screen.findByText('deepseek-flash')).toBeVisible()
  expect(http.mock.calls[0][0]).toContain('/api/settings/budget?page=1')
  expect(screen.getByText(/估算费用.*0\.00001234/)).toBeVisible()
  click('功能')
  expect(screen.getByText('文本生成')).toBeVisible()
  click('服务商')
  expect(screen.getByText('DeepSeek')).toBeVisible()
  click('日期')
  expect(screen.getByText('2027-01-03')).toBeVisible()
  click('请求明细')
  expect(screen.getByText('01-03 00:05:30')).toBeVisible()
  expect(screen.getByText('385')).toBeVisible()
  expect(screen.getByText('已完成')).toBeVisible()
  expect(http).toHaveBeenCalledTimes(1)
})

it('显示预警并限制月预算范围与精度，保存使用后端返回值', async () => {
  const http = vi
    .fn()
    .mockResolvedValueOnce(
      reply({ spent_cny: 75, reserved_cny: 5, remaining_cny: 20, warning: true })
    )
    .mockResolvedValueOnce(
      reply({ spent_cny: 75, reserved_cny: 5, remaining_cny: 40.15, limit_cny: 120.15 })
    )
  vi.stubGlobal('fetch', http)
  render(<UsageBudgetPanel />)
  expect(await screen.findByRole('alert')).toHaveTextContent('80%')
  click('调整预算')
  const input = screen.getByRole('textbox', { name: /每月上限/ })
  for (const value of ['99.99', '200.01', '100.001', '1e2']) {
    fireEvent.change(input, { target: { value } })
    expect(screen.getByRole('button', { name: '保存' })).toBeDisabled()
  }
  fireEvent.change(input, { target: { value: '120.15' } })
  click('保存')
  expect(await screen.findByText('月度预算已保存。')).toBeVisible()
  expect(http.mock.calls[1][1]).toMatchObject({ method: 'PUT', body: '{"limit_cny":120.15}' })
  expect(screen.getByText(/40\.15/)).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
})

it('预算用尽提示暂停，请求明细翻页，跨年切换后只读', async () => {
  const http = vi
    .fn()
    .mockResolvedValueOnce(
      reply({ exhausted: true, remaining_cny: 0, total_calls: 31, spent_cny: 100 })
    )
    .mockResolvedValueOnce(reply({ total_calls: 31, page: 2 }))
    .mockResolvedValueOnce(reply({ month: '2026-12', total_calls: 0, records: [] }))
  vi.stubGlobal('fetch', http)
  render(<UsageBudgetPanel />)
  expect(await screen.findByRole('alert')).toHaveTextContent('暂停新付费请求')
  click('请求明细')
  click('下一页')
  expect(await screen.findByText(/第 2 \/ 2 页/)).toBeVisible()
  expect(http.mock.calls[1][0]).toContain('page=2&month=2027-01')
  click('上个月')
  expect(await screen.findByText('所选月份暂无请求记录')).toBeVisible()
  expect(http.mock.calls[2][0]).toContain('page=1&month=2026-12')
  expect(screen.queryByRole('button', { name: '调整预算' })).toBeNull()
})

it('拒绝访问隐藏面板，网络失败不显示零费用，错误不泄露原始诊断', async () => {
  const http = vi
    .fn()
    .mockResolvedValueOnce(new Response('private diagnostics', { status: 502 }))
    .mockResolvedValueOnce(new Response('', { status: 403 }))
  vi.stubGlobal('fetch', http)
  const { container } = render(<UsageBudgetPanel />)
  expect(await screen.findByRole('alert')).toHaveTextContent('读取月度费用失败')
  expect(screen.queryByText('private diagnostics')).toBeNull()
  click('重新读取')
  await waitFor(() => expect(container).toBeEmptyDOMElement())
})

it('保存失败保留原预算，失去权限后清空已有账单', async () => {
  const http = vi
    .fn()
    .mockResolvedValueOnce(reply())
    .mockResolvedValueOnce(new Response('private diagnostics', { status: 503 }))
    .mockResolvedValueOnce(new Response('', { status: 403 }))
  vi.stubGlobal('fetch', http)
  const { container } = render(<UsageBudgetPanel />)
  expect(await screen.findByText('deepseek-flash')).toBeVisible()
  click('调整预算')
  fireEvent.change(screen.getByRole('textbox', { name: /每月上限/ }), { target: { value: '200' } })
  click('保存')
  expect(await screen.findByText(/预算保存失败/)).toBeVisible()
  expect(screen.getByText(/上限.*100\.00/)).toBeVisible()
  click('保存')
  await waitFor(() => expect(container).toBeEmptyDOMElement())
})
