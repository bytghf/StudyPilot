/**
 * 挂载正式 ChatWorkspace、ChatComposer 与 ChatStateAdapterProvider。
 * 合成知识库与版本，截取 UnifiedTurnClient 边界的命令，不接触网络、账户或学习资料。
 */
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { readFailedSubmissions } from '@/lib/failed-submissions'
import { updateRecoveryPrincipal } from '@/lib/recovery-principal'
import { SUBMIT_CONNECT_RETRY_LIMIT, SUBMIT_CONNECT_RETRY_INTERVAL_MS } from '@/lib/send-retry'
import { ensureLanguage, initI18n } from '@/i18n/init'
import { ChatStateAdapterProvider } from '@/features/chat/ChatStateAdapter'
import ChatWorkspace from '@/features/chat/components/ChatWorkspace'
import PdfSelectionArea from '@/features/chat/components/PdfSelectionArea'
import type {
  ClientCommand,
  KbDocumentScope,
  StartTurnCommand,
} from '@/contracts/generated/turn-protocol'

const mock = vi.hoisted(() => ({
  connected: true,
  emit: vi.fn<(event: Record<string, unknown>) => void>(),
  commands: [] as ClientCommand[],
  versions: vi.fn<(kb: string, path: string) => Promise<KbDocumentScope | null>>(),
  catalog: vi.fn(async () => [{ name: '原创库', status: 'ready', is_default: true }]),
  files: vi.fn(async (kb: string) => [
    { name: kb, type: 'folder' },
    { name: '课件/甲.pdf', type: 'file' },
    { name: '课件/乙.pdf', type: 'file' },
    { name: '笔记.txt', type: 'file' },
  ]),
  models: [] as import('@/lib/llm-options').LLMOption[],
  notify: vi.fn(),
  setActiveSessionId: vi.fn(),
  capabilities: [
    {
      value: '',
      label: 'Chat',
      description: '',
      allowedTools: [],
      defaultTools: [],
      icon: () => null,
    },
  ],
  route: { sessionId: null as string | null, router: { push: vi.fn(), replace: vi.fn() } },
}))

vi.mock('@/features/chat/transport/UnifiedTurnClient', () => ({
  UnifiedTurnClient: class {
    constructor(emit: (event: Record<string, unknown>) => void) {
      mock.emit.mockImplementation(emit)
    }
    get connected() {
      return mock.connected
    }
    connect() {}
    disconnect() {}
    setResumeState() {}
    send(message: ClientCommand) {
      mock.commands.push(message)
    }
  },
}))
vi.mock('@/features/knowledge/api/catalog', () => ({
  listKnowledgeBases: mock.catalog,
}))
vi.mock('@/features/chat/controllers/useChatRouteSession', () => ({
  useChatRouteSession: () => mock.route,
}))
vi.mock('next/navigation', () => ({ useSearchParams: () => new URLSearchParams() }))
vi.mock('next/dynamic', () => ({ default: () => () => null }))
vi.mock('@/components/chat/home/LazySessionViewerPanel', () => ({
  default: ({ reader }: { reader?: { active: boolean; body: React.ReactNode } }) => reader?.active ? reader.body : null,
}))
vi.mock('@/components/chat/home/StarterSuggestions', () => ({ default: () => null }))
vi.mock('@/components/chat/preview/FilePreviewDrawer', () => ({ default: () => null }))
vi.mock('@/features/chat/messages', () => ({ ChatMessageList: () => null }))
vi.mock('@/components/watching/WatchingWorkspace', () => ({
  WatchingSessionBridge: () => null,
  WatchingSurface: () => null,
}))
vi.mock('@/components/watching/WatchingPane', () => ({
  WatchingPane: () => null,
  WATCHING_ASK_EVENT: 'dt:watching-ask',
}))
vi.mock('@/features/capabilities/useCapabilityCatalog', () => ({
  useCapabilityCatalog: () => ({
    capabilities: mock.capabilities,
    visibleCapabilities: mock.capabilities,
    isLoading: false,
  }),
}))
vi.mock('@/context/AppShellContext', () => ({
  useAppShell: () => ({ setActiveSessionId: mock.setActiveSessionId, language: 'zh' }),
}))
vi.mock('@/hooks/useChatWorkspaces', () => ({
  useChatWorkspaces: () => ({ workspaces: [], error: '' }),
}))
vi.mock('@/hooks/useWorkspaceBinding', () => ({
  useWorkspaceBinding: () => ({ selectWorkspace: vi.fn(), error: '', pending: false }),
}))
vi.mock('@/hooks/useComposerResources', () => ({
  useComposerResources: () => ({ skills: [], mcp: [] }),
}))
vi.mock('@/hooks/useContextBudget', () => ({ useContextBudget: () => null }))
vi.mock('@/hooks/useLLMOptions', () => ({
  useLLMOptions: () => ({
    options: mock.models,
    activeDefault: mock.models[0] ?? null,
    loading: false,
    error: '',
    refresh: vi.fn(),
  }),
}))
vi.mock('@/hooks/usePartnerRoster', () => ({
  usePartnerRoster: () => ({ partners: [], error: '' }),
}))
vi.mock('@/hooks/usePartnerGroups', () => ({ usePartnerGroups: () => ({ groups: [], error: '' }) }))
vi.mock('@/lib/workspace-drafts', async importOriginal => ({
  ...(await importOriginal<typeof import('@/lib/workspace-drafts')>()),
  readWorkspaceDraft: async () => undefined,
  saveWorkspaceDraft: async () => {},
}))
vi.mock('@/lib/subagents-api', () => ({ getSubagentSettings: async () => ({ consult_budget: 3 }) }))
vi.mock('@/lib/tools-settings', () => ({
  getEnabledOptionalTools: async () => [],
  invalidateEnabledOptionalToolsCache: vi.fn(),
}))
vi.mock('@/lib/notifications', () => ({ notify: mock.notify }))
vi.mock('@/lib/chat-export', () => ({ downloadChatMarkdown: vi.fn() }))

const starts = () =>
  mock.commands.filter((cmd): cmd is StartTurnCommand => cmd.type === 'start_turn')
const first = { kb_name: '原创库', source_path: '课件/甲.pdf', source_hash: 'a'.repeat(64) }
const second = { ...first, source_path: '课件/乙.pdf', source_hash: 'b'.repeat(64) }
const other = { ...first, kb_name: '第二库', source_hash: 'd'.repeat(64) }
const prompt = '请分析这道同名例题。'
const button = (name: string) => screen.getByRole('button', { name })
const input = () => screen.getByRole('textbox', { hidden: false })

function branch(id: number, scope: KbDocumentScope) {
  const empty = { events: [], attachments: [] }
  return [
    {
      ...empty,
      id,
      parent_message_id: null,
      role: 'user',
      content: '上一轮问 ' + scope.source_path,
      metadata: {
        request_snapshot: {
          knowledgeBases: [scope.kb_name],
          kbDocumentScope: scope,
          language: 'zh',
        },
      },
    },
    { ...empty, id: id + 1, parent_message_id: id, role: 'assistant', content: '上一轮答复。' },
  ]
}

