import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { PaperSummary } from '@/lib/paper-api'
import { panel, muted } from './DiagnosisCommon'
import { PaperBacktest } from './PaperBacktest'

export function PaperTools({ papers, workspace }: { papers: PaperSummary[]; workspace: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const available = papers.filter(p => !p.sealed && p.count > 0)
  const real = available.filter(p => p.mode === 'real').length
  // 封存状态或卷面版本变化时抛弃内存中的旧报告，重新查询可见计划。
  const scope = JSON.stringify([workspace, papers.map(p => [p.id, p.revision, p.sealed]).sort()])
  return (
    <details className={panel} onToggle={e => setOpen(e.currentTarget.open)}>
      <summary className="cursor-pointer font-semibold">
        {t('同卷种历史回测')}
        <span className={muted + ' ml-2 inline-block font-normal'}>
          {t('可用真题 {{real}} 套 · 原创样卷 {{sample}} 套', {
            real,
            sample: available.length - real,
          })}
        </span>
      </summary>
      {open && <PaperBacktest key={scope} papers={papers} workspace={workspace} />}
    </details>
  )
}
