import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { ChevronLeft, ChevronRight, FileUp, Plus, Save, Trash2 } from 'lucide-react'
import { paperName, type PaperDraft, type PaperItem, type PaperPreview } from '@/lib/paper-api'
import { button, input, muted, panel, primary } from './DiagnosisCommon'

function blank(number: string): PaperItem {
  return {
    number,
    kind: '',
    points: 0,
    chapter: '',
    topic: '',
    question: '',
    answer: '',
    explanation: '',
    page: 1,
  }
}

function issues(item: PaperItem, numbers: Set<string>) {
  const problems: string[] = []
  if (!item.number.trim() || item.number.length > 20) problems.push('题号')
  else if (numbers.has(item.number.trim())) problems.push('题号重复')
  if (!item.kind.trim() || item.kind.length > 80) problems.push('题型')
  if (!(item.points > 0 && item.points <= 150 && Number.isInteger(item.points * 2)))
    problems.push('分值')
  if (!Number.isInteger(item.page) || item.page < 1 || item.page > 9999) problems.push('原卷页码')
  if (!item.question.trim() || item.question.length > 6000) problems.push('题干')
  if (!item.chapter.trim() || item.chapter.length > 80) problems.push('章节')
  if (!item.topic.trim() || item.topic.length > 80) problems.push('考点')
  if (item.answer.length > 6000) problems.push('答案过长')
  if (item.explanation.length > 6000) problems.push('解析过长')
  return problems
}

type Props = {
  initial: PaperDraft
  busy: boolean
  onChange: () => void
  onPreview: (file: File) => Promise<PaperPreview | null>
  onSave: (draft: PaperDraft) => void
}