beforeEach(async () => {
  initI18n('zh')
  await ensureLanguage('zh')
  vi.stubGlobal('fetch', async (url: string | URL | Request) => {
    const { pathname, searchParams } = new URL(
      url instanceof Request ? url.url : url,
      window.location.origin
    )
    if (process.env.STUDYPILOT_PDF_CASE && pathname.startsWith('/api/sessions/')) {
      const { session } = JSON.parse(process.env.STUDYPILOT_PDF_CASE)
      if (session && pathname === '/api/sessions/' + session.session_id) return Response.json(session)
    }
    if (pathname === '/api/sessions/scoped' || pathname === '/api/sessions/branches') {
      const hasSibling = pathname.endsWith('/branches')
      return Response.json({
        session_id: hasSibling ? 'branches' : 'scoped',
        status: 'idle',
        preferences: {
          knowledge_bases: ['原创库'],
          selected_branches: hasSibling ? { null: 1 } : {},
        },
        messages: hasSibling ? [...branch(1, first), ...branch(3, second)] : branch(1, first),
      })
    }
    const route = pathname.match(/^\/api\/knowledge-bases\/([^/]+)\/(files|document-scope)$/)
    if (!route) return Response.json({})
    const kb = decodeURIComponent(route[1])
    if (route[2] === 'files') return Response.json({ files: await mock.files(kb) })
    const path = searchParams.get('source_path') ?? ''
    const scope = await mock.versions(kb, path)
    return Response.json(scope, { status: scope ? 200 : 403 })
  })
  vi.stubGlobal(
    'WebSocket',
    class {
      constructor() {
        throw new Error('禁止联网')
      }
    }
  )
  mock.models = []
  mock.connected = true
  mock.route.sessionId = null
  mock.commands.length = 0
  mock.files.mockClear()
  mock.notify.mockClear()
  mock.versions.mockReset().mockImplementation(async (kb, path) => {
    return (
      [first, second, other].find(scope => scope.kb_name === kb && scope.source_path === path) ??
      null
    )
  })
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  act(() => {
    updateRecoveryPrincipal(null)
  })
})

async function open(library = '原创库') {
  render(
    <ChatStateAdapterProvider>
      <ChatWorkspace />
    </ChatStateAdapterProvider>
  )
  await screen.findByRole('button', { name: library || '发送' })
}

async function send(question = prompt) {
  fireEvent.change(input(), { target: { value: question } })
  await act(async () => {
    fireEvent.click(button('发送'))
  })
}

// test_kb_document_web.py feeds only its isolated ASGI responses. Return the
// exact wire command to the Python contract and retrieval pipeline.
if (process.env.STUDYPILOT_PDF_CASE) {
  it('接入原创 PDF 临时库并回传实际聊天命令', async () => {
    const { files, selected, verified, question, session } = JSON.parse(process.env.STUDYPILOT_PDF_CASE!)
    const name = selected.kb_name
    mock.catalog.mockResolvedValueOnce([{ name, status: 'ready', is_default: true }])
    if (session) {
      mock.route.sessionId = session.session_id
      mock.versions.mockResolvedValueOnce(verified)
      await open(name)
      expect(await screen.findByText(/仅使用.*pdf/i)).toBeVisible()
      await send(question)
      expect(mock.files).not.toHaveBeenCalled()
      expect(mock.versions).toHaveBeenCalledExactlyOnceWith(name, selected.source_path)
      expect(starts()[0]).toMatchObject({ session_id: session.session_id, content: question })
    } else {
      mock.files.mockResolvedValueOnce(files)
      mock.versions.mockResolvedValueOnce(selected).mockResolvedValueOnce(verified)
      await open(name)
      await selectPdf(selected)
      await send(question)
      expect(mock.files).toHaveBeenCalledExactlyOnceWith(name)
      expect(mock.versions.mock.calls).toEqual([[name, selected.source_path], [name, selected.source_path]])
    }
    expect(starts()).toHaveLength(1)
    expect(starts()[0].kb_document_scope).toEqual(selected)
    const { writeFileSync } = await import('node:fs')
    const { join } = await import('node:path')
    writeFileSync(join(process.env.DEEPTUTOR_HOME!, 'chat-command01.json'), JSON.stringify(starts()[0]), {
      encoding: 'utf8', flag: 'wx',
    })
  })
}

it('单文件请求被协议拒绝时提示核对冲突，保留失败问题和当前 PDF', async () => {
  await open()
  await selectPdf()
  await send()
  await act(async () => {
    mock.emit({
      type: 'error',
      content: '单文件请求未通过校验。请核对问题里指定的文件与所选 PDF 是否一致，再修改问题或重新选择文件。',
      metadata: { turn_terminal: true, reason: 'start_turn_rejected' },
    })
  })
  expect(starts()).toHaveLength(1)
  expect(mock.notify).toHaveBeenCalledWith(
    expect.stringContaining('与所选 PDF 是否一致'), expect.objectContaining({ tone: 'error' })
  )
  expect(screen.getByText(/与所选 PDF 是否一致/)).toBeVisible()
  expect(screen.getByText(/仅使用.*原创库.*甲\.pdf/)).toBeVisible()
  expect(button('切回整库')).toBeEnabled()
})

const unready = [
  { name: '处理中', status: 'indexing', is_default: false },
  { name: '不可用', status: 'ready', available: false, is_default: false },
  { name: '代理', status: 'ready', metadata: { type: 'subagent' }, is_default: false },
]
const multiple = [
  { name: '原创库', status: 'ready', is_default: true },
  { name: '第二库', status: 'ready', id: 'account:kb:第二库', is_default: false },
  ...unready,
]

it('多库新聊天保持空选项，仅列出可用的已就绪库，直接提问不带库', async () => {
  mock.catalog.mockResolvedValueOnce(multiple)
  await open('')
  const picker = await screen.findByRole('combobox', { name: '选择资料库' })
  expect(picker).toHaveValue('')
  expect(within(picker).getAllByRole('option').map(o => o.textContent)).toEqual(['选择资料库', '原创库', '第二库'])
  expect(screen.queryByRole('button', { name: '选择单份 PDF' })).toBeNull()
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].knowledge_bases ?? []).toEqual([])
  expect(mock.files).not.toHaveBeenCalled()
  expect(mock.versions).not.toHaveBeenCalled()
})

it('手动选资料库后才显示单份 PDF 入口，仅按需请求选中资料库的文件和版本', async () => {
  mock.catalog.mockResolvedValueOnce(multiple)
  const scoped = { ...other, kb_name: 'account:kb:第二库' }
  mock.versions.mockResolvedValue(scoped)
  await open('')
  const picker = await screen.findByRole('combobox', { name: '选择资料库' })
  fireEvent.change(picker, { target: { value: scoped.kb_name } })
  expect(await screen.findByRole('button', { name: '选择单份 PDF' })).toBeVisible()
  expect(screen.queryByRole('combobox', { name: '选择资料库' })).toBeNull()
  expect(mock.files).not.toHaveBeenCalled()
  expect(mock.versions).not.toHaveBeenCalled()
  await selectPdf(scoped)
  await send()
  expect(mock.files.mock.calls).toEqual([[scoped.kb_name]])
  expect(mock.versions.mock.calls).toEqual([[scoped.kb_name, scoped.source_path], [scoped.kb_name, scoped.source_path]])
  expect(starts()[0].knowledge_bases).toEqual([scoped.kb_name])
  expect(starts()[0].kb_document_scope).toEqual(scoped)
})

