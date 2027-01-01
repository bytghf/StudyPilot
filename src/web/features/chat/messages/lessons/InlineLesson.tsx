'use client'

import { memo, useMemo, useState } from 'react'
import { ChevronDown, ChevronLeft, ChevronRight, PanelsTopLeft } from 'lucide-react'
import { limits, parseLesson, type Lesson, type Point } from './lesson-model'
import s from './InlineLesson.module.css'

const colors = ['var(--ink)', 'var(--orange)', '#7873d8', '#147ec2', '#c64f85', '#979326']
const tick = (n: number) => String(Number(n.toPrecision(4)))

function Chart({ lesson, index }: { lesson: Lesson; index: number }) {
  const lines = lesson.steps[index].lines
  const [left, right] = limits(lesson.steps, 0)
  const [bottom, top] = limits(lesson.steps, 1)
  const x = (v: number) => 70 + (392 * (v - left)) / (right - left)
  const y = (v: number) => 205 - (181 * (v - bottom)) / (top - bottom)
  const text = (p: Point) => '(' + p.join(', ') + ')'
  return (
    <>
      <svg viewBox="0 0 516 236" role="img" aria-label={lesson.title} className={s.chart}>
        {[0, 0.25, 0.5, 0.75, 1].map(r => {
          const a = left + r * (right - left),
            b = bottom + r * (top - bottom)
          return (
            <g key={r} fill="currentColor" fontSize="13">
              <path
                d={'M70 ' + y(b) + ' H462 M' + x(a) + ' 24 V205'}
                stroke="currentColor"
                opacity=".12"
              />
              <text textAnchor="end" x={62} y={y(b) + 4}>
                {tick(b)}
              </text>
              <text textAnchor="middle" x={x(a)} y={225}>
                {tick(a)}
              </text>
            </g>
          )
        })}
        <path
          d={'M70 ' + y(0) + ' H462 M' + x(0) + ' 24 V205'}
          stroke="currentColor"
          opacity=".5"
          strokeWidth="1.5"
        />
        {lines.map(({ name, points }, i) => (
          <g key={i}>
            <polyline
              fill="none"
              stroke={colors[i]}
              strokeWidth="2.6"
              strokeLinejoin="round"
              points={points.map(([a, b]) => x(a) + ',' + y(b)).join(' ')}
            />
            {points.map((p, j) => (
              <circle
                key={j}
                cx={x(p[0])}
                cy={y(p[1])}
                r={points.length > 16 ? 2 : 3.7}
                fill={colors[i]}
              >
                <title>{name + ' ' + text(p)}</title>
              </circle>
            ))}
          </g>
        ))}
      </svg>
      <div className={s.legend}>
        {lines.map((series, i) => (
          <span key={i}>
            <i style={{ background: colors[i] }} />
            {series.name}
          </span>
        ))}
      </div>
      <details className={s.values}>
        <summary>查看坐标数据</summary>
        {lines.map((series, i) => (
          <div key={i}>
            {series.name}　{series.points.map(text).join('　')}
          </div>
        ))}
      </details>
    </>
  )
}

function Illustration({ lesson }: { lesson: Lesson }) {
  const [index, select] = useState(0)
  const step = lesson.steps[index]
  const count = lesson.steps.length
  const width = Math.max(0, ...step.rows.map(row => row.values.length))
  return (
    <details className={s.card} open data-study-lesson="model">
      <summary>
        <PanelsTopLeft size={17} aria-hidden />
        <strong>{lesson.title}</strong>
        <small>AI 图解</small>
        <ChevronDown size={16} aria-hidden />
      </summary>
      <div className={s.body}>
        {count > 1 && (
          <div className={s.bar}>
            <button type="button" disabled={index === 0} onClick={() => select(index - 1)}>
              <ChevronLeft size={15} />
              上一步
            </button>
            <span>
              {index + 1} / {count}
            </span>
            <button type="button" disabled={index === count - 1} onClick={() => select(index + 1)}>
              下一步
              <ChevronRight size={15} />
            </button>
          </div>
        )}
        {step.lines.length > 0 && <Chart lesson={lesson} index={index} />}
        {width > 0 && (
          <div className={s.scroll}>
            <table aria-label={lesson.title} style={{ minWidth: 78 + width * 45 }}>
              <tbody>
                {step.rows.map(({ name, values }, i) => (
                  <tr key={i}>
                    <th scope="row">{name}</th>
                    {values.map(({ text, active }, j) => (
                      <td key={j} className={active ? s.on : undefined}>
                        {text}
                      </td>
                    ))}
                    {values.length < width && <td colSpan={width - values.length} aria-hidden />}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {step.note && (
          <div className={s.note} aria-live="polite">
            {step.note}
          </div>
        )}
      </div>
    </details>
  )
}

export const InlineLesson = memo(function InlineLesson({ source }: { source: string }) {
  const lesson = useMemo(() => parseLesson(source), [source])
  if (!lesson)
    return (
      <div role="status" className={s.warning}>
        图解数据不完整，可点“补图”让助手重画。
      </div>
    )
  return <Illustration key={source} lesson={lesson} />
})
