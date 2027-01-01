'use client'

import { useRef, useState } from 'react'
import { ChevronDown, FileCheck2 } from 'lucide-react'
import { SettingSection, inputClass, selectClass } from '@/components/settings/shared'
import { requestJson } from '@/shared/api/client'
import { isApiError } from '@/shared/api/errors'

type Level = 'excerpts' | 'cloud'
type Version = { filename: string; sha256: string; kb: string }
type Grant = { target_id: string; label: string; mode: Level }
type AccessList = {
  files: (Version & { grants: Grant[] })[]
  targets: { id: string; label: string; service: string }[]
}
type Change = Version & { target_id: string; mode: Level | 'local' }
const levels = { excerpts: '仅允许相关片段', cloud: '允许云端解析与向量化' }
const button =
  'rounded-lg border border-[var(--border)] px-3 py-2 text-[13px] font-medium hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-50'
const note = 'text-xs leading-relaxed text-[var(--muted-foreground)]'

function levelName(mode: Level, service?: string) {
  return mode === 'excerpts' && service === 'embedding' ? '仅允许检索问题' : levels[mode]
}

function validName(name: string, nested = false) {
  return (
    typeof name === 'string' &&
    !!name.trim() &&
    name.length <= 1024 &&
    !/[\\:]/.test(name) &&
    !Array.from(name).some(c => c.charCodeAt(0) < 32) &&
    (nested || !name.includes('/')) &&
    name.split('/').every(part => part && part !== '.' && part !== '..')
  )
}

async function load(change?: Change): Promise<AccessList> {
  const result = await requestJson<AccessList>('/api/settings/material-access', {
    scope: 'settings',
    cache: 'no-store',
    redirect: 'error',
    signal: AbortSignal.timeout(15000),
    ...(change && {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(change),
    }),
  })
  if (
    !Array.isArray(result.files) ||
    !Array.isArray(result.targets) ||
    !result.files.every(
      f =>
        (f.kb === '' || validName(f.kb)) &&
        validName(f.filename, !!f.kb) &&
        typeof f.sha256 === 'string' &&
        /^[a-f0-9]{64}$/.test(f.sha256) &&
        Array.isArray(f.grants) &&
        f.grants.every(
          (g: Grant) =>
            typeof g.label === 'string' &&
            typeof g.target_id === 'string' &&
            g.target_id &&
            (g.mode === 'excerpts' || g.mode === 'cloud')
        )
    ) ||
    !result.targets.every(
      t =>
        typeof t.id === 'string' &&
        t.id &&
        typeof t.label === 'string' &&
        t.label &&
        ['llm', 'embedding', 'parse'].includes(t.service)
    ) ||
    new Set(result.targets.map(t => t.id)).size !== result.targets.length
  )
    throw new Error('授权记录格式异常')
  return result
}

function same(a: Version, b: Version) {
  return a.filename === b.filename && a.kb === b.kb && a.sha256 === b.sha256
}

function selectedFile({ filename, sha256, kb }: Version): Version {
  // 只拷贝文件标识，授权历史和文件内容均不进入写请求。
  return { filename, sha256, kb }
}

