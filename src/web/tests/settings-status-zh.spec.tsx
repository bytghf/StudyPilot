import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeAll, expect, it, vi } from 'vitest'
import { ProviderModelDiscovery } from '@/components/settings/ProviderModelDiscovery'
import UsageSettingsSection from '@/features/settings/sections/UsageSettingsSection'
import { ensureLanguage, initI18n } from '@/i18n/init'

vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => new URLSearchParams('year=2024'),
}))
vi.mock('@/components/settings/shared', () => ({
  inputClass: '',
  selectClass: '',
  SettingsPageHeader: ({ title }: { title: string }) => <h1>{title}</h1>,
}))
vi.mock('@/features/settings/components/UsageBudgetPanel', () => ({ default: () => null }))

beforeAll(async () => {
  const i18n = initI18n('zh')
  await ensureLanguage('zh')
  await i18n.changeLanguage('zh')
})
afterEach(() => vi.unstubAllGlobals())

const input = { binding: 'custom', base_url: 'https://test.invalid' }
const privateDetail = 'private-test-diagnostics'
const testConnection = () => fireEvent.click(screen.getByRole('button', { name: '测试供应商连接' }))

it.each([
  [400, { detail: 'Saved credentials were not found. Enter the key again.' }, '请先填写 API 密钥'],
  [403, { detail: privateDetail }, '仅管理员可管理提供方'],
  [429, { detail: privateDetail }, '限制请求频率'],
  [504, { detail: privateDetail }, '连接超时'],
  [500, { detail: privateDetail }, '供应商返回错误'],
  [200, { status: 'auth_error', models: [], detail: privateDetail }, '请检查 API 密钥及其权限'],
  [200, { status: 'connected', models: [{ id: null }] }, '供应商返回错误'],
  [200, { status: 'constructor', models: [] }, '供应商返回错误'],
] as const)('连接测试只显示本地化结果，HTTP %s，%j', async (status, payload, hint) => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json(payload, { status })))
  render(<ProviderModelDiscovery input={input} />)
  testConnection()
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent(hint))
  expect(document.body).not.toHaveTextContent(privateDetail)
})

it('连接失败与重试成功均使用中文，不回显网络错误详情', async () => {
  const http = vi.fn()
    .mockRejectedValueOnce(new Error(privateDetail))
    .mockResolvedValueOnce(Response.json({ status: 'connected', models: [{ id: 'test' }] }))
  vi.stubGlobal('fetch', http)
  render(<ProviderModelDiscovery input={input} />)
  testConnection()
  expect(await screen.findByText(/无法连接供应商/)).toBeVisible()
  expect(document.body).not.toHaveTextContent(privateDetail)
  testConnection()
  expect(await screen.findByText(/供应商返回了 1 个模型/)).toBeVisible()
  expect(screen.queryByText(/无法连接供应商/)).toBeNull()
})

it('年度用量页按失败类型显示中文和安全状态码，重试后显示词元数和速度', async () => {
  const http = vi.fn()
    .mockRejectedValueOnce(new Error(privateDetail))
    .mockResolvedValueOnce(Response.json({ detail: privateDetail }, { status: 502 }))
    .mockResolvedValueOnce(Response.json({
      year: 2024, days: [], active_days: 0, turns: 0, sessions: 0,
      totals: { total_calls: 2 },
      models: [
        { provider: 'test', model: 'mock', total_tokens: 9, ttft_seconds: 0.2, tokens_per_second: 2 },
        { provider: 'test', model: '', total_tokens: 12 },
      ],
    }))
  vi.stubGlobal('fetch', http)
  render(<UsageSettingsSection />)
  expect(await screen.findByRole('alert')).toHaveTextContent('无法连接到服务器')
  expect(document.body).not.toHaveTextContent(privateDetail)
  fireEvent.click(screen.getByRole('button', { name: '重试' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('无法加载用量统计。 (HTTP 502)')
  expect(document.body).not.toHaveTextContent(privateDetail)
  fireEvent.click(screen.getByRole('button', { name: '重试' }))
  expect(await screen.findByText('首词元延迟')).toBeVisible()
  expect(screen.getByText('生成速度')).toBeVisible()
  expect(screen.getByText('2.0 词元/秒')).toBeVisible()
  expect(screen.getByText('12 词元')).toBeVisible()
  expect(screen.queryByRole('alert')).toBeNull()
})
