/** 仅由本机启停回归显式启用。真实读接口 + jsdom，禁止写操作与外网访问。 */
import React from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ensureLanguage, initI18n } from '@/i18n/init'
import ModelSelector from '@/components/chat/home/ModelSelector'
import UsageBudgetPanel from '@/features/settings/components/UsageBudgetPanel'
import { listLLMOptions } from '@/lib/llm-options'
import type { UsageBudget } from '@/lib/usage-budget'

const api = 'http://127.0.0.1:8002'
const allowed = new Set(['/api/settings/ui', '/api/settings/llm-options', '/api/settings/budget'])
const actualFetch = globalThis.fetch

describe.skipIf(process.env.STUDYPILOT_READONLY_TEST !== '1')('StudyPilot 本机组件联调', () => {
  beforeEach(async () => {
    vi.stubGlobal('fetch', async (input: RequestInfo | URL, options?: RequestInit) => {
      const url = new URL(input instanceof Request ? input.url : String(input), api)
      const method = options?.method ?? (input instanceof Request ? input.method : 'GET')
      if (method !== 'GET' || !allowed.has(url.pathname) || !['localhost', '127.0.0.1'].includes(url.hostname)) {
        throw new Error('只允许读取本机的语言、模型列表和用量')
      }
      return actualFetch(api + url.pathname + url.search, { redirect: 'error', signal: AbortSignal.timeout(8000) })
    })
    const { language, response_language } = await (await fetch(api + '/api/settings/ui')).json()
    expect(language).toBe('zh')
    expect(response_language).toBe('zh')
    const i18n = initI18n(language)
    await ensureLanguage(language)
    await i18n.changeLanguage(language)
  })
  afterEach(() => vi.unstubAllGlobals())

  it('实际默认模型可在中文选择器展开，菜单操作不发出聊天请求', async () => {
    const { active, options } = await listLLMOptions({ force: true })
    const model = options.find(o => o.is_active_default)
    expect(model?.model).toBe('deepseek-flash')
    const changed = vi.fn()
    render(<ModelSelector options={options} activeDefault={active} value={null}
      loading={false} error={false} onChange={changed} />)
    fireEvent.click(screen.getByRole('button', { name: '选择模型' }))
    const option = screen.getByRole('button', { name: model!.model_name + ' | ' + model!.profile_name })
    fireEvent.click(option)
    expect(changed).toHaveBeenCalledWith(active)
  })

  it('从真实月度账本切换到请求明细，待核实记录数相符', async () => {
    const bill: UsageBudget = await (await fetch(api + '/api/settings/budget?page=1')).json()
    render(<UsageBudgetPanel />)
    expect(await screen.findByRole('heading', { name: '月度费用与预算' })).toBeVisible()
    fireEvent.click(await screen.findByRole('button', { name: '请求明细' }))
    expect(screen.queryAllByText('待核实')).toHaveLength(bill.records.filter(r => r.status === 'uncertain').length)
    expect(screen.queryAllByText('已完成')).toHaveLength(bill.records.filter(r => r.status === 'success').length)
    fireEvent.click(screen.getByRole('button', { name: '服务商' }))
    expect(screen.getByRole('heading', { name: '月度费用与预算' })).toBeVisible()
  })
})
