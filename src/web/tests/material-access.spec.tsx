import { createHash, webcrypto } from 'node:crypto'
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import MaterialAccessPanel from '@/features/settings/components/MaterialAccessPanel'

const endpoint = '/api/settings/material-access'
const first = { filename: '章节/示例.pdf', kb: '模拟小库', sha256: 'a'.repeat(64) }
const second = { ...first, sha256: 'b'.repeat(64) }
const model = { id: 'model-a', label: '服务甲 · 模型一', service: 'llm' }
const other = { id: 'model-b', label: '服务乙 · 模型二', service: 'llm' }
const parser = { id: 'parse', label: '解析服务', service: 'parse' }
const vector = { id: 'vector', label: '向量服务', service: 'embedding' }
const targets = [model, other, parser, vector]
const oldGrant = { target_id: model.id, label: model.label, mode: 'excerpts' }
const otherGrant = { target_id: other.id, label: other.label, mode: 'cloud' }
const list = () => ({
  files: [
    { ...first, grants: [oldGrant] },
    { ...second, grants: [] },
  ],
  targets,
})
const button = (name: string) => screen.getByRole('button', { name })
const choose = (value: string) => {
  fireEvent.change(screen.getByRole('combobox', { name: /已有文件与待授权记录/ }), {
    target: { value },
  })
}
const chooseModel = (value: string) => {
  fireEvent.change(screen.getByRole('combobox', { name: /服务商与模型/ }), { target: { value } })
}
const chooseLevel = (name: RegExp) => fireEvent.click(screen.getByRole('radio', { name }))
const serve = () => {
  const http = vi.fn().mockResolvedValueOnce(Response.json(list()))
  vi.stubGlobal('fetch', http)
  render(<MaterialAccessPanel />)
  return http
}
async function start() {
  const http = serve()
  fireEvent.click(button('管理资料授权'))
  await screen.findByRole('combobox', { name: /已有文件与待授权记录/ })
  return http
}

afterEach(() => vi.unstubAllGlobals())

it('打开面板前不读取文件，切换同名版本和目标时清空授权草稿', async () => {
  const http = serve()
  expect(http).not.toHaveBeenCalled()
  fireEvent.click(button('管理资料授权'))
  await screen.findByRole('combobox')
  expect(http.mock.calls[0][0]).toContain(endpoint)
  choose('0')
  expect(button('撤销 服务甲 · 模型一')).toBeVisible()
  chooseModel(other.id)
  chooseLevel(/允许云端解析/)
  expect(button('确认授权')).toBeEnabled()
  chooseModel(model.id)
  expect(button('确认授权')).toBeDisabled()
  chooseLevel(/允许云端解析/)
  choose('1')
  expect(screen.queryByText('确认授权')).toBeNull()
  expect(screen.getByText(/当前权限 · 仅本地/)).toBeVisible()
  expect(screen.getByText(/^版本摘要（SHA-256）/)).toHaveTextContent(second.sha256)
  expect(http).toHaveBeenCalledTimes(1)
})

it('权限单独确认，仅提交所选知识库、版本、模型及等级，再按目标和整份资料撤销', async () => {
  const http = await start()
  const updated = { files: [{ ...first, grants: [oldGrant, otherGrant] }], targets }
  http
    .mockResolvedValueOnce(Response.json(updated))
    .mockResolvedValueOnce(Response.json(list()))
    .mockResolvedValueOnce(Response.json({ files: [], targets }))
  choose('0')
  chooseModel(other.id)
  chooseLevel(/允许云端解析/)
  expect(http).toHaveBeenCalledTimes(1)
  fireEvent.click(button('确认授权'))
  expect(await screen.findByText(/已保存所选模型/)).toBeVisible()
  fireEvent.click(button('撤销 服务乙 · 模型二'))
  expect(await screen.findByText(/已撤销该模型/)).toBeVisible()
  expect(button('撤销 服务甲 · 模型一')).toBeVisible()
  fireEvent.click(button('撤销全部授权，设为仅本地'))
  expect(await screen.findByText(/此版本已设为仅本地/)).toBeVisible()
  expect(
    http.mock.calls.slice(1).map(([url, options]) => {
      expect(url).toContain(endpoint)
      expect(options.method).toBe('PUT')
      return JSON.parse(options.body)
    })
  ).toEqual([
    { ...first, target_id: other.id, mode: 'cloud' },
    { ...first, target_id: other.id, mode: 'local' },
    { ...first, target_id: '', mode: 'local' },
  ])
})