it('账户与工作区资料库同名时，按来源区分并保留工作区标识', async () => {
  const catalog = [
    { name: '原创库', id: 'account:kb:原创库', status: 'ready', is_default: false },
    { name: '原创库', id: 'workspace:w2:kb:原创库', status: 'ready', is_default: false },
  ]
  mock.catalog.mockResolvedValueOnce(catalog)
  await open('')
  const picker = await screen.findByRole('combobox', { name: '选择资料库' })
  expect(within(picker).getAllByRole('option').map(o => o.textContent))
    .toEqual(['选择资料库', '原创库 · 账户资料库', '原创库 · 工作区 w2'])
  const scoped = { ...first, kb_name: catalog[1].id }
  mock.versions.mockResolvedValue(scoped)
  fireEvent.change(picker, { target: { value: scoped.kb_name } })
  await selectPdf(scoped)
  expect(screen.getByText(/仅使用整份 PDF.*原创库 · 工作区 w2/)).toBeVisible()
  await send()
  expect(mock.files.mock.calls).toEqual([[scoped.kb_name]])
  expect(starts()[0].kb_document_scope).toEqual(scoped)
})

it('没有可用资料库时不提供快捷选择', async () => {
  mock.catalog.mockResolvedValueOnce(unready)
  await open('')
  expect(screen.queryByRole('combobox', { name: '选择资料库' })).toBeNull()
  expect(screen.queryByRole('button', { name: '选择单份 PDF' })).toBeNull()
  expect(mock.files).not.toHaveBeenCalled()
})

it('整库发送上报知识库，不主动逐个请求文件版本', async () => {
  await open()
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0]).toMatchObject({ content: prompt, knowledge_bases: ['原创库'] })
  expect(starts()[0]).not.toHaveProperty('kb_document_scope')
  expect(mock.files).not.toHaveBeenCalled()
  expect(mock.versions).not.toHaveBeenCalled()
})

async function selectPdf(scope = first, mode = '选择单份 PDF') {
  fireEvent.click(await screen.findByRole('button', { name: mode }))
  const dialog = await screen.findByRole('dialog', { name: '选择提问文件' })
  const item = await within(dialog).findByRole('button', { name: scope.source_path })
  expect(within(dialog).queryByRole('button', { name: '笔记.txt' })).not.toBeInTheDocument()
  await act(async () => {
    fireEvent.click(item)
  })
  await waitFor(() => expect(dialog).not.toBeInTheDocument())
  expect(screen.getByRole('button', { name: '切回整库' })).toBeEnabled()
}

function pdfImage(digest: string, total = '2') {
  return new Response(new Uint8Array([0x89, 0x50, 0x4e, 0x47]), {
    headers: {
      'content-type': 'image/png',
      'x-source-document-id': digest,
      'x-source-page-count': total,
    },
  })
}

function stubPdfReader(total = '2') {
  const fetchOther = globalThis.fetch
  const getPage = vi.fn(async (url: URL) => pdfImage(url.searchParams.get('source_hash') ?? '', total))
  vi.stubGlobal('fetch', (input: RequestInfo | URL, options?: RequestInit) => {
    const url = new URL(input instanceof Request ? input.url : input, location.origin)
    return url.pathname.endsWith('/source-page') ? getPage(url) : fetchOther(input, options)
  })
  const revoke = vi.fn()
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL = () => 'blob:reader-' + getPage.mock.calls.length
    static revokeObjectURL = revoke
  })
  return { getPage, revoke }
}

function stubPageText(
  lines: (string | {text: string; rect: number[]; review_rect?: unknown})[] = ['😀甲乙', '丙丁末'],
  version = first.source_hash,
) {
  const fetchOther = globalThis.fetch
  const text = vi.fn(async (url: URL) => Response.json({
    page: Number(url.searchParams.get('page')), page_count: 2, source_hash: version,
    lines: lines.map(value => typeof value === 'string' ? { text: value, rect: [0.05, 0.1, 0.8, 0.2] } : value),
  }, { headers: { 'x-source-page-count': '2', 'x-source-document-id': version } }))
  vi.stubGlobal('fetch', (request: RequestInfo | URL, options?: RequestInit) => {
    const url = new URL(request instanceof Request ? request.url : request, location.origin)
    return url.pathname.endsWith('/source-text') ? text(url) : fetchOther(request, options)
  })
  return text
}

it('选文件只展开右侧栏，不主动发题，直接在主聊天里要求总结', async () => {
  stubPdfReader('12')
  await open()
  const composer = input()
  await selectPdf()
  await screen.findByRole('button', { name: '下一页' })
  expect(screen.queryByText('初学讲解')).toBeNull()
  expect(starts()).toHaveLength(0)
  expect(input()).toBe(composer)
  await send('帮我总结这份课件')
  expect(starts()[0].content).toBe('帮我总结这份课件')
  expect(starts()[0].kb_document_scope).toEqual(first)
})

it('询问这页时带上正在阅读的页码', async () => {
  stubPdfReader()
  await open()
  await selectPdf()
  fireEvent.click(await screen.findByRole('button', { name: '下一页' }))
  await screen.findByRole('img', { name: /甲\.pdf PDF 第 2 页/ })
  await send('通俗讲一下这页')
  expect(starts()[0].content).toBe('通俗讲一下这页（当前阅读 PDF 第 2 页）')
})

it('在主对话提问选中的段落，不附带页码或额外按钮', async () => {
  stubPdfReader()
  stubPageText()
  await open()
  await selectPdf()
  await highlight()
  fireEvent.click(button('确认选区'))
  expect(screen.queryByText('通俗讲解这段')).toBeNull()
  await send('解释这一段')
  expect(starts()[0].content).toBe('解释这一段')
  expect(starts()[0].kb_document_scope).toEqual({
    ...first, selection: { kind: 'text', page: 1, start: 1, end: 6 },
  })
  expect(JSON.stringify(starts()[0])).not.toContain('甲乙')
})

async function highlight(from = 2, to = 7) {
  fireEvent.click(await screen.findByRole('button', { name: '划选文字' }))
  const area = await screen.findByRole('textbox', { name: '原页文字' }) as HTMLTextAreaElement
  area.focus()
  area.setSelectionRange(from, to)
  fireEvent.select(area)
}

it('划选文字按码点及单个换行定位，确认前阻止发送，命令和快照不携带选中文字', async () => {
  stubPdfReader()
  const text = stubPageText()
  await open()
  await selectPdf()
  fireEvent.click(await screen.findByRole('button', { name: '下一页' }))
  const composer = input()
  fireEvent.change(composer, { target: { value: prompt } })
  await highlight()
  expect(text).toHaveBeenCalledOnce()
  expect(text.mock.calls[0][0].searchParams.get('source_hash')).toBe(first.source_hash)
  expect(text.mock.calls[0][0].searchParams.get('page')).toBe('2')
  expect(await screen.findByText('待确认选区')).toBeVisible()
  await act(async () => { fireEvent.click(button('发送')) })
  expect(starts()).toHaveLength(0)
  expect(composer).toHaveValue(prompt)
  fireEvent.click(button('确认选区'))
  expect(screen.getByText('待提问选区')).toBeVisible()
  expect(screen.queryByText(/本页符号或上下标/)).toBeNull()
  expect(starts()).toHaveLength(0)
  await act(async () => { fireEvent.click(button('发送')) })
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toEqual({
    ...first, selection: { kind: 'text', page: 2, start: 1, end: 6 },
  })
  expect(starts()[0].content).toBe(prompt)
  expect(JSON.stringify(starts()[0])).not.toContain('甲乙')
  expect(screen.queryByText('待提问选区')).toBeNull()
  expect(screen.getByText(/仅使用整份 PDF/)).toBeVisible()
})