export default function MaterialAccessPanel() {
  const picker = useRef<HTMLInputElement>(null)
  const [open, setOpen] = useState(false)
  const [list, setList] = useState<AccessList | null>(null)
  const [file, setFile] = useState<Version | null>(null)
  const [manual, setManual] = useState(false)
  const [target, setTarget] = useState('')
  const [level, setLevel] = useState<Level | ''>('')
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const selected = manual && file ? { ...file, kb: file.kb.trim() } : file
  const invalidKb = !!selected?.kb && (!validName(selected.kb) || selected.kb.length > 255)
  const index = selected ? (list?.files.findIndex(f => same(f, selected)) ?? -1) : -1
  const grants = list?.files[index]?.grants ?? []
  const model = list?.targets.find(t => t.id === target)
  const current = grants.find(g => g.target_id === target)?.mode

  function choose(next: Version | null, local = false) {
    setFile(next && selectedFile(next))
    setManual(local)
    setTarget('')
    setLevel('')
    setNotice('')
    setError('')
  }

  async function pick(file?: File) {
    if (!file) return
    choose(null)
    setBusy('正在本机核对文件版本…')
    try {
      if (!validName(file.name)) {
        setError('文件名无效，请选择单个文件。')
        return
      }
      const bytes = await file.arrayBuffer()
      const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))
      choose(
        {
          filename: file.name,
          sha256: Array.from(hash, n => n.toString(16).padStart(2, '0')).join(''),
          kb: '',
        },
        true
      )
    } catch {
      setError('无法在本机核对版本。请检查文件是否可读，或从已有记录中选择。')
    } finally {
      setBusy('')
    }
  }

  async function sync(change?: Change) {
    setError('')
    setNotice('')
    setBusy(change ? '正在保存授权…' : '正在读取授权记录…')
    try {
      const updated = await load(change)
      if (change) {
        const active = updated.files.find(f => same(f, change))?.grants ?? []
        const grant = active.find(g => g.target_id === change.target_id)
        const matches =
          change.mode === 'local'
            ? change.target_id
              ? !grant
              : !active.length
            : grant?.mode === change.mode
        if (!matches) throw new Error('授权记录已变化')
        setNotice(
          change.mode !== 'local'
            ? '已保存所选模型的权限。'
            : change.target_id
              ? '已撤销该模型的权限。'
              : '此版本已设为仅本地。'
        )
        setTarget('')
        setLevel('')
      } else {
        choose(null)
      }
      setList(updated)
    } catch (failure) {
      choose(null)
      setList(null)
      const status = isApiError(failure) && failure.status
      setError(
        status === 401 || status === 403
          ? '当前账户无法管理资料授权。'
          : status === 409
            ? '文件或模型已变化，请刷新后重新选择。'
            : status === 422 || status === 400
              ? '资料或授权范围无效，请刷新并核对文件、知识库和模型。'
              : change
                ? '无法确认保存结果，请刷新后核对当前授权。'
                : '无法读取授权记录，请检查本机服务后重试。'
      )
    } finally {
      setBusy('')
    }
  }

  const save = (mode: Change['mode'], target_id: string) => {
    if (selected && !busy && !invalidKb) void sync({ ...selected, target_id, mode })
  }

  return (
    <SettingSection
      title="逐文件资料授权"
      description="未授权的文件默认仅在本机处理。授权只对当前账户、文件名、版本、来源及指定模型生效。"
    >
      <div className="py-3 text-[13px]">
        <button
          type="button"
          className={button + ' inline-flex items-center gap-2'}
          aria-expanded={open}
          disabled={!!busy}
          onClick={() => {
            setOpen(!open)
            choose(null)
            setList(null)
            if (!open) void sync()
          }}
        >
          <FileCheck2 size={15} aria-hidden />
          {open ? '收起资料授权' : '管理资料授权'}
          <ChevronDown size={14} aria-hidden className={open ? 'rotate-180' : ''} />
        </button>
        {open && (
          <>
            <button
              type="button"
              className="ml-3 underline underline-offset-4 disabled:opacity-50"
              disabled={!!busy}
              onClick={() => void sync()}
            >
              刷新授权记录
            </button>
            <div role="status" className="mt-2">
              {busy || notice}
            </div>
            {error && (
              <p role="alert" className="text-[var(--destructive)]">
                {error}
              </p>
            )}
            {list && (
              <fieldset disabled={!!busy} className="min-w-0 space-y-3">
                <label className="block font-medium">
                  已有文件与待授权记录
                  <select
                    className={selectClass + ' mt-1'}
                    value={index < 0 ? '' : String(index)}
                    onChange={e =>
                      choose(e.target.value ? list.files[Number(e.target.value)] : null)
                    }
                  >
                    <option value="">
                      {list.files.length ? '选择文件版本' : '暂无记录，可从本机选择文件'}
                    </option>
                    {list.files.map((f, i) => (
                      <option key={i} value={i}>
                        {f.filename} · {f.kb || '上传或附件'} · {f.sha256.slice(0, 12)} ·{' '}
                        {f.grants.length ? '已授权 ' + f.grants.length + ' 项' : '仅本地'}
                      </option>
                    ))}
                  </select>
                </label>
                <div className="flex flex-wrap items-center gap-2">
                  <input
                    type="file"
                    hidden
                    aria-label="从本机选择文件"
                    ref={picker}
                    onChange={e => {
                      void pick(e.target.files?.[0])
                      e.target.value = ''
                    }}
                  />
                  <button type="button" className={button} onClick={() => picker.current?.click()}>
                    选择本机文件
                  </button>
                  <p className={note}>
                    浏览器在本机计算文件摘要。确认时仅保存文件名、摘要、来源、模型和权限，不上传文件内容。
                  </p>
                </div>
                {file && (
                  <>
                    <div className="rounded-lg bg-[var(--muted)] p-3">
                      <p className="break-all font-medium">{file.filename}</p>
                      <p className={note + ' break-all'}>版本摘要（SHA-256） {file.sha256}</p>
                      {manual ? (
                        <label className="mt-2 block">
                          知识库名称（上传或附件留空）
                          <input
                            type="text"
                            className={inputClass + ' mt-1'}
                            value={file.kb}
                            aria-invalid={invalidKb}
                            onChange={e => choose({ ...file, kb: e.target.value }, true)}
                          />
                          {invalidKb && (
                            <span role="alert" className="text-[var(--destructive)]">
                              知识库名称不能超过 255 个字符，不能填写路径。
                            </span>
                          )}
                          <span className={note + ' block'}>
                            库中子目录的文件请直接选择已有记录，以便核对库内相对路径。
                          </span>
                        </label>
                      ) : (
                        <p className="break-all">来源 · {file.kb || '上传或附件'}</p>
                      )}
                    </div>
                    {grants.length ? (
                      <ul className="divide-y divide-[var(--border)]">
                        {grants.map(g => (
                          <li
                            className="flex flex-wrap items-center justify-between gap-2 py-2"
                            key={g.target_id}
                          >
                            <span className="break-all">
                              {g.label} ·{' '}
                              {levelName(
                                g.mode,
                                list.targets.find(t => t.id === g.target_id)?.service
                              )}
                            </span>
                            <button
                              type="button"
                              className={button}
                              aria-label={'撤销 ' + g.label}
                              onClick={() => save('local', g.target_id)}
                            >
                              撤销
                            </button>
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p>当前权限 · 仅本地</p>
                    )}
                    <button
                      type="button"
                      className={button}
                      disabled={invalidKb || (index !== -1 && !grants.length)}
                      onClick={() => save('local', '')}
                    >
                      {grants.length ? '撤销全部授权，设为仅本地' : '保存为仅本地'}
                    </button>
                    {invalidKb ? null : list.targets.length ? (
                      <>
                        <label className="block font-medium">
                          服务商与模型
                          <select
                            className={selectClass + ' mt-1'}
                            value={target}
                            onChange={e => {
                              setTarget(e.target.value)
                              setLevel('')
                              setNotice('')
                            }}
                          >
                            <option value="">请选择接收资料的模型</option>
                            {list.targets.map(t => (
                              <option key={t.id} value={t.id}>
                                {t.label}
                              </option>
                            ))}
                          </select>
                        </label>
                        {model && (
                          <fieldset className="space-y-2">
                            <legend className="mb-2 font-medium">允许的处理范围</legend>
                            {(['excerpts', 'cloud'] as const).map(item => (
                              <label key={item} className="flex cursor-pointer items-start gap-2">
                                <input
                                  className="mt-1"
                                  type="radio"
                                  name="material-access-level"
                                  value={item}
                                  checked={level === item}
                                  disabled={model.service === 'parse' && item === 'excerpts'}
                                  onChange={() => setLevel(item)}
                                />
                                <span>
                                  {levelName(item, model.service)}
                                  {current === item && '（当前权限）'}
                                  <span className={note + ' block'}>
                                    {item === 'cloud'
                                      ? '可为所选服务发送片段、全文和图片，用于答疑、识图、解析或向量化。'
                                      : model.service === 'parse'
                                        ? '云端解析需要读取原件，无法仅使用片段。'
                                        : model.service === 'embedding'
                                          ? '只允许对检索问题向量化，禁止发送文档正文。'
                                          : '仅可发送检索问题和命中的相关片段。禁止发送全文、附件原件或整张图片，也不能云端解析或将文档向量化。'}
                                  </span>
                                </span>
                              </label>
                            ))}
                            <button
                              type="button"
                              className={button}
                              disabled={!level || current === level}
                              onClick={() => {
                                if (level) save(level, model.id)
                              }}
                            >
                              确认授权
                            </button>
                          </fieldset>
                        )}
                      </>
                    ) : (
                      <p>尚无可用目标，请先配置模型。</p>
                    )}
                    <p className={note}>
                      更换文件、知识库、模型或服务商后需另行授权。附件入库后需按库名重新授权。这里的操作独立保存，立即生效，不会自动调用模型。撤销只影响之后的请求。
                    </p>
                  </>
                )}
              </fieldset>
            )}
          </>
        )}
      </div>
    </SettingSection>
  )
}
