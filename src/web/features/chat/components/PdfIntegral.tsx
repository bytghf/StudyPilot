'use client'

import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { ChartSpline, Download } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import Modal from '@/components/common/Modal'
import { apiFetch } from '@/lib/api'
import { kbPageTarget } from '@/lib/chat-file-link'
import type { PdfTextSelection } from '@/contracts/generated/turn-protocol'
import { isPdfSelection, samePdfSelection } from '../model/pdf-selection'

type Params = { lower: string; upper: string; power: number }
type Plot = {
  page: number
  source_hash: string
  parameters: Params
  origin: 'pdf' | 'manual' | 'selection'
  selection?: PdfTextSelection
  integral: string
  area: string
  png_base64: string
}
type Source = { file: string; page: number; image: string; selection?: PdfTextSelection }
const powers = ['x', 'x²', 'x³', 'x⁴', 'x⁵', 'x⁶']
const button =
  'rounded-lg border border-[var(--border)] px-3 py-2 text-sm font-medium hover:bg-[var(--muted)] disabled:opacity-50'
const field =
  'mt-1 block w-full min-w-0 rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 py-2 text-sm tabular-nums'
function valid(p?: Params) {
  return (
    !!p &&
    Number.isInteger(p.power) &&
    p.power >= 1 &&
    p.power <= 6 &&
    [p.lower, p.upper].every(
      value =>
        typeof value === 'string' &&
        /^[-+]?(?:\d{1,3}(?:\.\d{0,4})?|\.\d{1,4})$/.test(value) &&
        Math.abs(Number(value)) <= 100
    ) &&
    Number(p.lower) < Number(p.upper)
  )
}

function matches(
  plot: Plot,
  digest: string,
  page: number,
  manual?: Params,
  selected?: PdfTextSelection
) {
  const p = plot?.parameters
  return (
    plot?.page === page &&
    plot.source_hash === digest &&
    valid(p) &&
    plot.origin === (manual ? 'manual' : selected ? 'selection' : 'pdf') &&
    samePdfSelection(plot.selection, selected) &&
    (!manual ||
      (Number(p.lower) === Number(manual.lower) &&
        Number(p.upper) === Number(manual.upper) &&
        p.power === manual.power)) &&
    typeof plot.integral === 'string' &&
    /^-?\d+(?:\/[1-9]\d*)?$/.test(plot.integral) &&
    typeof plot.area === 'string' &&
    /^\d+(?:\/[1-9]\d*)?$/.test(plot.area) &&
    typeof plot.png_base64 === 'string' &&
    /^iVBORw0KGgo[A-Za-z0-9+/]+={0,2}$/.test(plot.png_base64)
  )
}

export default function PdfIntegral({ className, ...source }: Source & { className: string }) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  return (
    <>
      <button
        type="button"
        className={className}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <ChartSpline size={14} aria-hidden="true" />
        {t('积分区域')}
      </button>
      {open &&
        createPortal(
          <Modal
            isOpen
            title={t('积分区域')}
            width="xl"
            closeOnBackdrop={false}
            onClose={() => setOpen(false)}
          >
            <IntegralPanel
              key={JSON.stringify([source.file, source.page, source.selection])}
              {...source}
            />
          </Modal>,
          document.body
        )}
    </>
  )
}

function IntegralExplanation({ plot }: { plot: Plot }) {
  const { t } = useTranslation()
  const { lower, upper, power } = plot.parameters
  const degree = power + 1
  const exponent = '⁰¹²³⁴⁵⁶⁷'[degree]
  const term = (x: string) => (Number(x) < 0 ? '(' + x + ')' : x) + exponent
  const crosses = power % 2 === 1 && Number(lower) < 0 && Number(upper) > 0
  const below = power % 2 === 1 && Number(upper) <= 0
  return (
    <section
      aria-label={t('计算过程')}
      className="space-y-1 rounded-lg border border-[var(--border)] p-3 text-sm leading-6"
    >
      <h4 className="font-medium">{t('计算过程')}</h4>
      <p>
        {t('原函数')} {`F(x) = x${exponent} / ${degree}`}
      </p>
      <p className="break-words">
        {`F(${upper}) − F(${lower}) = [${term(upper)} − ${term(lower)}] / ${degree} = ${plot.integral}`}
      </p>
      {crosses ? (
        <>
          <p>{t('曲线在原点穿过 x 轴。求面积时，把左侧的负积分取反，再加上右侧的正积分。')}</p>
          <p className="break-words">
            {`S = [${term(lower)} + ${term(upper)}] / ${degree} = ${plot.area}`}
          </p>
        </>
      ) : below ? (
        <p>
          {t('曲线在 x 轴下方，面积取定积分的相反数。')} {`S = −(${plot.integral}) = ${plot.area}`}
        </p>
      ) : (
        <p>{t('区间内函数值非负，几何面积等于定积分。')}</p>
      )}
    </section>
  )
}