it.each(['\ufffd', '\uf0f2', '\u{f0001}'])('异常符号 %s 提示核对，不影响正常文字划选', async symbol => {
  stubPdfReader()
  stubPageText(['正常文字', symbol])
  await open()
  await selectPdf()
  await highlight(0, 5 + symbol.length)
  expect(screen.getByText(/本页部分符号可能显示错误/)).toBeVisible()
  expect(screen.getByText(/选区含无法核实的符号/)).toBeVisible()
  expect(screen.queryByRole('button', { name: '确认选区' })).toBeNull()
  const area = screen.getByRole('textbox', { name: '原页文字' }) as HTMLTextAreaElement
  area.setSelectionRange(0, 4)
  fireEvent.select(area)
  expect(await screen.findByRole('button', { name: '确认选区' })).toBeVisible()
  expect(starts()).toHaveLength(0)
})

it('符号异常页选取正常文字，确认和关闭阅读器后保留提醒，发题只携带原有定位', async () => {
  stubPdfReader()
  stubPageText(['😀函数 x', '2', '\uf0f2'])
  await open()
  await selectPdf()
  await highlight(2, 6)
  expect(screen.getByText(/上下标可能分行/)).toBeVisible()
  fireEvent.click(button('确认选区'))
  expect(screen.getByText(/若选区含公式/)).toBeVisible()
  fireEvent.click(button('下一页'))
  await screen.findByRole('img', { name: /甲\.pdf PDF 第 2 页/ })
  fireEvent.click(button('关闭阅读器'))
  expect(screen.getByText(/若选区含公式/)).toBeVisible()
  expect(starts()).toHaveLength(0)
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toStrictEqual({
    ...first, selection: { kind: 'text', page: 1, start: 1, end: 5 },
  })
  expect(JSON.stringify(starts()[0])).not.toMatch(/reviewSymbols|函数 x|若选区含公式/)
  expect(screen.queryByText(/若选区含公式/)).toBeNull()
})

it.each([['\ufffd', true], ['尾行', false]] as const)('引用回跳重新核对整页符号，不更改高亮 %s', async (tail, warned) => {
  stubPageText(['😀函数 x', '2', tail])
  render(<PdfSelectionArea
    file={'/api/knowledge-bases/fixture/files/source.pdf?source_hash=' + first.source_hash}
    page={1} total={2} image="blob:fixture" alt="选区原页" draft={null}
    marker={{ kind: 'text', page: 1, start: 1, end: 5 }}
    change={vi.fn()} invalidate={vi.fn()} onImageError={vi.fn()} onClose={vi.fn()}
  />)
  expect((await screen.findByText('函数 x', { selector: 'mark' })).textContent).toBe('函数 x')
  expect(Boolean(screen.queryByText(/本页符号或上下标/))).toBe(warned)
  expect(starts()).toHaveLength(0)
})

const formulaLine = { text: '函数 x', rect: [0.1, 0.2, 0.4, 0.23], review_rect: [0.09, 0.18, 0.43, 0.24] }

it('同页仅划中上下标行才提供原图框选，切换后先核对再发送矩形', async () => {
  const { getPage } = stubPdfReader()
  stubPageText(['😀甲', formulaLine, '2'])
  await open()
  await selectPdf()
  await highlight(2, 4)
  expect(screen.queryByText('改用原图框选')).toBeNull()
  const area = screen.getByRole('textbox', { name: '原页文字' }) as HTMLTextAreaElement
  area.setSelectionRange(4, 8)
  fireEvent.select(area)
  expect(screen.getByText('这段文字可能漏掉上下标。')).toBeVisible()
  fireEvent.click(button('改用原图框选'))
  expect(screen.getByText('待确认选区')).toBeVisible()
  expect(screen.getByText(/提问将包含框内/)).toBeVisible()
  expect(getPage).toHaveBeenCalledOnce()
  await send()
  expect(starts()).toHaveLength(0)
  expect(input()).toHaveValue(prompt)
  fireEvent.click(button('放大核对'))
  const modal = await screen.findByRole('dialog', { name: '核对框选区域' })
  await within(modal).findByAltText('框选原图')
  expect(getPage.mock.calls.at(-1)?.[0].searchParams.get('region')).toBe(formulaLine.review_rect.join(','))
  fireEvent.keyDown(modal, { key: 'Escape' })
  fireEvent.click(button('确认选区'))
  expect(starts()).toHaveLength(0)
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toStrictEqual({
    ...first, selection: { kind: 'region', page: 1, rect: formulaLine.review_rect },
  })
  expect(JSON.stringify(starts()[0])).not.toMatch(/函数 x|reviewRect|review_rect|fromText|reviewSymbols/)
  expect(starts()[0].attachments ?? []).toHaveLength(0)
})

it('上下标行仍可仅发原文位置，选区摘要保留提醒', async () => {
  stubPdfReader()
  stubPageText(['😀甲', formulaLine])
  await open()
  await selectPdf()
  await highlight(4, 8)
  fireEvent.click(button('确认选区'))
  expect(screen.getByText(/若选区含公式/)).toBeVisible()
  await send()
  expect(starts()[0].kb_document_scope).toStrictEqual({
    ...first, selection: { kind: 'text', page: 1, start: 3, end: 7 },
  })
  expect(JSON.stringify(starts()[0])).not.toMatch(/函数 x|reviewRect|review_rect|reviewSymbols/)
})

it('上下标跨行框覆盖全部选中行，取消后不保留旧框', async () => {
  const { getPage } = stubPdfReader()
  stubPageText([formulaLine, { text: '求导', rect: [0.1, 0.25, 0.51, 0.28] }])
  await open()
  await selectPdf()
  await highlight(0, 7)
  fireEvent.click(button('改用原图框选'))
  fireEvent.click(button('放大核对'))
  const modal = await screen.findByRole('dialog', { name: '核对框选区域' })
  await within(modal).findByAltText('框选原图')
  expect(getPage.mock.calls.at(-1)?.[0].searchParams.get('region')).toBe('0.09,0.18,0.51,0.28')
  fireEvent.keyDown(modal, { key: 'Escape' })
  fireEvent.click(button('取消选择'))
  expect(screen.queryByText('待确认选区')).toBeNull()
  expect(screen.queryByText('放大核对')).toBeNull()
  expect(starts()).toHaveLength(0)
})

it.each([
  { name: '越界', rect: [-0.01, 0.19, 0.5, 0.25] },
  { name: '不包含所选行', rect: [0.3, 0.2, 0.5, 0.24] },
  { name: '过大', rect: [0, 0, 0.95, 0.95] },
  { name: '跨栏', rect: formulaLine.review_rect, next: [0.75, 0.2, 0.95, 0.27] },
])('上下标候选范围$name时只建议手工框选', async ({ rect, next }) => {
  stubPdfReader()
  stubPageText([{ ...formulaLine, review_rect: rect }, ...(next ? [{ text: '求导', rect: next }] : [])])
  await open()
  await selectPdf()
  await highlight(0, next ? 7 : 4)
  expect(screen.getByText(/建议在原图上手动框选/)).toBeVisible()
  expect(screen.queryByText('改用原图框选')).toBeNull()
  expect(starts()).toHaveLength(0)
})

it('无法核实的字符不能按文字确认，改用上下标原图后可重新手工框选', async () => {
  stubPdfReader()
  stubPageText([{ ...formulaLine, text: '函数\ufffdx' }])
  await open()
  await selectPdf()
  await highlight(0, 4)
  expect(screen.queryByText('确认选区')).toBeNull()
  fireEvent.click(button('改用原图框选'))
  const target = document.querySelector('[data-pdf-region]') as HTMLDivElement
  target.getBoundingClientRect = () => new DOMRect(0, 0, 400, 800)
  fireEvent.pointerDown(target, { button: 0, pointerId: 1, clientX: 40, clientY: 160 })
  fireEvent.pointerUp(target, { pointerId: 1, clientX: 80, clientY: 320 })
  expect(starts()).toHaveLength(0)
  fireEvent.click(button('确认选区'))
  await send()
  expect(starts()[0].kb_document_scope).toStrictEqual({
    ...first, selection: { kind: 'region', page: 1, rect: [0.1, 0.2, 0.2, 0.4] },
  })
})

