'use client'

import { useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import { useTranslation } from 'react-i18next'
import { RECOVERY_PRINCIPAL_CHANGED, recoveryPrincipal } from '@/lib/recovery-principal'
import { activeWorkspaceId } from '@/lib/workspace-scope'
import { browserStorage, defineStorageKey } from '@/shared/storage'
import type { Report } from '@/features/knowledge/api/pdf-quality'

type Profile = { year: string; paper: string; edition: string; inside: string; outside: string }
type Filter = 'all' | 'inside' | 'outside' | 'unknown'
const papers = ['408', '数学一', '数学二', '数学三']
const blank: Profile = { year: '', paper: '', edition: '', inside: '', outside: '' }
const labels = { all: '全部页面', inside: '大纲内', outside: '大纲外', unknown: '范围待确认' }
const field = 'min-w-0 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-1.5'
const button =
  'rounded-md border border-[var(--border)] px-3 py-1.5 hover:bg-[var(--muted)] disabled:opacity-50'

function subscribe(notify: () => void) {
  window.addEventListener(RECOVERY_PRINCIPAL_CHANGED, notify)
  window.addEventListener('popstate', notify)
  return () => {
    window.removeEventListener(RECOVERY_PRINCIPAL_CHANGED, notify)
    window.removeEventListener('popstate', notify)
  }
}
export function usePdfOwner() {
  const owner = useSyncExternalStore(subscribe, recoveryPrincipal, () => null)
  const workspace = useSyncExternalStore(subscribe, activeWorkspaceId, () => '')
  return { owner, workspace }
}

function pages(raw: string, total: number) {
  const selected = new Set<number>()
  if (!raw.trim()) return selected
  const ranges: [number, number][] = []
  for (const part of raw.normalize('NFKC').split(/[,、]/)) {
    const match = /^\s*(\d+)(?:\s*[-–—~至]\s*(\d+))?\s*$/.exec(part)
    if (!match) throw Error('请按示例填写页码，如 2-5，8。')
    const start = Number(match[1])
    const end = Number(match[2] ?? match[1])
    if (start < 1 || start > end || end > total) throw Error('页码超出本文件范围或起止顺序有误。')
    ranges.push([start, end])
  }
  let last = 0
  for (const [start, end] of ranges.sort((a, b) => a[0] - b[0])) {
    for (let i = Math.max(start, last + 1); i <= end; i++) selected.add(i)
    last = Math.max(last, end)
  }
  return selected
}

// 未标注或同页混排的内容保持待确认，禁止根据另一类的补集推断。
export function syllabusPages(data: Profile, total: number) {
  if (
    !/^[1-9]\d{3}$/.test(data.year) ||
    !papers.includes(data.paper) ||
    !data.edition.trim() ||
    data.edition.length > 40
  )
    throw Error('请填写四位目标年份、科目和大纲版本。')
  const inside = pages(data.inside, total)
  const outside = pages(data.outside, total)
  for (const page of inside) {
    if (outside.has(page)) throw Error('同一页不能同时标为大纲内和大纲外。混排页请留待确认。')
  }
  return (page: number) => (inside.has(page) ? 'inside' : outside.has(page) ? 'outside' : 'unknown')
}

function id(p: Profile) {
  return JSON.stringify([p.year, p.paper, p.edition])
}

function keyFor(digest: string, total: number) {
  return defineStorageKey<Profile[]>({
    name: 'pdf-syllabus:' + digest,
    scope: 'local',
    version: 1,
    fallback: [],
    validate(value): value is Profile[] {
      if (!Array.isArray(value)) return false
      try {
        const keys = new Set<string>()
        for (const p of value) {
          if (
            !p ||
            Object.keys(p).length !== 5 ||
            !Object.keys(blank).every(k => typeof p[k] === 'string')
          )
            return false
          syllabusPages(p, total)
          if (keys.has(id(p))) return false
          keys.add(id(p))
        }
        return true
      } catch {
        return false
      }
    },
  })
}

type Library = {
  document: string
  key: ReturnType<typeof keyFor> | null
  profiles: Profile[]
  filter: Filter
  active: string
  notice?: string
}

export function usePdfSyllabus(owner: string | null, file: string, report?: Report) {
  const { t } = useTranslation()
  const total = report?.page_count ?? 0
  const target = report
    ? JSON.stringify([owner, file, report.source_path, report.source_hash, total])
    : ''
  const [saved, setSaved] = useState<Library>()
  const current = saved?.document === target ? saved : undefined
  useEffect(() => {
    if (!target || current) return
    let active = true
    async function load() {
      let key = null
      if (owner && globalThis.crypto?.subtle) {
        try {
          const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(target))
          key = keyFor(
            Array.from(new Uint8Array(digest), n => n.toString(16).padStart(2, '0')).join(''),
            total
          )
        } catch {
          /* 存储不可用时只在面板内使用。 */
        }
      }
      const profiles = key ? browserStorage.read(key) : []
      if (active)
        setSaved({
          document: target,
          profiles,
          key,
          active: profiles[0] ? id(profiles[0]) : '',
          filter: 'all',
        })
    }
    void load()
    return () => {
      active = false
    }
  }, [target, total, current, owner])

  const selected = current?.profiles.find(p => id(p) === current.active)
  const filter = current?.filter ?? 'all'
  const status = useMemo(
    () => (selected ? syllabusPages(selected, total) : () => 'unknown' as const),
    [selected, total]
  )
  const included = useMemo(
    () =>
      filter === 'all'
        ? undefined
        : report?.pages.map(p => p.page).filter(n => status(n) === filter),
    [filter, report, status]
  )

  const panel =
    current && report ? (
      <SyllabusPanel
        key={target}
        selected={selected}
        current={current}
        total={total}
        set={setSaved}
      />
    ) : null
  return { panel, included, rangeLabel: (page: number) => t(labels[status(page)]) }
}