function IntegralPanel({ file, page, image, selection }: Source) {
  const { t } = useTranslation()
  const [params, setParams] = useState<Params>({ lower: '', upper: '', power: 2 })
  const [plot, setPlot] = useState<Plot>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [showPage, setShowPage] = useState(true)
  const active = useRef<AbortController | null>(null)
  useEffect(
    () => () => {
      active.current?.abort()
      active.current = null
    },
    []
  )
  function edit(changes: Partial<Params>) {
    setParams({ ...params, ...changes })
    setPlot(undefined)
    setError('')
  }
  async function draw(manual?: Params, selected?: PdfTextSelection) {
    if (active.current) return
    setError('')
    setPlot(undefined)
    const target = kbPageTarget(file + '#page=' + page)
    if (!target) return setError('无法核对原件版本，请重新打开课件。')
    if (manual && !valid(manual)) return setError('请填写有效的十进制数，下限应小于上限。')
    const url = new URL(target.url, window.location.origin)
    const body = {
      source_path: url.searchParams.get('source_path'),
      source_hash: target.digest,
      page,
      parameters: manual,
      selection: selected,
    }
    for (const name of ['source_path', 'source_hash', 'page']) url.searchParams.delete(name)
    const path = url.pathname.replace(/\/source-page$/, '/pdf-integral') + url.search
    const c = new AbortController()
    active.current = c
    setBusy(true)
    const timer = setTimeout(() => {
      c.abort()
      if (active.current === c) {
        active.current = null
        setBusy(false)
        setError('绘图超时，请重试。')
      }
    }, 30000)
    try {
      const response = await apiFetch(path, {
        method: 'POST',
        cache: 'no-store',
        signal: c.signal,
        skipAuthRedirect: true,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      })
      if (c.signal.aborted) return
      if (response.status === 422) {
        const error = await response.json().catch(() => null)
        if (c.signal.aborted) return
        setShowPage(true)
        if (!manual && error?.detail?.code === 'verify_power') {
          return setError('上下标可能与公式分行。请对照原图确认幂次，手动填写上下限和幂次后再绘图。')
        }
        return setError(
          manual
            ? '参数无法绘制，请核对数值。'
            : selected
              ? '选区中没有可核对的完整积分式。请重新划选完整的公式行，或对照原图手动填写。'
              : '本页无法确定唯一的积分式。可先划选并确认一道题的完整公式。无法划选时请对照原图手动填写。'
        )
      }
      if ([401, 403, 404, 409].includes(response.status))
        return setError('原件版本或访问权限已变动，请重新打开课件。')
      if (!response.ok) throw Error()
      const data: Plot = await response.json()
      if (c.signal.aborted) return
      if (!matches(data, target.digest, page, manual, selected))
        return setError('图形与本页或参数不符，请重新核对。')
      setParams(data.parameters)
      setPlot(data)
      setShowPage(false)
    } catch {
      if (!c.signal.aborted) setError('未能生成图形，请稍后重试。')
    } finally {
      clearTimeout(timer)
      if (active.current === c) {
        active.current = null
        setBusy(false)
      }
    }
  }
  const src = plot ? 'data:image/png;base64,' + plot.png_base64 : ''
  const formula = 'y = ' + powers[params.power - 1]
  return (
    <div className="space-y-4 p-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-medium">{t('PDF 第 {{page}} 页 · y = xⁿ', { page })}</p>
          <p className="mt-1 text-xs text-[var(--muted-foreground)]">
            {t('仅在本地核算，不发送问题，也不改动课件。')}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isPdfSelection(selection) && selection.kind === 'text' && selection.page === page && (
            <button
              type="button"
              disabled={busy}
              className={button}
              onClick={() => void draw(undefined, selection)}
            >
              {t('从选区读取')}
            </button>
          )}
          <button type="button" disabled={busy} className={button} onClick={() => void draw()}>
            {t('从本页读取')}
          </button>
        </div>
      </div>
      <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
        {t(
          '可读取单行公式（如 ∫₀² x dx），也可读取同一行或相邻两行写明的上下限与积分式。请对照原图核对参数。'
        )}
      </p>
      <div className="grid grid-cols-3 gap-2 text-xs">
        {(['lower', 'upper'] as const).map(key => (
          <label className="min-w-0" key={key}>
            {t(key === 'lower' ? '积分下限' : '积分上限')}
            <input
              className={field}
              type="text"
              autoComplete="off"
              disabled={busy}
              value={params[key]}
              onChange={e => edit({ [key]: e.target.value })}
              placeholder={key === 'lower' ? '−1' : '1'}
            />
          </label>
        ))}
        <label className="min-w-0">
          {t('幂次 n')}
          <select
            className={field}
            disabled={busy}
            value={params.power}
            onChange={e => edit({ power: Number(e.target.value) })}
          >
            {powers.map((x, i) => (
              <option value={i + 1} key={x}>
                {i + 1} · {x}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-[var(--muted-foreground)]">
          {t('范围 −100 至 100，最多 4 位小数。')}
        </p>
        <button
          type="button"
          className="rounded-lg bg-[var(--primary)] px-3 py-2 font-medium text-[var(--primary-foreground)] disabled:opacity-50"
          disabled={busy}
          onClick={() => void draw(params)}
        >
          {t('按参数绘图')}
        </button>
      </div>
      {busy && <p role="status">{t('正在核对原页并绘图…')}</p>}
      {error && (
        <p role="alert" className="text-amber-800 dark:text-amber-300">
          {t(error)}
        </p>
      )}
      {plot && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-3">
            <p className="font-medium">
              {t(
                plot.origin === 'pdf'
                  ? '本页提取'
                  : plot.origin === 'selection'
                    ? '选区提取'
                    : '手动参数'
              )}{' '}
              · {formula} · [{params.lower}, {params.upper}]
            </p>
            <a
              href={src}
              download={'积分区域-第' + page + '页.png'}
              className="inline-flex items-center gap-1 text-[var(--primary)] underline"
            >
              <Download size={14} aria-hidden="true" />
              {t('下载 PNG')}
            </a>
          </div>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            className="mx-auto max-h-[42vh] w-full rounded-lg bg-white object-contain"
            src={src}
            alt={formula + t(' 与 x 轴之间的积分区域')}
            onError={() => {
              setPlot(undefined)
              setError('图形无法显示，请重试。')
            }}
          />
          <dl className="grid gap-2 sm:grid-cols-2">
            {[
              [t('定积分'), plot.integral, t('x 轴下方的部分取负。')],
              [t('几何面积'), plot.area, t('上下两侧的面积相加。')],
            ].map(([title, value, note]) => (
              <div key={title} className="rounded-lg bg-[var(--muted)] p-3">
                <dt>{title}</dt>
                <dd className="my-1 break-all text-lg font-semibold tabular-nums">{value}</dd>
                <dd className="text-xs text-[var(--muted-foreground)]">{note}</dd>
              </div>
            ))}
          </dl>
          <IntegralExplanation plot={plot} />
        </>
      )}
      <div className="border-t border-[var(--border)] pt-3">
        <button
          type="button"
          className="font-medium text-[var(--primary)]"
          aria-expanded={showPage}
          onClick={() => setShowPage(!showPage)}
        >
          {t(showPage ? '收起原图' : '查看原图')}
        </button>
        {showPage && (
          <div className="mt-2 max-h-[45vh] overflow-auto rounded-lg border border-[var(--border)]">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img className="block w-full" src={image} alt={t('本页原图')} />
          </div>
        )}
      </div>
    </div>
  )
}
