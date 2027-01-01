import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  BookOpen,
  ChevronRight,
  FilePlus2,
  LockKeyhole,
  LockKeyholeOpen,
  RefreshCw,
} from 'lucide-react'
import {
  paperSubjects,
  paperName,
  samePaper,
  type PaperIdentity,
  type PaperSubject,
  type PaperKey,
  type PaperSummary,
} from '@/lib/paper-api'
import { button, input, muted, panel, primary } from './DiagnosisCommon'

type Props = {
  children: React.ReactNode
  papers: PaperSummary[]
  selected: PaperSubject
  busy: boolean
  onSelect: (subject: PaperSubject) => void
  onCreate: (key: PaperIdentity) => void
  onOpen: (paper: PaperSummary) => void
  onExample: (key: PaperKey) => void
  onSeal: (key: PaperIdentity, sealed: boolean) => void
  onRefresh: () => void
}

export function PaperCatalog({
  children,
  papers,
  selected,
  busy,
  onSelect,
  onCreate,
  onOpen,
  onExample,
  onSeal,
  onRefresh,
}: Props) {
  const { t } = useTranslation()
  const [year, setYear] = useState('')
  const [sample, setSample] = useState(false)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [limit, setLimit] = useState(10)
  const list = papers
    .filter(p => p.subject === selected)
    .sort(
      (a, b) =>
        b.year - a.year || a.mode.localeCompare(b.mode) || (b.edition ?? 1) - (a.edition ?? 1)
    )
  const words = query.trim().toLowerCase().split(/\s+/)
  const matches = list.filter(
    p =>
      (filter === 'all' || (filter === 'sealed' ? p.sealed : p.mode === filter && !p.sealed)) &&
      words.every(w => (paperName(p) + ' ' + (p.sealed ? '' : p.title)).toLowerCase().includes(w))
  )
  const target: PaperKey = {
    subject: selected,
    year: Number(year),
    mode: sample ? 'sample' : 'real',
  }
  const invalid = !/^\d{4}$/.test(year) || target.year < 1980 || target.year > 2100
  const existing = list.find(p => samePaper(p, target))
  const sampleKey: PaperKey = {
    subject: selected,
    year: year ? Number(year) : new Date().getFullYear() - 1,
    mode: 'sample',
  }
  const sampleRow = list.find(p => samePaper(p, sampleKey))
  return (
    <>
      <nav aria-label={t('选择卷种')} className="flex flex-wrap gap-1 border-b border-border">
        {(Object.keys(paperSubjects) as PaperSubject[]).map(code => (
          <button
            key={code}
            disabled={busy}
            aria-pressed={selected === code}
            onClick={() => onSelect(code)}
            className="border-b-2 border-transparent px-4 py-3 text-sm text-muted-foreground hover:text-foreground aria-pressed:border-primary aria-pressed:font-semibold aria-pressed:text-primary"
          >
            {t(paperSubjects[code])}
          </button>
        ))}
      </nav>
      {children}
      <section className={panel}>
        <h2 className="font-semibold">{t('新增试卷')}</h2>
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-32 flex-1 text-sm">
            {t('试卷年份')}
            <input
              type="number"
              className={input + ' mt-1.5'}
              disabled={busy}
              min={1980}
              max={2100}
              placeholder={t('如 2024')}
              value={year}
              onChange={e => setYear(e.target.value)}
            />
          </label>
          <label className="min-w-32 flex-1 text-sm">
            {t('资料类型')}
            <select
              className={input + ' mt-1.5'}
              disabled={busy}
              value={target.mode}
              onChange={e => setSample(e.target.value === 'sample')}
            >
              <option value="real">{t('历年真题')}</option>
              <option value="sample">{t('原创样卷')}</option>
            </select>
          </label>
          {!existing && (
            <>
              <button
                className={primary}
                disabled={busy || invalid}
                onClick={() => onCreate(target)}
              >
                <FilePlus2 size={16} />
                {t('导入或录入')}
              </button>
              <button
                className={button}
                disabled={busy || invalid}
                onClick={() => onSeal(target, true)}
              >
                <LockKeyhole size={15} />
                {t('封存年份')}
              </button>
            </>
          )}
          {existing && !existing.sealed && (
            <button className={primary} disabled={busy} onClick={() => onOpen(existing)}>
              {existing.count ? t('查看已有试卷') : t('补录试卷')}
            </button>
          )}
        </div>
        {year && invalid ? (
          <p role="alert" className={muted}>
            {t('请输入 1980 至 2100 之间的年份。')}
          </p>
        ) : existing?.sealed ? (
          <p role="status" className={muted}>
            {t('该年份已封存。请先到目录解除封存，再导入或查看。')}
          </p>
        ) : existing ? (
          <p className={muted}>{t('目录中已有相同年份和类型的记录，可在原记录上补充。')}</p>
        ) : (
          <p className={muted}>
            {t('封存年份只登记卷种、年份和类型，不需要上传文件。真题与原创样卷分别保存。')}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-3 border-t border-border pt-3">
          <button
            className={button}
            disabled={busy || (!!year && invalid) || sampleRow?.sealed}
            onClick={() => (sampleRow ? onOpen(sampleRow) : onExample(sampleKey))}
          >
            <BookOpen size={15} />
            {sampleRow?.sealed
              ? t('原创样卷已封存')
              : sampleRow
                ? t('查看已有样卷')
                : t('载入原创示例')}
          </button>
          <span className={muted}>
            {paperName(sampleKey)}
            {!sampleRow && t(' · 可先预览，再决定是否保存')}
          </span>
        </div>
      </section>
      <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-semibold">
            {t('试卷目录')}{' '}
            <span className={muted}>· {t('{{count}} 份', { count: list.length })}</span>
          </h2>
          <button className={button} disabled={busy} onClick={onRefresh}>
            <RefreshCw size={15} />
            {t('刷新目录')}
          </button>
        </div>
        {!list.length && (
          <p className={muted}>
            {t('这个卷种还没有记录。填写年份后可导入文件，也可先用原创示例熟悉流程。')}
          </p>
        )}
        {!!list.length && (
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              className={input + ' min-w-32 flex-1'}
              aria-label={t('查找试卷')}
              placeholder={t('搜索标题、年份或套次')}
              value={query}
              onChange={e => {
                setQuery(e.target.value)
                setLimit(10)
              }}
            />
            <select
              className={input + ' max-w-36'}
              aria-label={t('筛选试卷')}
              value={filter}
              onChange={e => {
                setFilter(e.target.value)
                setLimit(10)
              }}
            >
              <option value="all">{t('全部试卷')}</option>
              <option value="real">{t('可用真题')}</option>
              <option value="sample">{t('可用样卷')}</option>
              <option value="sealed">{t('已封存')}</option>
            </select>
            <span role="status" className={muted}>
              {t('匹配 {{count}} 份', { count: matches.length })}
            </span>
          </div>
        )}
        <ul className="divide-y divide-border">
          {matches.slice(0, limit).map(p => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
              <div className="min-w-0 flex-1 basis-56">
                <p className="text-sm font-medium">{paperName(p)}</p>
                {p.sealed ? (
                  <p className="mt-1 inline-flex items-center gap-1 text-sm text-muted-foreground">
                    <LockKeyhole size={14} />
                    {t('已封存')}
                  </p>
                ) : p.count ? (
                  <>
                    <p className="mt-1 font-semibold">{p.title}</p>
                    <p className={muted}>
                      {p.structure} ·{' '}
                      {t('{{count}} 题 · {{total}} 分', { count: p.count, total: p.total })}
                    </p>
                  </>
                ) : (
                  <p className={muted}>{t('已解除封存，待补录试题。')}</p>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <button className={button} disabled={busy} onClick={() => onSeal(p, !p.sealed)}>
                  {p.sealed ? (
                    <>
                      <LockKeyholeOpen size={15} />
                      {t('解除封存')}
                    </>
                  ) : (
                    <>
                      <LockKeyhole size={15} />
                      {t('封存')}
                    </>
                  )}
                </button>
                {!p.sealed && (
                  <button className={button} disabled={busy} onClick={() => onOpen(p)}>
                    {p.count ? t('查看试卷') : t('补录试卷')}
                    <ChevronRight size={15} />
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
        {limit < matches.length && (
          <button className={button} type="button" onClick={() => setLimit(n => n + 10)}>
            {t('显示更多试卷')}
          </button>
        )}
      </section>
    </>
  )
}