it('上下标原文回跳只提示核对，保持高亮而不生成框选', async () => {
  stubPageText(['😀甲', formulaLine])
  render(<PdfSelectionArea
    file={'/api/knowledge-bases/fixture/files/source.pdf?source_hash=' + first.source_hash}
    page={1} total={2} image="blob:fixture" alt="选区原页" draft={null}
    marker={{ kind: 'text', page: 1, start: 3, end: 7 }}
    change={vi.fn()} invalidate={vi.fn()} onImageError={vi.fn()} onClose={vi.fn()}
  />)
  expect(await screen.findByText('函数 x', { selector: 'mark' })).toBeVisible()
  expect(screen.getByText(/本页符号或上下标/)).toBeVisible()
  expect(screen.queryByText('改用原图框选')).toBeNull()
  expect(starts()).toHaveLength(0)
})

function modelChoices(vision: boolean | undefined) {
  mock.models = [
    { profile_id: 'p', model_id: 'a', profile_name: '甲', model_name: '同名', model: 'shared',
      provider: 'openai', is_active_default: true, supports_vision: true, chat_supports_vision: vision },
    { profile_id: 'q', model_id: 'b', profile_name: '乙', model_name: '同名', model: 'shared',
      provider: 'openai', is_active_default: false, supports_vision: false, chat_supports_vision: true },
  ]
}

async function drawRegion() {
  stubPdfReader()
  await open()
  await selectPdf()
  fireEvent.click(await screen.findByRole('button', { name: '框选区域' }))
  const target = document.querySelector('[data-pdf-region]') as HTMLDivElement
  target.getBoundingClientRect = () => new DOMRect(0, 0, 400, 800)
  fireEvent.pointerDown(target, { button: 0, pointerId: 3, clientX: 100, clientY: 80 })
  fireEvent.pointerUp(target, { pointerId: 3, clientX: 300, clientY: 400 })
  await screen.findByText('待确认选区')
}

it('纯文字模型保留原框和问题，手动切换仅本题的同名识图模型后才发出', async () => {
  modelChoices(false)
  await drawRegion()
  expect(screen.getByText(/只能在本机核对原图/)).toBeVisible()
  fireEvent.click(button('确认选区'))
  expect(screen.getByText(/当前模型无法接收图片/)).toBeVisible()
  expect(screen.queryByText(/完整处理授权/)).toBeNull()
  const count = mock.versions.mock.calls.length
  await send()
  expect(starts()).toHaveLength(0)
  expect(mock.versions.mock.calls).toHaveLength(count)
  expect(input()).toHaveValue(prompt)
  expect(screen.getByText('待提问选区')).toBeVisible()
  fireEvent.click(button('选择识图模型'))
  const select = screen.getByRole('combobox', { name: '仅本题' })
  expect(select).toHaveFocus()
  expect(select).toHaveValue('')
  fireEvent.change(select, { target: { value: 'q:b' } })
  expect(screen.queryByText(/当前模型无法接收图片/)).toBeNull()
  expect(input()).toHaveValue(prompt)
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toEqual({
    ...first, selection: { kind: 'region', page: 1, rect: [0.25, 0.1, 0.75, 0.5] },
  })
})

it('没有识图选项时保留本机核对，支持清除原框后按文字提问', async () => {
  modelChoices(false)
  mock.models.pop()
  await drawRegion()
  fireEvent.click(button('确认选区'))
  expect(screen.getByText(/尚未配置可识图的聊天模型/)).toBeVisible()
  expect(screen.queryByRole('button', { name: '选择识图模型' })).toBeNull()
  fireEvent.click(button('清除选区'))
  expect(screen.queryByText(/当前模型无法接收图片/)).toBeNull()
  await send()
  expect(starts()[0].kb_document_scope).toEqual(first)
})

it('旧版未声明聊天识图能力时由后端核验', async () => {
  modelChoices(undefined)
  mock.models[0].supports_vision = false
  await drawRegion()
  fireEvent.click(button('确认选区'))
  await send()
  expect(starts()[0].kb_document_scope?.selection?.kind).toBe('region')
})

it('框选取显示原图坐标，反向拖动规范化，仅发送矩形位置', async () => {
  const { getPage, revoke } = stubPdfReader()
  const text = stubPageText()
  await open()
  await selectPdf()
  fireEvent.click(await screen.findByRole('button', { name: '框选区域' }))
  const notice = '框选需支持识图的模型，使用云端模型时还需完整处理授权。'
  expect(screen.getByText(notice)).toBeVisible()
  const target = document.querySelector('[data-pdf-region]') as HTMLDivElement
  target.getBoundingClientRect = () => new DOMRect(10, 30, 400, 800)
  fireEvent.pointerDown(target, { button: 0, pointerId: 3, clientX: 310, clientY: 430 })
  fireEvent.pointerMove(target, { pointerId: 3, clientX: 110, clientY: 110 })
  fireEvent.pointerUp(target, { pointerId: 3, clientX: 110, clientY: 110 })
  expect(await screen.findByText('待确认选区')).toBeVisible()
  fireEvent.click(button('放大核对'))
  const modal = await screen.findByRole('dialog', { name: '核对框选区域' })
  const preview = await within(modal).findByAltText('框选原图')
  const url = getPage.mock.calls.at(-1)?.[0]
  expect(url?.searchParams.get('region')).toBe('0.25,0.1,0.75,0.5')
  expect(url?.searchParams.get('source_hash')).toBe(first.source_hash)
  expect(url?.searchParams.get('page')).toBe('1')
  fireEvent.click(button('2×'))
  expect(preview).toHaveStyle({ width: '200%' })
  fireEvent.keyDown(modal, { key: 'Escape' })
  expect(revoke).toHaveBeenCalledWith(preview.getAttribute('src'))
  expect(starts()).toHaveLength(0)
  getPage.mockResolvedValueOnce(pdfImage(second.source_hash))
  fireEvent.click(button('放大核对'))
  const mismatch = await screen.findByRole('dialog', { name: '核对框选区域' })
  expect(await within(mismatch).findByRole('alert')).toHaveTextContent('无法核实引用的资料版本')
  expect(within(mismatch).queryByAltText('框选原图')).toBeNull()
  fireEvent.keyDown(mismatch, { key: 'Escape' })
  fireEvent.click(button('确认选区'))
  fireEvent.click(button('关闭阅读器'))
  expect(screen.getByText('待提问选区')).toBeVisible()
  expect(screen.getByText(notice)).toBeVisible()
  await send()
  expect(starts()[0].kb_document_scope).toEqual({
    ...first, selection: { kind: 'region', page: 1, rect: [0.25, 0.1, 0.75, 0.5] },
  })
  expect(starts()[0].content).toBe(prompt)
  expect(starts()[0].attachments ?? []).toHaveLength(0)
  expect(text).not.toHaveBeenCalled()
})

it('确认后主动清除及换卷均不复用选区', async () => {
  stubPdfReader()
  stubPageText()
  await open()
  await selectPdf()
  await highlight()
  fireEvent.click(button('确认选区'))
  fireEvent.click(button('清除选区'))
  expect(screen.queryByText('待提问选区')).toBeNull()
  await highlight()
  fireEvent.click(button('确认选区'))
  await selectPdf(second, '再开课件')
  expect(screen.queryByText('待提问选区')).toBeNull()
  await send()
  expect(starts()[0].kb_document_scope).toEqual(second)
})