it('本地文件仅计算摘要，不上传字节，更改库名后须重新选择模型与权限', async () => {
  vi.stubGlobal('crypto', webcrypto)
  const http = await start()
  const bytes = new TextEncoder().encode('原创，不发送文件内容')
  const version = {
    filename: '我的测试.pdf',
    sha256: createHash('sha256').update(bytes).digest('hex'),
    kb: '临时章节',
  }
  fireEvent.change(screen.getByLabelText('从本机选择文件'), {
    target: { files: [{ name: version.filename, arrayBuffer: async () => bytes.buffer }] },
  })
  expect(await screen.findByText(/^版本摘要（SHA-256）/)).toHaveTextContent(version.sha256)
  chooseModel(other.id)
  chooseLevel(/允许云端解析/)
  fireEvent.change(screen.getByRole('textbox'), { target: { value: '../错误路径' } })
  expect(screen.getByRole('alert')).toHaveTextContent('不能填写路径')
  expect(button('保存为仅本地')).toBeDisabled()
  fireEvent.change(screen.getByRole('textbox'), { target: { value: version.kb } })
  expect(screen.queryByRole('button', { name: '确认授权' })).toBeNull()
  expect(http).toHaveBeenCalledTimes(1)
  chooseModel(model.id)
  chooseLevel(/仅允许相关片段/)
  http.mockResolvedValueOnce(
    Response.json({ files: [{ ...version, grants: [oldGrant] }], targets })
  )
  fireEvent.click(button('确认授权'))
  await screen.findByText(/已保存所选模型/)
  expect(JSON.parse(http.mock.calls[1][1].body)).toEqual({
    ...version,
    mode: 'excerpts',
    target_id: model.id,
  })
  expect(http).toHaveBeenCalledTimes(2)
})

it('选择本地文件失败后不会沿用此前的版本或授权', async () => {
  const http = await start()
  choose('0')
  chooseModel(other.id)
  chooseLevel(/允许云端解析/)
  fireEvent.change(screen.getByLabelText('从本机选择文件'), {
    target: {
      files: [{ name: '读不到.pdf', arrayBuffer: vi.fn().mockRejectedValue(new Error('private')) }],
    },
  })
  expect(await screen.findByRole('alert')).toHaveTextContent('无法在本机核对版本')
  expect(screen.queryByRole('button', { name: '确认授权' })).toBeNull()
  expect(document.body).not.toHaveTextContent(first.sha256)
  expect(document.body).not.toHaveTextContent('private')
  expect(http).toHaveBeenCalledTimes(1)
})

it('云端解析不自动升级到全文，向量服务允许仅发送问题', async () => {
  const http = await start()
  choose('1')
  chooseModel(parser.id)
  expect(screen.getByRole('radio', { name: /仅允许相关片段/ })).toBeDisabled()
  expect(screen.getByRole('radio', { name: /允许云端解析/ })).not.toBeChecked()
  expect(button('确认授权')).toBeDisabled()
  chooseModel(vector.id)
  chooseLevel(/仅允许检索问题/)
  http.mockResolvedValueOnce(
    Response.json({
      files: [
        { ...second, grants: [{ target_id: vector.id, label: vector.label, mode: 'excerpts' }] },
      ],
      targets,
    })
  )
  fireEvent.click(button('确认授权'))
  await screen.findByText(/已保存所选模型/)
  expect(screen.getByText('向量服务 · 仅允许检索问题')).toBeVisible()
  expect(JSON.parse(http.mock.calls[1][1].body)).toEqual({
    ...second,
    target_id: vector.id,
    mode: 'excerpts',
  })
})

it.each([401, 403, 409, 422, 500])('保存失败 %i 不回显原文、旧权限或自动重试', async status => {
  const http = await start()
  choose('0')
  http.mockResolvedValueOnce(Response.json({ detail: 'private error' }, { status }))
  fireEvent.click(button('撤销全部授权，设为仅本地'))
  expect(await screen.findByRole('alert')).not.toHaveTextContent('private')
  expect(screen.queryByRole('button', { name: /撤销/ })).toBeNull()
  expect(http).toHaveBeenCalledTimes(2)
})

it('保存回执与预期不符时不提示成功', async () => {
  const http = await start()
  choose('0')
  http.mockResolvedValueOnce(Response.json(list()))
  fireEvent.click(button('撤销全部授权，设为仅本地'))
  expect(await screen.findByRole('alert')).toHaveTextContent('无法确认保存结果')
  expect(screen.queryByText(/此版本已设为仅本地/)).toBeNull()
})

it.each([
  { files: [{ ...first, grants: [], sha256: 'broken' }], targets },
  { files: [{ ...first, grants: [], filename: '../错误.pdf' }], targets },
  { files: [{ ...first, grants: [], filename: 'C:/资料/错误.pdf' }], targets },
  { files: [{ ...first, grants: [], kb: '' }], targets },
  { files: [], targets: [model, { ...other, id: model.id }] },
])('异常数据拒绝渲染，手动刷新可恢复 #%#', async payload => {
  const http = await start()
  choose('0')
  http.mockResolvedValueOnce(Response.json(payload)).mockResolvedValueOnce(Response.json(list()))
  fireEvent.click(button('刷新授权记录'))
  await screen.findByRole('alert')
  expect(screen.queryByRole('combobox')).toBeNull()
  fireEvent.click(button('刷新授权记录'))
  await screen.findByRole('combobox')
  expect(screen.queryByRole('alert')).toBeNull()
})
