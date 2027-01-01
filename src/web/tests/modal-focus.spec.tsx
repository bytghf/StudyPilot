import { fireEvent, render, screen } from '@testing-library/react'
import { vi, it, expect } from 'vitest'
import Modal from '@/components/common/Modal'

vi.mock('react-i18next', () => ({ useTranslation: () => ({ t: (s: string) => s }) }))

it('handles Escape once on the top dialog if a busy control dropped focus', () => {
  const first = vi.fn()
  const second = vi.fn()
  render(
    <>
      <Modal isOpen onClose={first}>
        基础
      </Modal>
      <Modal isOpen onClose={second}>
        <button disabled>绘图中</button>
      </Modal>
    </>
  )
  fireEvent.keyDown(document.body, { key: 'Escape' })
  expect(first).not.toHaveBeenCalled()
  expect(second).toHaveBeenCalledTimes(1)
})

it('does not dismiss a locked dialog or fall through to the one below', () => {
  const close = vi.fn()
  render(
    <>
      <Modal isOpen onClose={close}>
        底层
      </Modal>
      <Modal isOpen closeOnEscape={false} onClose={close}>
        保存中
      </Modal>
    </>
  )
  fireEvent.keyDown(document.body, { key: 'Escape' })
  expect(close).not.toHaveBeenCalled()
})

it('returns Tab and Shift+Tab to enabled controls after focus loss', () => {
  render(
    <Modal isOpen onClose={vi.fn()}>
      <button>撤回</button>
      <button disabled>保存中</button>
    </Modal>
  )
  fireEvent.keyDown(document.body, { key: 'Tab' })
  expect(document.activeElement).toBe(screen.getByRole('button', { name: 'Close' }))
  screen.getByRole('button', { name: 'Close' }).blur()
  fireEvent.keyDown(document.body, { key: 'Tab', shiftKey: true })
  expect(document.activeElement).toBe(screen.getByRole('button', { name: '撤回' }))
})

it('leaves outside controls and handled events alone and closes once on normal Escape', () => {
  const close = vi.fn()
  render(
    <>
      <input aria-label="其他输入" />
      <Modal isOpen onClose={close}>
        <button>绘图</button>
      </Modal>
    </>
  )
  fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Escape' })
  document.body.addEventListener('keydown', e => e.preventDefault(), { once: true })
  fireEvent.keyDown(document.body, { key: 'Escape' })
  expect(close).not.toHaveBeenCalled()
  fireEvent.keyDown(screen.getByRole('button', { name: '绘图' }), { key: 'Escape' })
  expect(close).toHaveBeenCalledTimes(1)
})

it('uses the current callback and stops listening on close', () => {
  const before = vi.fn()
  const after = vi.fn()
  const { rerender } = render(
    <Modal isOpen onClose={before}>
      旧
    </Modal>
  )
  rerender(
    <Modal isOpen onClose={after}>
      新
    </Modal>
  )
  fireEvent.keyDown(document.body, { key: 'Escape' })
  rerender(
    <Modal isOpen={false} onClose={after}>
      新
    </Modal>
  )
  fireEvent.keyDown(document.body, { key: 'Escape' })
  expect(before).not.toHaveBeenCalled()
  expect(after).toHaveBeenCalledTimes(1)
})