it('选区发送前版本改变，失效时阻止再次误发整份 PDF', async () => {
  stubPdfReader()
  stubPageText()
  await open()
  await selectPdf()
  await highlight()
  fireEvent.click(button('确认选区'))
  mock.versions.mockResolvedValueOnce({ ...first, source_hash: second.source_hash })
  await send()
  expect(await screen.findByText(/无法核实原页或选区/)).toBeVisible()
  expect(input()).toHaveValue(prompt)
  expect(screen.queryByText('待提问选区')).toBeNull()
  await act(async () => { fireEvent.click(button('发送')) })
  expect(starts()).toHaveLength(0)
})

it.each([
  [[], /本页没有可划选的文字/],
  [['甲'.repeat(3001)], /请选择 1 至 3000/],
] as const)('无可用文字或选区过长时不自动降为全文', async (lines, message) => {
  stubPdfReader()
  stubPageText([...lines])
  await open()
  await selectPdf()
  fireEvent.change(input(), { target: { value: prompt } })
  if (lines.length) await highlight(0, 3001)
  else fireEvent.click(await screen.findByRole('button', { name: '划选文字' }))
  expect(await screen.findByText(message)).toBeVisible()
  expect(screen.queryByRole('button', { name: '确认选区' })).toBeNull()
  await act(async () => { fireEvent.click(button('发送')) })
  expect(starts()).toHaveLength(0)
})

it('读取到其他版本的文字时拒绝展示原文和提交', async () => {
  stubPdfReader()
  stubPageText(['不应展示'], second.source_hash)
  await open()
  await selectPdf()
  fireEvent.click(await screen.findByRole('button', { name: '划选文字' }))
  expect(await screen.findByText(/无法核实原页或选区/)).toBeVisible()
  expect(screen.queryByDisplayValue('不应展示')).toBeNull()
  await send()
  expect(starts()).toHaveLength(0)
})

const previousText: KbDocumentScope = { ...first, selection: { kind: 'text', page: 2, start: 1, end: 6 } }

async function openSelectedSession(scope: KbDocumentScope = previousText) {
  const fetchOther = globalThis.fetch
  vi.stubGlobal('fetch', async (request: RequestInfo | URL, options?: RequestInit) => {
    const url = new URL(request instanceof Request ? request.url : request, location.origin)
    if (url.pathname === '/api/sessions/scoped') return Response.json({
      session_id: 'scoped', status: 'idle', preferences: { knowledge_bases: ['原创库'] },
      messages: branch(1, scope),
    })
    return fetchOther(request, options)
  })
  mock.route.sessionId = 'scoped'
  await open()
  expect(await screen.findByText(/仅使用整份 PDF/)).toBeVisible()
}

it('旧会话仅恢复文件版本，下一问不会自动携带历史选区', async () => {
  await openSelectedSession()
  await send()
  expect(starts()[0].kb_document_scope).toEqual(first)
})

it('刷新后主动沿用上次文字，原版本重新读页并待确认，再次提问仅发坐标', async () => {
  stubPdfReader()
  const text = stubPageText()
  await openSelectedSession()
  expect(text).not.toHaveBeenCalled()
  fireEvent.click(button('沿用上次选区'))
  expect(await screen.findByText('待确认选区')).toBeVisible()
  expect(text).toHaveBeenCalledOnce()
  expect(text.mock.calls[0][0].searchParams.get('source_hash')).toBe(first.source_hash)
  expect(text.mock.calls[0][0].searchParams.get('page')).toBe('2')
  expect(screen.getByText('甲乙 丙丁', { selector: 'mark' }).textContent).toBe('甲乙\n丙丁')
  expect(screen.getByText(/选区仅用于本次/)).toBeVisible()
  expect(screen.getByText(/不包含上次回答/)).toBeVisible()
  await send('请解释第一个条件。')
  expect(starts()).toHaveLength(0)
  fireEvent.click(button('确认选区'))
  await act(async () => { fireEvent.click(button('发送')) })
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toStrictEqual(previousText)
  expect(JSON.stringify(starts()[0])).not.toMatch(/上一轮问|甲乙|丙丁|reused|excerpt/)
})

it('上次框选不显示文字复用入口，也不读取原页', async () => {
  const { getPage } = stubPdfReader()
  const text = stubPageText()
  await openSelectedSession({ ...first, selection: { kind: 'region', page: 2, rect: [0, 0, 1, 1] } })
  expect(screen.queryByRole('button', { name: '沿用上次选区' })).toBeNull()
  expect(text).not.toHaveBeenCalled()
  expect(getPage).not.toHaveBeenCalled()
})

it('取消沿用后手工重选只提交新位置', async () => {
  stubPdfReader()
  stubPageText()
  await openSelectedSession()
  fireEvent.click(button('沿用上次选区'))
  await screen.findByText('待确认选区')
  fireEvent.click(button('取消选择'))
  expect(screen.queryByText(/不包含上次回答/)).toBeNull()
  await highlight(2, 3)
  fireEvent.click(button('确认选区'))
  await send()
  expect(starts()[0].kb_document_scope).toEqual({
    ...first, selection: { kind: 'text', page: 2, start: 1, end: 2 },
  })
})

it('沿用文字待确认时切换文件，清除草稿和沿用入口', async () => {
  stubPdfReader()
  stubPageText()
  await openSelectedSession()
  fireEvent.click(button('沿用上次选区'))
  await screen.findByText('待确认选区')
  await selectPdf(second, '再开课件')
  expect(screen.queryByRole('button', { name: '沿用上次选区' })).toBeNull()
  expect(screen.queryByText('待确认选区')).toBeNull()
  await send()
  expect(starts()[0].kb_document_scope).toEqual(second)
})

it.each([['换版', second.source_hash, '完整但不同版本'], ['区间越界', first.source_hash, '太短']])(
  '沿用时发现%s，拒绝确认且不降为整份文件', async (_, hash, value) => {
    stubPdfReader()
    stubPageText([value], hash)
    await openSelectedSession()
    fireEvent.click(button('沿用上次选区'))
    await screen.findByText(/无法核实原页或选区/)
    expect(screen.queryByRole('button', { name: '确认选区' })).toBeNull()
    await send()
    expect(starts()).toHaveLength(0)
  },
)

it('选择单份后直接核验整页与总页数，关闭重开及首问不丢阅读位置', async () => {
  const { getPage, revoke } = stubPdfReader()
  await open()
  await selectPdf()
  expect(starts()).toHaveLength(0)
  const page = await screen.findByRole('img', { name: /甲\.pdf PDF 第 1 页/ })
  expect(page).toHaveAttribute('src', 'blob:reader-1')
  expect(screen.getByRole('complementary', { name: '阅读原文' })).toBeVisible()
  expect(screen.getByText(/共 2 页/)).toBeVisible()
  expect(screen.getByText(/提问范围.*整份 PDF/)).toBeVisible()
  expect(button('上一页')).toBeDisabled()
  fireEvent.click(button('下一页'))
  expect(await screen.findByRole('img', { name: /甲\.pdf PDF 第 2 页/ })).toBeVisible()
  expect(button('下一页')).toBeDisabled()
  expect(revoke).toHaveBeenCalledWith('blob:reader-1')
  fireEvent.click(button('关闭阅读器'))
  expect(screen.queryByRole('heading', { name: '边读边问' })).toBeNull()
  expect(screen.queryByRole('img', { name: /甲\.pdf/ })).toBeNull()
  expect(revoke).toHaveBeenCalledWith('blob:reader-2')
  fireEvent.click(button('阅读原文'))
  const reopened = await screen.findByRole('img', { name: /甲\.pdf PDF 第 2 页/ })
  expect(reopened).toHaveAttribute('src', 'blob:reader-3')
  await send()
  expect(starts()[0].kb_document_scope).toEqual(first)
  expect(screen.getByRole('img', { name: /甲\.pdf PDF 第 2 页/ })).toBeVisible()
  expect(getPage.mock.calls.map(([url]) => url.searchParams.get('page'))).toEqual(['1', '2', '2'])
})

