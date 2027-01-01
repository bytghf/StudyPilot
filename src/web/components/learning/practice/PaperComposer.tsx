import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import {
  paperSubjects,
  type PaperComposition,
  type PaperSubject,
  type PaperSummary,
} from '@/lib/paper-api'
import { button, input, muted, panel, primary } from './DiagnosisCommon'

export function PaperComposer({
  subject,
  papers,
  busy,
  compose,
}: {
  subject: PaperSubject
  papers: PaperSummary[]
  busy: boolean
  compose: (config: PaperComposition, direct: boolean) => void
}) {
  const { t } = useTranslation()
  const [year, setYear] = useState(String(new Date().getFullYear()))
  const [focus, setFocus] = useState(subject === '408' ? 'full408' : 'fullmath')
  const maths = focus === 'fullmath'
  const full = focus === 'full408' || maths
  const [preferQuestions, setPreferQuestions] = useState(false)
  const [includeSections, setIncludeSections] = useState(false)
  const [difficulty, setDifficulty] = useState('standard')
  const [basic, setBasic] = useState('10')
  const [applied, setApplied] = useState('3')
  const sum = full ? 150 : Number(basic) * 2 + Number(applied) * 10
  const sameYear = papers.filter(
    p => p.year === Number(year) && p.subject === subject && p.mode === 'sample'
  )
  const edition = Math.max(0, ...sameYear.map(p => p.edition ?? 1)) + 1
  const taken = edition > 999 || sameYear.some(p => p.sealed)
  return (
    <details className={panel}>
      <summary className="cursor-pointer font-semibold">
        {t('组一套原创模拟卷')} · {paperSubjects[subject]}
      </summary>
      <p className={muted}>
        {t(
          '直接保存整卷后可分别下载试卷和解析，无需提前看答案。新卷单独编号，回测只使用每年第一套样卷。'
        )}
      </p>
      <form
        className="mt-3 space-y-3"
        onSubmit={event => {
          event.preventDefault()
          if (taken || !sum || sum > 150 || busy) return
          compose(
            {
              subject,
              year: Number(year),
              focus,
              difficulty,
              ...(full && preferQuestions ? { prefer_questions: true } : {}),
              ...(full && preferQuestions && includeSections ? { include_sections: true } : {}),
              edition,
              basic: maths ? 16 : full ? 40 : Number(basic),
              applied: maths ? 6 : full ? 7 : Number(applied),
            },
            full && (event.nativeEvent as SubmitEvent).submitter?.getAttribute('value') === 'save'
          )
        }}
      >
        <div className="grid gap-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
          <label>
            {t('样卷年份')}
            <input
              required
              type="number"
              className={input + ' mt-1'}
              min="1980"
              max="2100"
              value={year}
              onChange={e => setYear(e.target.value)}
            />
          </label>
          <label>
            {t('组卷范围')}
            <select
              className={input + ' mt-1'}
              value={focus}
              onChange={e => setFocus(e.target.value)}
            >
              {subject === '408' && <option value="full408">{t('四科整卷（2010 年结构）')}</option>}
              {subject !== '408' && <option value="fullmath">{t('数学整卷')}</option>}
              <option value="adaptive">{t('根据学情强化薄弱点')}</option>
              <option value="mixed">
                {subject === '408' ? t('二级页表与滑动窗口') : t('定积分与面积')}
              </option>
              {subject === '408' && (
                <>
                  <option value="paging">{t('二级页表寻址')}</option>
                  <option value="arq">{t('GBN 与 SR')}</option>
                </>
              )}
            </select>
          </label>
          {full ? (
            <>
              <label>
                {t('难度')}
                <select
                  className={input + ' mt-1'}
                  value={difficulty}
                  onChange={e => setDifficulty(e.target.value)}
                >
                  <option value="basic">{t('基础')}</option>
                  <option value="standard">{t('标准')}</option>
                  <option value="challenge">{t('提高')}</option>
                </select>
              </label>
              <p className={muted}>
                {maths
                  ? subject === 'math1'
                    ? t('10 道选择、6 道填空、6 道解答。高数 96 分，线代、概率统计各 27 分。')
                    : t('10 道选择、6 道填空、6 道解答。高数 123 分，线代 27 分。')
                  : t(
                      '单选 40 题，共 80 分。综合 7 题，共 70 分。数据结构、组成原理、操作系统、网络依次为 45、45、35、25 分。'
                    )}
              </p>
            </>
          ) : (
            <>
              <label>
                {t('填空题数（每题 2 分）')}
                <input
                  type="number"
                  required
                  min="0"
                  max="40"
                  className={input + ' mt-1'}
                  value={basic}
                  onChange={e => setBasic(e.target.value)}
                />
              </label>
              <label>
                {t('计算题数（每题 10 分）')}
                <input
                  type="number"
                  required
                  min="0"
                  max="15"
                  className={input + ' mt-1'}
                  value={applied}
                  onChange={e => setApplied(e.target.value)}
                />
              </label>
            </>
          )}
        </div>
        {full && (
          <div className="space-y-1">
            <label className="flex cursor-pointer items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                checked={preferQuestions}
                onChange={event => {
                  setPreferQuestions(event.target.checked)
                  setIncludeSections(false)
                }}
                className="size-4 accent-primary"
              />
              {t('优先覆盖我的疑问')}
            </label>
            {preferQuestions && (
              <label className="flex cursor-pointer items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={includeSections}
                  onChange={event => setIncludeSections(event.target.checked)}
                  className="size-4 accent-primary"
                />
                {subject === '408' ? t('同时汇总未归档的 408 专栏') : t('同时汇总未归档的数学专栏')}
              </label>
            )}
            <p className={muted}>
              {t(
                '参考近 30 天的提问，优先考虑自述错误和多轮困惑，最多选取 8 个考点。题型和分值不变，匹配不到时照常组卷。'
              )}
            </p>
          </div>
        )}
        {focus === 'adaptive' && (
          <p className={muted}>
            {t(
              '仅参考本机独立作答中仍需补练的步骤。优先安排对应基础题和同专题计算题，不自动发送学习记录。'
            )}
          </p>
        )}
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <button
            type="submit"
            disabled={busy || taken || sum <= 0 || sum > 150}
            className={full ? button : primary}
          >
            {t('生成并校对')}
          </button>
          {full && (
            <button type="submit" value="save" disabled={busy || taken} className={primary}>
              {t('生成并保存整卷')}
            </button>
          )}
          <span>
            {t('共 {{count}} 题 · {{sum}} 分', {
              count: maths ? 22 : full ? 47 : Number(basic) + Number(applied),
              sum,
            })}
          </span>
          {taken ? (
            <span>{t('该年有封存样卷或已达保存上限，请换一年。')}</span>
          ) : (
            <span>{t('第 {{edition}} 套', { edition })}</span>
          )}
          {(sum <= 0 || sum > 150) && <span>{t('总分应大于 0 且不超过 150 分。')}</span>}
        </div>
      </form>
    </details>
  )
}