function SyllabusPanel({
  current,
  selected,
  total,
  set,
}: {
  current: Library
  selected?: Profile
  total: number
  set: (entry: Library) => void
}) {
  const { t } = useTranslation()
  const [draft, edit] = useState(selected ?? blank)
  const [error, fail] = useState('')
  const change = (key: keyof Profile, value: string) => {
    fail('')
    edit({ ...draft, [key]: value })
  }
  const title = (p: Profile) => [p.year, p.paper, p.edition].join(' · ')
  const changed =
    !!selected && (draft.inside !== selected.inside || draft.outside !== selected.outside)
  function save(profile?: Profile) {
    edit(profile ?? blank)
    fail('')
    const remaining = current.profiles.filter(p => id(p) !== current.active)
    const profiles = profile ? [profile, ...remaining] : remaining
    const persisted = current.key && browserStorage.write(current.key, profiles)
    set({
      ...current,
      profiles,
      active: profile ? id(profile) : '',
      filter: profile ? current.filter : 'all',
      notice: persisted
        ? '已更新本浏览器中的标注。'
        : '本浏览器无法保存标注，本次更改仅在面板关闭前有效。',
    })
  }
  return (
    <details className="rounded-lg border border-[var(--border)] px-3 py-2">
      <summary className="cursor-pointer break-all">
        {t('按大纲筛选')} ·{' '}
        {selected ? title(selected) + ' · ' + t(labels[current.filter]) : t('范围待确认')}
      </summary>
      <p className="mt-2 text-xs leading-5 text-[var(--muted-foreground)]">
        {t(
          '请对照手头的大纲自行标注 PDF 页码，含封面。未标注的页面范围待确认。仅筛选本文件的本地搜索，不改变聊天和出题。'
        )}
      </p>
      {current.profiles.length > 0 && (
        <select
          className={field + ' my-2 w-full'}
          aria-label={t('选择大纲标注')}
          value={current.active}
          onChange={e => {
            edit(current.profiles.find(p => id(p) === e.target.value) ?? blank)
            fail('')
            set({ ...current, active: e.target.value, filter: 'all', notice: '' })
          }}
        >
          <option value="">{t('新建大纲标注')}</option>
          {current.profiles.map(p => (
            <option value={id(p)} key={id(p)}>
              {title(p)}
            </option>
          ))}
        </select>
      )}
      <form
        className="mt-2 space-y-2"
        onSubmit={e => {
          e.preventDefault()
          const next = {
            ...draft,
            edition: draft.edition.trim(),
            inside: draft.inside.trim(),
            outside: draft.outside.trim(),
          }
          try {
            syllabusPages(next, total)
            if (!selected && current.profiles.some(p => id(p) === id(next)))
              throw Error('此大纲已有标注，请在列表中选择。')
            save(next)
          } catch (err) {
            fail(err instanceof Error ? err.message : '请核对页码。')
          }
        }}
      >
        {!selected && (
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
            <input
              aria-label={t('目标年份')}
              placeholder={t('目标年份')}
              className={field}
              maxLength={4}
              inputMode="numeric"
              value={draft.year}
              onChange={e => change('year', e.target.value)}
            />
            <select
              aria-label={t('考试科目')}
              className={field}
              value={draft.paper}
              onChange={e => change('paper', e.target.value)}
            >
              <option value="">{t('选择科目')}</option>
              {papers.map(p => (
                <option key={p} value={p}>
                  {t(p)}
                </option>
              ))}
            </select>
            <input
              aria-label={t('大纲版本')}
              placeholder={t('大纲版本')}
              className={field}
              maxLength={40}
              value={draft.edition}
              onChange={e => change('edition', e.target.value)}
            />
          </div>
        )}
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {(['inside', 'outside'] as const).map(k => (
            <label key={k} className="flex min-w-0 items-center gap-2">
              <span className="shrink-0">{t(labels[k])}</span>
              <input
                className={field + ' w-full'}
                value={draft[k]}
                placeholder={t('如 2-5，8')}
                onChange={e => change(k, e.target.value)}
              />
            </label>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button type="submit" className={button}>
            {t('应用标注')}
          </button>
          {selected && (
            <>
              <button
                type="button"
                className={button}
                onClick={() => {
                  if (window.confirm(t('删除此版本的大纲标注？原件和校正不受影响。'))) save()
                }}
              >
                {t('删除标注')}
              </button>
              <select
                aria-label={t('本地搜索范围')}
                className={field}
                value={current.filter}
                onChange={e => {
                  set({ ...current, filter: e.target.value as Filter })
                }}
              >
                {(Object.keys(labels) as Filter[]).map(k => (
                  <option key={k} value={k}>
                    {t(labels[k])}
                  </option>
                ))}
              </select>
            </>
          )}
        </div>
        {changed && !error && (
          <p className="text-xs">{t('页码尚未应用，检索仍按已保存的标注筛选。')}</p>
        )}
        {error ? (
          <p role="alert">{t(error)}</p>
        ) : (
          <p className="text-xs leading-5" role="status">
            {t(
              current.notice ||
                (current.key
                  ? '标注保存在本浏览器，换版后需重新标注。'
                  : '当前只在面板关闭前保留标注。')
            )}
          </p>
        )}
      </form>
    </details>
  )
}