it('首读只请求一页，立即关闭重开时拒绝同版总页数漂移', async () => {
  const { getPage } = stubPdfReader()
  await open()
  await selectPdf()
  expect(await screen.findByText(/共 2 页/)).toBeVisible()
  expect(getPage).toHaveBeenCalledOnce()
  fireEvent.click(button('关闭阅读器'))
  getPage.mockResolvedValueOnce(pdfImage(first.source_hash, '5'))
  fireEvent.click(button('阅读原文'))
  expect(await screen.findByText(/页码与资料不符/)).toBeVisible()
  expect(screen.queryByRole('img', { name: /甲\.pdf/ })).toBeNull()
  expect(getPage).toHaveBeenCalledTimes(2)
})

it('切卷不采纳迟到的旧页，切回整库后释放原文且保留草稿', async () => {
  const { getPage, revoke } = stubPdfReader()
  let resolve!: (response: Response) => void
  getPage.mockImplementationOnce(() => new Promise<Response>(finish => { resolve = finish }))
  await open()
  fireEvent.change(input(), { target: { value: prompt } })
  await selectPdf()
  await selectPdf(second, '再开课件')
  expect(await screen.findByRole('img', { name: /乙\.pdf PDF 第 1 页/ })).toBeVisible()
  await act(async () => { resolve(pdfImage(first.source_hash)) })
  expect(screen.queryByRole('img', { name: /甲\.pdf/ })).toBeNull()
  expect(getPage.mock.calls.map(([url]) => url.searchParams.get('source_hash'))).toEqual([first.source_hash, second.source_hash])
  fireEvent.click(button('切回整库'))
  expect(screen.queryByRole('complementary', { name: '阅读原文' })).toBeNull()
  expect(revoke).toHaveBeenCalledWith('blob:reader-2')
  expect(input()).toHaveValue(prompt)
  expect(starts()).toHaveLength(0)
})

it('恢复历史会话后可重开所选原件，追问保持当前页和文件版本', async () => {
  const { getPage } = stubPdfReader()
  mock.route.sessionId = 'scoped'
  await open()
  fireEvent.click(await screen.findByRole('button', { name: '阅读原文' }))
  await screen.findByRole('img', { name: /甲\.pdf PDF 第 1 页/ })
  fireEvent.change(screen.getByRole('spinbutton', { name: 'PDF 页码' }), { target: { value: '2' } })
  fireEvent.click(button('跳转'))
  expect(await screen.findByRole('img', { name: /甲\.pdf PDF 第 2 页/ })).toBeVisible()
  await send()
  expect(starts()[0]).toMatchObject({ session_id: 'scoped', kb_document_scope: first })
  expect(screen.getByRole('img', { name: /甲\.pdf PDF 第 2 页/ })).toBeVisible()
  expect(getPage.mock.calls.map(([url]) => url.searchParams.get('page'))).toEqual(['1', '2'])
})

it.each([
  [() => pdfImage(second.source_hash), /无法核实/],
  [() => pdfImage(first.source_hash, '1'), /页码与资料不符/],
  [() => pdfImage(first.source_hash, '3'), /页码与资料不符/],
  [() => Response.json({ detail: 'Page must be between 1 and 1.' }, { status: 422 }), /页码超出 PDF 范围/],
  [() => new Response(null, { status: 403 }), /当前账号无法查看/],
  [() => Response.json({ detail: 'Source changed' }, { status: 422 }), /原件已更换/],
] as const)('翻页核验失败不保留旧图，不清空草稿', async (response, message) => {
  const { getPage, revoke } = stubPdfReader()
  await open()
  await selectPdf()
  await screen.findByRole('img', { name: /甲\.pdf PDF 第 1 页/ })
  fireEvent.change(input(), { target: { value: prompt } })
  getPage.mockResolvedValueOnce(response())
  fireEvent.click(button('下一页'))
  expect(await screen.findByText(message)).toBeVisible()
  expect(screen.queryByRole('img', { name: /甲\.pdf/ })).toBeNull()
  expect(revoke).toHaveBeenCalledWith('blob:reader-1')
  expect(input()).toHaveValue(prompt)
  expect(starts()).toHaveLength(0)
})

it('正式输入框发出限定文件命令，版本只查所选文件，作用域不放进 config', async () => {
  await open()
  await selectPdf()
  expect(mock.versions).toHaveBeenCalledTimes(1)
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0]).toMatchObject({
    knowledge_bases: ['原创库'],
    kb_document_scope: first,
    content: prompt,
  })
  expect(starts()[0].config ?? {}).not.toHaveProperty('kb_document_scope')
  expect(mock.versions.mock.calls).toEqual([
    ['原创库', first.source_path],
    ['原创库', first.source_path],
  ])
})

it('切换单份 PDF 后不发送第一份资料的路径或摘要', async () => {
  await open()
  await selectPdf()
  await selectPdf(second, '再开课件')
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toEqual(second)
  expect(JSON.stringify(starts()[0])).not.toContain(first.source_hash)
})

it('明确切回整库后可正常发送，不残留上一份文件的限定', async () => {
  await open()
  await selectPdf()
  const workspace = input().closest('[data-ordinary-chat]')
  expect(workspace).toHaveAttribute('data-ordinary-chat', 'true')
  fireEvent.click(button('切回整库'))
  expect(workspace).toHaveAttribute('data-ordinary-chat', 'true')
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].knowledge_bases).toEqual(['原创库'])
  expect(starts()[0]).not.toHaveProperty('kb_document_scope')
  expect(mock.versions).toHaveBeenCalledTimes(1)
})

it.each(['被替换', '接口拒绝'])('原件%s时既不发出旧版本，也不扩大搜索范围', async reason => {
  await open()
  await selectPdf()
  if (reason === '被替换') {
    mock.versions.mockResolvedValueOnce({ ...first, source_hash: 'c'.repeat(64) })
  } else {
    mock.versions.mockResolvedValueOnce(null)
  }
  await send()
  expect(mock.versions).toHaveBeenCalledTimes(2)
  expect(starts()).toHaveLength(0)
  expect(input()).toHaveValue(prompt)
  expect(button('切回整库')).toBeEnabled()
})

it('搜索只过滤可见文件，取消更换不应改变既有的提问范围', async () => {
  await open()
  await selectPdf()
  fireEvent.click(button('再开课件'))
  const dialog = await screen.findByRole('dialog', { name: '选择提问文件' })
  const chooser = within(dialog)
  await chooser.findByRole('button', { name: first.source_path })
  fireEvent.change(chooser.getByRole('searchbox', { name: '搜索 PDF' }), {
    target: { value: '乙' },
  })
  expect(chooser.queryByRole('button', { name: first.source_path })).not.toBeInTheDocument()
  expect(chooser.getByRole('button', { name: second.source_path })).toBeEnabled()
  fireEvent.click(chooser.getByRole('button', { name: '关闭文件选择' }))
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toEqual(first)
})

