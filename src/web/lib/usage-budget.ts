import type { components } from '@/contracts/generated/api'
import { requestJson } from '@/shared/api/client'

export type BudgetRecord = components['schemas']['BudgetRecord']
export type UsageBudget = components['schemas']['BudgetSummary']

const endpoint = '/api/settings/budget'

export function fetchBudget(month: string, page: number, signal: AbortSignal) {
  const query = new URLSearchParams({ page: String(page) })
  if (month) query.set('month', month)
  return requestJson<UsageBudget>(`${endpoint}?${query}`, {
    signal,
    cache: 'no-store',
    scope: 'settings',
  })
}

export function saveBudget(limit: number) {
  return requestJson<UsageBudget>(endpoint, {
    method: 'PUT',
    scope: 'settings',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ limit_cny: limit }),
  })
}
