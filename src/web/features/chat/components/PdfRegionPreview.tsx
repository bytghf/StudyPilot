'use client'

import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { ZoomIn } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import Modal from '@/components/common/Modal'
import { requestVerifiedPage, type PdfResult } from '@/components/chat/VerifiedPdfPage'
import { kbPageTarget } from '@/lib/chat-file-link'
import { isPdfRect, type PdfRect } from '../model/pdf-selection'

type Props = { file: string; page: number; total?: number; rect: PdfRect; className: string }

export default function PdfRegionPreview({ file, page, total, rect, className }: Props) {
  const { t } = useTranslation()
  const [open, setOpen] = useState(false)
  const [result, setResult] = useState<PdfResult>()
  const [zoom, setZoom] = useState(1)
  const region = isPdfRect(rect) ? rect.join(',') : ''
  useEffect(() => {
    if (!open || !region) return
    const target = kbPageTarget(file + '#page=' + page)
    if (target) {
      const url = new URL(target.url, window.location.origin)
      url.searchParams.set('region', region)
      target.url = url.pathname + url.search
    }
    // 与整页共用版本、页数、超时和对象 URL 回收逻辑，不创建聊天附件。
    return requestVerifiedPage(target, { page, total }, false, setResult, () =>
      setResult({ available: false, failure: '所选页不存在，请重新打开原件。' })
    )
  }, [open, region, file, page, total])
  if (!region) return null
  return (
    <>
      <button
        type="button"
        className={className}
        aria-haspopup="dialog"
        onClick={() => {
          setResult(undefined)
          setZoom(1)
          setOpen(true)
        }}
      >
        <ZoomIn size={14} aria-hidden="true" />
        {t('放大核对')}
      </button>
      {open &&
        createPortal(
          <Modal isOpen title={t('核对框选区域')} width="xl" onClose={() => setOpen(false)}>
            <div className="space-y-3 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <p>{t('PDF 第 {{page}} 页 · 仅在本机查看，不发送问题。', { page })}</p>
                {result?.available && (
                  <div className="flex gap-1">
                    {[1, 2, 3].map(scale => (
                      <button
                        type="button"
                        key={scale}
                        className={className}
                        aria-pressed={zoom === scale}
                        onClick={() => setZoom(scale)}
                      >
                        {scale === 1 ? t('适应宽度') : scale + '×'}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              {!result ? (
                <p role="status">{t('正在读取框选原图…')}</p>
              ) : result.available ? (
                <div
                  tabIndex={0}
                  className="max-h-[60vh] overflow-auto rounded-md border border-[var(--border)] bg-white"
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    className="block h-auto max-w-none"
                    style={{ width: zoom * 100 + '%' }}
                    alt={t('框选原图')}
                    src={result.pagePreview.image}
                    onError={() =>
                      setResult({ available: false, failure: '无法显示框选原图，请重新打开。' })
                    }
                  />
                </div>
              ) : (
                <p role="alert">{t(result.failure)}</p>
              )}
            </div>
          </Modal>,
          document.body
        )}
    </>
  )
}
