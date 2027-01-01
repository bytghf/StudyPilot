'use client'

import { useTranslation } from 'react-i18next'
import { useEffect, useState } from 'react'
import {
  BookOpenText,
  ChevronRight,
  FolderArchive,
  Library,
  MessageSquare,
  Settings2,
} from 'lucide-react'
import { useActiveWorkspaceId } from '@/hooks/useActiveWorkspaceId'
import { selectWorkspace } from '@/lib/workspace-scope'
import {
  listWorkspaces,
  saveWorkspace,
  studySummary,
  type ChatWorkspaceRegistration as Space,
  type StudyGroup,
  type StudySummary,
} from '@/lib/workspaces-api'

const groups: [StudyGroup, string, string[]][] = [
  ['math', '考研数学', ['高等数学', '线性代数', '概率论与数理统计']],
  ['408', '408 专业课', ['数据结构', '计算机组成原理', '操作系统', '计算机网络']],
  ['english', '考研英语', ['单词', '长难句', '阅读', '翻译', '写作']],
  ['politics', '考研政治', ['马原', '毛中特', '史纲', '思修', '时政']],
  ['other', '其他学习', []],
]
const small =
  'inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-3 text-sm hover:bg-muted disabled:opacity-50'
const primary = small + ' bg-primary text-primary-foreground hover:bg-primary/90'
const field = 'min-w-0 rounded-lg border border-border bg-background px-3 py-2 text-sm'
const diagnosis = '/space/questions?diagnosis=1'
const exams = '/space/questions?papers=1&exam='
type Editor = { row?: Space; group: StudyGroup; name: string; order: number }
type Tile = { row?: Space; name: string; order: number }

function tiles(code: StudyGroup, names: string[], rows: Space[]): Tile[] {
  const group = rows.filter(r => r.study_group === code)
  const items: Tile[] = group
    .filter(r => !r.archived)
    .map(row => {
      const i = names.indexOf(row.study_origin || '')
      return { row, name: row.display_name, order: row.study_order ?? (i < 0 ? 100 : (i + 1) * 10) }
    })
  names.forEach((name, i) => {
    if (!group.some(row => row.study_origin === name || row.display_name === name))
      items.push({ name, order: (i + 1) * 10 })
  })
  return items.sort((a, b) => a.order - b.order || a.name.localeCompare(b.name, 'zh-CN'))
}

