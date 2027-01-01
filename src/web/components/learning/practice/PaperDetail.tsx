import { useTranslation } from 'react-i18next'
import { PaperResults } from './PaperResults'
import { Download, PencilLine } from 'lucide-react'
import { paperName, type PaperDetail as Detail } from '@/lib/paper-api'
import { button, muted, panel, primary } from './DiagnosisCommon'

export function PaperDetail({
  paper,
  busy,
  onEdit,
  onPrint,
  onDirty,
  publicYears,
}: {
  paper: Detail
  busy: boolean
  onEdit: () => void
  onDirty: (value: boolean) => void
  publicYears: number[]
  onPrint: (solutions: boolean) => void
}) {
  const { t } = useTranslation()
  if (paper.sealed) return <p className={muted}>{t('该卷已封存，请返回试卷目录。')}</p>
  const outline = paper.items.some(item => item.question.includes('【考点摘要，非原题】'))
  const publicYear =
    paper.subject === '408' && paper.mode === 'real' && publicYears.includes(paper.year)
  const needsAnswers = paper.items.filter(
    item => !item.answer.trim() || !item.explanation.trim()
  ).length
  return (
    <>
      <section className={panel}>
        <p className={muted}>
          {paperName(paper)} · {paper.structure}
        </p>
        <h2 className="text-lg font-semibold">{paper.title}</h2>
        <p className={muted}>
          {t('{{count}} 题 · {{total}} 分', { count: paper.count, total: paper.total })}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <button
            className={primary}
            disabled={busy || !paper.count || outline}
            onClick={() => onPrint(false)}
          >
            <Download size={15} />
            {t('下载试卷 PDF')}
          </button>
          <button
            className={button}
            disabled={busy || !paper.count || outline || !!needsAnswers}
            onClick={() => onPrint(true)}
          >
            <Download size={15} />
            {t('下载解析 PDF')}
          </button>
          <button className={button} disabled={busy} onClick={onEdit}>
            <PencilLine size={15} />
            {t('编辑试卷')}
          </button>
        </div>
        {outline && (
          <p className={muted}>
            {t('结构标注用于分值统计和回测。请对照公开原卷作答，摘要不能作为试题打印。')}
            {publicYear && (
              <a
                target="_blank"
                rel="noopener noreferrer"
                className="ml-2 text-primary underline"
                href={'https://noobdream.com/media/upload/2019/11/15/' + paper.year + '408.pdf'}
              >
                {t('查看公开原卷 PDF（外部网站）')}
              </a>
            )}
          </p>
        )}
        {!!needsAnswers && !outline && (
          <p className={muted}>
            {t('还有 {{count}} 题缺少答案或解析，补齐后可下载解析卷。', { count: needsAnswers })}
          </p>
        )}
      </section>
      <PaperResults onDirty={onDirty} key={paper.id + ':' + paper.revision} paper={paper} />
      <ol className="space-y-3">
        {paper.items.map(item => (
          <li key={item.number} className={panel}>
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="font-semibold">
                {t('第 {{number}} 题', { number: item.number })} · {item.kind} ·{' '}
                {t('{{points}} 分', { points: item.points })}
              </h3>
              {paper.mode === 'real' && (
                <span className={muted}>{t('原卷第 {{page}} 页', { page: item.page })}</span>
              )}
            </div>
            <p className="whitespace-pre-wrap leading-7">{item.question}</p>
            <p className={muted}>
              {item.chapter} · {item.topic}
            </p>
            {(item.answer || item.explanation) && (
              <details className="space-y-2 border-t border-border pt-3 text-sm">
                <summary className="cursor-pointer font-medium text-primary">
                  {t('参考答案与解析')}
                </summary>
                {item.answer && <p className="whitespace-pre-wrap leading-6">{item.answer}</p>}
                {item.explanation && (
                  <p className="whitespace-pre-wrap leading-6">{item.explanation}</p>
                )}
              </details>
            )}
          </li>
        ))}
      </ol>
    </>
  )
}