it('从聊天栏移除知识库后，不再发送已移除库的文件或静默扩大为无范围提问', async () => {
  await open()
  await selectPdf()
  fireEvent.mouseOver(button('原创库'))
  fireEvent.click(button('移除 原创库'))
  await send()
  expect(starts()).toHaveLength(0)
  expect(input()).toHaveValue(prompt)
  expect(button('取消文件限定')).toBeEnabled()
  expect(mock.versions).toHaveBeenCalledTimes(1)
  expect(screen.queryByRole('combobox', { name: '选择资料库' })).toBeNull()
})

it('核验等待中移除原库，迟到的正确版本也不能发出请求', async () => {
  await open()
  await selectPdf()
  let finish!: (value: KbDocumentScope) => void
  mock.versions.mockImplementationOnce(
    () =>
      new Promise(resolve => {
        finish = resolve
      })
  )
  await send()
  expect(mock.versions).toHaveBeenCalledTimes(2)
  expect(starts()).toHaveLength(0)
  fireEvent.mouseOver(button('原创库'))
  fireEvent.click(button('移除 原创库'))
  await act(async () => {
    finish(first)
  })
  expect(starts()).toHaveLength(0)
  expect(input()).toHaveValue(prompt)
  expect(button('取消文件限定')).toBeEnabled()
})

it('从两库同一路径中选择第二库，核验与发送均绑定第二库', async () => {
  await open()
  mock.catalog.mockResolvedValueOnce([
    { name: '原创库', status: 'ready', is_default: true },
    { name: '第二库', status: 'ready', is_default: false },
  ])
  await act(async () => {
    fireEvent(window, new Event('pageshow'))
  })
  fireEvent.click(button('原创库'))
  fireEvent.click(await screen.findByRole('button', { name: '第二库' }))
  fireEvent.click(
    within(screen.getByRole('dialog', { name: '资源' })).getByRole('button', { name: '关闭' })
  )
  fireEvent.click(button('选择单份 PDF'))
  const dialog = within(screen.getByRole('dialog', { name: '选择提问文件' }))
  await dialog.findByRole('button', { name: first.source_path })
  fireEvent.change(dialog.getByRole('combobox', { name: '已选知识库' }), {
    target: { value: '第二库' },
  })
  const item = await dialog.findByRole('button', { name: other.source_path })
  await act(async () => {
    fireEvent.click(item)
  })
  expect(mock.files.mock.calls).toEqual([['原创库'], ['第二库']])
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0].kb_document_scope).toEqual(other)
  expect(mock.versions.mock.calls).toEqual([
    ['第二库', first.source_path],
    ['第二库', first.source_path],
  ])
})

it.each(['有效', '已替换'])('刷新页面后沿用末次文件，追问仍先核验原件是否%s', async state => {
  mock.route.sessionId = 'scoped'
  await open()
  expect(await screen.findByText(/仅使用.*原创库.*甲\.pdf/)).toBeVisible()
  expect(mock.versions).not.toHaveBeenCalled()
  if (state === '已替换')
    mock.versions.mockResolvedValueOnce({ ...first, source_hash: 'f'.repeat(64) })
  await send()
  expect(mock.versions).toHaveBeenCalledExactlyOnceWith('原创库', first.source_path)
  if (state === '有效') {
    expect(starts()).toHaveLength(1)
    expect(starts()[0]).toMatchObject({
      session_id: 'scoped',
      kb_document_scope: first,
      content: prompt,
    })
  } else {
    expect(starts()).toHaveLength(0)
    expect(input()).toHaveValue(prompt)
  }
})

it('发送前版本请求失败时保留草稿，重新选定其他文件后只发一次', async () => {
  await open()
  await selectPdf()
  mock.versions.mockRejectedValueOnce(new TypeError('模拟网络断开'))
  await send()
  expect(starts()).toHaveLength(0)
  expect(input()).toHaveValue(prompt)
  expect(mock.notify).toHaveBeenCalledWith(expect.stringContaining('重新选择'), { tone: 'error' })
  await selectPdf(second, '再开课件')
  expect(input()).toHaveValue(prompt)
  await act(async () => {
    fireEvent.click(button('发送'))
  })
  expect(starts()).toHaveLength(1)
  expect(starts()[0]).toMatchObject({ kb_document_scope: second, content: prompt })
})

it('连接失败时保留原件限定及待恢复命令，不产生已发送记录', async () => {
  updateRecoveryPrincipal({ enabled: true, authenticated: true, user_id: 'workspace-test' })
  mock.route.sessionId = 'scoped'
  mock.connected = false
  await open()
  expect(button('切回整库')).toBeEnabled()
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  await send()
  vi.mocked(console.error).mockImplementationOnce(message => {
    expect(message).toBe('WebSocket failed to connect after retries')
  })
  await act(async () => {
    await vi.advanceTimersByTimeAsync(SUBMIT_CONNECT_RETRY_LIMIT * SUBMIT_CONNECT_RETRY_INTERVAL_MS)
  })
  expect(starts()).toHaveLength(0)
  expect(mock.notify).toHaveBeenCalledWith(
    expect.any(String),
    expect.objectContaining({ tone: 'error' })
  )
  expect(button('切回整库')).toBeEnabled()
  expect(readFailedSubmissions('scoped')).toMatchObject([
    {
      content: prompt,
      requestSnapshot: {
        kbDocumentScope: first,
        submissionRequest: { content: prompt, kb_document_scope: first },
      },
    },
  ])
})

it('刷新存在多个分支的会话后，追问限定当前可见分支的文件，不沿用隐藏末条消息', async () => {
  mock.route.sessionId = 'branches'
  await open()
  expect(await screen.findByText(/仅使用.*原创库.*甲\.pdf/)).toBeVisible()
  await send()
  expect(starts()).toHaveLength(1)
  expect(starts()[0]).toMatchObject({ session_id: 'branches', kb_document_scope: first })
  expect(mock.versions).toHaveBeenCalledExactlyOnceWith('原创库', first.source_path)
})

it('选择时无权核验版本，关闭对话框后仍不允许悄悄改为整库发送', async () => {
  await open()
  mock.versions.mockResolvedValueOnce(null)
  fireEvent.click(button('选择单份 PDF'))
  const chooser = within(screen.getByRole('dialog', { name: '选择提问文件' }))
  fireEvent.click(await chooser.findByRole('button', { name: first.source_path }))
  expect(await chooser.findByRole('alert')).toHaveTextContent('重新选择')
  fireEvent.click(chooser.getByRole('button', { name: '关闭文件选择' }))
  await send()
  expect(starts()).toHaveLength(0)
  expect(input()).toHaveValue(prompt)
  expect(button('切回整库')).toBeEnabled()
})

it('核对积分不改动未确认的选区，也不会自动发题', async () => {
  stubPdfReader()
  stubPageText()
  await open()
  await selectPdf()
  await highlight()
  await screen.findByText('待确认选区')
  fireEvent.click(button('积分区域'))
  const modal = await screen.findByRole('dialog', { name: '积分区域' })
  expect(within(modal).getByAltText('本页原图')).toBeVisible()
  fireEvent.keyDown(modal, { key: 'Escape' })
  expect(screen.queryByRole('dialog', { name: '积分区域' })).toBeNull()
  expect(screen.getByText('待确认选区')).toBeVisible()
  expect(starts()).toHaveLength(0)
  fireEvent.click(button('确认选区'))
  expect(screen.getByText('待提问选区')).toBeVisible()
})
