import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { ChatMessageList } from '@/features/chat/messages'
import { parseLesson, limits } from '@/features/chat/messages/lessons/lesson-model'
import { ensureLanguage, initI18n } from '@/i18n/init'
import AssistantResponse from '@/components/common/AssistantResponse'

vi.mock('@/components/tasks/TaskPanelSection', () => ({ default: () => null }))
vi.mock('@/hooks/usePartnerRoster', () => ({
  usePartner: () => undefined,
  usePartnerRoster: () => ({ partners: [], loading: false, error: false }),
}))
vi.mock('@/hooks/usePartnerGroups', () => ({
  usePartnerGroups: () => ({ groups: [], loading: false, error: false }),
}))
const i18n = initI18n('zh')
await ensureLanguage('zh')
await i18n.changeLanguage('zh')

const title = '磁盘调度的磁头位置'
const data = {
  title,
  steps: [
    { note: '初始位置', rows: [['磁道', '*50', 80]] },
    { note: '向右移动', rows: [['磁道', 50, '*80']] },
  ],
}
const fence = (x: unknown) => '\n```studyviz\n' + JSON.stringify(x) + '\n```\n'
it('没有模型指令时，出现知识点名也不补预设图', () => {
  const { container } = render(
    <AssistantResponse content="SR 的窗口大小上限要考虑序号空间的一半，LRU 访问页面。" />
  )
  expect(container.querySelector('details[data-study-lesson]')).toBeNull()
})
it.each(['', '**DeepSeek · deepseek-flash**\n\n'])('在实际会话的解释中间渲染并切换步骤 %s', async prefix => {
  const { container } = render(
    <ChatMessageList
      messages={[
        { id: 1, role: 'user', content: '这一步呢？' },
        {
          id: 2,
          parentMessageId: 1,
          role: 'assistant',
          capability: 'chat',
          content: prefix + '先看移动方向。' + fence(data) + '再看总距离。',
          events: [],
        },
      ]}
      onPreviewAttachment={vi.fn()}
      isStreaming={false}
      onCopyAssistantMessage={vi.fn()}
      onRegenerateMessage={vi.fn()}
    />
  )
  await screen.findByText(title)
  expect(container.querySelectorAll('[data-study-lesson]')).toHaveLength(1)
  expect(container.textContent).not.toContain('studyviz')
  fireEvent.click(screen.getByRole('button', { name: '下一步' }))
  screen.getByText('向右移动')
  expect(screen.getByText('80')).toBeVisible()
})
it('多步共用坐标范围，模型决定采样点', () => {
  const points = {
    title: '温度记录',
    steps: [
      {
        lines: [
          {
            name: '甲',
            points: [
              [0, -5],
              [3, 20],
            ],
          },
        ],
      },
      {
        lines: [
          {
            name: '甲',
            points: [
              [0, 10],
              [6, 40],
            ],
          },
        ],
      },
    ],
  }
  expect(limits(parseLesson(JSON.stringify(points))!.steps, 1)).toEqual([-5, 40])
  const { container } = render(<AssistantResponse content={'逐步变化。' + fence(points)} />)
  expect(container.querySelectorAll('circle')).toHaveLength(2)
})
it('损坏或过大的数据只显示提示，不执行外部内容', () => {
  const { container } = render(
    <AssistantResponse
      content={
        '请看关系。' +
        fence({ title: 'X', rows: [['列', '<img src=x>']] }) +
        fence({ lines: [{ points: [[null, 1]] }] })
      }
    />
  )
  expect(container.querySelector('img')).toBeNull()
  expect(container.textContent).toContain('图解数据不完整')
  expect(parseLesson(JSON.stringify({ steps: Array(15).fill(data.steps[0]) }))).toBeNull()
  expect(parseLesson('invalid')).toBeNull()
})