export default function SubjectPage() {
  const { t } = useTranslation()
  const active = useActiveWorkspaceId()
  const [rows, setRows] = useState<Space[]>([])
  const [info, setInfo] = useState<StudySummary[]>([])
  const [busy, setBusy] = useState(true)
  const [ready, setReady] = useState(false)
  const [error, setError] = useState('')
  const [editor, setEditor] = useState<Editor>()
  const [revision, refresh] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    Promise.all([listWorkspaces(true), studySummary(controller.signal)])
      .then(([all, stats]) => {
        if (controller.signal.aborted) return
        setRows(all.filter(w => w.study_group && w.kind === 'workspace'))
        setInfo(stats)
        setReady(true)
      })
      .catch(e => {
        if (!controller.signal.aborted) setError(e instanceof Error ? e.message : '专栏加载失败。')
      })
      .finally(() => {
        if (!controller.signal.aborted) setBusy(false)
      })
    return () => controller.abort()
  }, [revision])
  const archived = rows.filter(row => row.archived)
  const go = (wid: string, url = '/chat') => void selectWorkspace(wid, url)
  async function save(
    group: StudyGroup,
    name: string,
    row?: Space,
    action: 'enter' | 'save' | 'archive' | 'restore' = 'enter',
    order?: number,
    url = '/chat'
  ) {
    if (busy || !ready) return
    const clean = name.trim()
    if (!clean) {
      setError('请输入专栏名称。')
      return
    }
    if (
      rows.some(
        r =>
          r.study_group === group &&
          r.workspace_id !== row?.workspace_id &&
          [r.study_origin, r.display_name].some(n => n?.toLowerCase() === clean.toLowerCase())
      )
    ) {
      setError('同组已有这个专栏，请检查已归档的专栏。')
      return
    }
    setBusy(true)
    setError('')
    try {
      const updated = await saveWorkspace(
        row
          ? action === 'save'
            ? { name: clean, study_order: order }
            : { archived: action === 'archive' }
          : { name: clean, study_group: group },
        row?.workspace_id
      )
      if (updated.study_group !== group) throw new Error('请重启 StudyPilot 并刷新后查看专栏。')
      setRows(prev => [...prev.filter(r => r.workspace_id !== updated.workspace_id), updated])
      setEditor(undefined)
      if (action === 'enter') go(updated.workspace_id, url)
      else if (action === 'restore') refresh(x => x + 1)
    } catch (e) {
      setError(
        e instanceof Error && /[\u4e00-\u9fff]/.test(e.message)
          ? e.message
          : '未能更新专栏，请等待学习任务结束后刷新重试。'
      )
    } finally {
      setBusy(false)
    }
  }
  function edit(value: Editor) {
    setEditor(value)
    setError('')
    document.getElementById('subject-top')?.scrollIntoView({ block: 'start' })
  }
  return (
    <main className="min-h-0 flex-1 overflow-y-auto bg-background text-foreground">
      <div id="subject-top" className="mx-auto w-full max-w-6xl space-y-7 px-4 py-6 sm:px-8">
        <header className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2 text-2xl font-semibold">
              <Library size={24} />
              {t('科目专栏')}
            </h1>
            <p className="mt-2 text-sm text-muted-foreground">
              {t('选择科目开始提问。每个专栏单独保存聊天、资料、学情和试卷。')}
            </p>
          </div>
          <div className="flex flex-wrap gap-1">
            <button className={small} onClick={() => go('')}>
              {t('普通聊天')}
            </button>
            <button
              className={small}
              disabled={busy}
              onClick={() => {
                setError('')
                setBusy(true)
                refresh(x => x + 1)
              }}
            >
              {t('刷新')}
            </button>
            <button
              className={primary}
              disabled={!ready || busy}
              onClick={() => edit({ group: 'other', name: '', order: 100 })}
            >
              {t('＋ 新建专栏')}
            </button>
          </div>
        </header>
        {error && (
          <p
            role="alert"
            className="rounded-xl bg-red-500/10 p-3 text-sm text-red-700 dark:text-red-300"
          >
            {error}
          </p>
        )}
        {editor && (
          <form
            className="flex flex-wrap items-end gap-3 rounded-2xl border bg-card p-4"
            onSubmit={e => {
              e.preventDefault()
              void save(editor.group, editor.name, editor.row, 'save', editor.order)
            }}
          >
            <label className="grid gap-1 text-xs">
              {t('学科')}
              <select
                disabled={!!editor.row}
                className={field}
                value={editor.group}
                onChange={e => setEditor({ ...editor, group: e.target.value as StudyGroup })}
              >
                {groups.map(([key, title]) => (
                  <option key={key} value={key}>
                    {title}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid min-w-0 flex-1 basis-44 gap-1 text-xs">
              {t('专栏名称')}
              <input
                className={field}
                maxLength={40}
                required
                value={editor.name}
                onChange={e => setEditor({ ...editor, name: e.target.value })}
              />
            </label>
            {editor.row && (
              <label className="grid gap-1 text-xs">
                {t('排序（数字小的靠前）')}
                <input
                  type="number"
                  required
                  min="0"
                  max="9999"
                  className={field}
                  value={editor.order}
                  onChange={e => setEditor({ ...editor, order: Number(e.target.value) })}
                />
              </label>
            )}
            <button className={primary} disabled={busy}>
              {editor.row ? '保存修改' : '创建'}
            </button>
            <button
              className={small}
              type="button"
              disabled={busy}
              onClick={() => setEditor(undefined)}
            >
              {t('取消')}
            </button>
            {editor.row && (
              <button
                type="button"
                title={
                  active === editor.row.workspace_id
                    ? '请先切换到普通聊天再归档'
                    : '归档后可恢复，保留原记录'
                }
                className={small}
                disabled={busy || active === editor.row.workspace_id}
                onClick={() =>
                  void save(editor.group, editor.row!.display_name, editor.row, 'archive')
                }
              >
                <FolderArchive size={15} />
                {active === editor.row.workspace_id ? '切换专栏后可归档' : '归档并保留记录'}
              </button>
            )}
          </form>
        )}
        {busy && !ready && <p role="status">{t('正在读取专栏…')}</p>}
        {ready && (
          <>
            <section className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-primary/20 bg-primary/5 p-4">
              <div>
                <h2 className="font-semibold">{t('学习总览')}</h2>
                <p className="my-1 text-sm">
                  {t('已开设 {{count}} 个专栏 · 需要留意', {
                    count: rows.length - archived.length,
                  })}{' '}
                  {info
                    .filter(i => !archived.some(a => a.workspace_id === i.id))
                    .reduce((n, i) => n + (i.attention ?? 0), 0)}{' '}
                  {t('项')}
                </p>
                <p className="text-xs leading-5 text-muted-foreground">
                  {t(
                    '按专栏分别计数。首次点击会创建专栏。综合卷保存在普通工作区，勾选“优先覆盖我的疑问”后可汇总同学科专栏。'
                  )}
                </p>
              </div>
              <div className="flex flex-wrap gap-1">
                {[
                  ['408', '408 整卷'],
                  ['math1', '数学一'],
                  ['math2', '数学二'],
                ].map(([key, name]) => (
                  <button
                    className={small + ' border bg-background'}
                    key={key}
                    onClick={() => go('', exams + key)}
                  >
                    {name}
                  </button>
                ))}
              </div>
            </section>
            {groups.map(([code, title, presets]) => (
              <section key={code}>
                <div className="mb-2 flex items-center justify-between">
                  <h2 className="text-lg font-semibold">{title}</h2>
                  <button
                    className={small}
                    disabled={busy}
                    onClick={() => edit({ group: code, name: '', order: 100 })}
                  >
                    {t('＋ 添加')}
                  </button>
                </div>
                <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                  {tiles(code, presets, rows).map(({ row, name, order }) => {
                    const report = info.find(r => r.id === row?.workspace_id)
                    const open = (url = '/chat') =>
                      row
                        ? go(row.workspace_id, url)
                        : void save(code, name, undefined, 'enter', undefined, url)
                    const selected = active === row?.workspace_id
                    const disabled = busy || (!!row && row.status !== 'ready')
                    return (
                      <article
                        key={row?.workspace_id || name}
                        className={
                          'min-w-0 rounded-2xl border bg-card p-4 ' +
                          (selected ? 'border-primary' : 'border-border')
                        }
                      >
                        <div className="flex items-center gap-1">
                          <button
                            className="flex min-w-0 flex-1 items-center gap-2 text-left font-medium hover:text-primary"
                            disabled={disabled}
                            onClick={() => open()}
                          >
                            <BookOpenText size={18} className="shrink-0 text-primary" />
                            <span className="break-all">{name}</span>
                            {selected && (
                              <span className="shrink-0 text-xs text-primary">{t('当前')}</span>
                            )}
                            <ChevronRight size={15} />
                          </button>
                          {row && (
                            <button
                              className={small}
                              aria-label={'管理' + name}
                              disabled={busy}
                              onClick={() => edit({ group: code, name, row, order })}
                            >
                              <Settings2 size={16} />
                            </button>
                          )}
                        </div>
                        <p className="mb-3 mt-2 text-xs text-muted-foreground">
                          {!row
                            ? '点击开始学习'
                            : report?.unavailable || row.status !== 'ready'
                              ? '暂时无法读取统计'
                              : (report?.topics ?? 0) +
                                ' 个主题 · ' +
                                (report?.attention ?? 0) +
                                ' 项需要留意'}
                        </p>
                        <div className="flex flex-wrap gap-1 border-t pt-2">
                          <button
                            disabled={disabled}
                            className={small + ' text-primary'}
                            onClick={() => open()}
                          >
                            <MessageSquare size={14} />
                            {t('提问')}
                          </button>
                          <button
                            disabled={disabled}
                            className={small}
                            onClick={() => open('/knowledge-bases')}
                          >
                            {t('资料')}
                          </button>
                          <button
                            disabled={disabled}
                            className={small}
                            onClick={() => open(diagnosis)}
                          >
                            {t('学情')}
                          </button>
                          {['408', 'math'].includes(code) && (
                            <button
                              disabled={disabled}
                              className={small}
                              onClick={() => open(exams + (code === 'math' ? 'math1' : '408'))}
                            >
                              {t('试卷')}
                            </button>
                          )}
                        </div>
                      </article>
                    )
                  })}
                </div>
              </section>
            ))}
            {archived.length > 0 && (
              <details className="rounded-xl border p-4 text-sm">
                <summary className="cursor-pointer">
                  {t('已归档 · ')}
                  {archived.length}
                </summary>
                {archived.map(row => (
                  <div className="mt-2 flex justify-between" key={row.workspace_id}>
                    <span>
                      {groups.find(([code]) => row.study_group === code)?.[1]} · {row.display_name}
                    </span>
                    <button
                      disabled={busy}
                      className={small}
                      onClick={() => void save(row.study_group!, row.display_name, row, 'restore')}
                    >
                      {t('恢复')}
                    </button>
                  </div>
                ))}
              </details>
            )}
          </>
        )}
      </div>
    </main>
  )
}