export function PaperEditor({ initial, busy, onChange, onPreview, onSave }: Props) {
  const { t } = useTranslation()
  const [draft, setDraft] = useState(() =>
    initial.items.length ? initial : { ...initial, items: [blank('1')] }
  )
  const [index, setIndex] = useState(0)
  const [report, setReport] = useState<{
    name: string
    pages: number
    count: number
    warnings: string[]
  } | null>(null)
  const { items } = draft
  const current = items[index]
  const seen = new Set<string>(),
    duplicates = new Set<string>()
  let total = 0
  for (const item of items) {
    const key = item.number.trim()
    if (seen.has(key)) duplicates.add(key)
    seen.add(key)
    total += item.points
  }
  const errors = items.map(item => issues(item, duplicates))
  const incomplete = errors.filter(e => e.length).length
  const canSave = !incomplete && total <= 150 && !!draft.title.trim() && !!draft.structure.trim()
  function change(fields: Partial<PaperDraft>) {
    setDraft(prev => ({ ...prev, ...fields }))
    onChange()
  }
  function update(partial: Partial<PaperItem>) {
    change({ items: items.map((item, i) => (i === index ? { ...item, ...partial } : item)) })
  }
  function add() {
    let number = items.length + 1
    while (seen.has(String(number))) number++
    change({ items: [...items, blank(String(number))] })
    setIndex(items.length)
  }
  function remove() {
    if (!window.confirm(t('从校对列表移除当前题目？需要保存试卷后才会生效。'))) return
    change({ items: items.filter((_, i) => i !== index) })
    setIndex(Math.min(index, items.length - 2))
  }
  async function preview(file: File) {
    if (
      (items.length > 1 || JSON.stringify(items[0]) !== JSON.stringify(blank('1'))) &&
      !window.confirm(t('预览新文件会替换当前表单里的题目。已保存的试卷不变，是否继续？'))
    )
      return
    const result = await onPreview(file)
    if (!result) return
    setReport({
      name: file.name,
      pages: result.pages,
      count: result.items.length,
      warnings: result.warnings,
    })
    if (!result.items.length) return
    change({
      items: result.items,
      title: draft.title || file.name.replace(/\.[^.]*$/, '').slice(0, 120),
    })
    setIndex(0)
  }
  return (
    <fieldset disabled={busy} className="min-w-0 space-y-4">
      <legend className="sr-only">{t('录入与校对试卷')}</legend>
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="font-semibold">{paperName(draft)}</h2>
          <span className={muted}>{t('只在本机解析，保存前请校对。')}</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm">
            {t('试卷标题')}
            <input
              className={input + ' mt-1.5'}
              maxLength={120}
              placeholder={t('输入试卷名称')}
              value={draft.title}
              onChange={e => change({ title: e.target.value })}
            />
          </label>
          <label className="text-sm">
            {t('结构版本')}
            <input
              className={input + ' mt-1.5'}
              maxLength={60}
              placeholder={t('如 2021 版，结构相同的年份请填同一名称')}
              value={draft.structure}
              onChange={e => change({ structure: e.target.value })}
            />
          </label>
        </div>
        <div className="space-y-2 border-t border-border pt-3">
          <label className="flex flex-wrap items-center gap-2 text-sm">
            <FileUp size={16} />
            {t('导入预览')}
            <input
              type="file"
              accept=".csv,.txt,.pdf"
              className="min-w-0 max-w-full file:mr-3 file:cursor-pointer file:rounded-lg file:border file:border-border file:bg-background file:px-3 file:py-2 file:text-foreground"
              onChange={e => {
                const file = e.target.files?.[0]
                e.target.value = ''
                if (file) void preview(file)
              }}
            />
          </label>
          <details className={muted}>
            <summary className="cursor-pointer">
              {t('支持文字版 PDF、TXT、CSV，最大 10 MB。查看导入格式')}
            </summary>
            <p>
              {t(
                'TXT 和 PDF 请将题号放在行首，如“1.”或“第 1 题”。请人工核对公式、选项和跨页内容。扫描图片无法自动拆题。'
              )}
            </p>
            <p>{t('TXT、CSV 请用 UTF-8 编码。CSV 表头可使用以下顺序。')}</p>
            <p className="select-all">{t('题号,题型,分值,章节,考点,题干,答案,解析,页码')}</p>
          </details>
          {report && (
            <div
              role="status"
              className="max-h-36 space-y-1 overflow-y-auto rounded-lg bg-muted/50 p-3 text-sm"
            >
              <p>
                {report.name} ·{' '}
                {t('{{pages}} 页，识别到 {{count}} 题', {
                  pages: report.pages,
                  count: report.count,
                })}
              </p>
              {!report.count && <p>{t('没有识别到题目，原表单未变。可改为手动录入。')}</p>}
              {report.warnings.map((warning, i) => (
                <p key={i}>{warning}</p>
              ))}
            </div>
          )}
        </div>
      </section>
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">
            {t('校对试题')}{' '}
            <span className={muted}>
              · {t('{{count}} 题 · {{total}} 分', { count: items.length, total })}
            </span>
          </h2>
          <div className="flex flex-wrap gap-2">
            <button className={button} disabled={items.length >= 200} onClick={add}>
              <Plus size={15} />
              {t('添加题目')}
            </button>
            <button className={button} disabled={items.length === 1} onClick={remove}>
              <Trash2 size={15} />
              {t('移除本题')}
            </button>
          </div>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <button
            aria-label={t('上一题')}
            className={button}
            disabled={!index}
            onClick={() => setIndex(index - 1)}
          >
            <ChevronLeft size={15} />
          </button>
          <select
            aria-label={t('选择校对题目')}
            className={input + ' min-w-24 flex-1'}
            value={index}
            onChange={e => setIndex(Number(e.target.value))}
          >
            {items.map((item, i) => (
              <option key={i} value={i}>
                {i + 1}/{items.length} ·{' '}
                {item.number ? t('第 {{number}} 题', { number: item.number }) : t('待填题号')} ·{' '}
                {errors[i].length ? t('待完善') : t('已填齐')} · {item.question.slice(0, 28)}
              </option>
            ))}
          </select>
          <button
            aria-label={t('下一题')}
            className={button}
            disabled={index === items.length - 1}
            onClick={() => setIndex(index + 1)}
          >
            <ChevronRight size={15} />
          </button>
        </div>
        <div className="grid grid-cols-2 gap-3 text-sm md:grid-cols-4">
          <label>
            {t('题号')}
            <input
              className={input + ' mt-1'}
              value={current.number}
              maxLength={20}
              onChange={e => update({ number: e.target.value })}
            />
          </label>
          <label>
            {t('题型')}
            <input
              list="paper-kinds"
              className={input + ' mt-1'}
              placeholder={t('如选择题')}
              value={current.kind}
              maxLength={80}
              onChange={e => update({ kind: e.target.value })}
            />
          </label>
          <datalist id="paper-kinds">
            {['选择题', '填空题', '解答题', '综合应用题'].map(kind => (
              <option key={kind} value={t(kind)} />
            ))}
          </datalist>
          <label>
            {t('分值')}
            <input
              className={input + ' mt-1'}
              type="number"
              min={0.5}
              step={0.5}
              max={150}
              value={current.points || ''}
              onChange={e => update({ points: Number(e.target.value) })}
            />
          </label>
          <label>
            {t('原卷页码')}
            <input
              className={input + ' mt-1'}
              type="number"
              min={1}
              max={9999}
              value={current.page || ''}
              onChange={e => update({ page: Number(e.target.value) })}
            />
          </label>
        </div>
        <label className="block text-sm">
          {t('题干与选项')}
          <textarea
            rows={5}
            className={input + ' mt-1'}
            maxLength={6000}
            value={current.question}
            onChange={e => update({ question: e.target.value })}
          />
        </label>
        <div className="grid gap-3 text-sm sm:grid-cols-2">
          <label>
            {t('章节')}
            <input
              className={input + ' mt-1'}
              maxLength={80}
              value={current.chapter}
              onChange={e => update({ chapter: e.target.value })}
            />
          </label>
          <label>
            {t('考点')}
            <input
              className={input + ' mt-1'}
              maxLength={80}
              value={current.topic}
              onChange={e => update({ topic: e.target.value })}
            />
          </label>
          <label>
            {t('参考答案（选填）')}
            <textarea
              rows={3}
              className={input + ' mt-1'}
              maxLength={6000}
              value={current.answer}
              onChange={e => update({ answer: e.target.value })}
            />
          </label>
          <label>
            {t('解析与评分参考（选填）')}
            <textarea
              rows={3}
              className={input + ' mt-1'}
              maxLength={6000}
              value={current.explanation}
              onChange={e => update({ explanation: e.target.value })}
            />
          </label>
        </div>
        <div className="space-y-1 text-sm text-muted-foreground" role="status">
          {!!errors[index].length && (
            <p>
              {t('本题请检查　')}
              {errors[index].map(error => t(error)).join('、')}
            </p>
          )}
          {(!draft.title.trim() || !draft.structure.trim()) && (
            <p>{t('请填写试卷标题、结构版本。')}</p>
          )}
          {total > 150 && <p>{t('总分不能超过 150 分，请检查每题分值。')}</p>}
          {!canSave && <p>{t('题号不能重复，每题分值为 0.5 分的正整数倍。')}</p>}
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          {!!incomplete && (
            <button
              className={button}
              onClick={() => setIndex(errors.findIndex(e => e.length > 0))}
            >
              {t('定位待完善题目 · {{count}} 题', { count: incomplete })}
            </button>
          )}
          <button className={primary} disabled={!canSave} onClick={() => onSave(draft)}>
            <Save size={15} />
            {t('保存试卷')}
          </button>
        </div>
      </section>
    </fieldset>
  )
}
